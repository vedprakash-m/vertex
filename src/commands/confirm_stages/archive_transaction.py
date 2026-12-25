from __future__ import annotations

from collections.abc import Mapping
from contextlib import nullcontext, suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from src.core.analytics_store import mark_analytics_dirty, project_confirmed_issue, record_override
from src.core.archive_signing import (
    get_archive_signing_key,
    manifest_signature_sidecar_path,
    sign_manifest_file,
    write_signature_record,
)
from src.core.archive_store import ConfirmedIssueArchivePaths
from src.core.archive_store import find_latest_confirmed_entry, read_archive_index
from src.core.checkpoint_store import create_checkpoint_snapshot
from src.core.exceptions import ConfigError
from src.core.fact_sor_state import get_fact_sor_state_path
from src.core.knowledge_store import get_shared_knowledge_root
from src.core.measurement_spine import IssueMetrics, write_issue_metrics
from src.core.program_fact_store import ProgramFactStore, _resolve_fact_db_root, load_program_facts, persist_program_fact_snapshot, resolve_fact_sor_mode
from src.core.ledger.event_log import ConfidenceTier, TemporalConfidence, build_event_envelope, read_events, write_event
from src.core.ledger.program_views import project_program_events
from src.core.ledger.source_refs import NewsletterRef, OperatorAssertionRef
from src.core.projections.snapshot_manager import build_baseline_hardlock_event, write_projection_snapshot
from src.core.section_proposal_store import ACCEPTED_PROPOSALS_FILENAME, load_proposals, write_accepted_proposals_archive
from src.core.semantic_index import mark_semantic_index_dirty, update_archive_semantic_index_for_issue
from src.core.signal_classification import SignalClass
from src.core.snapshot_store import ArchiveLock, get_archive_root, recover_staging, write_followthrough_record
from src.core.gather_state_store import load_gather_state
from src.core.maturity_engine import try_advance_earned_autonomy
from src.core.overrides_store import _load_overrides_from_path
from src.core.workspace_lease import cooperative_capture_fence

if TYPE_CHECKING:
    from src.commands.confirm_stages.draft_loaders import ConfirmDraftManifest
    from src.core.config_loader import ReportBundle
    from src.core.quality_gates import QualityGateReport


Artifacts = tuple[Any, ...]
SignalClassFn = Callable[[Any], Any]
SignalMetricFn = Callable[[Any], float | None]
ContextSnapshotWriter = Callable[..., None]
ContinuationPathLoader = Callable[..., Path | None]
ConfirmedEmlBuilder = Callable[..., bytes | None]
ClaimTrackerRecorder = Callable[..., tuple[str, ...]]
ProgramPolicyBoolFn = Callable[[Any], bool]
OptimizationProposalWriter = Callable[..., None]
RiskUpserter = Callable[..., object]
OverridesPathResolver = Callable[..., Path]
SemanticIndexUpdater = Callable[..., object]
DirtyMarker = Callable[..., object]
GatherStateLoader = Callable[..., Any]
SnapshotWriter = Callable[..., Path]
ArchiveWriter = Callable[..., ConfirmedIssueArchivePaths]
LedgerProjectionWriter = Callable[..., Any]
LedgerSnapshotWriter = Callable[..., Any]
LedgerEventReader = Callable[..., tuple[Any, ...]]
LedgerEventWriter = Callable[..., Any]


@dataclass(frozen=True, slots=True)
class ArchiveTransactionResult:
    archive_paths: ConfirmedIssueArchivePaths
    warnings: tuple[str, ...]


def evidence_fence_resources(
    *,
    program_id: str | None,
    programs_root: Path,
    draft_state: Mapping[str, Any],
    db_root: Path | None,
    effective_family_modes: tuple[tuple[str, str], ...] | None,
) -> tuple[Path, ...]:
    if program_id is None:
        return ()
    resources: list[Path] = []
    is_lookback = draft_state.get("edition_type") == "lookback"
    if "program_fact_snapshot" in draft_state:
        resources.append(ProgramFactStore(program_id, db_root=db_root).db_path)
    if not is_lookback and effective_family_modes is not None:
        resources.append(get_fact_sor_state_path(program_id, programs_root=programs_root))
    workstream_mode = dict(effective_family_modes or ()).get("workitem.state")
    if (
        draft_state.get("program_context_sha256") is not None
        or (workstream_mode is not None and workstream_mode != "legacy")
    ):
        resources.extend((
            ProgramFactStore(program_id, db_root=_resolve_fact_db_root(programs_root)).db_path,
            get_fact_sor_state_path(program_id, programs_root=programs_root),
            programs_root / program_id / "ledger",
            get_shared_knowledge_root(programs_root),
        ))
    return tuple(resources)


def revalidate_evidence(
    *,
    edition_name: str,
    issue_number: int,
    reports_root: Path,
    programs_root: Path,
    program_id: str | None,
    draft_state: Mapping[str, Any],
    draft_manifest: ConfirmDraftManifest,
    db_root: Path | None,
    effective_family_modes: tuple[tuple[str, str], ...] | None,
    load_bundle_fn: Callable[..., ReportBundle],
    hash_jsonable_fn: Callable[[Any], str],
    evaluate_fact_drift_fn: Callable[..., QualityGateReport],
    validate_pinned_gather_run_fn: Callable[..., tuple[str, ...]],
) -> None:
    current_bundle = load_bundle_fn(
        edition_name, reports_root=reports_root, programs_root=programs_root,
    )
    if hash_jsonable_fn(current_bundle.config) != draft_manifest.config_hash:
        raise ConfigError(
            "Confirmation configuration changed before archive write. "
            "Re-run `vertex report --dry-run` and review the updated draft before confirming."
        )
    fact_drift = evaluate_fact_drift_fn(
        draft_state=draft_state,
        program_id=program_id,
        db_root=db_root,
        edition_name=edition_name,
        issue_number=issue_number,
        milestone_assessments=draft_manifest.milestone_assessments,
        milestone_trajectory_snapshot=draft_manifest.milestone_trajectory_snapshot,
        programs_root=programs_root,
        effective_family_modes=effective_family_modes,
    )
    evidence_failures = tuple(result.message for result in fact_drift.failing_results)
    if program_id is not None:
        evidence_failures += validate_pinned_gather_run_fn(
            program_id,
            gather_run_id=draft_state.get("gather_run_id"),
            gather_run_hash=draft_state.get("gather_run_hash"),
            programs_root=programs_root,
        )
    if evidence_failures:
        raise ConfigError("Confirmation evidence changed before archive write: " + "; ".join(evidence_failures))
    expected_program_context_sha256 = draft_state.get("program_context_sha256")
    if expected_program_context_sha256 is not None and (
        current_bundle.program_context is None
        or hash_jsonable_fn(current_bundle.program_context) != expected_program_context_sha256
    ):
        raise ConfigError(
            "Confirmation program context changed or became unavailable before archive write. "
            "Re-run `vertex report --dry-run` and review the updated draft before confirming."
        )


def execute_archive_transaction(
    *,
    edition_name: str,
    issue_number: int,
    confirmed_at: datetime,
    warnings: tuple[str, ...],
    archive_root: Path,
    programs_root: Path,
    reports_root: Path,
    approved_signals: tuple[Any, ...],
    artifacts: tuple[Any, ...],
    bundle: Any,
    manifest: Any,
    overrides_document: Any,
    vitality_archive_entry: Any,
    chart_cache_entries: dict[str, dict[str, Any]] | None,
    review_status_path: Path,
    narrative_dir: Path,
    program_id: str | None,
    resolved_v2: Any,
    legacy_regex_extractor: bool,
    extraction_result: Any,
    extraction_mode: str,
    evidence_fence_resources: tuple[Path, ...],
    revalidate_evidence_fn: Callable[[], None],
    build_confirmed_eml_bytes_fn: ConfirmedEmlBuilder,
    write_confirmed_fn: SnapshotWriter,
    write_confirmed_issue_fn: ArchiveWriter,
    get_overrides_path_fn: OverridesPathResolver,
    load_draft_continuation_contract_path_fn: ContinuationPathLoader,
    write_context_snapshot_for_issue_fn: ContextSnapshotWriter,
    record_confirmed_claims_for_v2_fn: ClaimTrackerRecorder,
    semantic_index_enabled_fn: ProgramPolicyBoolFn,
    update_archive_semantic_index_for_issue_fn: SemanticIndexUpdater,
    mark_semantic_index_dirty_fn: DirtyMarker,
    write_optimization_proposals_fn: OptimizationProposalWriter,
    load_gather_state_fn: GatherStateLoader,
    compute_source_health_pct_fn: SignalMetricFn,
    compute_provenance_confidence_fn: SignalMetricFn,
    get_signal_class_fn: SignalClassFn,
    upsert_risk_from_signal_fn: RiskUpserter,
    confirmed_by: str = "vertex.confirm",
    project_program_events_fn: LedgerProjectionWriter = project_program_events,
    write_projection_snapshot_fn: LedgerSnapshotWriter = write_projection_snapshot,
    read_events_fn: LedgerEventReader = read_events,
    write_event_fn: LedgerEventWriter = write_event,
    confirmed_eml_bytes: bytes | None = None,
    confirmed_html_bytes: bytes | None = None,
    confirmed_md_bytes: bytes | None = None,
    revalidate_candidate_fn: Callable[[], None] | None = None,
    review_status_bytes: bytes | None = None,
    followthrough_record: Any = None,
    acquire_lock: bool = True,
    removed_sections: tuple[str, ...] | None = None,
    use_structured_runner: bool = False,
    confirmation_gather_mark: Any = None,
) -> ArchiveTransactionResult:
    selected_root_kwargs = {"programs_root": programs_root} if resolved_v2 is not None else {}
    edition_root = get_archive_root(edition_name, archive_root, **selected_root_kwargs)
    with ArchiveLock(edition_root) if acquire_lock else nullcontext():
        with cooperative_capture_fence(*evidence_fence_resources):
            from src.core.baseline_lock import assert_issue_unlocked
            assert_issue_unlocked(issue_number, target_path=edition_root / "snapshots" / f"issue_{issue_number:03d}.snapshot.json", artifact="confirmed snapshot")
            if any(entry.issue_number == issue_number and entry.kind == "confirmed" for entry in read_archive_index(edition_name, archive_root, **selected_root_kwargs).issues):
                raise ConfigError(f"Issue {issue_number} is already confirmed.")
            if (edition_root / "staging").exists() or (edition_root / ".staging-cleanup").exists():
                pending = recover_staging(edition_name, issue_number, archive_root, **selected_root_kwargs)
                if pending is not None:
                    raise ConfigError(f"Finish the interrupted confirmation of issue {pending:03d} before starting another.")
            revalidate_evidence_fn()
            if revalidate_candidate_fn is not None:
                revalidate_candidate_fn()
            if program_id is not None:
                from src.core.gather_unfinished import require_finished_gather
                require_finished_gather(program_id, programs_root, since=confirmation_gather_mark)
            create_checkpoint_snapshot(program_id, issue_number, programs_root=programs_root) if program_id is not None else None

            staged_snapshot_path = write_confirmed_fn(
                edition=edition_name,
                issue_number=issue_number,
                snapshot=artifacts[2],
                archive_root=archive_root,
                promote=False,
                acquire_lock=False,
                **selected_root_kwargs,
            )
            try:
                revalidate_evidence_fn()
                if revalidate_candidate_fn is not None:
                    revalidate_candidate_fn()
            except BaseException:
                staged_snapshot_path.unlink(missing_ok=True)
                recover_staging(edition_name, issue_number, archive_root, **selected_root_kwargs)
                for directory in (staged_snapshot_path.parent, staged_snapshot_path.parent.parent):
                    with suppress(OSError):
                        directory.rmdir()
                raise
            if followthrough_record is not None:
                write_followthrough_record(edition_root / "staging", followthrough_record)
            archive_paths = write_confirmed_issue_fn(
                edition=edition_name,
                issue_number=issue_number,
                snapshot=artifacts[2],
                eml_bytes=confirmed_eml_bytes if confirmed_eml_bytes is not None else build_confirmed_eml_bytes_fn(
                    bundle,
                    issue_number=issue_number,
                    as_of=artifacts[6].ado_data_as_of,
                    html_body=artifacts[4],
                    markdown_body=artifacts[5],
                    suggested_subject=str(manifest.metadata.get("suggested_subject") or ""),
                    generated_at=confirmed_at,
                ),
                html_body=artifacts[4],
                markdown_body=artifacts[5],
                **({"html_bytes": confirmed_html_bytes} if confirmed_html_bytes is not None else {}),
                **({"markdown_bytes": confirmed_md_bytes} if confirmed_md_bytes is not None else {}),
                manifest=manifest,
                overrides_source=get_overrides_path_fn(
                    edition_name,
                    reports_root,
                    issue_number=issue_number,
                    **({"programs_root": programs_root} if resolved_v2 is not None else {}),
                ),
                review_status_source=(review_status_path if review_status_path.exists() else None),
                **({"review_status_bytes": review_status_bytes} if review_status_bytes is not None else {}),
                narratives_source_dir=(narrative_dir if narrative_dir.exists() else None),
                continuation_contract_source=load_draft_continuation_contract_path_fn(
                    edition_name,
                    issue_number,
                    programs_root=programs_root,
                ),
                vitality_record=vitality_archive_entry,
                chart_cache_entries=chart_cache_entries,
                archive_root=archive_root,
                snapshot_source=staged_snapshot_path,
                snapshot_is_staged=True,
                acquire_lock=False,
                **selected_root_kwargs,
            )

        warnings = run_archive_followthrough(
            edition_name=edition_name, issue_number=issue_number, confirmed_at=confirmed_at,
            confirmed_by=confirmed_by, warnings=warnings, archive_root=archive_root,
            programs_root=programs_root, reports_root=reports_root, program_id=program_id,
            resolved_v2=resolved_v2, archive_paths=archive_paths, snapshot=artifacts[2],
            report_items=artifacts[6].items, approved_signals=approved_signals,
            override_values=tuple(
                (dimension.name, dimension.risk.value)
                for scorecard in overrides_document.scorecards for dimension in scorecard.dimensions
                if dimension.risk is not None
            ),
            vitality_archive_entry=vitality_archive_entry,
            suggested_subject=manifest.metadata.get("suggested_subject"),
            legacy_regex_extractor=legacy_regex_extractor, extraction_result=extraction_result,
            extraction_mode=extraction_mode,
            removed_sections=removed_sections,
            use_structured_runner=use_structured_runner,
            write_context_snapshot_for_issue_fn=write_context_snapshot_for_issue_fn,
            record_confirmed_claims_for_v2_fn=record_confirmed_claims_for_v2_fn,
            semantic_index_enabled_fn=semantic_index_enabled_fn,
            update_archive_semantic_index_for_issue_fn=update_archive_semantic_index_for_issue_fn,
            mark_semantic_index_dirty_fn=mark_semantic_index_dirty_fn,
            write_optimization_proposals_fn=write_optimization_proposals_fn,
            load_gather_state_fn=load_gather_state_fn,
            compute_source_health_pct_fn=compute_source_health_pct_fn,
            compute_provenance_confidence_fn=compute_provenance_confidence_fn,
            get_signal_class_fn=get_signal_class_fn, upsert_risk_from_signal_fn=upsert_risk_from_signal_fn,
            project_program_events_fn=project_program_events_fn, write_projection_snapshot_fn=write_projection_snapshot_fn,
            read_events_fn=read_events_fn, write_event_fn=write_event_fn,
        )
    return ArchiveTransactionResult(archive_paths=archive_paths, warnings=warnings)


def run_archive_followthrough(
    *,
    edition_name: str, issue_number: int, confirmed_at: datetime, confirmed_by: str,
    warnings: tuple[str, ...], archive_root: Path, programs_root: Path, reports_root: Path,
    program_id: str | None, resolved_v2: Any, archive_paths: ConfirmedIssueArchivePaths,
    snapshot: Any, report_items: tuple[Any, ...], approved_signals: tuple[Any, ...],
    override_values: tuple[tuple[str, str], ...], vitality_archive_entry: Any,
    suggested_subject: str | None, legacy_regex_extractor: bool, extraction_result: Any, extraction_mode: str,
    write_context_snapshot_for_issue_fn: ContextSnapshotWriter, record_confirmed_claims_for_v2_fn: ClaimTrackerRecorder,
    semantic_index_enabled_fn: ProgramPolicyBoolFn, update_archive_semantic_index_for_issue_fn: SemanticIndexUpdater,
    mark_semantic_index_dirty_fn: DirtyMarker, write_optimization_proposals_fn: OptimizationProposalWriter,
    load_gather_state_fn: GatherStateLoader, compute_source_health_pct_fn: SignalMetricFn,
    compute_provenance_confidence_fn: SignalMetricFn, get_signal_class_fn: SignalClassFn,
    upsert_risk_from_signal_fn: RiskUpserter,
    project_program_events_fn: LedgerProjectionWriter = project_program_events,
    write_projection_snapshot_fn: LedgerSnapshotWriter = write_projection_snapshot,
    read_events_fn: LedgerEventReader = read_events,
    write_event_fn: LedgerEventWriter = write_event,
    removed_sections: tuple[str, ...] | None = None,
    use_structured_runner: bool = False,
) -> tuple[str, ...]:
    from src.core.models_v2 import SectionRevisionStatus

    selected_root_kwargs = {"programs_root": programs_root} if resolved_v2 is not None else {}
    if resolved_v2 is not None:
        write_context_snapshot_for_issue_fn(
            program_id=resolved_v2.program.id,
            edition_id=edition_name,
            issue_number=issue_number,
            confirmed_at=confirmed_at,
            archive_root=archive_root,
            programs_root=programs_root,
            prior_issue_entry=find_latest_confirmed_entry(
                read_archive_index(edition_name, archive_root, **selected_root_kwargs),
                before_issue_number=issue_number,
            ),
        )

    if (resolved_v2 is not None and archive_paths.narratives_path is not None
            and not (archive_paths.narratives_path / ACCEPTED_PROPOSALS_FILENAME).exists()):
        accepted_proposals = load_proposals(
            resolved_v2.program.id,
            issue_number,
            programs_root=programs_root,
            status_filter={SectionRevisionStatus.ACCEPTED, SectionRevisionStatus.ACCEPTED_MODIFIED},
        )
        if accepted_proposals:
            write_accepted_proposals_archive(accepted_proposals, archive_paths.narratives_path)
    if resolved_v2 is not None and semantic_index_enabled_fn(resolved_v2.raw_program):
        try:
            update_archive_semantic_index_for_issue_fn(
                edition_name,
                issue_number,
                archive_root=archive_root,
                **selected_root_kwargs,
            )
        except Exception as exc:
            mark_semantic_index_dirty_fn(
                edition_name,
                f"confirm issue {issue_number:03d}: {exc}",
                archive_root=archive_root,
                **selected_root_kwargs,
            )
            warnings = warnings + (f"Semantic index update skipped: {exc}",)

    warnings += _try_sign_archive_manifest(
        manifest_path=archive_paths.manifest_path, edition_name=edition_name, issue_number=issue_number,
    )

    if resolved_v2 is not None:
        try:
            _write_ledger_baseline_artifacts(
                program_id=resolved_v2.program.id,
                edition_name=edition_name,
                issue_number=issue_number,
                confirmed_at=confirmed_at,
                confirmed_by=confirmed_by,
                archive_paths=archive_paths,
                published_title=str(suggested_subject or f"{edition_name} issue {issue_number:03d}"),
                programs_root=programs_root,
                project_program_events_fn=project_program_events_fn,
                write_projection_snapshot_fn=write_projection_snapshot_fn,
                read_events_fn=read_events_fn,
                write_event_fn=write_event_fn,
            )
        except Exception as exc:
            warnings = warnings + (f"Ledger baseline hardlock/snapshot skipped: {exc}",)

    try:
        if removed_sections is None:
            archived_overrides = _load_overrides_from_path(archive_paths.overrides_path) if archive_paths.overrides_path is not None else None
            removed_sections = archived_overrides.removed_sections if archived_overrides is not None else ()
        claim_tracking_warnings = record_confirmed_claims_for_v2_fn(
            edition_name=edition_name,
            issue_number=issue_number,
            confirmed_at=confirmed_at,
            reports_root=reports_root,
            items=report_items,
            legacy_regex_extractor=legacy_regex_extractor,
            extraction_result=extraction_result,
            extraction_mode=extraction_mode,
            resolve_extraction_if_missing=False,
            removed_sections=removed_sections,
            archive_root=archive_root,
            use_structured_runner=use_structured_runner,
            **({"programs_root": programs_root} if resolved_v2 is not None else {}),
        )
    except Exception as exc:
        warnings = warnings + (f"Claim tracker skipped: {exc}",)
    else:
        warnings = warnings + claim_tracking_warnings

    if resolved_v2 is not None:
        try:
            project_confirmed_issue(
                program_id=resolved_v2.program.id,
                edition_id=edition_name,
                snapshot=snapshot,
                confirmed_at=confirmed_at,
                vitality_entry=vitality_archive_entry,
                programs_root=programs_root,
            )
        except Exception as exc:
            mark_analytics_dirty(
                resolved_v2.program.id,
                reason=f"confirm projection failed: {exc}",
                programs_root=programs_root,
            )
            warnings = warnings + (f"Analytics projection skipped: {exc}",)
        else:
            override_count = 0
            for name, value in override_values:
                try:
                    record_override(
                        resolved_v2.program.id, dimension=name, edition_id=edition_name,
                        issue_number=issue_number, original_value=None, override_value=value,
                        programs_root=programs_root, recorded_at=confirmed_at,
                    )
                    override_count += 1
                except OSError:
                    pass
            try:
                write_optimization_proposals_fn(
                    resolved_v2.program.id,
                    edition_id=edition_name,
                    issue_number=issue_number,
                    approved_by=confirmed_by,
                    programs_root=programs_root,
                    observed_at=confirmed_at,
                )
            except OSError:
                pass
            try:
                try_advance_earned_autonomy(
                    resolved_v2.program.id,
                    edition_id=edition_name,
                    programs_root=programs_root,
                    evaluated_at=confirmed_at,
                )
            except OSError:
                pass
            try:
                gather_state = load_gather_state_fn(program_id, programs_root=programs_root) if program_id is not None else None
                write_issue_metrics(
                    IssueMetrics(
                        program_id=resolved_v2.program.id,
                        issue_number=issue_number,
                        edition_id=edition_name,
                        computed_at=confirmed_at,
                        override_count=override_count,
                        claim_coverage=None,
                        source_health_pct=compute_source_health_pct_fn(gather_state),
                        provenance_confidence=compute_provenance_confidence_fn(approved_signals),
                        baseline_parity_score=None,
                        manual_rewrite_rate=None,
                    ),
                    programs_root=programs_root,
                )
            except OSError:
                pass
            if program_id is not None:
                for signal in approved_signals:
                    try:
                        if get_signal_class_fn(signal) == SignalClass.RISK:
                            upsert_risk_from_signal_fn(
                                program_id,
                                signal_id=signal.id,
                                signal_text=signal.text or "",
                                signal_entity_refs=tuple(signal.entity_refs or ()),
                                signal_workstream_id=getattr(signal, "workstream_id", None),
                                programs_root=programs_root,
                            )
                    except (OSError, ValueError):
                        pass
            if program_id is not None:
                try:
                    fact_snapshot = load_program_facts(
                        program_id, programs_root=programs_root, archive_root=archive_root,
                    )
                    persist_program_fact_snapshot(
                        fact_snapshot,
                        recorded_at=confirmed_at,
                        accepted_by="vertex.confirm",
                        db_root=_resolve_fact_db_root(programs_root),
                    )
                except Exception as exc:
                    warnings = warnings + (f"FactStore shadow write skipped: {exc}",)

    return warnings


def _write_ledger_baseline_artifacts(
    *,
    program_id: str,
    edition_name: str,
    issue_number: int,
    confirmed_at: datetime,
    confirmed_by: str,
    archive_paths: ConfirmedIssueArchivePaths,
    published_title: str,
    programs_root: Path,
    project_program_events_fn: LedgerProjectionWriter,
    write_projection_snapshot_fn: LedgerSnapshotWriter,
    read_events_fn: LedgerEventReader,
    write_event_fn: LedgerEventWriter,
) -> None:
    ledger_events = read_events_fn(program_id, programs_root=programs_root)
    source = NewsletterRef(
        file_path=str(archive_paths.html_path),
        publication_date=confirmed_at.date(),
        issue_number=issue_number,
        section=edition_name,
    )
    if any(event.event_type == "artifact.published.v1" and event.source_ref == source for event in ledger_events):
        project_program_events_fn(program_id, programs_root=programs_root)
        return
    lock_source = OperatorAssertionRef(asserted_by=confirmed_by, asserted_at=confirmed_at, context="confirm")
    if not any(event.event_type == "operator.baseline_hardlock.v1" and event.payload.get("issue_number") == issue_number
               and event.source_ref == lock_source for event in ledger_events):
        projection_result = project_program_events_fn(program_id, programs_root=programs_root)
        snapshot_paths = write_projection_snapshot_fn(
            program_id, issue_number, projection_result, events=ledger_events, programs_root=programs_root,
        )
        hardlock_event = build_baseline_hardlock_event(
            program_id, issue_number, snapshot_paths, projection_result,
            source_ref=lock_source, actor=confirmed_by, recorded_at=confirmed_at,
        )
        write_event_fn(hardlock_event, programs_root=programs_root)
    published_event = build_event_envelope(
        program_id=program_id,
        event_type="artifact.published.v1",
        occurred_at=confirmed_at,
        recorded_at=confirmed_at,
        temporal_confidence=TemporalConfidence.EXACT,
        confidence=ConfidenceTier.SOURCE_AUTHORITATIVE,
        actor=confirmed_by,
        payload={
            "artifact_id": f"published_artifact:issue-{issue_number:03d}",
            "artifact_kind": "newsletter",
            "title": published_title,
            "location": str(archive_paths.html_path),
            "period_start": confirmed_at.date().isoformat(),
            "period_end": confirmed_at.date().isoformat(),
        },
        source_ref=source,
    )
    write_event_fn(published_event, programs_root=programs_root)
    project_program_events_fn(program_id, programs_root=programs_root)


def _try_sign_archive_manifest(
    *,
    manifest_path: Path,
    edition_name: str,
    issue_number: int,
) -> tuple[str, ...]:
    """Sign the just-written archive manifest + write a `.sig.json` sidecar.

    Returns an empty tuple on success, a tuple of warnings on any
    expected failure (no key configured, keyring unavailable, I/O error).
    An unexpected (e.g. malformed manifest) failure raises — those are
    genuine integrity problems that the caller should not paper over.

    The behavior matrix is:
    - No signing key configured: warning, sidecar NOT written. This is
      the operator-off-ramp (e.g. dev/CI machines without keyring).
      The future QG (WS-7 step 2) decides whether to *block* confirms
      with no key configured.
    - Keyring / I/O error: warning. Same as above; the manifest itself
      is unaffected.
    - Manifest exists but is not a JSON object: raise `ValueError` —
      this should never happen for a manifest Vertex wrote itself.
    """
    key = get_archive_signing_key()
    if key is None:
        return (
            "Archive signing skipped: no HMAC key configured "
            "(run `vertex admin archive-signing set-key` to enable).",
        )
    try:
        record = sign_manifest_file(
            manifest_path=manifest_path,
            edition=edition_name,
            issue_number=issue_number,
            key=key,
        )
        sidecar_path = manifest_signature_sidecar_path(manifest_path)
        write_signature_record(sidecar_path, record)
    except OSError as exc:
        return (f"Archive signing failed (I/O): {exc}",)
    return ()
