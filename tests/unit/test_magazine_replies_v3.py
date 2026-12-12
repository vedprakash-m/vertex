from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timezone
import json
from pathlib import Path

import pytest

from src.core.magazine.replies import (
    ReplyExcerpt,
    ReplyRecord,
    append_reply,
    append_reply_excerpt,
    current_replies,
    load_reply_excerpts,
    load_replies,
)


NOW = datetime(2027, 1, 12, 17, 4, tzinfo=timezone.utc)


def _reply(**changes: object) -> ReplyRecord:
    values = {
        "reply_id": "rpl-01",
        "code": "A1-a1b2c3",
        "packet_id": "pkt-01",
        "item_id": "itm-story",
        "item_revision": 1,
        "digest": "a" * 64,
        "owner_entity_id": "person:01",
        "verdict": "yes",
        "sender": "owner@example.test",
        "sender_not_owner": False,
        "received_at": NOW,
        "message_id": "message-1",
        "recorded_at": NOW,
    }
    values.update(changes)
    return ReplyRecord(**values)  # type: ignore[arg-type]


def test_reply_record_is_frozen_slotted_and_rejects_invalid_values() -> None:
    with pytest.raises(FrozenInstanceError):
        _reply().verdict = "no"  # type: ignore[misc]
    with pytest.raises(AttributeError):
        _reply().__dict__
    with pytest.raises(ValueError, match="digest"):
        replace(_reply(), digest="bad")
    with pytest.raises(ValueError, match="verdict"):
        replace(_reply(), verdict="maybe")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="timezone"):
        replace(_reply(), received_at=NOW.replace(tzinfo=None))


def test_reply_journal_v3_is_append_only_and_message_code_idempotent(
    tmp_path: Path,
) -> None:
    path = tmp_path / "replies.jsonl"
    reply = _reply()

    assert append_reply(path, reply) is True
    before = path.read_bytes()
    assert append_reply(path, replace(reply, reply_id="rpl-retry")) is False
    assert path.read_bytes() == before
    assert load_replies(path) == (reply,)
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "schema_version": "3.0",
        "reply_id": "rpl-01",
        "code": "A1-a1b2c3",
        "packet_id": "pkt-01",
        "item_id": "itm-story",
        "item_revision": 1,
        "digest": "a" * 64,
        "owner_entity_id": "person:01",
        "verdict": "yes",
        "sender": "owner@example.test",
        "sender_not_owner": False,
        "received_at": "2027-01-12T17:04:00Z",
        "message_id": "message-1",
        "recorded_at": "2027-01-12T17:04:00Z",
    }


def test_reply_journal_rejects_conflicting_deduplication_keys(
    tmp_path: Path,
) -> None:
    path = tmp_path / "replies.jsonl"
    append_reply(path, _reply())

    with pytest.raises(ValueError, match="already bound"):
        append_reply(path, replace(_reply(reply_id="rpl-02"), verdict="no"))


def test_reply_without_message_id_deduplicates_by_code_sender_and_received(
    tmp_path: Path,
) -> None:
    path = tmp_path / "replies.jsonl"
    call_reply = _reply(message_id=None)

    assert append_reply(path, call_reply) is True
    assert append_reply(path, replace(call_reply, reply_id="rpl-phone")) is False
    assert append_reply(
        path,
        replace(
            call_reply,
            reply_id="rpl-new",
            received_at=NOW.replace(minute=5),
        ),
    ) is True


def test_current_replies_select_latest_received_verdict_and_keep_history(
    tmp_path: Path,
) -> None:
    path = tmp_path / "replies.jsonl"
    first = _reply()
    later = _reply(
        reply_id="rpl-02",
        verdict="no",
        received_at=NOW.replace(minute=5),
        message_id="message-2",
    )
    append_reply(path, first)
    append_reply(path, later)

    assert load_replies(path) == (first, later)
    assert current_replies(load_replies(path)) == (later,)


def test_reply_excerpts_are_jsonl_reply_bound_and_capped(
    tmp_path: Path,
) -> None:
    path = tmp_path / "reply_excerpts.jsonl"
    excerpt = ReplyExcerpt(reply_id="rpl-01", text="Yes, with this wording.")

    assert append_reply_excerpt(path, excerpt) is True
    assert append_reply_excerpt(path, excerpt) is False
    assert load_reply_excerpts(path) == (excerpt,)
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "schema_version": "3.0",
        "reply_id": "rpl-01",
        "text": "Yes, with this wording.",
    }
    with pytest.raises(ValueError, match="500"):
        ReplyExcerpt(reply_id="rpl-02", text="x" * 501)


def test_reply_loaders_refuse_pre_v3_records(tmp_path: Path) -> None:
    replies = tmp_path / "replies.jsonl"
    replies.write_text('{"schema_version":"1.0"}\n', encoding="utf-8")
    excerpts = tmp_path / "reply_excerpts.jsonl"
    excerpts.write_text('{"schema_version":"2.0"}\n', encoding="utf-8")

    with pytest.raises(ValueError, match="LEGACY RECORDS"):
        load_replies(replies)
    with pytest.raises(ValueError, match="LEGACY RECORDS"):
        load_reply_excerpts(excerpts)
