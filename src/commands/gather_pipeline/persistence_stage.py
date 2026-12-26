from __future__ import annotations

from dataclasses import asdict, replace
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import portalocker

from src.ai.action_extractor import ActionExtractor, ActionExtractorError
from src.commands.gather_pipeline.models import PersistenceStageInput, PersistenceStageResult
from src.core.action_extractor_basic import extract_actions_from_signals, is_canonical_meeting_action_source, normalize_action_owner_alias
from src.core.action_tracker import append_action, build_action_id
from src.core.decision_extractor_basic import extract_decisions_from_signals
from src.core.decision_register import upsert_decisions
from src.core.incident_journal_store import append_incident_entry
from src.core.gather_unfinished import fence_gather_write
from src.core.m365_payload_support import has_provisional_workiq_identity
from src.core.models_v2 import IncidentEntry, Program, ReviewPolicy, Signal, SignalReviewDecision, Workstream
from src.core.program_fact_store import build_natural_key, load_program_facts, project_action_items
from src.core.program_paths import get_dedup_drop_log_path
from src.core.signal_classification import classify_signal
from src.core.signal_dedup import build_deterministic_signal_id, dedupe_signals_with_audit
from src.core.signal_ref_utils import widen_ws_wi_refs
from src.core.signal_review import (
    compute_auto_approval_policies, signal_can_be_auto_approved, signal_is_approved_for_evidence, write_autonomy_audit_entries,
)
from src.core.store_protocols import AtomicSignalBatchStore


log = logging.getLogger(__name__)


def run_persistence_stage(stage_input: PersistenceStageInput) -> PersistenceStageResult:
    candidate_signals = tuple(
        signal
        for signal in stage_input.candidate_signals
        if not (
            signal.source.startswith("workiq/")
            and has_provisional_workiq_identity(signal.metadata)
        )
    )
    rejected_preview_count = len(stage_input.candidate_signals) - len(candidate_signals)
    if rejected_preview_count:
        log.warning(
            "Excluded %s WorkIQ preview-only signal(s) from persistence and downstream extraction.",
            rejected_preview_count,
        )
    existing_signals = stage_input.existing_signals
    if stage_input.gather_run_id is not None:
        candidate_signals = tuple(
            classify_signal(widen_ws_wi_refs(signal, stage_input.workstreams))
            for signal in candidate_signals
        )
        existing_signals = tuple(classify_signal(signal) for signal in existing_signals)
    dedup_result = dedupe_signals_with_audit(
        candidate_signals,
        existing_signals=existing_signals,
    )
    # Stamp every genuinely new signal (from
    # any channel -- they all funnel through this single persistence stage)
    # with the current gather-run.v1 manifest run_id, so a future activated
    # reader can filter to signals from committed runs only. None when this
    # stage runs outside gather_program()'s lifecycle wrapper.
    new_signals = tuple(
        _stamp_gather_signal(
            signal,
            workstreams=stage_input.workstreams,
            gather_run_id=stage_input.gather_run_id,
        )
        for signal in dedup_result.signals
    )
    if not stage_input.dry_run and dedup_result.drop_log:
        fence_gather_write("dedup")
        write_dedup_drop_log(
            stage_input.program_id,
            dedup_result.drop_log,
            programs_root=stage_input.programs_root,
        )

    if not stage_input.dry_run:
        fence_gather_write("signals")
        if stage_input.gather_run_id is not None and isinstance(stage_input.signal_store, AtomicSignalBatchStore):
            stage_input.signal_store.append_atomic(
                stage_input.program_id,
                tuple(classify_signal(signal) for signal in new_signals),
                replace_failed_since=stage_input.signal_window_start,
                replace_failed_until=stage_input.current_time,
            )
        else:
            for signal in new_signals:
                classified = classify_signal(signal)
                if stage_input.gather_run_id is None:
                    stage_input.signal_store.append(classified)
                else:
                    stage_input.signal_store.append(classified, append_only=True)
        fence_gather_write("incidents")
        for entry in build_incident_entries(new_signals, recorded_at=stage_input.current_time):
            append_incident_entry(entry, programs_root=stage_input.programs_root)

    usable_signals = new_signals
    if any((signal.metadata or {}).get("label_unverified") is True for signal in new_signals):
        reviews = stage_input.signal_store.read_reviews(stage_input.program_id)
        usable_signals = tuple(
            signal for signal in new_signals
            if (signal.metadata or {}).get("label_unverified") is not True
            or signal_is_approved_for_evidence(signal, reviews)
        )
    non_meeting_signals = tuple(
        signal for signal in usable_signals if not is_canonical_meeting_action_source(signal)
    )
    if not stage_input.dry_run and stage_input.program.ai is not None and stage_input.program.ai.enabled:
        extracted_actions = list(
            stage_input.ai_action_extractor(stage_input.program, non_meeting_signals)
            if stage_input.ai_action_extractor is not None
            else extract_actions_with_ai(
                stage_input.program, non_meeting_signals, programs_root=stage_input.programs_root,
            )
        )
    else:
        extracted_actions = list(
            extract_actions_from_signals(non_meeting_signals, program_id=stage_input.program_id)
        )

    if not stage_input.dry_run:
        fence_gather_write("actions")
        fact_promotion_candidates: list[tuple[str, str]] = []
        filtered_snapshot = load_program_facts(
            stage_input.program_id,
            programs_root=stage_input.programs_root,
            fact_types=("action.item",),
            require_committed_gather_run=stage_input.gather_run_id is not None,
            _recover_uncommitted_supersessions=stage_input.gather_run_id is not None,
        )
        existing_actions = {
            action.id: action
            for action in project_action_items(filtered_snapshot)
        }
        existing_action_ids = set(existing_actions)
        if stage_input.gather_run_id is not None:
            # The legacy action shim is not run-filtered: an action written only by
            # an uncommitted run must still be re-stamped by this run.
            from src.core.gather_run_manifest import get_verified_committed_run_ids

            committed_run_ids = get_verified_committed_run_ids(
                stage_input.program_id, programs_root=stage_input.programs_root,
            )
            uncommitted_ids = {
                str(fact.payload["id"])
                for fact in load_program_facts(
                    stage_input.program_id,
                    programs_root=stage_input.programs_root, fact_types=("action.item",),
                ).facts
                if fact.fact_type == "action.item"
                and fact.gather_run_id is not None and fact.gather_run_id not in committed_run_ids
            }
            existing_action_ids -= uncommitted_ids
            recovered_ids = {
                str(fact.payload["id"])
                for fact in filtered_snapshot.facts
                if fact.fact_type == "action.item" and not fact.fact_id.startswith("shimf_")
            }
            for action_id in uncommitted_ids:
                if action_id not in recovered_ids:
                    existing_actions.pop(action_id, None)
        signals_by_id = {signal.id: signal for signal in new_signals}
        signal_aliases: dict[str, set[str]] = {}
        if stage_input.gather_run_id is not None:
            for signal in candidate_signals:
                signal_aliases.setdefault(build_deterministic_signal_id(signal), set()).add(signal.id)
        for action in extracted_actions:
            if action.id in existing_action_ids:
                continue
            action_signal = signals_by_id.get(action.source_signal_id) if action.source_signal_id is not None else None
            sender = action_signal.metadata.get("sender_alias") if action_signal is not None and action_signal.metadata is not None else None
            if action.owner_alias == "unknown" and isinstance(sender, str) and (sender_alias := normalize_action_owner_alias(sender)):
                legacy_id = build_action_id(
                    stage_input.program_id, text=action.text, owner_alias=sender_alias,
                    due_date=action.due_date, source_signal_id=action.source_signal_id,
                    workstream_id=action.workstream_id, linked_work_item_ids=action.linked_work_item_ids,
                )
                legacy = existing_actions.get(legacy_id)
                if legacy is not None and (
                    legacy.source_signal_id == action.source_signal_id
                    or legacy.source_signal_id in signal_aliases.get(action.source_signal_id or "", ())
                ):
                    log.warning("Action %s has a legacy inferred owner; retained for operator review.", legacy_id)
                    continue
            append_action(
                stage_input.program_id, action,
                programs_root=stage_input.programs_root, correlation_id=stage_input.correlation_id,
                gather_run_id=stage_input.gather_run_id,
            )
            fact_promotion_candidates.append((
                "action.item",
                build_natural_key(
                    "action.item",
                    entity_refs=(f"ACTION:{action.id}",),
                    scope="program",
                ),
            ))
            existing_action_ids.add(action.id)

        extracted_decisions = extract_decisions_from_signals(usable_signals, program_id=stage_input.program_id)
        if extracted_decisions:
            fence_gather_write("decisions")
            for decision in extracted_decisions:
                entity_refs = tuple(decision.entity_refs) or (f"DECISION:{decision.id}",)
                fact_promotion_candidates.append((
                    "decision.entry",
                    build_natural_key(
                        "decision.entry",
                        entity_refs=entity_refs,
                        scope="program",
                    ),
                ))
            upsert_decisions(
                stage_input.program_id, extracted_decisions,
                programs_root=stage_input.programs_root, correlation_id=stage_input.correlation_id,
                gather_run_id=stage_input.gather_run_id,
            )
        if stage_input.gather_run_id is not None and fact_promotion_candidates:
            from src.core.gather_run_manifest import write_staging_fact_promotion_candidates

            fence_gather_write("candidates")
            write_staging_fact_promotion_candidates(
                stage_input.program_id,
                stage_input.gather_run_id,
                tuple(fact_promotion_candidates),
                programs_root=stage_input.programs_root,
            )

    auto_reviews_written = 0
    pending_review = 0
    if not stage_input.dry_run:
        fence_gather_write("reviews")
    for signal in new_signals:
        if not signal_can_be_auto_approved(signal):
            pending_review += 1
            continue
        if stage_input.dry_run:
            continue
        stage_input.signal_store.append_review(
            stage_input.program_id,
            SignalReviewDecision(
                signal_id=signal.id,
                decision="approved",
                reviewed_at=stage_input.current_time,
                reviewed_by="system",
                note=None,
            ),
        )
        auto_reviews_written += 1

    if not stage_input.dry_run:
        try:
            fence_gather_write("review_policy")
            all_signals_for_review = stage_input.signal_store.read(stage_input.program_id)
            gathered_review_states = stage_input.signal_store.read_reviews(stage_input.program_id)
            auto_policy_changes = compute_auto_approval_policies(all_signals_for_review, gathered_review_states)
            if auto_policy_changes:
                for signal_id, new_policy in auto_policy_changes.items():
                    if new_policy != ReviewPolicy.AUTO_APPROVED or signal_id in gathered_review_states:
                        continue
                    matched_signal = next((candidate for candidate in all_signals_for_review if candidate.id == signal_id), None)
                    if matched_signal is None:
                        continue
                    stage_input.signal_store.append_review(
                        stage_input.program_id,
                        SignalReviewDecision(
                            signal_id=signal_id,
                            decision="approved",
                            reviewed_at=stage_input.current_time,
                            reviewed_by="auto_enforcement",
                            note="Promoted by adaptive auto-approval policy (FR-SG-38)",
                        ),
                    )
                write_autonomy_audit_entries(
                    stage_input.program_id,
                    auto_policy_changes,
                    programs_root=stage_input.programs_root,
                )
        except Exception as exc:
            # WS-13 PB-5: governance writes MUST be loud. The autonomy audit
            # is the substrate for trust decisions; a silent failure here
            # would let auto-approved actions land without an audit trail.
            # Surface the failure as a structured warning the stage result
            # can carry into gather_state.json + doctor, and re-raise
            # (the stage caller decides whether to force through).
            log.error(
                "WS-13 PB-5: autonomy audit write failed for program %s: %s",
                stage_input.program_id,
                exc,
            )
            raise

    return PersistenceStageResult(
        new_signals=new_signals,
        pending_review=pending_review,
        auto_reviews_written=auto_reviews_written,
        extracted_action_count=len(extracted_actions),
    )


def _stamp_gather_signal(
    signal: Signal,
    *,
    workstreams: tuple[Workstream, ...],
    gather_run_id: str | None,
) -> Signal:
    """Attach gather lineage and canonicalize only manifest-backed signals.

    Legacy/manual callers that do not have a gather manifest retain their
    source IDs unchanged.  Once a signal is emitted through the lifecycle
    wrapper, its semantic content—not a transient extractor ID—becomes its
    durable identity.
    """
    widened = widen_ws_wi_refs(signal, workstreams)
    if gather_run_id is None:
        return widened
    return replace(
        widened,
        id=build_deterministic_signal_id(widened),
        gather_run_id=gather_run_id,
    )


def write_dedup_drop_log(program_id: str, drop_log: tuple, *, programs_root: Path) -> None:
    path = get_dedup_drop_log_path(program_id, programs_root=programs_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        portalocker.lock(handle, portalocker.LOCK_EX)
        try:
            for event in drop_log:
                handle.write(json.dumps(asdict(event)) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        finally:
            portalocker.unlock(handle)


def build_incident_entries(
    signals: tuple[Signal, ...],
    *,
    recorded_at: datetime,
) -> tuple[IncidentEntry, ...]:
    entries: list[IncidentEntry] = []
    for signal in signals:
        if signal.source.strip().lower() != "icm":
            continue
        incident_id = incident_id_from_signal(signal)
        if incident_id is None:
            continue
        metadata = signal.metadata or {}
        ado_entity_refs = tuple(
            ref
            for ref in signal.entity_refs
            if ref.upper().startswith("WI:")
        )
        linked_work_item_ids = tuple(
            int(ref.split(":", 1)[1])
            for ref in ado_entity_refs
            if ref.split(":", 1)[1].isdigit()
        )
        entries.append(
            IncidentEntry(
                program_id=signal.program_id,
                incident_id=incident_id,
                signal_id=signal.id,
                observed_at=signal.timestamp,
                recorded_at=recorded_at,
                belief_change_summary=signal.text,
                workstream_id=signal.workstream_id,
                owning_team=str(metadata.get("owning_team", "")).strip() or None,
                severity=_severity_from_value(metadata.get("severity")),
                source_path=str(metadata.get("source_path", "")).strip() or None,
                query_id=str(metadata.get("query_id", "")).strip() or None,
                linked_work_item_ids=linked_work_item_ids,
                ado_entity_refs=ado_entity_refs,
                raw_ref=signal.raw_ref,
                confidence=signal.confidence,
            )
        )
    return tuple(entries)


def incident_id_from_signal(signal: Signal) -> str | None:
    metadata = signal.metadata or {}
    incident_value = metadata.get("incident_id")
    if incident_value not in (None, ""):
        return str(incident_value).strip() or None
    for entity_ref in signal.entity_refs:
        if entity_ref.upper().startswith("ICM:"):
            return entity_ref.split(":", 1)[1].strip() or None
    if signal.raw_ref is not None and signal.raw_ref.lower().startswith("icm:"):
        return signal.raw_ref.split(":", 1)[1].strip() or None
    return None


def extract_actions_with_ai(
    program: Program, signals: tuple[Signal, ...], *, programs_root: Path | None = None,
) -> tuple:
    if program.ai is None or not program.ai.enabled or not signals:
        return ()
    try:
        extractor = ActionExtractor.from_program(program)
    except (ActionExtractorError, RuntimeError):
        log.warning("AI action extraction skipped: not configured.")
        return ()
    try:
        return extractor.extract_actions(program_id=program.id, signals=signals, programs_root=programs_root)
    except (ActionExtractorError, RuntimeError):
        log.warning("AI action extraction skipped: failed.")
        return ()


def _severity_from_value(raw_value: object) -> int:
    if raw_value is None:
        return 0
    text = str(raw_value).strip()
    match = next((char for char in text if char.isdigit()), None)
    return int(match) if match is not None else 0
