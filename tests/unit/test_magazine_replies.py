from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from datetime import date
from pathlib import Path

import pytest
import yaml

from src.core.magazine.replies import (
    ReplyRecord,
    append_replies,
    delete_reply_excerpts,
    load_replies,
    load_reply_excerpts,
    write_reply_excerpts,
)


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


def test_reply_record_rejects_line_breaks() -> None:
    with pytest.raises(ValueError, match="line breaks"):
        replace(_reply(), sender="person@example.test\r\nBcc: x@example.test")


@pytest.mark.parametrize(
    "text",
    (
        "[",
        "- not-an-object\n",
        "schema_version: '2.0'\nbatch_id: batch-1\nrows: []\n",
        "schema_version: '1.0'\nbatch_id: ''\nrows: []\n",
        "schema_version: '1.0'\nbatch_id: batch-1\nrows: []\n",
        (
            "schema_version: '1.0'\n"
            "batch_id: batch-1\n"
            "rows:\n"
            "  - code: A1-a1b2c3\n"
        ),
    ),
)
def test_load_replies_refuses_invalid_documents(
    tmp_path: Path, text: str,
) -> None:
    path = tmp_path / "replies.yaml"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(ValueError):
        load_replies(path)


def test_load_replies_returns_empty_for_missing_file(tmp_path: Path) -> None:
    assert load_replies(tmp_path / "missing.yaml") == ()


def test_append_replies_appends_distinct_batches(tmp_path: Path) -> None:
    path = tmp_path / "replies.yaml"
    append_replies(path, (_reply(),))

    second = replace(
        _reply(),
        batch_id="batch-2",
        code="A2-d4e5f6",
        packet_id="packet-2",
    )
    assert append_replies(path, (second,)) is True
    assert load_replies(path) == (_reply(), second)


def test_append_replies_rejects_code_conflicts_between_batches(
    tmp_path: Path,
) -> None:
    path = tmp_path / "replies.yaml"
    append_replies(path, (_reply(),))
    conflict = replace(_reply(), batch_id="batch-2", verdict="no")

    with pytest.raises(ValueError, match="conflicts"):
        append_replies(path, (conflict,))


def test_append_replies_rejects_invalid_batch_shapes() -> None:
    with pytest.raises(ValueError, match="at least one"):
        append_replies(Path("unused.yaml"), ())
    with pytest.raises(ValueError, match="ReplyRecord"):
        append_replies(Path("unused.yaml"), ("not-a-record",))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="share batch_id"):
        append_replies(
            Path("unused.yaml"),
            (_reply(), replace(_reply(), batch_id="batch-2", code="A2-d4e5f6")),
        )
    with pytest.raises(ValueError, match="unique"):
        append_replies(Path("unused.yaml"), (_reply(), _reply()))


def test_reply_excerpts_round_trip_replace_and_delete(tmp_path: Path) -> None:
    path = tmp_path / "reply_excerpts.yaml"
    assert load_reply_excerpts(path) == {}
    assert write_reply_excerpts(path, {"A1-a1b2c3": "Yes"}) == path
    assert load_reply_excerpts(path) == {"A1-a1b2c3": "Yes"}
    write_reply_excerpts(path, {"A1-a1b2c3": "Edit"})
    assert load_reply_excerpts(path) == {"A1-a1b2c3": "Edit"}
    assert delete_reply_excerpts(path) is True
    assert delete_reply_excerpts(path) is False


@pytest.mark.parametrize(
    "payload",
    (
        "[]\n",
        "schema_version: '2.0'\nrows: []\n",
        "schema_version: '1.0'\nrows: nope\n",
        "schema_version: '1.0'\nrows: [1]\n",
        "schema_version: '1.0'\nrows: [{code: '', text: yes}]\n",
        "schema_version: '1.0'\nrows: [{code: A1-a1b2c3, text: ''}]\n",
    ),
)
def test_load_reply_excerpts_rejects_invalid_records(
    tmp_path: Path, payload: str,
) -> None:
    path = tmp_path / "reply_excerpts.yaml"
    path.write_text(payload, encoding="utf-8")

    with pytest.raises(ValueError):
        load_reply_excerpts(path)


def test_load_reply_excerpts_rejects_invalid_yaml(tmp_path: Path) -> None:
    path = tmp_path / "reply_excerpts.yaml"
    path.write_text("[", encoding="utf-8")

    with pytest.raises(ValueError, match="invalid YAML"):
        load_reply_excerpts(path)


def test_append_replies_refuses_invalid_existing_yaml(tmp_path: Path) -> None:
    path = tmp_path / "replies.yaml"
    path.write_text("[", encoding="utf-8")

    with pytest.raises(ValueError, match="invalid YAML"):
        append_replies(path, (_reply(),))


@pytest.mark.parametrize("received_on", (123, "not-a-date"))
def test_load_replies_rejects_invalid_received_on(
    tmp_path: Path, received_on: object,
) -> None:
    path = tmp_path / "replies.yaml"
    payload = {
        "schema_version": "1.0",
        "batch_id": "batch-1",
        "rows": [
            {
                "code": "A1-a1b2c3",
                "packet_id": "packet-1",
                "owner_entity_id": "person_a",
                "verdict": "yes",
                "sender": "person-a@example.test",
                "received_on": received_on,
                "message_reference": "message-1",
                "path": "original",
            }
        ],
    }
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="invalid row"):
        load_replies(path)


def test_load_reply_excerpts_rejects_conflicting_duplicate_codes(
    tmp_path: Path,
) -> None:
    path = tmp_path / "reply_excerpts.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "schema_version": "1.0",
                "rows": [
                    {"code": "A1-a1b2c3", "text": "yes"},
                    {"code": "A1-a1b2c3", "text": "no"},
                ],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="conflicts"):
        load_reply_excerpts(path)


@pytest.mark.parametrize("excerpts", ({"": "text"}, {"code": ""}))
def test_write_reply_excerpts_rejects_invalid_rows(
    tmp_path: Path, excerpts: dict[str, str],
) -> None:
    with pytest.raises(ValueError):
        write_reply_excerpts(tmp_path / "reply_excerpts.yaml", excerpts)
