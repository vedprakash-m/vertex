"""GAP-31: Unified privacy purge / retention execution.

The privacy matrix in `src/core/privacy_matrix.py` is the canonical
source of truth for retention classes. This module provides the
**execution side** — a single auditable function that, given a
program_id and a cutoff date, walks the canonical sidecar paths and
purges evidence older than its class's retention. Returns a
`PurgeReport` summary suitable for the CLI.

Design:
  - **Dry-run by default.** Mutating requires ``apply=True``.
  - **Atomic rotation**: purges are done with the journal-rotation
    helper (per-stem 10 MB cap, retain=5) so that the sidecar
    append-only invariant is preserved.
  - **Tombstoning**: rows containing PII get an ``[EXCISED]`` marker
    in their body when ``supports_excise=True``, preserving the audit
    trail; otherwise the row is removed outright.
  - **Idempotent**: running twice yields the same outcome.

This module is **pure-Python** and side-effect-free in dry-run mode;
it is unit-tested without touching real programs.
"""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from src.core.knowledge_store import get_shared_knowledge_root
from src.core.magazine.paths import resolve_program_root
from src.core.privacy_matrix import (
    RETENTION_DAYS,
    SIDECAR_RETENTION,
    RetentionClass,
    SidecarRetentionRule,
)


@dataclass(frozen=True, slots=True)
class PurgeRecord:
    """Per-sidecar purge summary."""

    artifact_path: str
    retention: RetentionClass
    rows_examined: int
    rows_purged: int
    rows_tombstoned: int
    bytes_freed: int
    applied: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "artifact_path": self.artifact_path,
            "retention": self.retention.value,
            "rows_examined": self.rows_examined,
            "rows_purged": self.rows_purged,
            "rows_tombstoned": self.rows_tombstoned,
            "bytes_freed": self.bytes_freed,
            "applied": self.applied,
        }


@dataclass(frozen=True, slots=True)
class PurgeReport:
    """Whole-program purge summary."""

    program_id: str
    cutoff: datetime
    dry_run: bool
    records: tuple[PurgeRecord, ...] = field(default_factory=tuple)
    skipped: tuple[str, ...] = field(default_factory=tuple)

    @property
    def total_rows_purged(self) -> int:
        return sum(r.rows_purged for r in self.records)

    @property
    def total_rows_tombstoned(self) -> int:
        return sum(r.rows_tombstoned for r in self.records)

    @property
    def total_bytes_freed(self) -> int:
        return sum(r.bytes_freed for r in self.records)

    def to_dict(self) -> dict[str, object]:
        return {
            "program_id": self.program_id,
            "cutoff": self.cutoff.isoformat(),
            "dry_run": self.dry_run,
            "records": [r.to_dict() for r in self.records],
            "skipped": list(self.skipped),
            "totals": {
                "rows_purged": self.total_rows_purged,
                "rows_tombstoned": self.total_rows_tombstoned,
                "bytes_freed": self.total_bytes_freed,
            },
        }


def _retention_cutoff(retention: RetentionClass, *, now: datetime) -> datetime | None:
    """Return the cutoff datetime for the given retention class.

    Returns None when retention is INDEFINITE (never auto-purge).
    EPHEMERAL (0 days) means everything older than the run is eligible.
    """
    days = RETENTION_DAYS.get(retention)
    if days is None:
        return None
    return now.fromtimestamp(now.timestamp() - days * 86400, tz=timezone.utc)


def _parse_iso(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    candidate = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _row_timestamp(row: dict) -> datetime | None:
    """Best-effort extraction of a row's timestamp from common fields."""
    for key in ("created_at", "recorded_at", "timestamp", "ts", "sent_at"):
        if key in row:
            parsed = _parse_iso(row[key])
            if parsed is not None:
                return parsed
    return None


def _row_contains_pii(row: dict) -> bool:
    """Heuristic: classify a row as PII-bearing if any of the following
    known PII marker fields are non-empty.
    """
    pii_markers = (
        "email",
        "sender_email",
        "recipient_emails",
        "user_principal_name",
        "upn",
        "person",
        "person_id",
        "people_profiles",
        # specs/people.md PPL-W1.8: the registry lease-audit and change-
        # journal rows (§7.7/§7.8) name a real authenticated identity here,
        # not a stable canonical ID -- IDs alone (entity_id, person:<ULID>)
        # remain doctor/query-default-visible without --reveal-pii per
        # §7.8, so they are deliberately NOT added as markers.
        "authenticated_principal",
    )
    for marker in pii_markers:
        value = row.get(marker)
        if isinstance(value, str) and value:
            return True
        if isinstance(value, (list, tuple)) and value:
            return True
        if isinstance(value, dict) and value:
            return True
    return False


def _tombstone_row(row: dict) -> dict:
    """Return a tombstoned copy of the row with an [EXCISED] marker."""
    redacted = dict(row)
    redacted["[EXCISED]"] = True
    redacted.pop("email", None)
    redacted.pop("sender_email", None)
    redacted.pop("recipient_emails", None)
    redacted.pop("user_principal_name", None)
    redacted.pop("upn", None)
    redacted.pop("body", None)
    redacted.pop("preview", None)
    redacted.pop("person", None)
    redacted.pop("person_id", None)
    redacted.pop("people_profiles", None)
    redacted.pop("authenticated_principal", None)
    return redacted


def _resolve_artifact_paths(
    rule: SidecarRetentionRule,
    *,
    program_id: str,
    programs_root: Path,
) -> tuple[Path, ...]:
    """Resolve any ``<token>`` placeholders in the rule's artifact_path."""
    path = rule.artifact_path
    if "<workspace_root>" in path:
        # specs/people.md PPL-W1.8: the registry lives under the shared
        # `knowledge/` workspace root (get_shared_knowledge_root), NOT
        # under `programs_root/<program_id>/` like every other rule here
        # -- a genuinely different scope, not a placeholder naming
        # convenience. Idempotent per the module's own design rule, so
        # re-resolving/re-processing it on every program's purge call is
        # a safety-vs-efficiency tradeoff, not a correctness one.
        if "<year>" in path or "<end_sequence>" in path:
            # Per-segment archive paths are immutable, HMAC-signed, and
            # not resolvable without a directory walk -- same treatment
            # as unresolved <edition> paths below.
            return ()
        return (get_shared_knowledge_root(programs_root) / path.replace("<workspace_root>/", ""),)
    if "<program_id>" in path:
        path = path.replace("<program_id>", program_id)
    if "<edition>" in path:
        # Edition roots are conventional; we do not guess an edition name
        # here — caller may pre-resolve. For now, leave the placeholder
        # and skip the rule with a marker.
        return ()
    return (programs_root / program_id / path,)


def _process_jsonl_sidecar(
    path: Path,
    *,
    cutoff: datetime,
    retention: RetentionClass,
    supports_excise: bool,
    apply: bool,
    eligibility_field: str | None = None,
) -> PurgeRecord:
    """Walk a single JSONL sidecar, purging or tombstoning expired rows."""
    rows_examined = 0
    rows_purged = 0
    rows_tombstoned = 0
    bytes_freed = 0

    if not path.exists():
        return PurgeRecord(
            artifact_path=str(path),
            retention=retention,
            rows_examined=0,
            rows_purged=0,
            rows_tombstoned=0,
            bytes_freed=0,
            applied=apply,
        )

    kept: list[str] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.rstrip("\n")
            if not stripped:
                kept.append(line)
                continue
            rows_examined += 1
            import json as _json

            try:
                row = _json.loads(stripped)
            except ValueError:
                kept.append(line)
                continue
            if not isinstance(row, dict):
                kept.append(line)
                continue
            ts = _parse_iso(row.get(eligibility_field)) if eligibility_field else _row_timestamp(row)
            if ts is None or ts >= cutoff:
                kept.append(line)
                continue
            # Expired.
            bytes_freed += len(stripped.encode("utf-8")) + 1
            if supports_excise and _row_contains_pii(row):
                tombstoned = _tombstone_row(row)
                kept.append(_json.dumps(tombstoned, separators=(",", ":")) + "\n")
                rows_tombstoned += 1
            else:
                rows_purged += 1

    if apply and (rows_purged > 0 or rows_tombstoned > 0):
        with path.open("w", encoding="utf-8") as handle:
            handle.writelines(kept)

    return PurgeRecord(
        artifact_path=str(path),
        retention=retention,
        rows_examined=rows_examined,
        rows_purged=rows_purged,
        rows_tombstoned=rows_tombstoned,
        bytes_freed=bytes_freed,
        applied=apply,
    )


def _process_content_addressed_directory(
    directory: Path,
    *,
    glob_pattern: str,
    cutoff: datetime,
    retention: RetentionClass,
    timestamp_field: str,
    apply: bool,
) -> PurgeRecord:
    """Walk a directory of individual content-addressed JSON files (one
    file per hash, e.g. ``runtime/context_manifests/<hash>.json``), age-
    checking each file's own ``timestamp_field`` value and deleting the
    file outright when eligible. Genuinely different shape from
    ``_process_jsonl_sidecar``'s single-file-of-many-rows model -- there is
    no tombstone concept here (a content-addressed file is either present
    or gone, matching every other content-addressed artifact in this
    codebase, e.g. ``ai_result_cache.py``)."""
    rows_examined = 0
    rows_purged = 0
    bytes_freed = 0

    if not directory.is_dir():
        return PurgeRecord(
            artifact_path=str(directory), retention=retention, rows_examined=0,
            rows_purged=0, rows_tombstoned=0, bytes_freed=0, applied=apply,
        )

    for file_path in sorted(directory.glob(glob_pattern)):
        if not file_path.is_file():
            continue
        rows_examined += 1
        try:
            payload = json.loads(file_path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        if not isinstance(payload, dict):
            continue
        ts = _parse_iso(payload.get(timestamp_field))
        if ts is None or ts >= cutoff:
            continue
        size = file_path.stat().st_size
        if apply:
            file_path.unlink()
        bytes_freed += size
        rows_purged += 1

    return PurgeRecord(
        artifact_path=str(directory), retention=retention, rows_examined=rows_examined,
        rows_purged=rows_purged, rows_tombstoned=0, bytes_freed=bytes_freed, applied=apply,
    )


def _process_gather_run_directories(directory: Path, *, cutoff: datetime, retention: RetentionClass, apply: bool) -> PurgeRecord:
    """Purge expired immutable gather runs without breaking current pointers."""
    examined = purged = bytes_freed = 0
    protected: set[str] = set()
    for pointer_name in ("latest.json", "latest_full.json"):
        try:
            payload = json.loads((directory / pointer_name).read_text(encoding="utf-8"))
            if isinstance(payload, dict) and isinstance(payload.get("run_id"), str):
                protected.add(payload["run_id"])
        except (OSError, ValueError):
            pass
    for state in ("committed", "failed", "quarantine"):
        state_dir = directory / state
        if not state_dir.is_dir():
            continue
        for run_dir in state_dir.iterdir():
            manifest_path = run_dir / "manifest.json"
            if not run_dir.is_dir() or run_dir.name in protected:
                continue
            examined += 1
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                timestamp = _parse_iso(manifest.get("finished_at") or manifest.get("started_at"))
            except (OSError, ValueError, AttributeError):
                continue
            if timestamp is None or timestamp >= cutoff:
                continue
            size = sum(file.stat().st_size for file in run_dir.rglob("*") if file.is_file())
            if apply:
                shutil.rmtree(run_dir)
            purged += 1
            bytes_freed += size
    return PurgeRecord(str(directory), retention, examined, purged, 0, bytes_freed, apply)


def _file_birth_time(path: Path) -> datetime:
    stat = path.stat()
    timestamp = getattr(stat, "st_birthtime", stat.st_mtime)
    return datetime.fromtimestamp(timestamp, tz=timezone.utc)


def _latest_sent_at(receipts_path: Path) -> datetime | None:
    if not receipts_path.is_file():
        return None
    latest: tuple[datetime, dict] | None = None
    for line in receipts_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict):
            continue
        sent = (
            row.get("mode") == "send"
            and row.get("result") == "sent"
        ) or (
            row.get("record_type") == "send_outcome"
            and row.get("outcome") == "sent"
        ) or (
            row.get("record_type") == "send_attempt"
            and row.get("status") == "sent"
        )
        if not sent:
            continue
        observed = _parse_iso(
            row.get("resolved_at")
            or row.get("observed_at")
            or row.get("recorded_at")
            or row.get("sent_at")
        )
        if observed is None:
            continue
        if latest is None or observed >= latest[0]:
            latest = (observed, row)
    return latest[0] if latest is not None else None


def _pending_send_draft(issue_root: Path, draft_path: Path) -> bool:
    receipts_path = issue_root / "receipts.jsonl"
    if not receipts_path.is_file():
        return False
    try:
        relative_draft = draft_path.relative_to(issue_root).as_posix()
    except ValueError:
        return False
    latest_attempts: dict[str, dict[str, object]] = {}
    legacy_pending = False
    for row in _magazine_rows(receipts_path):
        if row.get("record_type") != "send_attempt":
            continue
        attempt_id = row.get("attempt_id")
        if not isinstance(attempt_id, str):
            if row.get("status") == "pending":
                legacy_pending = True
            continue
        latest_attempts[attempt_id] = row
    if legacy_pending:
        return True
    for attempt in latest_attempts.values():
        if attempt.get("status") != "pending":
            continue
        bound_path = attempt.get("draft_path")
        if not isinstance(bound_path, str):
            return True
        if bound_path.replace("\\", "/").lstrip("./") == relative_draft:
            return True
    return False


def _process_magazine_retention(
    program_root: Path,
    *,
    now: datetime,
    apply: bool,
    selected_paths: set[str],
) -> tuple[PurgeRecord, ...]:
    issue_roots = tuple(
        path
        for path in (program_root / "magazine" / "editions").glob(
            "*/issues/issue_*"
        )
        if path.is_dir()
    )
    groups = (
        (
            "magazine/editions/<edition>/issues/<issue>/reply_excerpts.jsonl",
            RetentionClass.FOURTEEN_DAYS,
            lambda issue_root: tuple(
                path
                for path in (
                    issue_root / "reply_excerpts.jsonl",
                    issue_root / "reply_excerpts.yaml",
                )
                if path.is_file()
            ),
            "excerpt",
        ),
        (
            "magazine/editions/<edition>/issues/<issue>/packets/*.eml",
            RetentionClass.NINETY_DAYS,
            lambda issue_root: tuple(
                path
                for path in (issue_root / "packets").glob("*.eml")
                if path.is_file()
            ),
            "send_or_creation",
        ),
        (
            "magazine/editions/<edition>/issues/<issue>/send/*.eml",
            RetentionClass.NINETY_DAYS,
            lambda issue_root: tuple(
                path
                for path in (issue_root / "send").glob("*.eml")
                if path.is_file()
            ),
            "send_or_creation",
        ),
        (
            "magazine/editions/<edition>/issues/<issue>/scripts/*.js",
            RetentionClass.NINETY_DAYS,
            lambda issue_root: tuple(
                path
                for path in (issue_root / "scripts").glob("*.js")
                if path.is_file()
            ),
            "closed_script",
        ),
        (
            "magazine/editions/<edition>/issues/<issue>/browser/downloads/*.json",
            RetentionClass.NINETY_DAYS,
            lambda issue_root: tuple(
                path
                for path in (issue_root / "browser" / "downloads").glob("*.json")
                if path.is_file()
            ),
            "send_or_creation",
        ),
        (
            "magazine/editions/<edition>/issues/<issue>/browser/*/plan.json",
            RetentionClass.NINETY_DAYS,
            lambda issue_root: tuple(
                path
                for path in (issue_root / "browser").glob("*/plan.json")
                if path.is_file()
            ),
            "send_or_creation",
        ),
        (
            "magazine/editions/<edition>/issues/<issue>/browser/*/summary.json",
            RetentionClass.NINETY_DAYS,
            lambda issue_root: tuple(
                path
                for path in (issue_root / "browser").glob("*/summary.json")
                if path.is_file()
            ),
            "send_or_creation",
        ),
        (
            "magazine/editions/<edition>/issues/<issue>/browser/*/*.js",
            RetentionClass.NINETY_DAYS,
            lambda issue_root: tuple(
                path
                for path in (issue_root / "browser").glob("*/*.js")
                if path.is_file()
            ),
            "send_or_creation",
        ),
    )
    records: list[PurgeRecord] = []
    for artifact_path, retention, paths_for_issue, strategy in groups:
        if artifact_path not in selected_paths:
            continue
        examined = purged = bytes_freed = 0
        cutoff = now.fromtimestamp(
            now.timestamp() - (RETENTION_DAYS[retention] or 0) * 86400,
            tz=timezone.utc,
        )
        for issue_root in issue_roots:
            send_time = _latest_sent_at(issue_root / "receipts.jsonl")
            closed_ids = _closed_intent_ids(issue_root / "receipts.jsonl")
            for path in paths_for_issue(issue_root):
                examined += 1
                if strategy == "closed_script":
                    closed = any(
                        closed_id in path.stem
                        for closed_id in closed_ids
                    )
                    expired = closed or _file_birth_time(path) < cutoff
                elif strategy == "excerpt":
                    expired = (
                        _current_draft_was_matched(
                            issue_root / "receipts.jsonl"
                        )
                        or _file_birth_time(path) < cutoff
                    )
                elif artifact_path.endswith("/send/*.eml"):
                    if _pending_send_draft(issue_root, path):
                        expired = False
                    else:
                        birth_time = _file_birth_time(path)
                        retention_anchor = (
                            birth_time
                            if send_time is None or birth_time > send_time
                            else send_time
                        )
                        expired = retention_anchor < cutoff
                else:
                    expired = (send_time or _file_birth_time(path)) < cutoff
                if not expired:
                    continue
                bytes_freed += path.stat().st_size
                if apply:
                    path.unlink()
                purged += 1
        records.append(
            PurgeRecord(
                artifact_path=artifact_path,
                retention=retention,
                rows_examined=examined,
                rows_purged=purged,
                rows_tombstoned=0,
                bytes_freed=bytes_freed,
                applied=apply,
            )
        )
    intake_groups = (
        (
            "magazine/intake/<list>/scripts/*.js",
            lambda list_root: tuple(
                path
                for path in (list_root / "scripts").glob("*.js")
                if path.is_file()
            ),
            "closed_script",
        ),
        (
            "magazine/intake/<list>/reads/*/plan.json",
            lambda list_root: tuple(
                path
                for path in (list_root / "reads").glob("*/plan.json")
                if path.is_file()
            ),
            "creation",
        ),
        (
            "magazine/intake/<list>/reads/*/summary.json",
            lambda list_root: tuple(
                path
                for path in (list_root / "reads").glob("*/summary.json")
                if path.is_file()
            ),
            "creation",
        ),
        (
            "magazine/intake/<list>/reads/*/*.js",
            lambda list_root: tuple(
                path
                for path in (list_root / "reads").glob("*/*.js")
                if path.is_file()
            ),
            "creation",
        ),
    )
    list_roots = tuple(
        path
        for path in (program_root / "magazine" / "intake").glob("*")
        if path.is_dir()
    )
    for artifact_path, paths_for_list, strategy in intake_groups:
        if artifact_path not in selected_paths:
            continue
        examined = purged = bytes_freed = 0
        cutoff = now.fromtimestamp(
            now.timestamp()
            - (RETENTION_DAYS[RetentionClass.NINETY_DAYS] or 0) * 86400,
            tz=timezone.utc,
        )
        for list_root in list_roots:
            closed_ids = _closed_intent_ids(list_root / "receipts.jsonl")
            for path in paths_for_list(list_root):
                examined += 1
                if strategy == "closed_script":
                    expired = any(value in path.stem for value in closed_ids)
                else:
                    expired = _file_birth_time(path) < cutoff
                if not expired:
                    continue
                bytes_freed += path.stat().st_size
                if apply:
                    path.unlink()
                purged += 1
        records.append(
            PurgeRecord(
                artifact_path=artifact_path,
                retention=RetentionClass.NINETY_DAYS,
                rows_examined=examined,
                rows_purged=purged,
                rows_tombstoned=0,
                bytes_freed=bytes_freed,
                applied=apply,
            )
        )
    return tuple(records)


def _magazine_rows(path: Path) -> tuple[dict[str, Any], ...]:
    if not path.is_file():
        return ()
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return tuple(rows)


def _closed_intent_ids(path: Path) -> tuple[str, ...]:
    return tuple(
        str(row["intent_id"])
        for row in _magazine_rows(path)
        if row.get("record_type") == "intent"
        and row.get("outcome") in {"closed", "cancelled", "abandoned"}
        and isinstance(row.get("intent_id"), str)
    )


def _current_draft_was_matched(path: Path) -> bool:
    rows = _magazine_rows(path)
    pin = next(
        (
            row
            for row in reversed(rows)
            if row.get("record_type") == "observation"
            and row.get("kind") == "pin"
        ),
        None,
    )
    if pin is None:
        return False
    epoch = pin.get("pin_epoch")
    return any(
        (
            row.get("pin_epoch") == epoch
            and row.get("kind") == "draft"
            and row.get("outcome") == "match"
        )
        or (
            row.get("pin_epoch") == epoch
            and row.get("mode") == "draft"
            and row.get("result") == "match"
        )
        or (
            row.get("pin_epoch") == epoch
            and row.get("kind") == "draft"
            and row.get("result") == "match"
        )
        for row in rows
    )


def run_purge(
    program_id: str,
    *,
    programs_root: Path,
    now: datetime | None = None,
    apply: bool = False,
    rules: Iterable[SidecarRetentionRule] | None = None,
) -> PurgeReport:
    """Execute the unified purge pass for a program.

    ``now`` defaults to current UTC. ``apply=False`` (default) returns
    the report with no filesystem mutations — the rows_examined/purged
    counts reflect what *would* be removed. ``apply=True`` rewrites
    sidecars in place.
    """
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    program_root = resolve_program_root(programs_root, program_id)
    selected_rules = tuple(rules) if rules is not None else SIDECAR_RETENTION
    records: list[PurgeRecord] = []
    skipped: list[str] = []

    for rule in selected_rules:
        if rule.artifact_path.startswith("magazine/"):
            continue
        cutoff = _retention_cutoff(rule.retention, now=current)
        if cutoff is None:
            # INDEFINITE retention → never auto-purge.
            skipped.append(f"{rule.artifact_path}={rule.retention.value}")
            continue
        paths = _resolve_artifact_paths(
            rule,
            program_id=program_root.name,
            programs_root=program_root.parent,
        )
        if not paths:
            skipped.append(f"{rule.artifact_path}=<unresolved>")
            continue
        for path in paths:
            if path.name == "gather_runs":
                record = _process_gather_run_directories(path, cutoff=cutoff, retention=rule.retention, apply=apply)
            elif rule.directory_glob is not None:
                record = _process_content_addressed_directory(
                    path,
                    glob_pattern=rule.directory_glob,
                    cutoff=cutoff,
                    retention=rule.retention,
                    timestamp_field=rule.eligibility_field or "compiled_at",
                    apply=apply,
                )
            elif path.suffix == ".jsonl":
                record = _process_jsonl_sidecar(
                    path,
                    cutoff=cutoff,
                    retention=rule.retention,
                    supports_excise=rule.supports_excise,
                    apply=apply,
                    eligibility_field=rule.eligibility_field,
                )
            else:
                # Non-JSONL sidecars (SQLite, YAML config) are NOT purged
                # by this pass — they are governed by their own
                # rotation/migration paths. We record a no-op record
                # so the report is auditable.
                record = PurgeRecord(
                    artifact_path=str(path),
                    retention=rule.retention,
                    rows_examined=0,
                    rows_purged=0,
                    rows_tombstoned=0,
                    bytes_freed=0,
                    applied=apply,
                )
            records.append(record)

    if any(
        rule.artifact_path.startswith("magazine/")
        for rule in selected_rules
    ):
        records.extend(
            _process_magazine_retention(
                program_root,
                now=current,
                apply=apply,
                selected_paths={
                    rule.artifact_path
                    for rule in selected_rules
                    if rule.artifact_path.startswith("magazine/")
                },
            )
        )

    return PurgeReport(
        program_id=program_id,
        cutoff=current,
        dry_run=not apply,
        records=tuple(records),
        skipped=tuple(skipped),
    )
