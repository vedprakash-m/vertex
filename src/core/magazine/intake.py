from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml

from src.core.jsonl_utils import append_jsonl_lines, read_jsonl_records
from src.core.yaml_utils import load_yaml_mapping

_DECISIONS = {"Accepted", "Needs info", "Declined"}
_MAX_INDEX_ROWS = 500
_MAX_INDEX_ROW_BYTES = 200
_MAX_CONTENT_ROWS = 15
_CONTRIBUTOR_FIELDS = (
    "Title",
    "Owner",
    "Team",
    "Kind",
    "Problem",
    "What changed",
    "Before and after",
    "Evidence",
    "Try it",
    "Restricted content",
)


def import_intake_read(
    intake_root: Path,
    summary: Mapping[str, object],
) -> Mapping[str, object]:
    """Validate and import one intake index or content read without external effects."""
    raw = _mapping(summary, "summary")
    if raw.get("schema_version") != "3.0":
        raise ValueError("Intake read must use schema_version 3.0.")
    read_id = _text(raw.get("read_id"), "read_id")
    purpose = raw.get("purpose")
    if purpose not in {"intake-index", "intake-content"}:
        raise ValueError("Intake read purpose must be index or content.")
    if _duplicate_read(intake_root, read_id, raw):
        return {
            "imported": False,
            "read_id": read_id,
            "purpose": purpose,
            "changed_ids": (),
            "missing_ids": (),
            "rejected_ids": (),
        }
    fields = _fields(raw)
    list_id = _text(fields.get("list_id", raw.get("list_id")), "list_id")
    observed_at = _wire_datetime(
        raw.get("observed_at", fields.get("observed_at")),
        "observed_at",
    )
    if purpose == "intake-index":
        result = _import_index(intake_root, fields, raw, list_id, observed_at)
    else:
        result = _import_content(intake_root, fields, raw, list_id, observed_at)
    append_jsonl_lines(
        intake_root / "receipts.jsonl",
        (
            json.dumps(
                {
                    "schema_version": "3.0",
                    "record_type": "intake_read",
                    "read_id": read_id,
                    "purpose": purpose,
                    "observed_at": observed_at.isoformat(),
                    "summary": dict(raw),
                    "result": result,
                },
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n",
        ),
    )
    return result


def build_intake_vetting_proposals(
    intake_root: Path,
) -> tuple[Mapping[str, object], ...]:
    """Build undecided or reopened intake vetting proposals."""
    proposals: list[Mapping[str, object]] = []
    if not intake_root.exists():
        return ()
    index_path = intake_root / "index.json"
    index_rows: dict[str, Mapping[str, object]] = {}
    if index_path.exists():
        index = _load_json_mapping(index_path)
        raw_index_rows = index.get("rows")
        if not isinstance(raw_index_rows, list):
            raise ValueError("Stored intake index rows are invalid.")
        index_rows = {
            str(row["id"]): row
            for row in raw_index_rows
            if isinstance(row, Mapping)
        }
    for item_dir in sorted(path for path in intake_root.iterdir() if path.is_dir()):
        revision = _latest_revision(item_dir)
        if revision is None:
            continue
        content = _mapping(revision.get("content"), "intake revision content")
        fingerprint = _text(revision.get("content_sha256"), "content_sha256")
        decision_path = item_dir / "decision.yaml"
        decision = (
            load_yaml_mapping(decision_path)
            if decision_path.exists()
            else None
        )
        reopened = (
            decision is not None
            and decision.get("decided_fingerprint") != fingerprint
        )
        if decision is not None and not reopened:
            continue
        index_row = index_rows.get(str(revision["id"]))
        etag = revision.get("etag")
        if (
            index_row is not None
            and index_row.get("content_sha256") == fingerprint
        ):
            etag = index_row.get("etag")
        restricted = str(content.get("Restricted content", "")).strip().casefold() == "yes"
        proposals.append({
            "schema_version": "3.0",
            "id": str(revision["id"]),
            "etag": etag,
            "content": dict(content),
            "content_sha256": fingerprint,
            "reopened": reopened,
            "proposed_decision": "Declined" if restricted else "Accepted",
            "proposed_note": (
                "Declined because the submission contains restricted content."
                if restricted
                else "Accepted after intake review."
            ),
        })
    return tuple(proposals)


def decide_intake_rows(
    intake_root: Path,
    decisions: tuple[Mapping[str, object], ...],
    *,
    login: Mapping[str, object],
    decided_at: datetime,
) -> tuple[Mapping[str, object], ...]:
    """Record valid human intake decisions and return status-script rows."""
    login_text = _login(login)
    proposal_by_id = {
        str(proposal["id"]): proposal
        for proposal in build_intake_vetting_proposals(intake_root)
    }
    decided_rows: list[Mapping[str, object]] = []
    seen: set[str] = set()
    for index, raw in enumerate(decisions):
        decision = _mapping(raw, f"decisions[{index}]")
        item_id = _item_id(decision.get("id"))
        if item_id in seen:
            raise ValueError(f"Duplicate intake decision for item {item_id}.")
        seen.add(item_id)
        proposal = proposal_by_id.get(item_id)
        if proposal is None:
            raise ValueError(f"Item {item_id} has no undecided or reopened revision.")
        outcome = _text(decision.get("decision"), f"decisions[{index}].decision")
        if outcome not in _DECISIONS:
            raise ValueError("Invalid intake decision.")
        content = _mapping(proposal.get("content"), "proposal content")
        if (
            outcome == "Accepted"
            and str(content.get("Restricted content", "")).strip().casefold() == "yes"
        ):
            raise ValueError("Restricted intake rows cannot be Accepted.")
        reasoning = decision.get("reasoning", "")
        note = decision.get("note", proposal.get("proposed_note", ""))
        if not isinstance(reasoning, str) or not isinstance(note, str):
            raise ValueError(  # noqa: TRY004
                "Intake reasoning and note must be text."
            )
        if outcome == "Declined" and not note.strip():
            raise ValueError("Declined intake decisions require a contributor-safe note.")
        decision_path = intake_root / item_id / "decision.yaml"
        previous = (
            load_yaml_mapping(decision_path)
            if decision_path.exists()
            else None
        )
        payload: dict[str, object] = {
            "schema_version": "3.0",
            "decision": outcome,
            "reasoning": reasoning,
            "note": note,
            "decided_fingerprint": proposal["content_sha256"],
            "etag": proposal.get("etag"),
            "decided_at": _utc_time(decided_at).isoformat(),
            "decided_by_login": login_text,
        }
        if previous is not None:
            history = previous.get("history")
            retained = list(history) if isinstance(history, list) else []
            retained.append(dict(previous))
            payload["history"] = retained
        _write_yaml_atomic(decision_path, payload)
        decided_rows.append({
            "id": item_id,
            "etag": proposal.get("etag"),
            "decision": outcome,
            "status_note": note,
            "issue": proposal.get("issue"),
        })
    append_jsonl_lines(
        intake_root / "receipts.jsonl",
        (
            json.dumps(
                {
                    "schema_version": "3.0",
                    "record_type": "intake_decision",
                    "decided_at": _utc_time(decided_at).isoformat(),
                    "login": login_text,
                    "rows": list(decided_rows),
                },
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n",
        ),
    )
    return tuple(decided_rows)


def import_intake_status_result(
    intake_root: Path,
    result: Mapping[str, object],
) -> tuple[Mapping[str, object], ...]:
    """Validate a Ved-run intake status result and close successful rows."""
    raw = _mapping(result, "result")
    if raw.get("schema_version") != "3.0":
        raise ValueError("Intake status result must use schema_version 3.0.")
    intent_id = _text(raw.get("intent_id"), "intent_id")
    payload_fingerprint = _sha256_text(
        raw.get("payload_fingerprint"),
        "payload_fingerprint",
    )
    for previous in _read_receipts(intake_root):
        if (
            previous.get("record_type") == "intake_status_result"
            and previous.get("intent_id") == intent_id
            and previous.get("result") == dict(raw)
        ):
            closed_ids = previous.get("closed_ids", ())
            if not isinstance(closed_ids, Sequence) or isinstance(
                closed_ids, (str, bytes, bytearray)
            ):
                raise ValueError("Stored intake status ids are invalid.")
            return tuple(
                {"id": item_id, "outcome": "closed"}
                for item_id in closed_ids
            )
    intent = next(
        (
            row
            for row in _read_receipts(intake_root)
            if row.get("record_type") == "intent"
            and row.get("operation") == "intake_status"
            and row.get("intent_id") == intent_id
        ),
        None,
    )
    if intent is None:
        raise ValueError(f"No intake-status intent {intent_id!r} exists.")
    if intent.get("payload_fingerprint") != payload_fingerprint:
        raise ValueError("Intake status result does not match the issued intent.")
    expires_at = _wire_datetime(intent.get("expires_at"), "intent.expires_at")
    if datetime.now(UTC) > expires_at:
        raise ValueError("Intake status intent has expired.")
    issued_rows = intent.get("rows")
    if not isinstance(issued_rows, list):
        raise ValueError(  # noqa: TRY004
            "Stored intake-status intent rows are invalid."
        )
    expected_etags = {
        str(row["id"]): row.get("etag")
        for row in issued_rows
        if isinstance(row, Mapping)
    }
    rows = raw.get("rows")
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes, bytearray)):
        raise ValueError("Intake status result rows must be an array.")  # noqa: TRY004
    closed: list[Mapping[str, object]] = []
    seen: set[str] = set()
    for index, value in enumerate(rows):
        row = _mapping(value, f"rows[{index}]")
        item_id = _item_id(row.get("id"))
        if item_id in seen:
            raise ValueError(f"Duplicate intake status result row {item_id}.")
        seen.add(item_id)
        if item_id not in expected_etags or row.get("etag") != expected_etags[item_id]:
            raise ValueError("Intake status result row is not bound to the issued intent.")
        outcome = row.get("outcome")
        code = row.get("code")
        if outcome not in {"closed", "pending"}:
            raise ValueError("Intake status row outcome must be closed or pending.")
        if code is not None and (
            isinstance(code, bool) or not isinstance(code, int)
        ):
            raise ValueError("Intake status row code must be an integer.")
        if outcome == "pending":
            continue
        if code is not None and not 200 <= code < 300:
            raise ValueError("A closed intake status row requires a 2xx result.")
        decision_path = intake_root / item_id / "decision.yaml"
        if not decision_path.exists():
            raise ValueError(f"Item {item_id} has no intake decision to close.")
        decision = load_yaml_mapping(decision_path)
        recorded_at = _wire_datetime(
            row.get("recorded_at", raw.get("recorded_at")),
            "recorded_at",
        ) if row.get("recorded_at", raw.get("recorded_at")) is not None else datetime.now(UTC)
        decision = {
            **decision,
            "status_applied_at": recorded_at.isoformat(),
            "status_intent_id": intent_id,
            "status_etag": row.get("etag"),
        }
        _write_yaml_atomic(decision_path, decision)
        closed.append({"id": item_id, "outcome": "closed"})
    append_jsonl_lines(
        intake_root / "receipts.jsonl",
        (
            json.dumps(
                {
                    "schema_version": "3.0",
                    "record_type": "intake_status_result",
                    "intent_id": intent_id,
                    "result": dict(raw),
                    "rows": list(rows),
                    "closed_ids": [row["id"] for row in closed],
                },
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n",
        ),
    )
    return tuple(closed)


def intake_item_binding_state(
    intake_root: Path,
    issue_intake: str,
    bound_item_ids: tuple[str, ...],
) -> Mapping[str, object]:
    """Return freshness, completeness and missing-row blockers for bound items."""
    if issue_intake in {"none", "email"}:
        return {
            "blocked": False,
            "blockers": (),
            "complete": True,
            "fresh": True,
            "missing_ids": (),
            "changed_ids": (),
        }
    if issue_intake != "list":
        raise ValueError("issue intake must be list, email or none.")
    blockers: list[str] = []
    path = intake_root / "index.json"
    if not path.exists():
        return {
            "blocked": True,
            "blockers": ("unavailable",),
            "complete": False,
            "fresh": False,
            "missing_ids": tuple(sorted(set(bound_item_ids))),
            "changed_ids": (),
        }
    if (intake_root / "index_refusal.json").exists():
        blockers.append("refused")
    index = json.loads(path.read_text(encoding="utf-8"))
    complete = index.get("complete") is True
    if not complete:
        blockers.append("incomplete")
    observed_at = _wire_datetime(index.get("observed_at"), "index observed_at")
    fresh = datetime.now(UTC) - observed_at <= _FRESHNESS_WINDOW
    if not fresh:
        blockers.append("stale")
    rows = _mapping(index, "index").get("rows")
    if not isinstance(rows, list):
        raise ValueError("Stored intake index rows are invalid.")  # noqa: TRY004
    indexed = {str(row["id"]): row for row in rows if isinstance(row, Mapping)}
    missing = tuple(sorted(set(map(str, bound_item_ids)) - indexed.keys()))
    changed: list[str] = []
    for item_id in sorted(set(map(str, bound_item_ids)) - set(missing)):
        revision = _latest_revision(intake_root / item_id)
        expected = indexed[item_id].get("content_sha256")
        if revision is None or revision.get("content_sha256") != expected:
            changed.append(item_id)
            continue
        decision_path = intake_root / item_id / "decision.yaml"
        decision = (
            load_yaml_mapping(decision_path)
            if decision_path.exists()
            else None
        )
        if (
            decision is None
            or decision.get("decision") != "Accepted"
            or decision.get("decided_fingerprint") != expected
        ):
            changed.append(item_id)
    if missing:
        blockers.append("missing")
    if changed:
        blockers.append("changed")
    return {
        "blocked": bool(blockers),
        "blockers": tuple(blockers),
        "complete": complete,
        "fresh": fresh,
        "missing_ids": missing,
        "changed_ids": tuple(changed),
    }


_FRESHNESS_WINDOW = timedelta(hours=2)


def _fields(summary: Mapping[str, object]) -> Mapping[str, object]:
    value = summary.get("fields")
    return dict(summary) if value is None else _mapping(value, "summary.fields")


def _mapping(value: object, field: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{field} must be an object.")  # noqa: TRY004
    return value


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be non-empty text.")
    return value.strip()


def _item_id(value: object) -> str:
    item_id = _text(value, "item id")
    if any(char not in "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_." for char in item_id):
        raise ValueError("Item id contains unsupported characters.")
    return item_id


def _wire_datetime(value: object, field: str) -> datetime:
    raw = _text(value, field)
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as error:
        raise ValueError(f"{field} must be an ISO-8601 timestamp.") from error
    return _utc_time(parsed)


def _utc_time(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("datetime values must include a UTC offset.")
    return value.astimezone(UTC)


def _login(value: Mapping[str, object]) -> str:
    raw = _mapping(value, "login")
    return _text(raw.get("login"), "login.login")


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _sha256(value: object) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _duplicate_read(
    intake_root: Path,
    read_id: str,
    summary: Mapping[str, object],
) -> bool:
    for row in _read_receipts(intake_root):
        if row.get("record_type") != "intake_read" or row.get("read_id") != read_id:
            continue
        if row.get("summary") != dict(summary):
            raise ValueError(f"read_id {read_id!r} is already bound to different bytes.")
        return True
    return False


def _read_receipts(intake_root: Path) -> tuple[Mapping[str, object], ...]:
    path = intake_root / "receipts.jsonl"
    rows = read_jsonl_records(path, repair_corruption=False)
    for row in rows:
        if row.get("schema_version") != "3.0":
            raise ValueError("Pre-v3 intake records are refused.")
    return tuple(rows)


def _import_index(
    intake_root: Path,
    fields: Mapping[str, object],
    summary: Mapping[str, object],
    list_id: str,
    observed_at: datetime,
) -> dict[str, object]:
    rows = fields.get("rows")
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes, bytearray)):
        raise ValueError("Intake index rows must be an array.")  # noqa: TRY004
    if len(rows) > _MAX_INDEX_ROWS:
        _write_json_atomic(
            intake_root / "index_refusal.json",
            {
                "schema_version": "3.0",
                "read_id": summary.get("read_id"),
                "list_id": list_id,
                "observed_at": observed_at.isoformat(),
                "reason": "over_cap",
                "count": len(rows),
            },
        )
        raise ValueError(f"Intake index exceeds {_MAX_INDEX_ROWS} rows.")
    complete = fields.get("complete")
    count = fields.get("count")
    if not isinstance(complete, bool):
        raise ValueError(  # noqa: TRY004
            "Intake index complete must be boolean."
        )
    if isinstance(count, bool) or not isinstance(count, int) or count != len(rows):
        raise ValueError("Intake index count does not match rows.")
    normalized: list[dict[str, object]] = []
    for position, value in enumerate(rows):
        row = _mapping(value, f"rows[{position}]")
        normalized_row: dict[str, object] = {
            "id": _item_id(row.get("id")),
            "etag": _text(row.get("etag"), f"rows[{position}].etag"),
            "modified": _wire_datetime(
                row.get("modified"), f"rows[{position}].modified"
            ).isoformat(),
            "content_sha256": _sha256_text(
                row.get("content_sha256"), f"rows[{position}].content_sha256"
            ),
        }
        if len(_canonical(normalized_row)) > _MAX_INDEX_ROW_BYTES:
            raise ValueError(
                f"Intake index row exceeds {_MAX_INDEX_ROW_BYTES} bytes."
            )
        normalized.append(normalized_row)
    index_path = intake_root / "index.json"
    previous: Mapping[str, object] = (
        json.loads(index_path.read_text(encoding="utf-8"))
        if index_path.exists()
        else {}
    )
    previous_raw_rows = previous.get("rows", ())
    if not isinstance(previous_raw_rows, Sequence) or isinstance(
        previous_raw_rows, (str, bytes, bytearray)
    ):
        raise ValueError("Stored intake index rows are invalid.")  # noqa: TRY004
    previous_rows = {
        str(row["id"]): row
        for row in previous_raw_rows
        if isinstance(row, Mapping) and "id" in row
    }
    current_rows = {str(row["id"]): row for row in normalized}
    changed = tuple(sorted(
        item_id
        for item_id in current_rows
        if (
            item_id in previous_rows
            and previous_rows[item_id].get("content_sha256")
            != current_rows[item_id].get("content_sha256")
        )
    ))
    missing = tuple(sorted(previous_rows.keys() - current_rows.keys()))
    payload = {
        "schema_version": "3.0",
        "list_id": list_id,
        "read_id": summary["read_id"],
        "observed_at": observed_at.isoformat(),
        "signed_in": fields.get("signed_in"),
        "complete": complete,
        "count": len(normalized),
        "rows": normalized,
    }
    _write_json_atomic(index_path, payload)
    (intake_root / "index_refusal.json").unlink(missing_ok=True)
    return {
        "imported": True,
        "read_id": summary["read_id"],
        "purpose": "intake-index",
        "changed_ids": changed,
        "missing_ids": missing,
        "rejected_ids": (),
    }


def _import_content(
    intake_root: Path,
    fields: Mapping[str, object],
    summary: Mapping[str, object],
    list_id: str,
    observed_at: datetime,
) -> dict[str, object]:
    rows = fields.get("rows")
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes, bytearray)):
        raise ValueError("Intake content rows must be an array.")  # noqa: TRY004
    if len(rows) > _MAX_CONTENT_ROWS:
        raise ValueError(f"Intake content read exceeds {_MAX_CONTENT_ROWS} rows.")
    accepted: list[str] = []
    rejected: list[str] = []
    changed: list[str] = []
    for position, value in enumerate(rows):
        row = _mapping(value, f"rows[{position}]")
        item_id = _item_id(row.get("id"))
        try:
            content = _normalized_content(
                _mapping(row.get("content"), f"rows[{position}].content")
            )
        except ValueError:
            rejected.append(item_id)
            continue
        actual = _sha256(content)
        expected = row.get("content_sha256")
        if actual != expected:
            rejected.append(item_id)
            continue
        item_dir = intake_root / item_id
        revision_path = item_dir / f"{actual}.yaml"
        previous = _latest_revision(item_dir)
        if previous is None or previous.get("content_sha256") != actual:
            changed.append(item_id)
        payload = {
            "schema_version": "3.0",
            "id": item_id,
            "list_id": list_id,
            "etag": _text(row.get("etag"), f"rows[{position}].etag"),
            "content": dict(content),
            "content_sha256": actual,
            "status": row.get("status"),
            "status_note": row.get("status_note"),
            "issue": row.get("issue"),
            "imported_at": observed_at.isoformat(),
            "read_id": summary["read_id"],
        }
        if not revision_path.exists():
            _write_yaml_atomic(revision_path, payload)
        accepted.append(item_id)
    return {
        "imported": True,
        "read_id": summary["read_id"],
        "purpose": "intake-content",
        "changed_ids": tuple(changed),
        "missing_ids": (),
        "rejected_ids": tuple(rejected),
        "accepted_ids": tuple(accepted),
    }


def _sha256_text(value: object, field: str) -> str:
    raw = _text(value, field)
    if len(raw) != 64 or any(char not in "0123456789abcdef" for char in raw):
        raise ValueError(f"{field} must be a lowercase SHA-256 value.")
    return raw


def _normalized_content(content: Mapping[str, object]) -> dict[str, str]:
    if set(content) != set(_CONTRIBUTOR_FIELDS):
        raise ValueError("Normalized intake content fields are invalid.")
    normalized: dict[str, str] = {}
    for name in _CONTRIBUTOR_FIELDS:
        value = content[name]
        if not isinstance(value, str):
            raise ValueError(  # noqa: TRY004
                "Normalized intake content values must be text."
            )
        normalized[name] = value
    if not normalized["Title"].strip():
        raise ValueError("Normalized intake Title must be non-empty.")
    if normalized["Restricted content"].strip().casefold() not in {"yes", "no"}:
        raise ValueError(
            "Normalized intake Restricted content must be Yes or No."
        )
    return normalized


def _latest_revision(item_dir: Path) -> Mapping[str, object] | None:
    if not item_dir.exists():
        return None
    candidates = [
        load_yaml_mapping(path)
        for path in sorted(item_dir.glob("*.yaml"))
        if path.name != "decision.yaml"
    ]
    return max(
        candidates,
        key=lambda row: (
            _wire_datetime(row.get("imported_at"), "revision imported_at"),
            str(row.get("read_id", "")),
        ),
        default=None,
    )


def _load_json_mapping(path: Path) -> Mapping[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError("Stored intake JSON is malformed.") from error
    return _mapping(payload, str(path))


def _write_yaml_atomic(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            yaml.safe_dump(
                dict(payload),
                handle,
                sort_keys=False,
                allow_unicode=True,
            )
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _write_json_atomic(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(
                payload,
                handle,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            )
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
