from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import os
from pathlib import Path
import tempfile
from typing import Any, Literal, Mapping, Sequence

import portalocker
import yaml


_SCHEMA_VERSION = "1.0"


@dataclass(frozen=True, slots=True)
class ReplyRecord:
    batch_id: str
    code: str
    packet_id: str
    owner_entity_id: str
    verdict: Literal["yes", "no", "edit"]
    sender: str
    received_on: date
    message_reference: str
    path: Literal["original", "operator_confirmation"]

    def __post_init__(self) -> None:
        for field_name in (
            "batch_id",
            "code",
            "packet_id",
            "owner_entity_id",
            "sender",
            "message_reference",
        ):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be non-empty text.")
            if "\r" in value or "\n" in value:
                raise ValueError(f"{field_name} must not contain line breaks.")
        if self.verdict not in {"yes", "no", "edit"}:
            raise ValueError("verdict must be yes, no, or edit.")
        if self.path not in {"original", "operator_confirmation"}:
            raise ValueError(
                "path must be original or operator_confirmation."
            )
        if (
            not isinstance(self.received_on, date)
            or isinstance(self.received_on, datetime)
        ):
            raise TypeError("received_on must be a date.")


def load_replies(path: Path) -> tuple[ReplyRecord, ...]:
    """Load a validated, immutable reply batch journal."""
    if not path.exists():
        return ()
    try:
        documents = tuple(yaml.safe_load_all(path.read_text(encoding="utf-8")))
    except (OSError, yaml.YAMLError) as error:
        raise ValueError("Reply journal is invalid YAML.") from error
    records: list[ReplyRecord] = []
    for document_number, document in enumerate(documents, start=1):
        if document is None:
            continue
        if not isinstance(document, Mapping):
            raise ValueError(
                f"Reply document {document_number} must be an object."
            )
        if document.get("schema_version") != _SCHEMA_VERSION:
            raise ValueError("Unsupported reply journal schema_version.")
        batch_id = document.get("batch_id")
        rows = document.get("rows")
        if not isinstance(batch_id, str) or not batch_id.strip():
            raise ValueError("Reply document batch_id is required.")
        if not isinstance(rows, list) or not rows:
            raise ValueError("Reply document rows must be a non-empty list.")
        batch: list[ReplyRecord] = []
        for raw in rows:
            try:
                record = _reply_from_payload(raw, batch_id=batch_id)
            except (KeyError, TypeError, ValueError) as error:
                raise ValueError(
                    f"Reply document {document_number} has an invalid row."
                ) from error
            batch.append(record)
        _validate_batch(tuple(batch))
        records.extend(batch)
    return tuple(records)


def append_replies(path: Path, replies: tuple[ReplyRecord, ...]) -> bool:
    """Append a new reply batch once, rejecting duplicate or conflicting rows."""
    _validate_batch(replies)
    path.parent.mkdir(parents=True, exist_ok=True)
    with portalocker.Lock(
        str(path), mode="a+", timeout=5, encoding="utf-8"
    ) as handle:
        handle.seek(0)
        try:
            documents = tuple(yaml.safe_load_all(handle))
        except yaml.YAMLError as error:
            raise ValueError("Reply journal is invalid YAML.") from error
        existing = _records_from_documents(documents)
        batch_id = replies[0].batch_id
        matches = tuple(
            record for record in existing if record.batch_id == batch_id
        )
        if matches:
            if matches == replies:
                return False
            raise ValueError(f"batch_id {batch_id!r} is already in use.")
        for reply in replies:
            if any(
                record.code == reply.code
                and record.packet_id == reply.packet_id
                and record != reply
                for record in existing
            ):
                raise ValueError(
                    f"Reply code {reply.code!r} conflicts with an existing row."
                )
        document = {
            "schema_version": _SCHEMA_VERSION,
            "batch_id": batch_id,
            "rows": [_reply_to_payload(record) for record in replies],
        }
        handle.seek(0, os.SEEK_END)
        if handle.tell():
            handle.write("---\n")
        yaml.safe_dump(
            document,
            handle,
            sort_keys=False,
            allow_unicode=True,
        )
        handle.flush()
        os.fsync(handle.fileno())
    return True


def load_reply_excerpts(path: Path) -> dict[str, str]:
    """Load the transient code-to-excerpt mapping."""
    if not path.exists():
        return {}
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:
        raise ValueError("Reply excerpts are invalid YAML.") from error
    if payload is None:
        return {}
    if not isinstance(payload, Mapping) or payload.get("schema_version") != _SCHEMA_VERSION:
        raise ValueError("Reply excerpts have an unsupported schema.")
    rows = payload.get("rows")
    if not isinstance(rows, list):
        raise ValueError("Reply excerpt rows must be a list.")
    excerpts: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            raise ValueError("Reply excerpt rows must be objects.")
        code = row.get("code")
        text = row.get("text")
        if not isinstance(code, str) or not code.strip():
            raise ValueError("Reply excerpt code is required.")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Reply excerpt text is required.")
        if code in excerpts and excerpts[code] != text:
            raise ValueError(f"Reply excerpt code {code!r} conflicts.")
        excerpts[code] = text
    return excerpts


def write_reply_excerpts(path: Path, excerpts: Mapping[str, str]) -> Path:
    """Replace the transient excerpt file atomically with validated rows."""
    rows = []
    for code, text in sorted(excerpts.items()):
        if not isinstance(code, str) or not code.strip():
            raise ValueError("Reply excerpt code is required.")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Reply excerpt text is required.")
        rows.append({"code": code, "text": text})
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            yaml.safe_dump(
                {
                    "schema_version": _SCHEMA_VERSION,
                    "rows": rows,
                },
                handle,
                sort_keys=False,
                allow_unicode=True,
            )
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path


def delete_reply_excerpts(path: Path) -> bool:
    """Delete the transient excerpt file after a successful save approval."""
    if not path.exists():
        return False
    path.unlink()
    return True


def _records_from_documents(
    documents: Sequence[object],
) -> tuple[ReplyRecord, ...]:
    records: list[ReplyRecord] = []
    for document in documents:
        if document is None:
            continue
        if not isinstance(document, Mapping):
            raise ValueError("Reply journal document must be an object.")
        if document.get("schema_version") != _SCHEMA_VERSION:
            raise ValueError("Unsupported reply journal schema_version.")
        batch_id = document.get("batch_id")
        rows = document.get("rows")
        if not isinstance(batch_id, str) or not batch_id.strip():
            raise ValueError("Reply document batch_id is required.")
        if not isinstance(rows, list) or not rows:
            raise ValueError("Reply document rows must be a non-empty list.")
        batch = tuple(_reply_from_payload(row, batch_id=batch_id) for row in rows)
        _validate_batch(batch)
        records.extend(batch)
    return tuple(records)


def _validate_batch(replies: Sequence[ReplyRecord]) -> None:
    if not replies:
        raise ValueError("A reply batch must contain at least one row.")
    if not all(isinstance(reply, ReplyRecord) for reply in replies):
        raise ValueError("Reply batches must contain ReplyRecord values.")
    batch_ids = {reply.batch_id for reply in replies}
    if len(batch_ids) != 1:
        raise ValueError("All replies in a batch must share batch_id.")
    codes = [reply.code for reply in replies]
    if len(codes) != len(set(codes)):
        raise ValueError("Reply codes must be unique within a batch.")


def _reply_to_payload(reply: ReplyRecord) -> dict[str, Any]:
    return {
        "code": reply.code,
        "packet_id": reply.packet_id,
        "owner_entity_id": reply.owner_entity_id,
        "verdict": reply.verdict,
        "sender": reply.sender,
        "received_on": reply.received_on.isoformat(),
        "message_reference": reply.message_reference,
        "path": reply.path,
    }


def _reply_from_payload(
    payload: object,
    *,
    batch_id: str,
) -> ReplyRecord:
    if not isinstance(payload, Mapping):
        raise ValueError("Reply row must be an object.")
    raw_date = payload["received_on"]
    if not isinstance(raw_date, str):
        raise TypeError("received_on must be an ISO date string.")
    try:
        received_on = date.fromisoformat(raw_date)
    except ValueError as error:
        raise ValueError("received_on must be an ISO date string.") from error
    return ReplyRecord(
        batch_id=batch_id,
        code=str(payload["code"]),
        packet_id=str(payload["packet_id"]),
        owner_entity_id=str(payload["owner_entity_id"]),
        verdict=str(payload["verdict"]),  # type: ignore[arg-type]
        sender=str(payload["sender"]),
        received_on=received_on,
        message_reference=str(payload["message_reference"]),
        path=str(payload["path"]),  # type: ignore[arg-type]
    )


__all__ = [
    "ReplyRecord",
    "append_replies",
    "delete_reply_excerpts",
    "load_replies",
    "load_reply_excerpts",
    "write_reply_excerpts",
]
