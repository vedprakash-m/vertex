from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Mapping

import portalocker

from src.core.jsonl_utils import parse_jsonl_line

_SCHEMA_VERSION = "3.0"
_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")


@dataclass(frozen=True, slots=True)
class ReplyRecord:
    reply_id: str
    code: str
    packet_id: str
    item_id: str
    item_revision: int
    digest: str
    owner_entity_id: str
    verdict: Literal["yes", "no", "edit"]
    sender: str
    sender_not_owner: bool
    received_at: datetime
    message_id: str | None
    recorded_at: datetime

    def __post_init__(self) -> None:
        for field_name in (
            "reply_id",
            "code",
            "packet_id",
            "item_id",
            "owner_entity_id",
            "sender",
        ):
            _require_text(getattr(self, field_name), field_name)
        if (
            isinstance(self.item_revision, bool)
            or not isinstance(self.item_revision, int)
            or self.item_revision <= 0
        ):
            raise ValueError("item_revision must be a positive integer.")
        if not isinstance(self.digest, str) or _SHA256_RE.fullmatch(self.digest) is None:
            raise ValueError("digest must be a lowercase SHA-256 value.")
        if self.verdict not in {"yes", "no", "edit"}:
            raise ValueError("verdict must be yes, no, or edit.")
        if not isinstance(self.sender_not_owner, bool):
            raise TypeError("sender_not_owner must be a boolean.")
        _require_utc(self.received_at, "received_at")
        _require_utc(self.recorded_at, "recorded_at")
        if self.message_id is not None:
            _require_text(self.message_id, "message_id")


@dataclass(frozen=True, slots=True)
class ReplyExcerpt:
    reply_id: str
    text: str

    def __post_init__(self) -> None:
        _require_text(self.reply_id, "reply_id")
        if not isinstance(self.text, str) or not self.text.strip():
            raise ValueError("text must be non-empty.")
        if len(self.text) > 500:
            raise ValueError("text cannot exceed 500 characters.")
        if "\r" in self.text or "\n" in self.text:
            raise ValueError("text must be a single line.")


def append_reply(path: Path, reply: ReplyRecord) -> bool:
    """Append a v3 reply once, rejecting a conflicting deduplication key."""
    payload = _reply_to_payload(reply)
    return _append_locked(
        path,
        payload,
        same_identity=lambda row: _same_reply_key(row, reply),
        reject_identity=lambda row: (
            str(row.get("reply_id")) == reply.reply_id
            or str(row.get("code")) == reply.code
            and (
                str(row.get("message_id")) if row.get("message_id") is not None else None
            )
            == reply.message_id
            and str(row.get("sender")) == reply.sender
            and str(row.get("received_at")) == _wire_time(reply.received_at)
        ),
        semantically_equal=_reply_without_identity,
        identity_name="reply deduplication key",
    )


def load_replies(path: Path) -> tuple[ReplyRecord, ...]:
    """Load a validated v3 append-only reply journal."""
    if not path.exists():
        return ()
    return tuple(_reply_from_payload(row) for row in _read_records(path))


def current_replies(replies: tuple[ReplyRecord, ...]) -> tuple[ReplyRecord, ...]:
    """Return the latest received row per packet reply code."""
    current: dict[str, tuple[int, ReplyRecord]] = {}
    for index, reply in enumerate(replies):
        previous = current.get(reply.code)
        if previous is None or (
            reply.received_at,
            reply.recorded_at,
            index,
        ) > (
            previous[1].received_at,
            previous[1].recorded_at,
            previous[0],
        ):
            current[reply.code] = index, reply
    return tuple(
        reply
        for _index, reply in sorted(current.values(), key=lambda value: value[0])
    )


def append_reply_excerpt(path: Path, excerpt: ReplyExcerpt) -> bool:
    """Append a v3 excerpt once, rejecting a changed reply binding."""
    payload = _excerpt_to_payload(excerpt)
    return _append_locked(
        path,
        payload,
        same_identity=lambda row: str(row.get("reply_id")) == excerpt.reply_id,
        reject_identity=lambda row: str(row.get("reply_id")) == excerpt.reply_id,
        semantically_equal=lambda value: (
            value.get("text"),
        ),
        identity_name="reply excerpt ID",
    )


def load_reply_excerpts(path: Path) -> tuple[ReplyExcerpt, ...]:
    """Load a validated v3 reply excerpt journal."""
    if not path.exists():
        return ()
    return tuple(_excerpt_from_payload(row) for row in _read_records(path))


def excerpt_by_reply_id(
    excerpts: tuple[ReplyExcerpt, ...],
) -> dict[str, str]:
    """Index validated excerpts by reply ID."""
    return {excerpt.reply_id: excerpt.text for excerpt in excerpts}


def delete_reply_excerpts(path: Path) -> bool:
    """Delete transient reply excerpts after a matching draft is recorded."""
    if not path.exists():
        return False
    path.unlink()
    return True


def _same_reply_key(row: Mapping[str, Any], reply: ReplyRecord) -> bool:
    if str(row.get("code")) != reply.code:
        return False
    if reply.message_id is not None:
        return row.get("message_id") == reply.message_id
    return (
        row.get("message_id") is None
        and row.get("sender") == reply.sender
        and row.get("received_at") == _wire_time(reply.received_at)
    )


def _reply_without_identity(row: Mapping[str, Any]) -> tuple[object, ...]:
    return (
        row.get("code"),
        row.get("packet_id"),
        row.get("item_id"),
        row.get("item_revision"),
        row.get("digest"),
        row.get("owner_entity_id"),
        row.get("verdict"),
        row.get("sender"),
        row.get("sender_not_owner"),
        row.get("received_at"),
        row.get("message_id"),
    )


def _append_locked(
    path: Path,
    payload: dict[str, Any],
    *,
    same_identity: Any,
    reject_identity: Any,
    semantically_equal: Any,
    identity_name: str,
) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    with portalocker.Lock(
        str(path), mode="a+", timeout=5, encoding="utf-8"
    ) as handle:
        handle.seek(0)
        rows = tuple(_decode_line(line, number) for number, line in enumerate(handle, 1))
        matching = tuple(row for row in rows if same_identity(row))
        if matching:
            if len(matching) == 1 and semantically_equal(matching[0]) == semantically_equal(payload):
                return False
            raise ValueError(f"{identity_name} is already bound to different content.")
        if any(reject_identity(row) for row in rows):
            raise ValueError(f"{identity_name} is already bound to different content.")
        handle.seek(0, os.SEEK_END)
        handle.write(_canonical_line(payload))
        handle.flush()
        os.fsync(handle.fileno())
    return True


def _read_records(path: Path) -> tuple[dict[str, Any], ...]:
    try:
        with path.open(encoding="utf-8") as handle:
            return tuple(_decode_line(line, number) for number, line in enumerate(handle, 1))
    except OSError as error:
        raise ValueError(f"Cannot read reply journal {path.name}.") from error


def _decode_line(line: str, line_number: int) -> dict[str, Any]:
    if not line.strip():
        return {}
    try:
        payload = parse_jsonl_line(line)
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid JSONL record at line {line_number}.") from error
    if not isinstance(payload, dict):
        raise ValueError(f"JSONL record at line {line_number} is not an object.")
    if payload.get("schema_version") != _SCHEMA_VERSION:
        raise ValueError(
            "LEGACY RECORDS: reply journals require schema_version 3.0."
        )
    return payload


def _reply_to_payload(reply: ReplyRecord) -> dict[str, Any]:
    return {
        "schema_version": _SCHEMA_VERSION,
        "reply_id": reply.reply_id,
        "code": reply.code,
        "packet_id": reply.packet_id,
        "item_id": reply.item_id,
        "item_revision": reply.item_revision,
        "digest": reply.digest,
        "owner_entity_id": reply.owner_entity_id,
        "verdict": reply.verdict,
        "sender": reply.sender,
        "sender_not_owner": reply.sender_not_owner,
        "received_at": _wire_time(reply.received_at),
        "message_id": reply.message_id,
        "recorded_at": _wire_time(reply.recorded_at),
    }


def _reply_from_payload(payload: Mapping[str, Any]) -> ReplyRecord:
    try:
        return ReplyRecord(
            reply_id=str(payload["reply_id"]),
            code=str(payload["code"]),
            packet_id=str(payload["packet_id"]),
            item_id=str(payload["item_id"]),
            item_revision=int(payload["item_revision"]),
            digest=str(payload["digest"]),
            owner_entity_id=str(payload["owner_entity_id"]),
            verdict=str(payload["verdict"]),  # type: ignore[arg-type]
            sender=str(payload["sender"]),
            sender_not_owner=bool(payload["sender_not_owner"]),
            received_at=_parse_time(payload["received_at"], "received_at"),
            message_id=(
                str(payload["message_id"])
                if payload.get("message_id") is not None
                else None
            ),
            recorded_at=_parse_time(payload["recorded_at"], "recorded_at"),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("Reply journal contains an invalid row.") from error


def _excerpt_to_payload(excerpt: ReplyExcerpt) -> dict[str, Any]:
    return {
        "schema_version": _SCHEMA_VERSION,
        "reply_id": excerpt.reply_id,
        "text": excerpt.text,
    }


def _excerpt_from_payload(payload: Mapping[str, Any]) -> ReplyExcerpt:
    try:
        return ReplyExcerpt(
            reply_id=str(payload["reply_id"]),
            text=str(payload["text"]),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("Reply excerpt journal contains an invalid row.") from error


def _canonical_line(payload: object) -> str:
    return (
        json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        + "\n"
    )


def _wire_time(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse_time(value: object, name: str) -> datetime:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be an ISO-8601 string.")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{name} must include a timezone.")
    return parsed.astimezone(timezone.utc)


def _require_text(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be non-empty text.")
    if "\r" in value or "\n" in value:
        raise ValueError(f"{name} must not contain line breaks.")


def _require_utc(value: object, name: str) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must include a timezone.")
    value.astimezone(timezone.utc)


__all__ = [
    "ReplyExcerpt",
    "ReplyRecord",
    "append_reply",
    "append_reply_excerpt",
    "current_replies",
    "delete_reply_excerpts",
    "excerpt_by_reply_id",
    "load_reply_excerpts",
    "load_replies",
]
