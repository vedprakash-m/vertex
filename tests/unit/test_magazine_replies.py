from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from datetime import date
from pathlib import Path

import pytest

from src.core.magazine.replies import ReplyRecord, append_replies, load_replies


def _reply(**changes: object) -> ReplyRecord:
    values = {
        "batch_id": "batch-1",
        "code": "A1-a1b2c3",
        "packet_id": "packet-1",
        "owner_entity_id": "person_a",
        "verdict": "yes",
        "sender": "person-a@example.test",
        "received_on": date(2026, 12, 12),
        "message_reference": "message-1",
        "path": "original",
    }
    values.update(changes)
    return ReplyRecord(**values)  # type: ignore[arg-type]


def test_reply_record_is_frozen_and_slotted() -> None:
    with pytest.raises(FrozenInstanceError):
        _reply().verdict = "no"  # type: ignore[misc]
    with pytest.raises(AttributeError):
        _reply().__dict__


def test_append_replies_is_append_only_and_batch_idempotent(
    tmp_path: Path,
) -> None:
    path = tmp_path / "replies.yaml"
    rows = (_reply(), _reply(code="A2-d4e5f6", packet_id="packet-2"))

    assert append_replies(path, rows) is True
    before = path.read_bytes()
    assert append_replies(path, rows) is False
    assert path.read_bytes() == before
    assert load_replies(path) == rows


def test_append_replies_rejects_conflicting_batch_id(
    tmp_path: Path,
) -> None:
    path = tmp_path / "replies.yaml"
    append_replies(path, (_reply(),))

    with pytest.raises(ValueError, match="batch_id"):
        append_replies(path, (_reply(verdict="no"),))


def test_load_replies_rejects_malformed_documents(tmp_path: Path) -> None:
    path = tmp_path / "replies.yaml"
    path.write_text(
        "schema_version: '1.0'\nbatch_id: batch-1\nrows: nope\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="rows"):
        load_replies(path)


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("batch_id", ""),
        ("code", " "),
        ("packet_id", ""),
        ("owner_entity_id", ""),
        ("verdict", "maybe"),
        ("sender", ""),
        ("message_reference", ""),
        ("path", "forwarded"),
    ),
)
def test_reply_record_rejects_invalid_fields(
    field: str, value: object,
) -> None:
    with pytest.raises((TypeError, ValueError), match=field):
        replace(_reply(), **{field: value})


def test_reply_record_requires_received_date() -> None:
    with pytest.raises(TypeError, match="received_on"):
        replace(_reply(), received_on="2026-12-12")  # type: ignore[arg-type]
