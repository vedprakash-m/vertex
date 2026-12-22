from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from enum import Enum
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Literal, overload
import warnings

from src.core.jsonl_utils import append_jsonl_line, parse_jsonl_line
from src.core.ledger.source_refs import OperatorAssertionRef, source_ref_to_dict
from src.core.magazine.intent_state import open_save_intents
from src.core.magazine.normalize import PageObservation, Projection, compare_projection, normalize_observation
from src.core.magazine.models import PageIdentity, PagePin


@dataclass(frozen=True, slots=True)
class Receipt:
    mode: str
    observation_id: str
    observed_at: datetime
    page: PageIdentity
    page_version: str | None
    result: str
    render_digest: str | None
    archive_digest: str | None
    audience_id: str | None
    publish_observation_id: str | None
    active_minutes: int | None
    recorded: OperatorAssertionRef
    record_type: str = "observation"
    schema_version: str = "2.0"
    pin_epoch: int = 0
    intent_id: str | None = None
    payload_fingerprint: str | None = None
    layout_fingerprint: str | None = None
    signed_in: Mapping[str, object] = field(default_factory=dict)
    field_hashes: Mapping[str, str] = field(default_factory=dict)
    pre_save_layout_fingerprint: str | None = None
    draft_committed: bool | None = False
    draft_observation_id: str | None = None

    @property
    def outcome(self) -> str:
        return self.result


class ReceiptRecordType(str, Enum):
    INTENT = "intent"
    OBSERVATION = "observation"


class IntentOperation(str, Enum):
    SAVE = "save"


class ObservationMode(str, Enum):
    PIN = "pin"
    DRAFT = "draft"
    CHECK = "check"
    PUBLISH = "publish"
    SEND = "send"
    METRICS = "metrics"


class ObservationOutcome(str, Enum):
    MATCH = "match"
    FAIL = "fail"
    NO_CHANGE = "no_change"
    ABANDONED = "abandoned"
    SENT = "sent"
    FAILED = "failed"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class SaveIntent:
    schema_version: str
    intent_id: str
    operation: IntentOperation
    principal: str
    created_at: datetime
    expires_at: datetime
    page: PageIdentity
    pin_epoch: int
    expected_version: str
    layout_fingerprint: str
    payload_fingerprint: str
    render_digest: str
    recorded: OperatorAssertionRef
    record_type: str = "intent"
    login: str | None = None
    os_principal: str | None = None
    pinned_user_id: str | None = None
    field_hashes: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Readiness:
    open_intents: tuple[SaveIntent, ...]
    pin_epoch: int
    expected_version: str | None
    latest_pin: Receipt | None
    latest_draft: Receipt | None
    latest_check: Receipt | None
    latest_publish: Receipt | None
    ready_for_save: bool
    ready_to_publish: bool
    ready_to_send: bool
    blocked_by: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MetricObservation:
    page: PageIdentity
    observation_id: str
    observed_at: datetime
    published_at: datetime
    metric: str
    interval: str
    value: int
    complete: bool


def _wire_time(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("Datetime values must include a UTC offset.")
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _is_sha256(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _time(value: object, name: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be an ISO-8601 string.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"{name} must be an ISO-8601 string.") from error
    if parsed.tzinfo is None:
        raise ValueError(f"{name} must include a UTC offset.")
    return parsed.astimezone(timezone.utc)


def _version_tuple(value: str) -> tuple[int, ...]:
    try:
        parts = tuple(int(part) for part in value.split("."))
    except ValueError as error:
        raise ValueError("Page versions must contain numeric components.") from error
    if not parts or len(parts) > 3:
        raise ValueError("Page version is required.")
    return parts + (0,) * (3 - len(parts))


def _observation(value: PageObservation | Mapping[str, object]) -> PageObservation:
    return value if isinstance(value, PageObservation) else normalize_observation(value)


def _recorded(value: OperatorAssertionRef) -> OperatorAssertionRef:
    if not isinstance(value, OperatorAssertionRef):
        raise ValueError("recorded must be an OperatorAssertionRef.")
    return value


def _identity(
    value: PagePin | PageIdentity | Mapping[str, str],
) -> PageIdentity:
    if isinstance(value, PagePin):
        return value.identity
    if isinstance(value, PageIdentity):
        return value
    return PageIdentity(**{
        name: value[name]
        for name in ("site", "list_id", "item_id", "file_name")
    })


def _page_matches(
    expected: PagePin | PageIdentity | Mapping[str, str],
    observed: PageIdentity,
) -> bool:
    return _identity(expected) == observed


def _receipt_payload(record: Receipt) -> dict[str, Any]:
    payload = {
        "record_type": "observation",
        "schema_version": record.schema_version,
        "mode": record.mode,
        "outcome": record.result,
        "observation_id": record.observation_id,
        "intent_id": record.intent_id,
        "observed_at": _wire_time(record.observed_at),
        "page": {
            "site": record.page.site,
            "list_id": record.page.list_id,
            "item_id": record.page.item_id,
            "file_name": record.page.file_name,
        },
        "page_version": record.page_version,
        "pin_epoch": record.pin_epoch,
        "payload_fingerprint": record.payload_fingerprint,
        "layout_fingerprint": record.layout_fingerprint,
        "pre_save_layout_fingerprint": record.pre_save_layout_fingerprint,
        "draft_committed": record.draft_committed,
        "render_digest": record.render_digest,
        "archive_digest": record.archive_digest,
        "audience_id": record.audience_id,
        "publish_observation_id": record.publish_observation_id,
        "active_minutes": record.active_minutes,
        "recorded": source_ref_to_dict(record.recorded),
    }
    if record.draft_observation_id is not None:
        payload["draft_observation_id"] = record.draft_observation_id
    return payload


def _receipt_from_payload(payload: Mapping[str, object]) -> Receipt:
    schema_version = payload.get("schema_version")
    if schema_version not in {"1.0", "2.0", "3.0"}:
        raise ValueError("Unsupported receipt schema version.")
    if schema_version in {"2.0", "3.0"} and payload.get("record_type") != "observation":
        raise ValueError("Versioned receipts require observation record_type.")
    if "record_type" in payload and payload.get("record_type") != "observation":
        raise ValueError("Receipt record_type must be observation.")
    outcome = payload.get("outcome", payload.get("result"))
    legacy_result = payload.get("result")
    if legacy_result is not None and outcome != legacy_result:
        raise ValueError("Receipt outcome and result disagree.")
    mode, result, page, recorded = (
        payload.get("mode"), outcome,
        payload.get("page"), payload.get("recorded"),
    )
    if schema_version == "3.0":
        mode = payload.get("kind")
        observation_id = payload.get("read_id", payload.get("intent_id"))
        if observation_id is None:
            raise ValueError("Invalid receipt observation identity.")
        if not isinstance(page, Mapping):
            page_payload = payload.get("target")
            page = page_payload if isinstance(page_payload, Mapping) else None
        recorded = recorded or {
            "asserted_by": "magazine-read",
            "asserted_at": payload.get("observed_at"),
        }
        page_version = payload.get("version", payload.get("page_version"))
    else:
        observation_id = payload.get("observation_id")
        page_version = payload.get("page_version")
    if mode not in {"pin", "draft", "check", "publish", "send", "metrics"} or result not in {
        "match", "mismatch", "fail", "no_change", "abandoned", "sent", "failed",
        "unknown",
    }:
        raise ValueError("Invalid receipt mode or result.")
    if not isinstance(page, Mapping) or not all(
        isinstance(page.get(key), str)
        for key in ("site", "list_id", "item_id", "file_name")
    ):
        raise ValueError("Invalid receipt page.")
    if not isinstance(recorded, Mapping):
        raise ValueError("Invalid receipt operator assertion.")
    minutes = payload.get("active_minutes")
    if minutes is not None and (
        isinstance(minutes, bool) or not isinstance(minutes, int)
    ):
        raise ValueError("Invalid receipt active_minutes.")
    if page_version is not None and not isinstance(page_version, str):
        raise ValueError("Invalid receipt page_version.")
    optional = lambda key: str(payload[key]) if payload.get(key) is not None else None
    epoch = payload.get("pin_epoch", 0)
    if isinstance(epoch, bool) or not isinstance(epoch, int) or epoch < 0:
        raise ValueError("Invalid receipt pin_epoch.")
    signed_in = payload.get("signed_in")
    field_hashes = payload.get("field_hashes")
    committed = payload.get("draft_committed", False)
    if committed is not None and not isinstance(committed, bool):
        raise ValueError("Invalid receipt draft_committed.")
    return Receipt(
        str(mode), str(observation_id),
        _time(payload["observed_at"], "observed_at"),
        _identity({str(key): str(value) for key, value in page.items()}),
        page_version, str(result), optional("render_digest"), optional("archive_digest"),
        optional("audience_id"), optional("publish_observation_id"), minutes,
        OperatorAssertionRef(
            asserted_by=str(recorded["asserted_by"]),
            asserted_at=_time(recorded["asserted_at"], "recorded.asserted_at"),
            context=str(recorded["context"]) if isinstance(recorded.get("context"), str) else None,
            vault_hash=str(recorded["vault_hash"]) if isinstance(recorded.get("vault_hash"), str) else None,
            principal=str(recorded["principal"]) if isinstance(recorded.get("principal"), str) else None,
            machine=str(recorded["machine"]) if isinstance(recorded.get("machine"), str) else None,
            session=str(recorded["session"]) if isinstance(recorded.get("session"), str) else None,
        ),
        "observation",
        str(schema_version),
        epoch,
        optional("intent_id"),
        optional("payload_fingerprint"),
        optional("layout_fingerprint"),
        dict(signed_in) if isinstance(signed_in, Mapping) else {},
        (
            {str(key): str(value) for key, value in field_hashes.items()}
            if isinstance(field_hashes, Mapping)
            else {}
        ),
        optional("pre_save_layout_fingerprint"),
        committed,
        optional("draft_observation_id"),
    )


def _intent_payload(intent: SaveIntent) -> dict[str, object]:
    payload: dict[str, object] = {
        "record_type": "intent",
        "schema_version": intent.schema_version,
        "intent_id": intent.intent_id,
        "operation": intent.operation.value,
        "principal": intent.principal,
        "expires_at": _wire_time(intent.expires_at),
        "page": {
            "site": intent.page.site,
            "list_id": intent.page.list_id,
            "item_id": intent.page.item_id,
            "file_name": intent.page.file_name,
        },
        "pin_epoch": intent.pin_epoch,
        "expected_version": intent.expected_version,
        "layout_fingerprint": intent.layout_fingerprint,
        "payload_fingerprint": intent.payload_fingerprint,
        "render_digest": intent.render_digest,
        "recorded": source_ref_to_dict(intent.recorded),
    }
    if intent.schema_version == "3.0":
        payload.update({
            "login": intent.login or intent.principal,
            "os_principal": intent.os_principal or intent.principal,
            "pinned_user_id": intent.pinned_user_id,
            "issued_at": _wire_time(intent.created_at),
            "target": payload.pop("page"),
            "layout_hash": payload.pop("layout_fingerprint"),
            "field_hashes": dict(intent.field_hashes),
            "outcome": "open",
            "reason": None,
        })
    else:
        payload["created_at"] = _wire_time(intent.created_at)
    return payload


def _intent_from_payload(payload: Mapping[str, object]) -> SaveIntent:
    if payload.get("record_type") != "intent" or payload.get("schema_version") not in {
        "2.0",
        "3.0",
    }:
        raise ValueError("Invalid intent record.")
    page = payload.get("target", payload.get("page"))
    recorded = payload.get("recorded")
    if not isinstance(page, Mapping) or not isinstance(recorded, Mapping):
        raise ValueError("Invalid intent binding.")
    try:
        operation = IntentOperation(str(payload["operation"]))
    except ValueError as error:
        raise ValueError("Invalid intent operation.") from error
    epoch = payload.get("pin_epoch")
    if isinstance(epoch, bool) or not isinstance(epoch, int) or epoch < 1:
        raise ValueError("Intent pin_epoch must be positive.")
    fingerprint = tuple(
        payload.get(name)
        for name in (
            "layout_hash" if payload.get("schema_version") == "3.0"
            else "layout_fingerprint",
            "payload_fingerprint",
            "render_digest",
        )
    )
    if not all(_is_sha256(value) for value in fingerprint):
        raise ValueError("Intent fingerprints must be SHA-256 values.")
    if not isinstance(recorded, Mapping):
        raise ValueError("Invalid intent operator assertion.")
    created = _time(
        payload.get("issued_at", payload.get("created_at")),
        "issued_at" if payload.get("schema_version") == "3.0" else "created_at",
    )
    expires = _time(payload.get("expires_at"), "expires_at")
    if expires <= created:
        raise ValueError("Intent expiry must follow creation.")
    field_hashes = payload.get("field_hashes")
    return SaveIntent(
        str(payload["schema_version"]),
        str(payload["intent_id"]),
        operation,
        str(payload.get("principal", payload.get("login", ""))),
        created,
        expires,
        _identity({str(key): str(value) for key, value in page.items()}),
        epoch,
        str(payload["expected_version"]),
        str(fingerprint[0]),
        str(fingerprint[1]),
        str(fingerprint[2]),
        OperatorAssertionRef(
            asserted_by=str(recorded["asserted_by"]),
            asserted_at=_time(recorded["asserted_at"], "recorded.asserted_at"),
            context=str(recorded["context"]) if isinstance(recorded.get("context"), str) else None,
            vault_hash=str(recorded["vault_hash"]) if isinstance(recorded.get("vault_hash"), str) else None,
            principal=str(recorded["principal"]) if isinstance(recorded.get("principal"), str) else None,
            machine=str(recorded["machine"]) if isinstance(recorded.get("machine"), str) else None,
            session=str(recorded["session"]) if isinstance(recorded.get("session"), str) else None,
        ),
        "intent",
        str(payload["login"]) if payload.get("login") is not None else None,
        str(payload["os_principal"]) if payload.get("os_principal") is not None else None,
        str(payload["pinned_user_id"]) if payload.get("pinned_user_id") is not None else None,
        (
            {str(key): str(value) for key, value in field_hashes.items()}
            if isinstance(field_hashes, Mapping)
            else {}
        ),
    )


def _journal_payloads(path: Path) -> tuple[Mapping[str, object], ...]:
    if not path.exists():
        return ()
    payloads: list[Mapping[str, object]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        payload = parse_jsonl_line(line)
        if not isinstance(payload, Mapping):
            raise ValueError("Receipt journal entries must be objects.")
        payloads.append(payload)
    return tuple(payloads)


def load_intents(path: Path) -> tuple[SaveIntent, ...]:
    return tuple(
        _intent_from_payload(payload)
        for payload in _journal_payloads(path)
        if payload.get("record_type") == "intent"
    )


@overload
def load_receipts(
    path: Path, *, include_intents: Literal[False] = False,
) -> tuple[Receipt, ...]:
    ...


@overload
def load_receipts(
    path: Path, *, include_intents: Literal[True],
) -> tuple[Receipt | SaveIntent, ...]:
    ...


def load_receipts(
    path: Path, *, include_intents: bool = False,
) -> tuple[Receipt, ...] | tuple[Receipt | SaveIntent, ...]:
    if not path.exists():
        return ()
    records: list[Receipt | SaveIntent] = []
    for payload in _journal_payloads(path):
        record_type = payload.get("record_type")
        if record_type == "intent":
            intent = _intent_from_payload(payload)
            if include_intents:
                records.append(intent)
            continue
        if record_type is not None and record_type != "observation":
            continue
        records.append(_receipt_from_payload(payload))
    return tuple(records)


def _append(path: Path, receipt: Receipt) -> Receipt:
    duplicate = next(
        (row for row in load_receipts(path) if row.observation_id == receipt.observation_id),
        None,
    )
    if duplicate is not None:
        if duplicate == receipt:
            return duplicate
        raise ValueError(
            f"observation_id {receipt.observation_id!r} is already bound."
        )
    line = json.dumps(
        _receipt_payload(receipt), sort_keys=True, separators=(",", ":"),
    ) + "\n"
    append_jsonl_line(path, line)
    return receipt


def record_intent(path: Path, intent: SaveIntent) -> SaveIntent:
    if intent.schema_version not in {"2.0", "3.0"} or intent.record_type != "intent":
        raise ValueError("Intent must use receipt schema version 2.0 or 3.0.")
    if not isinstance(intent.operation, IntentOperation) or intent.operation != IntentOperation.SAVE:
        raise ValueError("Only save intents are supported.")
    if not intent.intent_id.strip():
        raise ValueError("Intent ID is required.")
    if not intent.principal.strip():
        raise ValueError("Intent principal is required.")
    _recorded(intent.recorded)
    _wire_time(intent.created_at)
    _wire_time(intent.expires_at)
    if intent.expires_at <= intent.created_at:
        raise ValueError("Intent expiry must follow creation.")
    if intent.expires_at - intent.created_at > timedelta(hours=24):
        raise ValueError("Intent lifetime cannot exceed 24 hours.")
    if intent.pin_epoch < 1:
        raise ValueError("Intent pin_epoch must be positive.")
    for fingerprint in (
        intent.layout_fingerprint,
        intent.payload_fingerprint,
        intent.render_digest,
    ):
        if not _is_sha256(fingerprint):
            raise ValueError("Intent fingerprints must be SHA-256 values.")
    duplicate = next(
        (row for row in load_intents(path) if row.intent_id == intent.intent_id),
        None,
    )
    if duplicate is not None:
        if _intent_payload(duplicate) == _intent_payload(intent):
            return duplicate
        raise ValueError(f"intent_id {intent.intent_id!r} is already bound.")
    line = json.dumps(
        _intent_payload(intent), sort_keys=True, separators=(",", ":"),
    ) + "\n"
    append_jsonl_line(path, line)
    return intent


def close_intent(
    path: Path, *, intent_id: str, observation_id: str,
    outcome: ObservationOutcome, observed_at: datetime,
    page: PageIdentity, page_version: str,
    payload_fingerprint: str | None, layout_fingerprint: str | None,
    render_digest: str | None, recorded: OperatorAssertionRef,
) -> Receipt:
    if not isinstance(outcome, ObservationOutcome):
        raise ValueError("Intent outcome must be an ObservationOutcome.")
    intent = next(
        (row for row in load_intents(path) if row.intent_id == intent_id),
        None,
    )
    if intent is None:
        raise ValueError(f"No open intent {intent_id!r} exists.")
    receipts = load_receipts(path)
    if any(row.intent_id == intent_id for row in receipts):
        raise ValueError(f"Intent {intent_id!r} is already closed.")
    if (
        page != intent.page
        or payload_fingerprint != intent.payload_fingerprint
        or layout_fingerprint != intent.layout_fingerprint
        or render_digest != intent.render_digest
    ):
        raise ValueError("Observation does not match the intent binding.")
    version = _version_tuple(page_version)
    expected_version = _version_tuple(intent.expected_version)
    if outcome == ObservationOutcome.MATCH and version <= expected_version:
        raise ValueError("A matching draft must advance the page version.")
    if outcome == ObservationOutcome.NO_CHANGE and version != expected_version:
        raise ValueError("A no-change result must retain the expected version.")
    return _append(path, Receipt(
        "draft", observation_id, observed_at, page, page_version,
        outcome.value, render_digest, None, None, None, None,
        _recorded(recorded), "observation", "2.0", intent.pin_epoch,
        intent_id, payload_fingerprint, layout_fingerprint,
    ))


def latest_receipt(
    receipts: Iterable[Receipt], mode: str | ObservationMode,
) -> Receipt | None:
    normalized = mode.value if isinstance(mode, ObservationMode) else mode
    matches = [
        (index, record)
        for index, record in enumerate(receipts)
        if record.mode == normalized
    ]
    return max(matches, key=lambda item: (item[1].observed_at, item[0]))[1] if matches else None


def latest_observation(
    receipts: Iterable[Receipt], mode: ObservationMode,
    *, pin_epoch: int | None = None,
) -> Receipt | None:
    rows = tuple(receipts)
    if pin_epoch is None and rows:
        pin_epoch = max(row.pin_epoch for row in rows)
    candidates = (
        row
        for row in rows
        if isinstance(row, Receipt)
        and (pin_epoch is None or row.pin_epoch == pin_epoch)
    )
    return latest_receipt(candidates, mode)


def readiness(
    receipts: Iterable[Receipt | SaveIntent], *, now: datetime,
    release: object | None = None,
) -> Readiness:
    rows = tuple(receipts)
    observations = tuple(row for row in rows if isinstance(row, Receipt))
    intents = tuple(row for row in rows if isinstance(row, SaveIntent))
    open_intents = tuple(
        intent
        for intent in open_save_intents(rows)
        if isinstance(intent, SaveIntent) and intent.expires_at > now
    )
    pin = latest_observation(observations, ObservationMode.PIN)
    epoch = (
        pin.pin_epoch
        if pin is not None
        else max((row.pin_epoch for row in observations), default=0)
    )
    draft = latest_observation(observations, ObservationMode.DRAFT, pin_epoch=epoch)
    check = latest_observation(observations, ObservationMode.CHECK, pin_epoch=epoch)
    publish = latest_observation(observations, ObservationMode.PUBLISH, pin_epoch=epoch)
    expected_version = (
        draft.page_version
        if draft is not None and draft.result == "match"
        else pin.page_version if pin is not None and pin.result == "match"
        else None
    )
    blocked: list[str] = []
    retryable_draft = (
        draft is not None
        and draft.intent_id is not None
        and draft.result in {"fail", "no_change", "failed"}
    )
    if pin is None or pin.result != "match":
        blocked.append("no matching pin")
    if (
        draft is not None
        and draft.result in {"fail", "no_change", "failed"}
        and not retryable_draft
    ):
        blocked.append(f"latest draft {draft.result} failed readiness")
    if open_intents:
        expired = any(intent.expires_at <= now for intent in open_intents)
        blocked.append("an expired save intent is open" if expired else "a save intent is open")
    base_ready = (
        pin is not None
        and pin.result == "match"
        and epoch > 0
        and expected_version is not None
        and not open_intents
        and not (
            draft is not None
            and draft.result != "match"
            and not retryable_draft
        )
    )
    ready_for_save = (
        base_ready
        and (draft is None or draft.result in {"match", "failed"})
        and (publish is None or publish.result != "match")
    )
    ready_to_publish = (
        base_ready
        and draft is not None
        and draft.result == "match"
        and check is not None
        and check.result == "match"
        and (publish is None or publish.result != "match")
    )
    release_digest = getattr(release, "archive_digest", None)
    ready_to_send = (
        base_ready
        and draft is not None
        and draft.result == "match"
        and publish is not None
        and publish.result == "match"
        and check is not None
        and check.result == "match"
        and check.observed_at > publish.observed_at
        and draft.observed_at <= publish.observed_at
        and (release_digest is None or publish.archive_digest == release_digest)
    )
    return Readiness(
        open_intents, epoch, expected_version, pin, draft, check, publish,
        ready_for_save, ready_to_publish, ready_to_send, tuple(blocked),
    )


def _current_epoch(path: Path) -> int:
    pin = latest_observation(load_receipts(path), ObservationMode.PIN)
    return pin.pin_epoch if pin is not None else 0


def _observation_layout_fingerprint(
    observation: PageObservation | Mapping[str, object],
) -> str | None:
    if not isinstance(observation, Mapping):
        return None
    payload = observation.get("payload")
    if not isinstance(payload, Mapping):
        return None
    layout = payload.get("layout")
    if not isinstance(layout, str):
        raw = observation.get("layout_fingerprint")
        return raw if isinstance(raw, str) and _is_sha256(raw) else None
    return hashlib.sha256(layout.encode("utf-8")).hexdigest()


def record_pin(
    path: Path, observation: PageObservation | Mapping[str, object], *,
    expected_page: PagePin | PageIdentity | Mapping[str, str] | None = None,
    recorded: OperatorAssertionRef,
) -> Receipt:
    observed = _observation(observation)
    recorded = _recorded(recorded)
    if expected_page is not None and not _page_matches(expected_page, observed.page):
        raise ValueError("Readback page identity does not match the expected pin.")
    existing = next(
        (row for row in load_receipts(path) if row.observation_id == observed.observation_id),
        None,
    )
    epoch = existing.pin_epoch if existing is not None else _current_epoch(path) + 1
    layout_fingerprint = _observation_layout_fingerprint(observation)
    return _append(path, Receipt(
        "pin", observed.observation_id, observed.observed_at, observed.page,
        observed.page_version, "match",
        None, None, None, None, None, recorded,
        "observation", "2.0", epoch,
        layout_fingerprint=layout_fingerprint,
    ))


def record_draft(
    path: Path, observation: PageObservation | Mapping[str, object], *,
    expected_page: PagePin | PageIdentity | Mapping[str, str], expected_projection: Projection,
    render_digest: str, recorded: OperatorAssertionRef,
) -> Receipt:
    raw = observation if isinstance(observation, Mapping) else None
    observed = _observation(observation)
    matched = (
        _page_matches(expected_page, observed.page)
        and observed.publication.get("render_digest") == render_digest
        and compare_projection(expected_projection, observed.canvas).matches
    )
    result = "match" if matched else "fail"
    prior = latest_receipt(load_receipts(path), "draft")
    if prior is None or prior.result != "match":
        prior = latest_receipt(load_receipts(path), "pin")
    if (
        matched
        and prior is not None
        and prior.result == "match"
        and observed.page_version == prior.page_version
    ):
        result = "no_change"
    payload_fingerprint = (
        raw.get("payload_fingerprint") if raw is not None else None
    )
    layout_fingerprint = _observation_layout_fingerprint(observation)
    intent_id = raw.get("intent_id") if raw is not None else None
    if intent_id is not None:
        if not isinstance(intent_id, str):
            raise ValueError("intent_id must be a string.")
        return close_intent(
            path,
            intent_id=intent_id,
            observation_id=observed.observation_id,
            outcome=ObservationOutcome(result),
            observed_at=observed.observed_at,
            page=observed.page,
            page_version=observed.page_version,
            payload_fingerprint=(
                payload_fingerprint
                if isinstance(payload_fingerprint, str)
                else None
            ),
            layout_fingerprint=layout_fingerprint,
            render_digest=render_digest,
            recorded=_recorded(recorded),
        )
    return _append(path, Receipt(
        "draft", observed.observation_id, observed.observed_at, observed.page,
        observed.page_version,
        result, render_digest, None, None, None, None,
        _recorded(recorded), "observation", "2.0", _current_epoch(path),
        payload_fingerprint=(
            payload_fingerprint if isinstance(payload_fingerprint, str) else None
        ),
        layout_fingerprint=layout_fingerprint,
    ))


def record_check(
    path: Path, observation: PageObservation | Mapping[str, object], *,
    expected_page: PagePin | PageIdentity | Mapping[str, str],
    expected_projection: Projection, render_digest: str,
    recorded: OperatorAssertionRef,
) -> Receipt:
    observed = _observation(observation)
    matched = (
        _page_matches(expected_page, observed.page)
        and not observed.has_newer_draft
        and compare_projection(expected_projection, observed.canvas).matches
    )
    return _append(path, Receipt(
        "check", observed.observation_id, observed.observed_at, observed.page,
        observed.page_version, "match" if matched else "fail",
        render_digest, None, None, None, None, _recorded(recorded),
        "observation", "2.0", _current_epoch(path),
    ))


def _require_publication(
    observed: PageObservation, *, allow_newer_draft: bool = False,
) -> datetime:
    publication = observed.publication
    if observed.has_newer_draft and not allow_newer_draft:
        raise ValueError("Readback has a newer draft; publication cannot be verified.")
    published = publication.get("published_version")
    if not isinstance(published, str) or not published:
        raise ValueError("Readback is not published.")
    if publication.get("latest_published_version") != published:
        raise ValueError("Readback is not the latest published version.")
    if observed.page_version != published:
        raise ValueError("Readback current version is not the published version.")
    try:
        major = float(published).is_integer()
    except ValueError as error:
        raise ValueError("Readback published version is invalid.") from error
    if not major:
        raise ValueError("Readback current version is not a published major version.")
    if publication.get("approved") is False:
        raise ValueError("Readback publication is pending content approval.")
    published_at = publication.get("published_at")
    if not isinstance(published_at, str) or not published_at:
        raise ValueError("Readback publication time is missing.")
    return _time(published_at, "publication.published_at")


def record_publish(
    path: Path, observation: PageObservation | Mapping[str, object], *,
    expected_page: PagePin | PageIdentity | Mapping[str, str], expected_projection: Projection,
    archive_digest: str, render_digest: str, recorded: OperatorAssertionRef,
    draft_observation_id: str | None = None,
) -> Receipt:
    observed = _observation(observation)
    _require_publication(observed)
    matched = (
        _page_matches(expected_page, observed.page)
        and compare_projection(expected_projection, observed.canvas).matches
    )
    return _append(path, Receipt(
        "publish", observed.observation_id, observed.observed_at, observed.page,
        observed.page_version,
        "match" if matched else "fail", render_digest, archive_digest,
        None, None, None, _recorded(recorded),
        "observation", "2.0", _current_epoch(path),
        draft_observation_id=draft_observation_id,
    ))


def record_sent(
    path: Path, result: str, *, archive_digest: str,
    publish_observation_id: str, audience_id: str, active_minutes: int | None,
    recorded: OperatorAssertionRef,
) -> Receipt:
    if result not in {"sent", "failed", "unknown"}:
        raise ValueError("Send result must be sent, failed or unknown.")
    if active_minutes is not None and active_minutes < 0:
        raise ValueError("active_minutes cannot be negative.")
    publish = latest_receipt(load_receipts(path), "publish")
    if (
        publish is None or publish.result != "match"
        or publish.archive_digest != archive_digest
        or publish.observation_id != publish_observation_id
    ):
        raise ValueError("Send requires the latest publish match for the release.")
    recorded = _recorded(recorded)
    key_time = recorded.asserted_at.astimezone(timezone.utc)
    observation_id = (
        f"send:{archive_digest}:{publish_observation_id}:{result}:{_wire_time(key_time)}"
    )
    if result == "unknown":
        warnings.warn("Newsletter send state is unknown.", RuntimeWarning, stacklevel=2)
    return _append(path, Receipt(
        "send", observation_id, key_time, publish.page, None, result,
        publish.render_digest,
        archive_digest, audience_id, publish_observation_id, active_minutes, recorded,
        "observation", "2.0", publish.pin_epoch,
    ))


def _metric_payload(metric: MetricObservation) -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "page": {
            "site": metric.page.site,
            "list_id": metric.page.list_id,
            "item_id": metric.page.item_id,
            "file_name": metric.page.file_name,
        },
        "observation_id": metric.observation_id,
        "observed_at": _wire_time(metric.observed_at),
        "published_at": _wire_time(metric.published_at),
        "metric": metric.metric, "interval": metric.interval,
        "value": metric.value, "complete": metric.complete,
    }


def _metric_rows_by_key(
    path: Path,
) -> dict[tuple[str, str, str], MetricObservation]:
    return {
        (row.observation_id, row.metric, row.interval): row
        for row in load_metric_observations(path)
    }


def load_metric_observations(path: Path) -> tuple[MetricObservation, ...]:
    if not path.exists():
        return ()
    metrics: list[MetricObservation] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        payload = parse_jsonl_line(line)
        if not isinstance(payload, Mapping):
            raise ValueError("Metric journal entries must be objects.")
        if payload.get("schema_version") != "1.0":
            raise ValueError("Unsupported metric schema version.")
        page = payload.get("page")
        if not isinstance(page, Mapping):
            raise ValueError("Invalid metric page.")
        value, complete = payload.get("value"), payload.get("complete")
        if isinstance(value, bool) or not isinstance(value, int) or not isinstance(complete, bool):
            raise ValueError("Invalid metric value.")
        metrics.append(MetricObservation(
            page=_identity({str(key): str(item) for key, item in page.items()}),
            observation_id=str(payload["observation_id"]),
            observed_at=_time(payload["observed_at"], "observed_at"),
            published_at=_time(payload["published_at"], "published_at"),
            metric=str(payload["metric"]),
            interval=str(payload["interval"]),
            value=value,
            complete=complete,
        ))
    return tuple(metrics)


def _metric_rows(value: object, name: str) -> list[tuple[str, int, bool]]:
    rows = value if isinstance(value, list) else [value]
    result: list[tuple[str, int, bool]] = []
    for row in rows:
        if row is None:
            continue
        if not isinstance(row, Mapping):
            raise ValueError(f"Analytics {name} must contain objects.")
        interval, count, complete = row.get("interval"), row.get("value"), row.get("complete")
        if not isinstance(interval, str) or isinstance(count, bool) or not isinstance(count, int) or not isinstance(complete, bool):
            raise ValueError(f"Analytics {name} row is invalid.")
        result.append((interval, count, complete))
    return result


def record_metrics(
    path: Path, observation: PageObservation | Mapping[str, object], *,
    recorded: OperatorAssertionRef,
) -> tuple[MetricObservation, ...]:
    observed = _observation(observation)
    seen = _metric_rows_by_key(path)
    _recorded(recorded)
    published_at = _require_publication(observed, allow_newer_draft=True)
    result: list[MetricObservation] = []
    for name in ("views_daily", "unique_viewers_daily", "unique_viewers_lifetime"):
        for interval, value, complete in _metric_rows(observed.analytics.get(name), name):
            key = (observed.observation_id, name, interval)
            metric = MetricObservation(
                observed.page, observed.observation_id, observed.observed_at,
                published_at, name, interval, value, complete,
            )
            existing = seen.get(key)
            if existing is not None:
                if existing != metric:
                    raise ValueError(
                        f"Metric observation {observed.observation_id!r} "
                        "is already bound."
                    )
                continue
            append_jsonl_line(
                path,
                json.dumps(
                    _metric_payload(metric), sort_keys=True, separators=(",", ":"),
                ) + "\n",
            )
            seen[key] = metric
            result.append(metric)
    return tuple(result)


def _after_publication_day(metric: MetricObservation) -> bool:
    try:
        return date.fromisoformat(metric.interval) > metric.published_at.date()
    except ValueError:
        return False


def metric_totals(
    observations: Sequence[MetricObservation], *, published_at: datetime,
) -> dict[str, int | None]:
    latest: dict[tuple[str, str], MetricObservation] = {}
    for metric in observations:
        key = (metric.metric, metric.interval)
        current = latest.get(key)
        if (
            current is None or (
                not current.complete and metric.observed_at >= current.observed_at
            ) or (
                current.complete and metric.complete
                and metric.observed_at >= current.observed_at
            )
        ):
            latest[key] = metric
    views = [
        row for row in latest.values()
        if row.metric == "views_daily" and row.complete
        and row.observed_at >= published_at and _after_publication_day(row)
    ]
    lifetimes = [
        row for row in latest.values()
        if row.metric == "unique_viewers_lifetime" and row.complete
    ]
    lifetime = max(lifetimes, key=lambda row: row.observed_at) if lifetimes else None
    return {
        "views": sum(row.value for row in views) if views else None,
        "complete_days": len(views),
        "unique_viewers_daily": None,
        "unique_viewers_lifetime": lifetime.value if lifetime else None,
    }
