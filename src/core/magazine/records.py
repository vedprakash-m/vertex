from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from src.core.jsonl_utils import append_jsonl_line, parse_jsonl_line
from src.core.magazine.intent_state import open_save_intents
from src.core.yaml_utils import load_yaml_mapping

_SCHEMA_VERSION = "3.0"
_EDITION_ID = re.compile(r"^[a-z][a-z0-9_-]{1,39}$")
_LEGACY = (
    "LEGACY RECORDS: move {path} to issues/issue_{issue:03d}/legacy/ "
    "and re-pin"
)


@dataclass(frozen=True, slots=True)
class IssueRecords:
    """Schema-v3 records that define one newsletter issue's lifecycle."""

    receipts: tuple[Mapping[str, object], ...] = ()
    replies: tuple[Mapping[str, object], ...] = ()
    reply_excerpts: tuple[Mapping[str, object], ...] = ()
    approvals: tuple[Mapping[str, object], ...] = ()
    metrics: tuple[Mapping[str, object], ...] = ()
    releases: tuple[Mapping[str, object], ...] = ()
    qa: tuple[Mapping[str, object], ...] = ()


@dataclass(frozen=True, slots=True)
class LoadedIssueRecords(IssueRecords):
    """Issue records plus loader context needed by lifecycle derivation."""

    program_id: str = ""
    edition_id: str = ""
    issue: int = 0
    plan: Mapping[str, object] = field(default_factory=dict)
    reads: tuple[Mapping[str, object], ...] = ()
    packets: tuple[Mapping[str, object], ...] = ()


@dataclass(frozen=True, slots=True)
class EditionRecords:
    """Schema-v3 records that define newsletter intake and edition state."""

    receipts: tuple[Mapping[str, object], ...] = ()
    decisions: tuple[Mapping[str, object], ...] = ()
    reads: tuple[Mapping[str, object], ...] = ()


@dataclass(frozen=True, slots=True)
class LoadedEditionRecords(EditionRecords):
    """Edition records plus loader context."""

    edition_id: str = ""


@dataclass(frozen=True, slots=True)
class ReleaseState:
    revision: int | None = None
    draft_observation_id: str | None = None
    draft_version: str | None = None
    pin_epoch: int | None = None
    render_digest: str | None = None
    archive_digest: str | None = None
    refusal: str | None = None
    draft: Mapping[str, object] | None = None
    release: Mapping[str, object] | None = None

    def fields(self) -> dict[str, object]:
        return {
            "release_revision": self.revision,
            "draft_observation_id": self.draft_observation_id,
            "draft_version": self.draft_version,
            "pin_epoch": self.pin_epoch,
            "render_digest": self.render_digest,
            "archive_digest": self.archive_digest,
        }


def _revision(row: Mapping[str, object]) -> int:
    value = row.get("arev")
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _version(value: object) -> tuple[int, ...]:
    if not isinstance(value, str) or re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", value) is None:
        return ()
    return tuple(int(part) for part in value.split("."))


def _time_value(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def active_release(
    records: IssueRecords, *, revision: int | None = None, allow_withdrawn: bool = False,
) -> ReleaseState:
    """Derive the single release binding and refusal from all issue records."""
    release = max(records.releases, key=_revision, default=None) if revision is None else next(
        (row for row in records.releases if _revision(row) == revision), None
    )
    if release is None:
        return ReleaseState(refusal="no approved release")
    if release.get("state") == "withdrawn" and not allow_withdrawn:
        return ReleaseState(revision=_revision(release), refusal="release was withdrawn", release=release)
    binding = release.get("binding")
    if not isinstance(binding, Mapping):
        return ReleaseState(revision=_revision(release), refusal="release binding is missing", release=release)
    identifier = binding.get("draft_observation_id")
    version = binding.get("page_version")
    epoch = binding.get("pin_epoch")
    render = binding.get("render_digest")
    archive = release.get("archive_digest")
    state = ReleaseState(
        revision=_revision(release),
        draft_observation_id=identifier if isinstance(identifier, str) and identifier else None,
        draft_version=version if isinstance(version, str) and version else None,
        pin_epoch=epoch if isinstance(epoch, int) and not isinstance(epoch, bool) else None,
        render_digest=render if isinstance(render, str) and render else None,
        archive_digest=archive if isinstance(archive, str) and archive else None,
        release=release,
    )
    if state.draft_observation_id is None:
        return replace(state, refusal="release binding is incomplete")
    if (state.draft_version is None or state.pin_epoch is None or state.render_digest is None
            or state.archive_digest is None):
        return replace(state, refusal="release binding is incomplete")
    drafts = [row for row in records.receipts if row.get("record_type") == "observation"
              and row.get("kind") == "draft" and row.get("pin_epoch") == state.pin_epoch]
    exact = next((row for row in drafts if row.get("read_id", row.get("observation_id", row.get("intent_id")))
                  == identifier), None)
    if exact is None:
        return replace(state, refusal=None if revision is not None else "no verified draft reference")
    approval = release.get("publisher_approval")
    approved = _time_value(approval.get("asserted_at")) if isinstance(approval, Mapping) else None
    approved_draft = _time_value(exact.get("observed_at"))
    current_epoch = max((epoch for row in records.receipts
                         if row.get("record_type") == "observation" and row.get("kind") == "pin"
                         and isinstance(epoch := row.get("pin_epoch"), int)), default=0)
    if current_epoch > state.pin_epoch:
        refusal = "page was re-pinned after release approval"
    else:
        refusal = None
        for row in drafts:
            if row is exact:
                continue
            candidate = _version(row.get("version"))
            bound = _version(state.draft_version)
            observed = _time_value(row.get("observed_at"))
            outcome = row.get("outcome", row.get("result"))
            newer_version = bool(candidate and bound and candidate > bound)
            newer_observation = bool(approved_draft is not None and observed is not None and observed > approved_draft)
            if (outcome not in {"no_change", "abandoned"} and row.get("draft_committed") is not False
                    and (newer_version or newer_observation)):
                refusal = "draft changed after approval; a new release approval is required"
                break
        for intent in open_save_intents(records.receipts):
            if intent.get("pin_epoch") != state.pin_epoch or intent.get("intent_id") == identifier:
                continue
            issued = _time_value(intent.get("issued_at"))
            if approved is None or issued is None or issued > approved:
                refusal = "draft changed after approval; a new release approval is required"
                break
    if revision is not None or release.get("state") == "withdrawn" and allow_withdrawn:
        refusal = None
    return replace(state, refusal=refusal, draft=exact)


def receipt_matches_release(row: Mapping[str, object], state: ReleaseState) -> bool:
    if state.refusal is not None and not (
        state.refusal == "release binding is incomplete" and state.draft_observation_id is None
    ):
        return False
    if state.draft_observation_id is None:
        return True
    return (
        row.get("result") == "match"
        and all(row.get(key) == value for key, value in state.fields().items())
    )


def load_issue(
    program_root: Path,
    edition_id: str,
    issue: int,
) -> LoadedIssueRecords:
    """Load and validate all schema-v3 records for one issue."""
    edition_id = _identity(edition_id)
    _issue(issue)
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / edition_id
        / "issues"
        / f"issue_{issue:03d}"
    )
    plan_path = issue_root / "plan.yaml"
    plan = dict(load_yaml_mapping(plan_path)) if plan_path.exists() else {}
    receipts = _jsonl(issue_root / "receipts.jsonl", issue=issue, kind="receipt")
    packets = _jsonl(issue_root / "packets.jsonl", issue=issue, kind="packet")
    replies = _jsonl(issue_root / "replies.jsonl", issue=issue, kind="reply")
    excerpts = _jsonl(
        issue_root / "reply_excerpts.jsonl",
        issue=issue,
        kind="reply_excerpt",
    )
    approvals = _jsonl(
        issue_root / "approvals.jsonl",
        issue=issue,
        kind="approval",
    )
    qa = tuple(
        row
        for row in receipts
        if row.get("record_type") == "qa"
    )
    metrics = _jsonl(issue_root / "metrics.jsonl", issue=issue, kind="metric")
    archive_root = (
        program_root
        / "magazine"
        / "archive"
        / edition_id
        / f"issue_{issue:03d}"
    )
    return LoadedIssueRecords(
        program_id=program_root.name,
        edition_id=edition_id,
        issue=issue,
        plan=plan,
        receipts=receipts,
        reads=tuple(
            _json(path, issue=issue, kind="read_summary")
            for path in sorted(issue_root.glob("browser/*/summary.json"))
        ),
        packets=packets,
        replies=replies,
        reply_excerpts=excerpts,
        approvals=approvals,
        metrics=metrics,
        releases=_load_releases(archive_root, issue),
        qa=qa,
    )


def load_edition(
    program_root: Path,
    edition_id: str,
) -> LoadedEditionRecords:
    """Load and validate all schema-v3 records for one edition."""
    edition_id = _identity(edition_id)
    intake_root = program_root / "magazine" / "intake"
    receipts: list[Mapping[str, object]] = []
    decisions: list[Mapping[str, object]] = []
    reads: list[Mapping[str, object]] = []
    if intake_root.exists():
        for path in sorted(intake_root.glob("*/receipts.jsonl")):
            rows = _jsonl(path, issue=0, kind="receipt")
            receipts.extend(rows)
            for row in rows:
                if row.get("record_type") != "intake_read":
                    continue
                summary = row.get("summary")
                if not isinstance(summary, Mapping):
                    raise ValueError(
                        "Intake read receipt summary must be an object."
                    )
                _validate_record(
                    summary,
                    kind="intake_summary",
                    path=path,
                    issue=0,
                )
                reads.append(dict(summary))
        for path in sorted(intake_root.glob("*/*/decision.yaml")):
            payload = load_yaml_mapping(path)
            _validate_record(payload, kind="decision", path=path, issue=0)
            decisions.append({**payload, "item_id": path.parent.name})
        for path in sorted(intake_root.glob("*/reads/*/summary.json")):
            summary = _json(path, issue=0, kind="intake_summary")
            if not any(
                row.get("read_id") == summary.get("read_id")
                for row in reads
            ):
                reads.append(summary)
    return LoadedEditionRecords(
        edition_id=edition_id,
        receipts=tuple(receipts),
        decisions=tuple(decisions),
        reads=tuple(reads),
    )


def close_save_intent(
    path: Path,
    intent_id: str,
    *,
    outcome: str,
    reason: str,
    closed_at: datetime,
) -> Mapping[str, object]:
    """Append one immutable v3 closure for an open save intent."""
    if outcome not in {"closed", "cancelled", "abandoned"}:
        raise ValueError("Intent closure outcome is invalid.")
    reason = reason.strip()
    if outcome == "abandoned" and not reason:
        raise ValueError("Abandoned intent reason is required.")
    latest = next(
        (
            row
            for row in reversed(_jsonl(path, issue=1, kind="receipt"))
            if row.get("record_type") == "intent"
            and row.get("intent_id") == intent_id
        ),
        None,
    )
    if latest is None:
        raise ValueError("NO OPEN SAVE")
    if latest.get("outcome") != "open":
        if latest.get("outcome") == outcome and latest.get("reason") == reason:
            return latest
        raise ValueError("NO OPEN SAVE")
    row = dict(latest)
    row.update(
        {
            "outcome": outcome,
            "reason": reason,
            "closed_at": _wire_time(closed_at),
        }
    )
    _append_mapping(path, row)
    return row


def append_send_attempt(
    path: Path,
    attempt: Mapping[str, object],
) -> bool:
    """Append a pending v3 send attempt, idempotently by attempt ID."""
    row = dict(attempt)
    row.setdefault("schema_version", _SCHEMA_VERSION)
    if row.get("record_type") != "send_attempt" or row.get("status") != "pending":
        raise ValueError("Send attempt must be pending.")
    _validate_record(row, kind="receipt", path=path, issue=1)
    existing = tuple(
        item
        for item in _jsonl(path, issue=1, kind="receipt")
        if item.get("record_type") == "send_attempt"
        and item.get("attempt_id") == row.get("attempt_id")
    )
    if existing:
        if any(item == row for item in existing):
            return False
        raise ValueError("Send attempt ID is already bound.")
    _append_mapping(path, row)
    return True


def resolve_send_attempt(
    path: Path,
    attempt_id: str,
    *,
    status: str,
    resolved_at: datetime,
    sent_at: datetime | None = None,
) -> bool:
    """Append one terminal v3 outcome for a pending send attempt."""
    if status not in {"sent", "failed"}:
        raise ValueError("Send outcome must be sent or failed.")
    if status == "failed" and sent_at is not None:
        raise ValueError("Failed send cannot have a sent time.")
    matching = [
        row
        for row in _jsonl(path, issue=1, kind="receipt")
        if row.get("record_type") == "send_attempt"
        and row.get("attempt_id") == attempt_id
    ]
    if not matching:
        raise ValueError("NO PENDING SEND")
    latest = matching[-1]
    if latest.get("status") == status:
        return False
    if latest.get("status") != "pending":
        raise ValueError("Send attempt is already resolved differently.")
    row = dict(latest)
    row.update(
        {
            "status": status,
            "resolved_at": _wire_time(resolved_at),
        }
    )
    if sent_at is not None:
        row["sent_at"] = _wire_time(sent_at)
    elif status == "failed":
        row.pop("sent_at", None)
    _validate_record(row, kind="receipt", path=path, issue=1)
    _append_mapping(path, row)
    return True


def append_ved_minutes(
    path: Path,
    *,
    step: str,
    elapsed_seconds: int,
    recorded_at: datetime,
) -> Mapping[str, object]:
    """Append one successful Ved terminal-command wall-time record."""
    step = step.strip()
    if (
        not step
        or isinstance(elapsed_seconds, bool)
        or not isinstance(elapsed_seconds, int)
        or elapsed_seconds < 0
    ):
        raise ValueError("Ved timing step and elapsed seconds are invalid.")
    row: Mapping[str, object] = {
        "schema_version": _SCHEMA_VERSION,
        "record_type": "ved_minutes",
        "step": step,
        "elapsed_seconds": elapsed_seconds,
        "recorded_at": _wire_time(recorded_at),
    }
    _validate_record(row, kind="receipt", path=path, issue=1)
    _append_mapping(path, row)
    return row


def append_issue_record(
    path: Path,
    payload: Mapping[str, object],
    *,
    issue: int,
    kind: str,
    identity: tuple[str, ...],
) -> bool:
    """Append one validated v3 issue record with immutable identity binding."""
    row = dict(payload)
    _validate_record(row, kind=kind, path=path, issue=issue)
    _validate_new_matching_checkout(row)
    for existing in _jsonl(path, issue=issue, kind=kind):
        if tuple(existing.get(key) for key in identity) != tuple(
            row.get(key) for key in identity
        ):
            continue
        if existing == row:
            return False
        raise ValueError(
            f"read record {tuple(row.get(key) for key in identity)!r} "
            "is already bound to different bytes"
        )
    _append_mapping(path, row)
    return True


def append_save_observation(
    path: Path,
    payload: Mapping[str, object],
) -> bool:
    """Append one validated save observation or return its exact duplicate."""
    row = dict(payload)
    _validate_record(row, kind="receipt", path=path, issue=1)
    _validate_new_matching_checkout(row)
    existing = tuple(
        item
        for item in _jsonl(path, issue=1, kind="receipt")
        if item.get("record_type") == "observation"
        and item.get("kind") == "draft"
        and item.get("intent_id") == row.get("intent_id")
    )
    if any(item == row for item in existing):
        return False
    if any(
        item.get("outcome") in {"match", "mismatch", "failed"}
        for item in existing
    ):
        raise ValueError(
            "intent_id is already closed by a different save download"
        )
    _append_mapping(path, row)
    return True


def load_issue_records(
    path: Path,
    *,
    issue: int,
    kind: str,
) -> tuple[Mapping[str, object], ...]:
    """Load one issue-owned JSONL sidecar through the records authority."""
    return _jsonl(path, issue=issue, kind=kind)


def write_release_tombstone(
    revision_path: Path,
    *,
    reason: str,
    withdrawn_at: datetime,
    recorded: Mapping[str, object],
) -> Mapping[str, object]:
    """Atomically write one schema-v3 withdrawal tombstone."""
    reason = reason.strip()
    if not reason:
        raise ValueError("Withdrawal reason is required.")
    manifest = _json(revision_path / "manifest.json", issue=1, kind="release")
    archive_digest = str(manifest["archive_digest"])
    row: dict[str, object] = {
        "schema_version": _SCHEMA_VERSION,
        "state": "withdrawn",
        "withdrawn_at": _wire_time(withdrawn_at),
        "recorded": dict(recorded),
        "reason": reason,
        "removed_archive_digest": archive_digest,
    }
    path = revision_path / "tombstone.json"
    if path.exists():
        existing = _json(path, issue=1, kind="tombstone")
        if existing == row:
            return existing
        raise ValueError("Release is already withdrawn.")
    revision_path.mkdir(parents=True, exist_ok=True)
    temporary = revision_path / f".tombstone-{uuid4().hex}.json"
    try:
        temporary.write_text(
            json.dumps(row, sort_keys=True, separators=(",", ":")),
            encoding="utf-8",
        )
        with temporary.open("r+b") as handle:
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return row


def _identity(value: str) -> str:
    if not isinstance(value, str) or _EDITION_ID.fullmatch(value) is None:
        raise ValueError(f"edition id has invalid format: {value!r}.")
    return value


def _issue(value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError("issue must be a positive integer.")


def _jsonl(
    path: Path,
    *,
    issue: int,
    kind: str,
) -> tuple[Mapping[str, object], ...]:
    if not path.exists():
        return ()
    rows: list[Mapping[str, object]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as error:
        raise ValueError(f"Cannot read magazine record {path.name}.") from error
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            payload = parse_jsonl_line(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"Invalid magazine record at {path.name}:{number}.") from error
        if not isinstance(payload, Mapping):
            raise ValueError(f"Magazine record at {path.name}:{number} must be an object.")
        _validate_record(payload, kind=kind, path=path, issue=issue)
        rows.append(payload)
    return tuple(rows)


def _json(path: Path, *, issue: int, kind: str) -> Mapping[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Invalid magazine record {path.name}.") from error
    if not isinstance(payload, Mapping):
        raise ValueError(f"Magazine record {path.name} must be an object.")
    _validate_record(payload, kind=kind, path=path, issue=issue)
    return payload


def _append_mapping(path: Path, payload: Mapping[str, object]) -> None:
    append_jsonl_line(
        path,
        json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n",
    )


def _wire_time(value: datetime) -> str:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("Datetime must include a UTC offset.")
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _validate_new_matching_checkout(payload: Mapping[str, object]) -> None:
    if payload.get("record_type") != "observation":
        return
    kind = payload.get("kind")
    matching = (
        kind == "draft"
        and payload.get("outcome") in {"match", "mismatch"}
    ) or (
        kind in {"pin", "check", "publish"}
        and payload.get("result") == "match"
    )
    if matching and payload.get("checked_out") is not False:
        raise ValueError("Matching observation requires a checked-in SitePage.")


def _load_releases(
    archive_root: Path,
    issue: int,
) -> tuple[Mapping[str, object], ...]:
    if not archive_root.exists():
        return ()
    releases: list[Mapping[str, object]] = []
    for path in sorted(archive_root.glob("arev_*")):
        match = re.fullmatch(r"arev_([1-9][0-9]*)", path.name)
        manifest_path = path / "manifest.json"
        if match is None or not path.is_dir() or not manifest_path.is_file():
            continue
        payload = dict(_json(manifest_path, issue=issue, kind="release"))
        payload["arev"] = int(match.group(1))
        payload["state"] = "released"
        tombstone_path = path / "tombstone.json"
        if tombstone_path.is_file():
            tombstone = _json(tombstone_path, issue=issue, kind="tombstone")
            if tombstone.get("state") != "withdrawn":
                raise ValueError("Invalid release tombstone state.")
            payload["state"] = "withdrawn"
            payload["tombstone"] = dict(tombstone)
        releases.append(payload)
    return tuple(releases)


def _validate_record(
    payload: Mapping[str, object],
    *,
    kind: str,
    path: Path,
    issue: int,
) -> None:
    if payload.get("schema_version") != _SCHEMA_VERSION:
        if issue > 0:
            relative = _record_path(path)
            raise ValueError(_LEGACY.format(path=relative, issue=issue))
        raise ValueError("LEGACY RECORDS: move intake records to legacy/ and re-read")
    required: tuple[str, ...]
    if kind == "receipt":
        record_type = payload.get("record_type")
        if record_type == "intent":
            operation = payload.get("operation")
            if operation not in {"save", "intake_status"}:
                raise ValueError("Invalid schema-v3 intent operation.")
            if payload.get("outcome") not in {
                "open", "closed", "cancelled", "abandoned",
            }:
                raise ValueError("Invalid schema-v3 intent outcome.")
            if operation == "intake_status":
                required = (
                    "intent_id", "operation", "login", "os_principal",
                    "target", "payload_fingerprint", "rows", "issued_at",
                    "expires_at", "outcome", "reason",
                )
                if not isinstance(payload.get("target"), Mapping):
                    raise ValueError("Intake status intent target is invalid.")
                if not isinstance(payload.get("rows"), list):
                    raise ValueError("Intake status intent rows are invalid.")
                if not _sha256(payload.get("payload_fingerprint")):
                    raise ValueError(
                        "Intent payload_fingerprint must be SHA-256."
                    )
            else:
                required = (
                    "intent_id", "operation", "pin_epoch", "login",
                    "os_principal", "target", "payload_fingerprint",
                    "layout_hash", "field_hashes", "issued_at", "expires_at",
                    "outcome", "reason",
                )
                epoch = payload.get("pin_epoch")
                if (
                    isinstance(epoch, bool)
                    or not isinstance(epoch, int)
                    or epoch < 1
                ):
                    raise ValueError("Intent pin_epoch must be positive.")
                for name in ("payload_fingerprint", "layout_hash"):
                    if not _sha256(payload.get(name)):
                        raise ValueError(f"Intent {name} must be SHA-256.")
        elif record_type in {
            "intake_read",
            "intake_decision",
            "intake_status_result",
        }:
            if record_type == "intake_read":
                required = (
                    "read_id", "purpose", "observed_at", "summary", "result",
                )
                if payload.get("purpose") not in {
                    "intake-index", "intake-content",
                }:
                    raise ValueError("Invalid schema-v3 intake read purpose.")
                if not isinstance(payload.get("summary"), Mapping) or not isinstance(
                    payload.get("result"), Mapping
                ):
                    raise ValueError("Invalid schema-v3 intake read payload.")
            elif record_type == "intake_decision":
                required = ("decided_at", "login", "rows")
                if not isinstance(payload.get("rows"), list):
                    raise ValueError("Invalid schema-v3 intake decision rows.")
            else:
                required = ("intent_id", "result", "rows", "closed_ids")
                if (
                    not isinstance(payload.get("result"), Mapping)
                    or not isinstance(payload.get("rows"), list)
                    or not isinstance(payload.get("closed_ids"), list)
                ):
                    raise ValueError(
                        "Invalid schema-v3 intake status result payload."
                    )
        elif record_type == "observation":
            observation_kind = payload.get("kind")
            if observation_kind == "draft":
                required = (
                    "kind", "intent_id", "pin_epoch", "observed_at",
                    "outcome", "version", "field_hashes", "projection_match",
                    "download_sha256",
                )
                if (
                    payload.get("outcome") in {"match", "mismatch"}
                    and "checked_out" in payload
                    and payload.get("checked_out") is not False
                ):
                    raise ValueError(
                        "Saved draft observation must report checked_in."
                    )
            elif observation_kind in {"pin", "check", "publish"}:
                required = (
                    "kind", "read_id", "pin_epoch", "observed_at", "result",
                    "reasons",
                )
            elif observation_kind in {
                "intake-index", "intake-content", "intake-status", "metrics",
            }:
                required = ("kind", "read_id", "result", "reasons")
            else:
                raise ValueError("Invalid schema-v3 observation kind.")
            if observation_kind in {"draft", "pin", "check", "publish"}:
                epoch = payload.get("pin_epoch")
                if (
                    isinstance(epoch, bool)
                    or not isinstance(epoch, int)
                    or epoch < 1
                ):
                    raise ValueError(
                        "Observation pin_epoch must be positive."
                    )
                observed_at = payload.get("observed_at")
                if not isinstance(observed_at, str):
                    raise ValueError(
                        "Observation observed_at must be ISO-8601."
                    )
                try:
                    parsed_observed_at = datetime.fromisoformat(
                        observed_at.replace("Z", "+00:00")
                    )
                except ValueError as error:
                    raise ValueError(
                        "Observation observed_at must be ISO-8601."
                    ) from error
                if parsed_observed_at.tzinfo is None:
                    raise ValueError(
                        "Observation observed_at must include a UTC offset."
                    )
        elif record_type == "qa":
            required = (
                "observed_at", "draft_observation_id", "render_digest",
                "pin_epoch", "result", "codes", "note",
            )
        elif record_type == "send_attempt":
            required = (
                "attempt_id", "kind", "arev", "observation_id",
                "distribution", "status", "resolved_at",
            )
            if payload.get("kind") not in {"issue", "correction_notice"}:
                raise ValueError("Invalid schema-v3 send attempt kind.")
            if payload.get("status") not in {"pending", "sent", "failed"}:
                raise ValueError("Invalid schema-v3 send attempt status.")
        elif record_type == "ved_minutes":
            required = ("step", "elapsed_seconds", "recorded_at")
            elapsed_seconds = payload.get("elapsed_seconds")
            if (
                not isinstance(payload.get("step"), str)
                or not str(payload.get("step")).strip()
                or isinstance(elapsed_seconds, bool)
                or not isinstance(elapsed_seconds, int)
                or elapsed_seconds < 0
            ):
                raise ValueError("Invalid schema-v3 Ved timing record.")
            recorded_at = payload.get("recorded_at")
            if not isinstance(recorded_at, str):
                raise ValueError("Invalid schema-v3 Ved timing record.")
            try:
                parsed_recorded_at = datetime.fromisoformat(
                    recorded_at.replace("Z", "+00:00")
                )
            except ValueError as error:
                raise ValueError(
                    "Invalid schema-v3 Ved timing record."
                ) from error
            if parsed_recorded_at.tzinfo is None:
                raise ValueError("Invalid schema-v3 Ved timing record.")
        else:
            raise ValueError("Invalid schema-v3 receipt record_type.")
    elif kind == "packet":
        required = ("packet_id", "item_id", "item_revision", "digest")
    elif kind == "reply":
        required = (
            "reply_id", "code", "packet_id", "item_id", "item_revision",
            "digest", "owner_entity_id", "verdict", "sender",
            "sender_not_owner", "received_at", "message_id", "recorded_at",
        )
        if payload.get("verdict") not in {"yes", "edit", "no"}:
            raise ValueError("Invalid schema-v3 reply verdict.")
    elif kind == "reply_excerpt":
        required = ("reply_id", "text")
        text = payload.get("text")
        if not isinstance(text, str) or not 1 <= len(text) <= 500:
            raise ValueError("Reply excerpt must contain 1 to 500 characters.")
    elif kind == "approval":
        if payload.get("record_type") == "draft_visibility":
            required = (
                "approval_id", "page_pin", "expected_version",
                "render_digest", "answer", "recorded_at", "recorded",
            )
        else:
            required = (
                "approval_id", "item_id", "item_revision", "digest",
                "reply_id", "approved_by_os_principal", "approved_at",
                "rejected_reply_ids",
            )
    elif kind == "qa":
        required = (
            "observed_at", "draft_observation_id", "render_digest",
            "pin_epoch", "result", "codes", "note",
        )
        if payload.get("record_type") != "qa":
            raise ValueError("Invalid schema-v3 QA record_type.")
    elif kind == "metric":
        required = (
            "read_id", "observed_at", "views", "unique_viewers", "complete",
        )
    elif kind == "intake_summary":
        required = (
            "read_id", "purpose", "observed_at", "list_id", "rows",
        )
        purpose = payload.get("purpose")
        if purpose == "intake-index":
            required += ("complete", "count", "signed_in")
            signed_in = payload.get("signed_in")
            if (
                not isinstance(signed_in, Mapping)
                or any(
                    not isinstance(signed_in.get(name), str)
                    or not signed_in[name].strip()
                    for name in ("id", "login", "email")
                )
            ):
                raise ValueError(
                    "Intake index signed_in.id/login/email must be non-empty."
                )
        elif purpose != "intake-content":
            raise ValueError("Invalid schema-v3 intake summary purpose.")
        rows = payload.get("rows")
        if not isinstance(rows, list):
            raise ValueError("Intake summary rows must be a list.")
    elif kind == "read_summary":
        required = (
            "read_id", "purpose", "pin_epoch", "observed_at", "runner",
            "calls", "summary_digest",
        )
        purpose = payload.get("purpose")
        purpose_fields: dict[str, tuple[str, ...]] = {
            "pin": (
                "page", "version", "versions", "latest_published_version",
                "published_at", "promoted_state", "moderation",
                "checkout_user_id", "signed_in", "hashes",
            ),
            "check": (
                "page", "version", "versions", "latest_published_version",
                "published_at", "promoted_state", "moderation",
                "checkout_user_id", "signed_in", "hashes",
            ),
            "publish": (
                "page", "version", "versions", "latest_published_version",
                "published_at", "promoted_state", "moderation",
                "checkout_user_id", "signed_in", "hashes",
            ),
            "metrics": ("page", "lifetime", "daily", "window_aggregates"),
            "intake-index": (
                "list_id", "complete", "count", "signed_in", "rows",
            ),
            "intake-content": ("list_id", "rows"),
        }
        if purpose not in purpose_fields:
            raise ValueError("Invalid schema-v3 read purpose.")
        required += purpose_fields[str(purpose)]
        if purpose in {"pin", "check", "publish", "intake-index"}:
            signed_in = payload.get("signed_in")
            if (
                not isinstance(signed_in, Mapping)
                or any(
                    not isinstance(signed_in.get(name), str)
                    or not signed_in[name].strip()
                    for name in ("id", "login", "email")
                )
            ):
                raise ValueError(
                    "Read summary signed_in.id/login/email must be non-empty."
                )
    elif kind == "decision":
        required = (
            "decision", "reasoning", "note", "decided_fingerprint",
            "etag", "decided_at",
        )
        if payload.get("decision") not in {
            "Accepted", "Needs info", "Declined", "Published",
        }:
            raise ValueError("Invalid schema-v3 intake decision.")
    elif kind == "release":
        required = ("archive_digest", "binding")
        binding = payload.get("binding")
        if (
            not isinstance(binding, Mapping)
            or isinstance(binding.get("pin_epoch"), bool)
            or not isinstance(binding.get("pin_epoch"), int)
            or int(binding["pin_epoch"]) < 1
        ):
            raise ValueError("Release binding pin_epoch must be positive.")
    elif kind == "tombstone":
        required = (
            "state", "withdrawn_at", "recorded", "reason",
            "removed_archive_digest",
        )
    else:
        raise ValueError(f"Unknown magazine record kind {kind!r}.")
    for field_name in required:
        if field_name not in payload:
            raise ValueError(
                f"Magazine record {path.name} is missing {field_name!r}."
            )


def _record_path(path: Path) -> str:
    parts = path.parts
    for index, part in enumerate(parts):
        if part.startswith("issue_"):
            return "/".join(("issues", *parts[index:]))
    return path.as_posix()


def _sha256(value: object) -> bool:
    return (
        isinstance(value, str)
        and re.fullmatch(r"[0-9a-f]{64}", value) is not None
    )


__all__ = [
    "EditionRecords",
    "IssueRecords",
    "LoadedEditionRecords",
    "LoadedIssueRecords",
    "append_send_attempt",
    "close_save_intent",
    "load_edition",
    "load_issue",
    "resolve_send_attempt",
    "append_ved_minutes",
    "append_issue_record",
    "append_save_observation",
    "load_issue_records",
    "write_release_tombstone",
]
