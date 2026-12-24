from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

import portalocker
import yaml

from src.core.fact_db_root import _resolve_fact_db_root
from src.core.exceptions import ConfigError
from src.core.journal import PROGRAMS_ROOT
from src.core.jsonl_utils import append_jsonl_line, parse_jsonl_line, read_jsonl_records
from src.core.lifecycle_states import LIFECYCLE_EVENT_FACT_TYPES, is_terminal_lifecycle_status
from src.core.models import RiskLevel, WorkItem
from src.core.models_v2 import LifecycleEvent, LifecycleEventKind, RiskCategory, RiskDerivedLevel, RiskEntry, RiskImpact, RiskKind, RiskProbability, RiskStatus
from src.core.risk_dedupe import parse_risk_lifecycle_fields, risk_lifecycle_record
from src.core.runtime_backups import copy_runtime_backup


_STALE_REVIEW_DAYS = 30

# High-risk append-only file — grows with every risk status change.
# Rotated at 10 MB (spec §11.3 Phase 5 / D-23) to bound on-disk footprint.
_RISK_UPDATES_MAX_BYTES = 10 * 1024 * 1024

_IMPACT_ORDINAL = {
    RiskImpact.LOW: 1,
    RiskImpact.MEDIUM: 2,
    RiskImpact.HIGH: 3,
    RiskImpact.CRITICAL: 4,
}
_PROBABILITY_ORDINAL = {
    RiskProbability.UNLIKELY: 1,
    RiskProbability.POSSIBLE: 2,
    RiskProbability.LIKELY: 3,
    RiskProbability.VERY_LIKELY: 4,
}
_ACTIVE_RISK_STATUSES = {RiskStatus.OPEN, RiskStatus.ESCALATED}
HIGH_RISK_SCORE_THRESHOLD = 9


def get_risk_register_path(program_id: str, programs_root: Path = PROGRAMS_ROOT) -> Path:
    return programs_root / program_id / "risk_register.yaml"


def get_risk_updates_path(program_id: str, programs_root: Path = PROGRAMS_ROOT) -> Path:
    return programs_root / program_id / "journal" / "risk_updates.jsonl"


def risk_record_content_hash(record: dict[str, object]) -> str:
    canonical = json.dumps(record, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class ArchivedRiskHistoryEntry:
    record: RiskEntry
    archived_at: str
    archive_path: str
    content_hash: str


def _resolve_risk_history_path(path: Path) -> Path:
    try:
        return path.resolve()
    except RuntimeError as error:
        raise ConfigError(f"Invalid risk history path {path}: {error}") from error


def load_archived_risk_history(
    program_id: str,
    risk_id: str | None = None,
    programs_root: Path = PROGRAMS_ROOT,
) -> tuple[ArchivedRiskHistoryEntry, ...]:
    try:
        root = _resolve_risk_history_path(programs_root)
        program = _resolve_risk_history_path(root / program_id)
        if program == root or not program.is_relative_to(root):
            raise ValueError("program path escapes selected programs root")
        archive_root = _resolve_risk_history_path(program / ".archive" / "risk_register")
        if not archive_root.is_relative_to(program):
            raise ValueError("archive root escapes selected program")
        if not archive_root.exists():
            return ()
        entries: list[ArchivedRiskHistoryEntry] = []
        for directory in sorted(archive_root.iterdir()):
            if not directory.is_dir():
                continue
            if not _resolve_risk_history_path(directory).is_relative_to(archive_root):
                raise ValueError("archive directory escapes selected archive root")
            manifest = directory / "rollback_manifest.json"
            archive = directory / "archived_risks.yaml"
            if not manifest.exists() and not archive.exists():
                continue
            if not _resolve_risk_history_path(manifest).is_relative_to(archive_root) or not _resolve_risk_history_path(archive).is_relative_to(archive_root):
                raise ValueError("archive pair escapes selected archive root")
            entries.extend(_read_archived_risk_pair(program_id, program, manifest, archive))
        return tuple(sorted(
            (entry for entry in entries if risk_id is None or entry.record.id == risk_id),
            key=lambda entry: (entry.archived_at, entry.archive_path, entry.record.id),
        ))
    except (OSError, UnicodeError, KeyError, TypeError, ValueError, yaml.YAMLError) as error:
        raise ConfigError(f"Invalid risk archive history for '{program_id}': {error}") from error


def _read_archived_risk_pair(
    program_id: str,
    program: Path,
    manifest_path: Path,
    archive_path: Path,
) -> tuple[ArchivedRiskHistoryEntry, ...]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("schema_version") != "1":
        raise ValueError(f"unsupported risk archive manifest in {manifest_path}")
    for field in ("program_id", "created_at", "reason", "archive_path"):
        _required_string(manifest.get(field), field_name=field)
    relative = Path(manifest["archive_path"])
    if relative.is_absolute() or relative.drive or relative.root or ".." in relative.parts:
        raise ValueError("archive_path must name the relative writer archive")
    if _resolve_risk_history_path(program / relative) != _resolve_risk_history_path(archive_path):
        raise ValueError("archive_path does not name the manifest's sibling archive")
    if manifest["program_id"] != program_id:
        raise ValueError("foreign archive manifest program")
    summaries = manifest.get("archived")
    count = manifest.get("archived_count")
    if not isinstance(summaries, list) or not isinstance(count, int) or isinstance(count, bool) or count < 0 or count != len(summaries):
        raise ValueError("invalid archive manifest count or archived list")

    archive = yaml.safe_load(archive_path.read_text(encoding="utf-8"))
    if not isinstance(archive, dict) or archive.get("schema_version") != "1.0":
        raise ValueError(f"unsupported risk archive in {archive_path}")
    if (archive.get("program_id") != program_id or archive.get("archived_at") != manifest["created_at"]
            or archive.get("reason") != manifest["reason"]):
        raise ValueError("archive envelope does not match manifest")
    rows = archive.get("risks")
    if not isinstance(rows, list) or len(rows) != count:
        raise ValueError("invalid archive risks list or count")
    by_id: dict[str, dict[str, Any]] = {}
    for summary in summaries:
        if not isinstance(summary, dict):
            raise ValueError("archive summary must be a mapping")
        for field in ("risk_id", "title", "kind", "status", "content_hash"):
            _required_string(summary.get(field), field_name=field)
        if not summary["risk_id"].strip() or summary["risk_id"] in by_id:
            raise ValueError("missing or duplicate archive summary risk id")
        by_id[summary["risk_id"]] = summary
    entries: list[ArchivedRiskHistoryEntry] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("archived risk must be a mapping")
        row_id = _required_string(row.get("id"), field_name="id")
        if not row_id.strip() or row_id in seen or row_id not in by_id or row.get("program_id") != program_id:
            raise ValueError("archived risk identity does not match selected manifest")
        seen.add(row_id)
        summary = by_id[row_id]
        if risk_record_content_hash(row) != summary["content_hash"]:
            raise ValueError(f"archive content hash mismatch for '{row_id}'")
        entry = _parse_risk_entry(program_id, row)
        if (entry.id != row_id or entry.title != summary["title"] or entry.kind != summary["kind"]
                or entry.status.value != summary["status"]):
            raise ValueError(f"archive summary mismatch for '{row_id}'")
        entries.append(ArchivedRiskHistoryEntry(
            record=entry, archived_at=manifest["created_at"],
            archive_path=manifest["archive_path"], content_hash=summary["content_hash"],
        ))
    return tuple(entries)


def build_risk_id(
    program_id: str,
    *,
    title: str,
    description: str,
    owner_alias: str,
    entity_refs: tuple[str, ...] = (),
) -> str:
    normalized_title = " ".join(title.strip().lower().split())
    normalized_description = " ".join(description.strip().lower().split())
    normalized_owner = owner_alias.strip().lower()
    # Include sorted entity_refs so two signals with identical text but different WIs get distinct IDs.
    refs_key = "|".join(sorted(entity_refs)) if entity_refs else ""
    return str(
        uuid5(
            NAMESPACE_URL,
            f"vertex:risk:{program_id}:{normalized_title}:{normalized_description}:{normalized_owner}:{refs_key}",
        )
    )


def load_risk_register(program_id: str, programs_root: Path = PROGRAMS_ROOT) -> tuple[RiskEntry, ...]:
    path = get_risk_register_path(program_id, programs_root)
    if not path.exists():
        return ()

    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as error:
        raise ConfigError(f"Invalid YAML in {path}.") from error

    if not isinstance(document, dict):
        raise ConfigError(f"Expected mapping in {path}.")

    schema_version = document.get("schema_version")
    if not isinstance(schema_version, str) or schema_version.split(".", 1)[0] != "1":
        raise ConfigError(f"Unsupported risk register schema_version {schema_version!r} in {path}.")

    raw_entries = document.get("risks")
    if not isinstance(raw_entries, list):
        raise ConfigError(f"Expected 'risks' list in {path}.")

    entries: list[RiskEntry] = []
    seen_ids: set[str] = set()
    for index, raw_entry in enumerate(raw_entries, start=1):
        if not isinstance(raw_entry, dict):
            raise ConfigError(f"Risk entry #{index} in {path} must be a mapping.")
        try:
            entry = _parse_risk_entry(program_id, raw_entry)
        except (KeyError, TypeError, ValueError) as error:
            raise ConfigError(f"Invalid risk entry #{index} in {path}: {error}") from error
        if entry.id in seen_ids:
            raise ConfigError(f"Duplicate risk id '{entry.id}' in {path}.")
        seen_ids.add(entry.id)
        entries.append(entry)
    return tuple(entries)


def save_risk_register(program_id: str, entries: tuple[RiskEntry, ...], programs_root: Path = PROGRAMS_ROOT) -> None:
    path = get_risk_register_path(program_id, programs_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        copy_runtime_backup(path, program_dir=programs_root / program_id)

    document = {
        "schema_version": "1.0",
        "risks": [_risk_entry_to_record(entry) for entry in entries],
    }
    temp_path = path.with_suffix(f"{path.suffix}.tmp")
    temp_path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    os.replace(temp_path, path)
    _sync_risk_facts(program_id, entries, programs_root=programs_root)


def _sync_risk_facts(
    program_id: str,
    entries: tuple[RiskEntry, ...],
    *,
    programs_root: Path,
) -> None:
    from src.core.program_fact_store import (
        FactLifecycleState,
        FactPrecedence,
        ProgramFactInput,
        ProgramFactStore,
        build_natural_key,
    )

    store = ProgramFactStore(program_id, db_root=_resolve_fact_db_root(programs_root))
    sync_time = datetime.now(timezone.utc)
    active_snapshot = store.snapshot(as_of=sync_time)
    active_risks = {
        fact.natural_key: fact
        for fact in active_snapshot.facts
        if fact.fact_type == "risk.entry" and fact.lifecycle_state == FactLifecycleState.ACTIVE
    }
    current_natural_keys: set[str] = set()

    for entry in entries:
        entity_refs = (f"RISK:{entry.id}",)
        natural_key = build_natural_key("risk.entry", entity_refs=entity_refs, scope="program")
        current_natural_keys.add(natural_key)
        active_revision = active_risks.get(natural_key)
        store.append_fact(
            ProgramFactInput(
                fact_type="risk.entry",
                scope="program",
                entity_refs=entity_refs,
                payload=_risk_fact_payload(entry),
                source_signal_ids=entry.source_signal_ids,
                precedence=FactPrecedence.ACTIVE_PM_JUDGMENT,
                natural_key=natural_key,
                created_by="vertex.risk_register",
                privacy_classification=(
                    active_revision.privacy_classification if active_revision is not None else "internal"
                ),
                accepted_by=active_revision.accepted_by if active_revision is not None else None,
                domain_event_id=None,
                candidate_id=active_revision.candidate_id if active_revision is not None else None,
                source_document_key=(
                    active_revision.source_document_key if active_revision is not None else None
                ),
                source_hash=active_revision.source_hash if active_revision is not None else None,
                evidence_ref=active_revision.evidence_ref if active_revision is not None else None,
                approval_event_id=(
                    active_revision.approval_event_id if active_revision is not None else None
                ),
                source_event_id=(
                    active_revision.source_event_id if active_revision is not None else None
                ),
                projector_version=(
                    active_revision.projector_version if active_revision is not None else None
                ),
                extractor_version=(
                    active_revision.extractor_version if active_revision is not None else None
                ),
                redaction_status=(
                    active_revision.redaction_status if active_revision is not None else "active"
                ),
                retention_class=(
                    active_revision.retention_class if active_revision is not None else "pilot_local"
                ),
                gather_run_id=(
                    active_revision.gather_run_id if active_revision is not None else None
                ),
            ),
            recorded_at=sync_time,
        )

    for natural_key, fact in active_risks.items():
        if natural_key in current_natural_keys:
            continue
        store.append_fact(
            ProgramFactInput(
                fact_type="risk.entry",
                scope=fact.scope,
                entity_refs=fact.entity_refs,
                payload=fact.payload,
                source_signal_ids=fact.source_signal_ids,
                confidence=fact.confidence,
                precedence=fact.precedence,
                review_state=fact.review_state,
                lifecycle_state=FactLifecycleState.CLOSED,
                valid_from=fact.valid_from,
                valid_until=sync_time,
                projection_history=fact.projection_history,
                natural_key=natural_key,
                created_by="vertex.risk_register",
                privacy_classification=fact.privacy_classification,
                accepted_by=fact.accepted_by,
            ),
            recorded_at=sync_time,
        )


def _risk_fact_payload(entry: RiskEntry) -> dict[str, object]:
    return {
        "id": entry.id,
        "program_id": entry.program_id,
        "title": entry.title,
        "description": entry.description,
        "probability": entry.probability.value,
        "impact": entry.impact.value,
        "category": entry.category.value,
        "owner_alias": entry.owner_alias,
        "mitigation_plan": entry.mitigation_plan,
        "mitigation_due_date": entry.mitigation_due_date.isoformat() if entry.mitigation_due_date is not None else None,
        "linked_workstream_ids": list(entry.linked_workstream_ids),
        "linked_work_item_ids": list(entry.linked_work_item_ids),
        "linked_milestone_ids": list(entry.linked_milestone_ids),
        "linked_claim_ids": list(entry.linked_claim_ids),
        "linked_action_ids": list(entry.linked_action_ids),
        "status": entry.status.value,
        "identified_date": entry.identified_date.isoformat(),
        "identified_in_vertex_issue": entry.identified_in_vertex_issue,
        "last_reviewed_date": entry.last_reviewed_date.isoformat() if entry.last_reviewed_date is not None else None,
        "entity_refs": list(entry.entity_refs),
        "source_signal_ids": list(entry.source_signal_ids),
        "kind": entry.kind,
        **risk_lifecycle_record(entry),
    }


def link_risk_action(
    program_id: str,
    risk_id: str,
    action_id: str,
    *,
    programs_root: Path = PROGRAMS_ROOT,
) -> RiskEntry:
    entries = list(load_risk_register(program_id, programs_root=programs_root))
    for index, entry in enumerate(entries):
        if entry.id != risk_id:
            continue
        if action_id in entry.linked_action_ids:
            return entry
        updated = replace(entry, linked_action_ids=entry.linked_action_ids + (action_id,))
        entries[index] = updated
        save_risk_register(program_id, tuple(entries), programs_root=programs_root)
        return updated
    raise ValueError(f"Unknown risk '{risk_id}' for program '{program_id}'.")


def assess_risk_staleness(entry: RiskEntry, as_of: date) -> bool:
    if entry.status not in _ACTIVE_RISK_STATUSES:
        return False
    review_date = entry.last_reviewed_date or entry.identified_date
    return (as_of - review_date).days > _STALE_REVIEW_DAYS


def compute_risk_score(entry: RiskEntry) -> int:
    # ADF-W4.2: an unassessed candidate (kind=CANDIDATE, probability/impact
    # UNASSESSED) has no meaningful score. Return 0 so it never outranks a
    # human-assessed strategic risk in severity-sorted rendering; it surfaces
    # for review on its own merits, not on false-precision arithmetic.
    if entry.probability is RiskProbability.UNASSESSED or entry.impact is RiskImpact.UNASSESSED:
        return 0
    return _PROBABILITY_ORDINAL[entry.probability] * _IMPACT_ORDINAL[entry.impact]


def risk_summary_sort_key(entry: RiskEntry) -> tuple[int, int, str]:
    return (
        0 if entry.status == RiskStatus.ESCALATED else 1,
        -compute_risk_score(entry),
        entry.title.lower(),
    )


def record_risk_update(
    program_id: str,
    risk_id: str,
    old_status: str,
    new_status: str,
    author: str,
    note: str | None,
    programs_root: Path = PROGRAMS_ROOT,
) -> None:
    RiskStatus.from_string(old_status)
    RiskStatus.from_string(new_status)
    timestamp = datetime.now(timezone.utc)
    record = {
        "risk_id": risk_id,
        "old_status": old_status.strip().lower(),
        "new_status": new_status.strip().lower(),
        "timestamp": timestamp.isoformat(),
        "author": author.strip(),
        "note": note.strip() if note is not None and note.strip() else None,
    }
    path = get_risk_updates_path(program_id, programs_root)
    payload = json.dumps(record, ensure_ascii=False) + "\n"
    append_jsonl_line(path, payload, max_bytes=_RISK_UPDATES_MAX_BYTES)
    next_status = RiskStatus.from_string(new_status)
    kind = (
        LifecycleEventKind.ESCALATION
        if next_status is RiskStatus.ESCALATED
        else LifecycleEventKind.CLOSURE
        if is_terminal_lifecycle_status("risk", next_status)
        else None
    )
    if kind is not None:
        _write_lifecycle_event(
            program_id,
            "risk.lifecycle",
            risk_id,
            kind,
            actor=author,
            note=note,
            effective=None,
            next_review_at=None,
            evidence_refs=(),
            occurred_at=timestamp,
            programs_root=programs_root,
        )


def load_risk_history(program_id: str, risk_id: str | None, programs_root: Path = PROGRAMS_ROOT) -> tuple[dict[str, Any], ...]:
    path = get_risk_updates_path(program_id, programs_root)
    if risk_id is None:
        # The history projection must not invoke the legacy corruption-repair reader.
        try:
            root = _resolve_risk_history_path(programs_root)
            program = _resolve_risk_history_path(root / program_id)
            if program == root or not program.is_relative_to(root) or not _resolve_risk_history_path(path).is_relative_to(program):
                raise ValueError("journal path escapes selected program")
            if not path.exists():
                return ()
            records: list[dict[str, Any]] = []
            for line in path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                record = parse_jsonl_line(line)
                if not isinstance(record, dict):
                    raise ValueError("risk update must be a mapping")
                records.append(record)
            return tuple(records)
        except (OSError, UnicodeError, TypeError, ValueError) as error:
            raise ConfigError(f"Invalid risk history in {path}: {error}") from error
    if not path.exists():
        return ()
    return tuple(record for record in read_jsonl_records(path) if str(record.get("risk_id") or "") == risk_id)


def record_risk_lifecycle(
    program_id: str,
    risk_id: str,
    kind: LifecycleEventKind,
    *,
    actor: str,
    note: str | None = None,
    effective: bool | None = None,
    next_review_at: datetime | None = None,
    evidence_refs: tuple[str, ...] = (),
    occurred_at: datetime | None = None,
    programs_root: Path = PROGRAMS_ROOT,
) -> LifecycleEvent:
    at = occurred_at or datetime.now(timezone.utc)
    entries = list(load_risk_register(program_id, programs_root))
    index = next((index for index, entry in enumerate(entries) if entry.id == risk_id), None)
    if index is None:
        raise ValueError(f"Unknown risk '{risk_id}' for program '{program_id}'.")
    event = _write_lifecycle_event(
        program_id, "risk.lifecycle", risk_id, kind, actor=actor, note=note,
        effective=effective, next_review_at=next_review_at, evidence_refs=evidence_refs,
        occurred_at=at, programs_root=programs_root,
    )
    current = entries[index]
    if kind is LifecycleEventKind.ESCALATION:
        entries[index] = replace(current, status=RiskStatus.ESCALATED, escalation_state="active")
    elif kind is LifecycleEventKind.MITIGATION_EFFECTIVENESS:
        entries[index] = replace(current, effectiveness="effective" if effective is True else "ineffective")
    elif kind is LifecycleEventKind.REVISIT:
        entries[index] = replace(current, last_reviewed_date=at.date())
    elif kind is LifecycleEventKind.CLOSURE:
        entries[index] = replace(current, status=RiskStatus.CLOSED, outcome=note or "closed")
    save_risk_register(program_id, tuple(entries), programs_root=programs_root)
    return event


def load_risk_lifecycle(
    program_id: str,
    risk_id: str,
    *,
    programs_root: Path = PROGRAMS_ROOT,
    as_of: datetime | None = None,
) -> tuple[LifecycleEvent, ...]:
    return load_domain_lifecycle(
        program_id, "risk", risk_id,
        programs_root=programs_root,
        as_of=as_of,
    )


def load_domain_lifecycle(
    program_id: str, domain: str, object_id: str, *,
    programs_root: Path = PROGRAMS_ROOT, as_of: datetime | None = None,
) -> tuple[LifecycleEvent, ...]:
    fact_type = f"{domain}.lifecycle"
    if fact_type not in LIFECYCLE_EVENT_FACT_TYPES:
        raise ValueError(f"Unknown lifecycle domain '{domain}'.")
    return _load_lifecycle_events(
        program_id, fact_type, object_id, programs_root=programs_root, as_of=as_of,
    )


def _write_lifecycle_event(
    program_id: str,
    fact_type: str,
    object_id: str,
    kind: LifecycleEventKind,
    *,
    actor: str,
    note: str | None,
    effective: bool | None,
    next_review_at: datetime | None,
    evidence_refs: tuple[str, ...],
    occurred_at: datetime,
    programs_root: Path,
    source_document_key: str | None = None,
    source_hash: str | None = None,
) -> LifecycleEvent:
    from src.core.program_fact_store import FactPrecedence, ProgramFactInput, ProgramFactStore
    if occurred_at.utcoffset() is None:
        raise ValueError("Lifecycle event occurred_at must be timezone-aware.")
    if not actor.strip():
        raise ValueError("Lifecycle event actor must be nonempty.")
    if next_review_at is not None and next_review_at.utcoffset() is None:
        raise ValueError("Lifecycle event next_review_at must be timezone-aware.")
    event = LifecycleEvent(
        object_id=object_id, kind=kind, occurred_at=occurred_at, actor=actor,
        note=note, effective=effective, next_review_at=next_review_at, evidence_refs=evidence_refs,
    )
    ProgramFactStore(program_id, db_root=_resolve_fact_db_root(programs_root)).append_fact(
        ProgramFactInput(
            fact_type=fact_type,
            entity_refs=(f"{fact_type.split('.', 1)[0].upper()}:{object_id}",),
            payload={
                "object_id": object_id, "event_kind": kind.value, "occurred_at": occurred_at.isoformat(),
                "actor": actor, "note": note, "effective": effective,
                "next_review_at": next_review_at.isoformat() if next_review_at else None,
                "evidence_refs": list(evidence_refs),
            },
            source_signal_ids=evidence_refs,
            precedence=FactPrecedence.ACTIVE_PM_JUDGMENT,
            valid_from=occurred_at,
            natural_key=f"{fact_type}:{object_id}:{occurred_at.isoformat()}:{kind.value}",
            created_by=f"vertex.{fact_type}.lifecycle",
            source_document_key=source_document_key,
            source_hash=source_hash,
        ),
        recorded_at=occurred_at,
    )
    return event


def _load_lifecycle_events(
    program_id: str,
    fact_type: str,
    object_id: str,
    *,
    programs_root: Path,
    as_of: datetime | None = None,
) -> tuple[LifecycleEvent, ...]:
    from src.core.program_fact_store import ProgramFactStore
    selected_at = as_of or datetime.now(timezone.utc)
    if selected_at.utcoffset() is None:
        raise ValueError("Lifecycle history as_of must be timezone-aware.")
    facts = ProgramFactStore(
        program_id, db_root=_resolve_fact_db_root(programs_root)
    ).snapshot(as_of=selected_at, valid_at=selected_at).facts
    events: list[LifecycleEvent] = []
    for fact in facts:
        if fact.fact_type != fact_type or fact.payload.get("object_id") != object_id:
            continue
        occurred_at = datetime.fromisoformat(str(fact.payload["occurred_at"])).astimezone(timezone.utc)
        if occurred_at <= selected_at.astimezone(timezone.utc):
            events.append(LifecycleEvent(
                object_id=object_id, kind=LifecycleEventKind(str(fact.payload["event_kind"])),
                occurred_at=occurred_at, actor=str(fact.payload["actor"]),
                note=fact.payload.get("note") if isinstance(fact.payload.get("note"), str) else None,
                effective=fact.payload.get("effective") if isinstance(fact.payload.get("effective"), bool) else None,
                next_review_at=(
                    datetime.fromisoformat(str(fact.payload["next_review_at"])).astimezone(timezone.utc)
                    if fact.payload.get("next_review_at") else None
                ),
                evidence_refs=tuple(str(value) for value in fact.payload.get("evidence_refs", ())),
            ))
    return tuple(sorted(events, key=lambda event: (event.occurred_at, event.kind.value)))


def is_unsourced(entry: RiskEntry) -> bool:
    """Return True when a risk has no evidence links (signal IDs or claim IDs)."""
    return not entry.source_signal_ids and not entry.linked_claim_ids


def _decide_risk_upsert(
    program_id: str,
    entries: list[RiskEntry],
    *,
    signal_id: str,
    signal_text: str,
    signal_entity_refs: tuple[str, ...],
    signal_workstream_id: str | None,
) -> tuple[RiskEntry, str]:
    """Pure decision shared by ``upsert_risk_from_signal`` (real, mutating) and
    ``preview_risk_upserts_from_signals`` (AG-6.3 confirm dry-run preview, no
    persistence) -- exactly one place implements the entity-refs matching
    rule so the two can never drift apart.

    Matches an existing risk by entity_refs overlap; if no match is found,
    decides a new OPEN risk with placeholder fields would be created. Either
    way, the signal's ID would be accumulated into source_signal_ids.

    Mutates ``entries`` in place (replaces the matched entry / appends the new
    one) so a caller folding a whole signal batch through this sequentially
    sees the same entity-ref matches a live run would produce. Returns
    ``(resulting_entry, action)`` where ``action`` is one of ``"new"``,
    ``"updated"``, or ``"no_change"`` (the signal was already recorded on its
    matched risk).
    """
    today = datetime.now(timezone.utc).date()
    ref_set = frozenset(signal_entity_refs)
    matched_index: int | None = None
    recorded = next((entry for entry in entries if signal_id in entry.source_signal_ids), None)
    if recorded is not None:
        return recorded, "no_change"
    for i, entry in enumerate(entries):
        if ref_set and frozenset(entry.entity_refs) & ref_set:
            matched_index = i
            break

    if matched_index is not None:
        existing = entries[matched_index]
        updated = replace(
            existing,
            source_signal_ids=existing.source_signal_ids + (signal_id,),
            last_reviewed_date=today,
        )
        entries[matched_index] = updated
        return updated, "updated"

    title = signal_text[:120].strip().rstrip(".,;") or "Untitled risk from signal"
    new_entry = RiskEntry(
        id=build_risk_id(program_id, title=title, description=signal_text[:500], owner_alias="unassigned", entity_refs=signal_entity_refs),
        program_id=program_id,
        title=title,
        description=signal_text[:500],
        # ADF-W4.2 / INV-ADF-13: machine-derived risks are CANDIDATEs with
        # UNASSESSED probability/impact -- never the rejected POSSIBLE/MEDIUM
        # false-precision defaults. A human review establishes the assessed
        # judgment (Section 8.10.1: "Human acceptance establishes judgment").
        probability=RiskProbability.UNASSESSED,
        impact=RiskImpact.UNASSESSED,
        category=RiskCategory.SCHEDULE,
        owner_alias="unassigned",
        mitigation_plan=None,
        mitigation_due_date=None,
        linked_workstream_ids=(signal_workstream_id,) if signal_workstream_id else (),
        linked_work_item_ids=(),
        linked_milestone_ids=(),
        linked_claim_ids=(),
        linked_action_ids=(),
        status=RiskStatus.OPEN,
        identified_date=today,
        identified_in_vertex_issue=None,
        last_reviewed_date=today,
        entity_refs=signal_entity_refs,
        source_signal_ids=(signal_id,),
        kind=RiskKind.CANDIDATE.value,
    )
    entries.append(new_entry)
    return new_entry, "new"


def upsert_risk_from_signal(
    program_id: str,
    signal_id: str,
    signal_text: str,
    signal_entity_refs: tuple[str, ...],
    signal_workstream_id: str | None,
    programs_root: Path = PROGRAMS_ROOT,
) -> RiskEntry:
    """Create or update a risk entry from a risk-class signal.

    Matches an existing risk by entity_refs overlap; if no match is found,
    creates a new OPEN risk with placeholder fields.  Either way, the
    calling signal's ID is accumulated into source_signal_ids.
    """
    entries = list(load_risk_register(program_id, programs_root=programs_root))
    result, action = _decide_risk_upsert(
        program_id,
        entries,
        signal_id=signal_id,
        signal_text=signal_text,
        signal_entity_refs=signal_entity_refs,
        signal_workstream_id=signal_workstream_id,
    )
    if action != "no_change":
        save_risk_register(program_id, tuple(entries), programs_root=programs_root)
    return result


@dataclass(frozen=True, slots=True)
class RiskDeltaPreviewEntry:
    """One row of a confirm dry-run's risk-register delta preview (D-17/
    ARM-GATHER-11 AG-6.3): what ``upsert_risk_from_signal`` would do for one
    RISK-class signal, computed without mutating ``risk_register.yaml``."""

    signal_id: str
    action: str  # "new" | "updated" | "no_change"
    risk_id: str
    title: str


def preview_risk_upserts_from_signals(
    program_id: str,
    signals: tuple[tuple[str, str, tuple[str, ...], str | None], ...],
    programs_root: Path = PROGRAMS_ROOT,
) -> tuple[RiskDeltaPreviewEntry, ...]:
    """Non-mutating preview of what ``upsert_risk_from_signal`` would do for
    each ``(signal_id, signal_text, signal_entity_refs, signal_workstream_id)``
    tuple, applied in order against the *current* ``risk_register.yaml``.
    Never calls ``save_risk_register``; reuses ``_decide_risk_upsert`` so the
    preview can never drift from the real upsert's matching rules (AG-6.5:
    "real confirm matches preview").
    """
    entries = list(load_risk_register(program_id, programs_root=programs_root))
    previews: list[RiskDeltaPreviewEntry] = []
    for signal_id, signal_text, signal_entity_refs, signal_workstream_id in signals:
        result, action = _decide_risk_upsert(
            program_id,
            entries,
            signal_id=signal_id,
            signal_text=signal_text,
            signal_entity_refs=signal_entity_refs,
            signal_workstream_id=signal_workstream_id,
        )
        previews.append(RiskDeltaPreviewEntry(signal_id=signal_id, action=action, risk_id=result.id, title=result.title))
    return tuple(previews)


def compute_risk_delta_preview_hash(previews: tuple[RiskDeltaPreviewEntry, ...]) -> str:
    """Canonical hash binding a risk-delta preview to the exact signal set and
    resulting actions it was computed from (AG-6.3: "hash-bound"). A real
    confirm recomputing the same preview over an unchanged approved-signal
    set and risk register produces an identical hash; any divergence (a
    signal newly approved/unapproved, or a risk register edited between
    dry-run and real confirm) changes it, making drift detectable."""
    payload = [
        {"signal_id": entry.signal_id, "action": entry.action, "risk_id": entry.risk_id, "title": entry.title}
        for entry in previews
    ]
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _parse_risk_entry(program_id: str, raw_entry: dict[str, Any]) -> RiskEntry:
    raw_program_id = _optional_string(raw_entry.get("program_id"), field_name="program_id") or program_id
    title = _required_string(raw_entry.get("title"), field_name="title").strip()
    description = _required_string(raw_entry.get("description"), field_name="description").strip()
    owner_alias = _required_string(raw_entry.get("owner_alias"), field_name="owner_alias").strip()
    if not title:
        raise ValueError("missing title")
    if not description:
        raise ValueError("missing description")
    if not owner_alias:
        raise ValueError("missing owner_alias")

    raw_id = raw_entry.get("id")
    risk_id = (
        build_risk_id(raw_program_id, title=title, description=description, owner_alias=owner_alias)
        if raw_id in (None, "")
        else _required_string(raw_id, field_name="id").strip()
    )

    return RiskEntry(
        id=risk_id,
        program_id=raw_program_id,
        title=title,
        description=description,
        probability=RiskProbability.from_string(_required_string(raw_entry.get("probability"), field_name="probability")),
        impact=RiskImpact.from_string(_required_string(raw_entry.get("impact"), field_name="impact")),
        category=RiskCategory.from_string(_required_string(raw_entry.get("category"), field_name="category")),
        owner_alias=owner_alias,
        mitigation_plan=_optional_string(raw_entry.get("mitigation_plan"), field_name="mitigation_plan"),
        mitigation_due_date=_parse_optional_date(raw_entry.get("mitigation_due_date"), field_name="mitigation_due_date"),
        linked_workstream_ids=_parse_string_tuple(raw_entry.get("linked_workstream_ids"), field_name="linked_workstream_ids"),
        linked_work_item_ids=_parse_int_tuple(raw_entry.get("linked_work_item_ids"), field_name="linked_work_item_ids"),
        linked_milestone_ids=_parse_string_tuple(raw_entry.get("linked_milestone_ids"), field_name="linked_milestone_ids"),
        linked_claim_ids=_parse_string_tuple(raw_entry.get("linked_claim_ids"), field_name="linked_claim_ids"),
        linked_action_ids=_parse_string_tuple(raw_entry.get("linked_action_ids"), field_name="linked_action_ids"),
        status=RiskStatus.from_string(_required_string(raw_entry.get("status"), field_name="status")),
        identified_date=_parse_required_date(raw_entry.get("identified_date"), field_name="identified_date"),
        identified_in_vertex_issue=_parse_optional_int(raw_entry.get("identified_in_vertex_issue"), field_name="identified_in_vertex_issue"),
        last_reviewed_date=_parse_optional_date(raw_entry.get("last_reviewed_date"), field_name="last_reviewed_date"),
        entity_refs=_parse_string_tuple(raw_entry.get("entity_refs"), field_name="entity_refs"),
        source_signal_ids=_parse_string_tuple(raw_entry.get("source_signal_ids"), field_name="source_signal_ids"),
        # ADF-W4.2: parse the three-way kind; absent -> "strategic" default
        # (existing human-curated rows are strategic by convention). Unknown
        # values fall back to the enum's from_string tolerance.
        kind=_parse_risk_kind(raw_entry.get("kind")),
        **parse_risk_lifecycle_fields(raw_entry),
    )


def _risk_entry_to_record(entry: RiskEntry) -> dict[str, Any]:
    return {
        "id": entry.id,
        "program_id": entry.program_id,
        "title": entry.title,
        "description": entry.description,
        "probability": entry.probability.value,
        "impact": entry.impact.value,
        "category": entry.category.value,
        "owner_alias": entry.owner_alias,
        "mitigation_plan": entry.mitigation_plan,
        "mitigation_due_date": entry.mitigation_due_date.isoformat() if entry.mitigation_due_date is not None else None,
        "linked_workstream_ids": list(entry.linked_workstream_ids),
        "linked_work_item_ids": list(entry.linked_work_item_ids),
        "linked_milestone_ids": list(entry.linked_milestone_ids),
        "linked_claim_ids": list(entry.linked_claim_ids),
        "linked_action_ids": list(entry.linked_action_ids),
        "status": entry.status.value,
        "identified_date": entry.identified_date.isoformat(),
        "identified_in_vertex_issue": entry.identified_in_vertex_issue,
        "last_reviewed_date": entry.last_reviewed_date.isoformat() if entry.last_reviewed_date is not None else None,
        "entity_refs": list(entry.entity_refs),
        "source_signal_ids": list(entry.source_signal_ids),
        # ADF-W4.2: persist the three-way kind so candidates/hygiene survive a
        # save/load round-trip instead of silently defaulting to "strategic".
        "kind": entry.kind,
        **risk_lifecycle_record(entry),
    }


def _parse_required_date(value: object, *, field_name: str) -> date:
    parsed = _parse_optional_date(value, field_name=field_name)
    if parsed is None:
        raise ValueError(f"missing {field_name}")
    return parsed


def _parse_risk_kind(value: object) -> str:
    """ADF-W4.2: parse the ``kind`` field with a safe strategic default.

    Absent/empty -> ``strategic`` (existing human-curated rows are strategic by
    convention). A recognized ``RiskKind`` value is validated; an unrecognized
    string is passed through unchanged rather than crashing the whole register
    load (honest degradation -- the row still loads with its raw kind).
    """
    if value in (None, ""):
        return RiskKind.STRATEGIC.value
    kind_str = str(value).strip().lower()
    try:
        return RiskKind.from_string(kind_str).value
    except ValueError:
        return kind_str


def _parse_optional_date(value: object, *, field_name: str) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    if not isinstance(value, str):
        raise ValueError(f"invalid {field_name}")
    return date.fromisoformat(value)


def _required_string(value: object, *, field_name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string")
    return value


def _parse_string_tuple(value: object, *, field_name: str) -> tuple[str, ...]:
    raw_values = value or ()
    if not isinstance(raw_values, (list, tuple)):
        raise ValueError(f"{field_name} must be a list of strings")
    parsed: list[str] = []
    for entry in raw_values:
        if not isinstance(entry, str):
            raise TypeError(f"{field_name} must contain strings only")
        text = entry.strip()
        if text:
            parsed.append(text)
    return tuple(parsed)


def _parse_int_tuple(value: object, *, field_name: str) -> tuple[int, ...]:
    raw_values = value or ()
    if not isinstance(raw_values, (list, tuple)):
        raise ValueError(f"{field_name} must be a list of integers")
    parsed: list[int] = []
    for entry in raw_values:
        if not isinstance(entry, int) or isinstance(entry, bool):
            raise TypeError(f"{field_name} must contain integers only")
        parsed.append(entry)
    return tuple(parsed)


def _parse_optional_int(value: object, *, field_name: str) -> int | None:
    if value in (None, ""):
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    raise TypeError(f"{field_name} must be an integer")


def _optional_string(value: object, *, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string")
    text = value.strip()
    return text or None


# ---------------------------------------------------------------------------
# FR-SG-20: Strategic risk derivation
# ---------------------------------------------------------------------------

_BLOCKED_HIGH = {RiskLevel.BLOCKED, RiskLevel.HIGH}
_MEDIUM_AND_ABOVE = {RiskLevel.BLOCKED, RiskLevel.HIGH, RiskLevel.MEDIUM}
_LOW_CREDIBILITY_THRESHOLD = 0.5


def derive_strategic_risk_level(
    workstream_id: str | None,
    items: tuple[WorkItem, ...],
    *,
    scope_delta_new_high_risk: int = 0,
    trajectory_credibility: float | None = None,
    risk_entries: tuple[RiskEntry, ...] = (),
) -> RiskDerivedLevel:
    """FR-SG-20: Propose a strategic risk level for a workstream from multi-factor inputs.

    Inputs:
    - items: current workstream work items (for item_risk_mix base level)
    - scope_delta_new_high_risk: count of newly BLOCKED/HIGH items this cycle
    - trajectory_credibility: 0.0–1.0 from trajectory_analyzer; low value → upgrade hint
    - risk_entries: program risk register (for governance / ESCALATED entries)

    Returns a RiskDerivedLevel proposal — never auto-applied, always requires
    human confirmation before use.
    """
    base_level = _compute_item_risk_mix(items)

    upgrade_reasons: list[str] = []
    downgrade_reasons: list[str] = []

    # Scope-delta upgrade: new BLOCKED/HIGH items appeared this cycle
    if scope_delta_new_high_risk > 0:
        upgrade_reasons.append(
            f"{scope_delta_new_high_risk} new BLOCKED/HIGH item(s) this cycle"
        )

    # Trajectory upgrade: low credibility signals plan instability
    if trajectory_credibility is not None and trajectory_credibility < _LOW_CREDIBILITY_THRESHOLD:
        upgrade_reasons.append(
            f"timeline credibility {trajectory_credibility:.0%} (below {_LOW_CREDIBILITY_THRESHOLD:.0%} threshold)"
        )

    # Active ESCALATED risk in this workstream → upgrade hint
    ws_escalated = [
        e for e in risk_entries
        if e.status == RiskStatus.ESCALATED
        and (workstream_id is None or workstream_id in e.linked_workstream_ids)
    ]
    if ws_escalated:
        upgrade_reasons.append(
            f"{len(ws_escalated)} escalated risk(s) in register"
        )

    # Downgrade: all active risks are MEDIUM or below with no ESCALATED
    ws_active_risks = [
        e for e in risk_entries
        if e.status in _ACTIVE_RISK_STATUSES
        and (workstream_id is None or workstream_id in e.linked_workstream_ids)
    ]
    if ws_active_risks and not ws_escalated:
        all_medium_or_below = all(
            e.impact in (RiskImpact.LOW, RiskImpact.MEDIUM) for e in ws_active_risks
        )
        if all_medium_or_below:
            downgrade_reasons.append("all active risks are MEDIUM impact or below")

    # Compute proposed level: start from base, apply upgrades
    proposed = base_level
    if upgrade_reasons and proposed in (RiskLevel.LOW, RiskLevel.MEDIUM):
        proposed = RiskLevel.HIGH if proposed == RiskLevel.MEDIUM else RiskLevel.MEDIUM
    elif downgrade_reasons and proposed == RiskLevel.HIGH and not upgrade_reasons:
        proposed = RiskLevel.MEDIUM

    return RiskDerivedLevel(
        proposed_level=proposed,
        upgrade_reason="; ".join(upgrade_reasons) if upgrade_reasons else None,
        downgrade_reason="; ".join(downgrade_reasons) if downgrade_reasons else None,
    )


def _compute_item_risk_mix(items: tuple[WorkItem, ...]) -> RiskLevel:
    """Derive a base risk level from the mix of work item risk levels."""
    if not items:
        return RiskLevel.UNKNOWN
    risk_counts: dict[RiskLevel, int] = {}
    for item in items:
        rl = getattr(item, "risk_level", None) or RiskLevel.UNKNOWN
        risk_counts[rl] = risk_counts.get(rl, 0) + 1

    if risk_counts.get(RiskLevel.BLOCKED, 0) > 0:
        return RiskLevel.BLOCKED
    if risk_counts.get(RiskLevel.HIGH, 0) > 0:
        return RiskLevel.HIGH
    if risk_counts.get(RiskLevel.MEDIUM, 0) > 0:
        return RiskLevel.MEDIUM
    if risk_counts.get(RiskLevel.LOW, 0) > 0:
        return RiskLevel.LOW
    return RiskLevel.UNKNOWN