from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import typer
import yaml

from src.commands import magazine_lifecycle
from src.commands.magazine_lifecycle import attest_command, confirm_command
from src.core.magazine.lifecycle import evaluate, evaluate_edition
from src.core.magazine.records import (
    EditionRecords,
    LoadedIssueRecords as IssueRecords,
    append_send_attempt,
    close_save_intent,
    load_edition,
    load_issue,
    resolve_send_attempt,
    write_release_tombstone,
)


NOW = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)
SHA = "a" * 64


def _config() -> SimpleNamespace:
    return SimpleNamespace(program_id="acme", edition_id="wins")


def _item(item_id: str = "itm-one", revision: int = 1) -> SimpleNamespace:
    return SimpleNamespace(item=SimpleNamespace(id=item_id, revision=revision))


def _reply(**changes: object) -> dict[str, object]:
    row: dict[str, object] = {
        "schema_version": "3.0",
        "reply_id": "reply-1",
        "code": "A1-aaaaaa",
        "packet_id": "packet-1",
        "item_id": "itm-one",
        "item_revision": 1,
        "digest": SHA,
        "owner_entity_id": "person:one",
        "verdict": "yes",
        "sender": "owner@example.test",
        "sender_not_owner": False,
        "received_at": "2026-12-12T10:00:00Z",
        "message_id": "message-1",
        "recorded_at": "2026-12-12T10:01:00Z",
    }
    row.update(changes)
    return row


def _intent(**changes: object) -> dict[str, object]:
    row: dict[str, object] = {
        "schema_version": "3.0",
        "record_type": "intent",
        "intent_id": "intent-1",
        "operation": "save",
        "pin_epoch": 1,
        "login": "ACME\\ved",
        "os_principal": "acme\\ved",
        "target": {"page": "page-1"},
        "payload_fingerprint": SHA,
        "layout_hash": SHA,
        "field_hashes": {"canvas": SHA},
        "issued_at": "2026-12-12T10:00:00Z",
        "expires_at": "2026-12-12T14:00:00Z",
        "outcome": "open",
        "reason": None,
    }
    row.update(changes)
    return row


def _observation(kind: str, **changes: object) -> dict[str, object]:
    row: dict[str, object] = {
        "schema_version": "3.0",
        "record_type": "observation",
        "kind": kind,
        "read_id": f"read-{kind}",
        "pin_epoch": 1,
        "result": "match",
        "reasons": [],
        "observed_at": "2026-12-12T10:00:00Z",
    }
    row.update(changes)
    return row


def _draft(**changes: object) -> dict[str, object]:
    row: dict[str, object] = {
        "schema_version": "3.0",
        "record_type": "observation",
        "kind": "draft",
        "intent_id": "intent-1",
        "outcome": "match",
        "version": "2.0",
        "field_hashes": {"canvas": SHA},
        "projection_match": True,
        "download_sha256": SHA,
        "pin_epoch": 1,
        "observed_at": "2026-12-12T10:05:00Z",
    }
    row.update(changes)
    return row


def _release(**changes: object) -> dict[str, object]:
    row: dict[str, object] = {
        "schema_version": "3.0",
        "arev": 1,
        "state": "released",
        "archive_digest": SHA,
        "binding": {"pin_epoch": 1},
    }
    row.update(changes)
    return row


def _replied_records() -> IssueRecords:
    return IssueRecords(
        issue=1,
        plan={"slots": {"featured": ("itm-one",)}},
        packets=(
            {
                "schema_version": "3.0",
                "packet_id": "packet-1",
                "item_id": "itm-one",
                "item_revision": 1,
                "digest": SHA,
            },
        ),
        replies=(_reply(),),
        reply_excerpts=(
            {"schema_version": "3.0", "reply_id": "reply-1", "text": "Yes"},
        ),
    )


def _write_jsonl(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def test_load_issue_reads_schema_v3_records_and_release_state(
    tmp_path: Path,
) -> None:
    root = tmp_path / "acme"
    issue = root / "magazine" / "editions" / "wins" / "issues" / "issue_001"
    issue.mkdir(parents=True)
    _write_jsonl(issue / "receipts.jsonl", [_intent()])
    _write_jsonl(issue / "replies.jsonl", [_reply()])
    archive = (
        root
        / "magazine"
        / "archive"
        / "wins"
        / "issue_001"
        / "arev_1"
    )
    archive.mkdir(parents=True)
    (archive / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "archive_digest": SHA,
                "binding": {"pin_epoch": 1},
            }
        ),
        encoding="utf-8",
    )

    records = load_issue(root, "wins", 1)

    assert records.issue == 1
    assert records.receipts == (_intent(),)
    assert records.replies == (_reply(),)
    assert records.releases[0]["arev"] == 1
    assert records.releases[0]["state"] == "released"


def test_load_issue_refuses_pre_v3_records_with_exact_text(
    tmp_path: Path,
) -> None:
    root = tmp_path / "acme"
    issue = root / "magazine" / "editions" / "wins" / "issues" / "issue_001"
    _write_jsonl(issue / "receipts.jsonl", [{"schema_version": "2.0"}])

    with pytest.raises(ValueError) as exc:
        load_issue(root, "wins", 1)

    assert str(exc.value) == (
        "LEGACY RECORDS: move issues/issue_001/receipts.jsonl to "
        "issues/issue_001/legacy/ and re-pin"
    )


@pytest.mark.parametrize(
    ("file_name", "row"),
    (
        (
            "receipts.jsonl",
            {
                "schema_version": "3.0",
                "record_type": "intent",
                **_intent(operation="destroy"),
            },
        ),
        (
            "receipts.jsonl",
            {
                **_intent(),
                "pin_epoch": 0,
            },
        ),
        (
            "receipts.jsonl",
            {
                **_intent(),
                "payload_fingerprint": "short",
            },
        ),
        (
            "receipts.jsonl",
            {
                "schema_version": "3.0",
                "record_type": "observation",
                "kind": "unknown",
            },
        ),
        (
            "receipts.jsonl",
            {
                **_observation("pin"),
                "observed_at": None,
            },
        ),
        (
            "receipts.jsonl",
            {
                **_draft(),
                "pin_epoch": None,
            },
        ),
        ("packets.jsonl", {"schema_version": "3.0", "packet_id": "packet-1"}),
        (
            "replies.jsonl",
            _reply(verdict="maybe"),
        ),
        (
            "reply_excerpts.jsonl",
            {"schema_version": "3.0", "reply_id": "reply-1", "text": ""},
        ),
        (
            "approvals.jsonl",
            {"schema_version": "3.0", "approval_id": "approval-1"},
        ),
        (
            "metrics.jsonl",
            {"schema_version": "3.0", "read_id": "metrics-1"},
        ),
    ),
)
def test_load_issue_refuses_invalid_schema_v3_rows(
    tmp_path: Path,
    file_name: str,
    row: dict[str, object],
) -> None:
    root = tmp_path / "acme"
    issue = root / "magazine" / "editions" / "wins" / "issues" / "issue_001"
    _write_jsonl(issue / file_name, [row])

    with pytest.raises(ValueError):
        load_issue(root, "wins", 1)


def test_load_edition_collects_read_decision_and_status_receipt(
    tmp_path: Path,
) -> None:
    root = tmp_path / "acme"
    list_root = root / "magazine" / "intake" / "00000000-list"
    read_root = list_root / "reads" / "read-1"
    decision_root = list_root / "12"
    read_root.mkdir(parents=True)
    decision_root.mkdir(parents=True)
    summary = {
        "schema_version": "3.0",
        "read_id": "read-1",
        "purpose": "intake-index",
        "pin_epoch": 1,
        "observed_at": "2026-12-12T10:00:00Z",
        "runner": "agent",
        "calls": [{"url_key": "index", "outcome": "ok", "code": "ok"}],
        "list_id": "00000000-list",
        "complete": True,
        "count": 1,
        "signed_in": {"id": "1", "login": "acme\\ved", "email": "ved@example.test"},
        "rows": [
            {
                "id": "12",
                "etag": "etag-1",
                "modified": "2026-12-12T09:00:00Z",
                "content_sha256": SHA,
            }
        ],
        "summary_digest": SHA,
    }
    (read_root / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    decision = {
        "schema_version": "3.0",
        "decision": "Accepted",
        "reasoning": "Synthetic.",
        "note": "Accepted.",
        "decided_fingerprint": SHA,
        "etag": "etag-1",
        "decided_at": "2026-12-12T10:05:00Z",
        "item_id": "12",
    }
    (decision_root / "decision.yaml").write_text(
        yaml.safe_dump(decision),
        encoding="utf-8",
    )
    _write_jsonl(
        list_root / "receipts.jsonl",
        [
            {
                "schema_version": "3.0",
                "record_type": "observation",
                "kind": "intake-status",
                "read_id": "status-1",
                "result": "match",
                "reasons": [],
            }
        ],
    )

    records = load_edition(root, "wins")

    assert records.reads == (summary,)
    assert records.decisions == (decision,)
    assert records.receipts[0]["kind"] == "intake-status"


def test_load_edition_refuses_incomplete_read_shape(tmp_path: Path) -> None:
    root = tmp_path / "acme"
    read_root = (
        root
        / "magazine"
        / "intake"
        / "00000000-list"
        / "reads"
        / "read-1"
    )
    read_root.mkdir(parents=True)
    (read_root / "summary.json").write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "read_id": "read-1",
                "purpose": "unknown",
                "pin_epoch": 1,
                "observed_at": "2026-12-12T10:00:00Z",
                "runner": "agent",
                "calls": [],
                "signed_in": {
                    "id": "1",
                    "login": "acme\\ved",
                    "email": "ved@example.test",
                },
                "summary_digest": SHA,
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="read purpose"):
        load_edition(root, "wins")


@pytest.mark.parametrize(
    ("edition_id", "issue"),
    (("Bad", 1), ("wins", 0), ("wins", True)),
)
def test_load_issue_refuses_invalid_identity(
    tmp_path: Path,
    edition_id: str,
    issue: int,
) -> None:
    with pytest.raises(ValueError):
        load_issue(tmp_path / "acme", edition_id, issue)


@pytest.mark.parametrize("content", ("[", "[]\n"))
def test_load_issue_refuses_malformed_jsonl(
    tmp_path: Path,
    content: str,
) -> None:
    root = tmp_path / "acme"
    issue = root / "magazine" / "editions" / "wins" / "issues" / "issue_001"
    issue.mkdir(parents=True)
    (issue / "receipts.jsonl").write_text(content, encoding="utf-8")

    with pytest.raises(ValueError):
        load_issue(root, "wins", 1)


def test_load_issue_reads_withdrawn_release_and_page_summary(
    tmp_path: Path,
) -> None:
    root = tmp_path / "acme"
    issue = root / "magazine" / "editions" / "wins" / "issues" / "issue_001"
    browser = issue / "browser" / "read-pin"
    archive = (
        root
        / "magazine"
        / "archive"
        / "wins"
        / "issue_001"
        / "arev_1"
    )
    browser.mkdir(parents=True)
    archive.mkdir(parents=True)
    page = {
        "schema_version": "3.0",
        "read_id": "read-pin",
        "purpose": "pin",
        "pin_epoch": 1,
        "observed_at": "2026-12-12T10:00:00Z",
        "runner": "console",
        "calls": [],
        "page": {},
        "version": "1.0",
        "versions": ["1.0"],
        "latest_published_version": "1.0",
        "published_at": "2026-12-12T09:00:00Z",
        "promoted_state": 2,
        "moderation": "approved",
        "checkout_user_id": None,
        "signed_in": {"id": "1", "login": "acme\\ved", "email": "ved@example.test"},
        "hashes": {"canvas": SHA},
        "summary_digest": SHA,
    }
    (browser / "summary.json").write_text(json.dumps(page), encoding="utf-8")
    (archive / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "archive_digest": SHA,
                "binding": {"pin_epoch": 1},
            }
        ),
        encoding="utf-8",
    )
    (archive / "tombstone.json").write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "state": "withdrawn",
                "withdrawn_at": "2026-12-12T11:00:00Z",
                "recorded": {},
                "reason": "Correction.",
                "removed_archive_digest": SHA,
            }
        ),
        encoding="utf-8",
    )
    (archive / "ignored-path").write_text("ignored", encoding="utf-8")

    records = load_issue(root, "wins", 1)

    assert records.reads == (page,)
    assert records.releases[0]["state"] == "withdrawn"


@pytest.mark.parametrize(
    "receipt",
    (
        {
            "schema_version": "3.0",
            "record_type": "qa",
            "draft_version": "2.0",
            "result": "pass",
            "codes": [],
            "note": "Complete.",
        },
        {
            "schema_version": "3.0",
            "record_type": "send_attempt",
            "attempt_id": "attempt-1",
            "kind": "correction_notice",
            "arev": 1,
            "observation_id": "read-publish",
            "distribution": "readers@example.test",
            "status": "failed",
            "resolved_at": "2026-12-12T11:00:00Z",
        },
        {
            **_intent(),
            "outcome": "unknown",
        },
        {
            **_intent(),
            "layout_hash": "short",
        },
    ),
)
def test_load_issue_validates_additional_receipt_variants(
    tmp_path: Path,
    receipt: dict[str, object],
) -> None:
    root = tmp_path / "acme"
    issue = root / "magazine" / "editions" / "wins" / "issues" / "issue_001"
    _write_jsonl(issue / "receipts.jsonl", [receipt])

    if receipt.get("outcome") == "unknown" or receipt.get("layout_hash") == "short":
        with pytest.raises(ValueError):
            load_issue(root, "wins", 1)
    else:
        assert load_issue(root, "wins", 1).receipts == (receipt,)


@pytest.mark.parametrize(
    "purpose",
    ("check", "publish", "metrics", "intake-content"),
)
def test_load_issue_accepts_each_read_summary_purpose(
    tmp_path: Path,
    purpose: str,
) -> None:
    root = tmp_path / "acme"
    read_root = (
        root
        / "magazine"
        / "editions"
        / "wins"
        / "issues"
        / "issue_001"
        / "browser"
        / f"read-{purpose}"
    )
    read_root.mkdir(parents=True)
    summary: dict[str, object] = {
        "schema_version": "3.0",
        "read_id": f"read-{purpose}",
        "purpose": purpose,
        "pin_epoch": 1,
        "observed_at": "2026-12-12T10:00:00Z",
        "runner": "agent",
        "calls": [],
        "signed_in": {
            "id": "1",
            "login": "acme\\ved",
            "email": "ved@example.test",
        },
        "summary_digest": SHA,
    }
    if purpose in {"check", "publish"}:
        summary.update(
            {
                "page": {},
                "version": "2.0",
                "versions": ["2.0"],
                "latest_published_version": "2.0",
                "published_at": "2026-12-12T09:00:00Z",
                "promoted_state": 2,
                "moderation": "approved",
                "checkout_user_id": None,
                "hashes": {"canvas": SHA},
            }
        )
    elif purpose == "metrics":
        summary.update(
            {
                "page": {},
                "lifetime": {"views": 1},
                "daily": [],
                "window_aggregates": None,
            }
        )
    else:
        summary.update({"list_id": "list-1", "rows": []})
    (read_root / "summary.json").write_text(json.dumps(summary), encoding="utf-8")

    assert load_issue(root, "wins", 1).reads == (summary,)


def test_evaluate_derives_content_reply_revision_and_page_epoch() -> None:
    records = IssueRecords(
        issue=1,
        plan={"slots": {"featured": ("itm-one",)}},
        packets=(
            {
                "schema_version": "3.0",
                "packet_id": "packet-1",
                "item_id": "itm-one",
                "item_revision": 1,
                "digest": SHA,
            },
        ),
        replies=(_reply(),),
        reply_excerpts=({"schema_version": "3.0", "reply_id": "reply-1", "text": "Yes"},),
        receipts=(_observation("pin"),),
    )

    result = evaluate(records, (_item(),), _config(), NOW)

    assert result.position["content"] == "replied"
    assert result.position["page"] == "pinned"
    assert result.position["release"] == "none"


def test_evaluate_returns_item_to_authoring_after_revision_change() -> None:
    records = IssueRecords(
        issue=1,
        plan={"slots": {"featured": ("itm-one",)}},
        packets=(
            {
                "schema_version": "3.0",
                "packet_id": "packet-1",
                "item_id": "itm-one",
                "item_revision": 1,
                "digest": SHA,
            },
        ),
        replies=(_reply(),),
        reply_excerpts=({"schema_version": "3.0", "reply_id": "reply-1", "text": "Yes"},),
    )

    result = evaluate(records, (_item(revision=2),), _config(), NOW)

    assert result.position["content"] == "authoring"
    assert result.position["items"]["itm-one"] == "authoring"


def test_evaluate_edition_derives_intake_track() -> None:
    index = {
        "schema_version": "3.0",
        "purpose": "intake-index",
        "complete": True,
        "rows": [{"id": "12", "content_sha256": SHA}],
    }
    decision = {"item_id": "12", "decided_fingerprint": SHA}
    read = EditionRecords(reads=(index,))
    vetted = EditionRecords(reads=(index,), decisions=(decision,))
    written = EditionRecords(
        reads=(index,),
        decisions=(decision,),
        receipts=(
            {
                "record_type": "observation",
                "kind": "intake-status",
                "result": "match",
            },
        ),
    )

    assert evaluate_edition(read, _config(), NOW).position["intake"] == "read"
    assert evaluate_edition(vetted, _config(), NOW).position["intake"] == "vetted"
    assert evaluate_edition(written, _config(), NOW).position["intake"] == "status_written"


def test_evaluate_edition_reads_first_and_refuses_incomplete_index() -> None:
    result = evaluate_edition(EditionRecords(), _config(), NOW)
    incomplete = EditionRecords(
        reads=(
            {
                "purpose": "intake-index",
                "complete": False,
                "rows": [],
            },
        )
    )

    assert result.next is not None
    assert "read" in result.next.argv
    with pytest.raises(ValueError, match="RECORD REFUSED: intake index is incomplete"):
        evaluate_edition(incomplete, _config(), NOW)
    with pytest.raises(ValueError, match="UTC offset"):
        evaluate(incomplete, (), _config(), NOW.replace(tzinfo=None))  # type: ignore[arg-type]


def test_evaluate_blocks_open_intent_even_after_expiry() -> None:
    records = IssueRecords(issue=1, receipts=(_observation("pin"), _intent()))

    result = evaluate(
        records,
        (),
        _config(),
        NOW + timedelta(hours=3),
    )

    assert result.position["page"] == "pinned"
    assert result.position["release"] == "save_issued"
    assert any(blocker.startswith("SAVE NOT READY:") for blocker in result.blockers)


def test_evaluate_closes_intent_only_when_matching_draft_is_recorded() -> None:
    records = IssueRecords(
        issue=1,
        receipts=(_observation("pin"), _intent(), _draft()),
    )

    result = evaluate(records, (), _config(), NOW)

    assert result.position["release"] == "draft_verified"
    assert not any("open save intent" in blocker for blocker in result.blockers)


def test_evaluate_keeps_intent_open_after_failed_draft_observation() -> None:
    records = IssueRecords(
        issue=1,
        receipts=(
            _observation("pin"),
            _intent(),
            _draft(outcome="failed", projection_match=False),
        ),
    )

    result = evaluate(records, (), _config(), NOW)

    assert result.position["release"] == "save_issued"
    assert any("save intent is open" in blocker for blocker in result.blockers)
    assert result.next is not None
    assert result.next.kind == "handoff"
    assert result.next.handoff is not None
    assert result.next.handoff["type"] == "external_input"
    assert "re-pin" in result.next.why.casefold()


@pytest.mark.parametrize(
    ("records", "expected_route", "expected_actor", "expected_kind"),
    (
        (IssueRecords(issue=1), "plan", "agent", "command"),
        (
            IssueRecords(
                issue=1,
                plan={"slots": {"featured": ("itm-one",)}},
            ),
            "packets",
            "agent",
            "command",
        ),
        (_replied_records(), "read", "agent", "command"),
        (
            replace(_replied_records(), receipts=(_observation("pin"),)),
            "approve",
            "ved",
            "command",
        ),
        (
            replace(
                _replied_records(),
                receipts=(_observation("pin"), _intent()),
            ),
            "scripts",
            "ved",
            "handoff",
        ),
        (
            replace(
                _replied_records(),
                receipts=(
                    _observation("pin"),
                    _intent(),
                    _draft(outcome="failed", projection_match=False),
                ),
            ),
            "external_input",
            "ved",
            "handoff",
        ),
        (
            replace(
                _replied_records(),
                receipts=(
                    _observation("pin"),
                    _intent(),
                    _draft(),
                ),
            ),
            "qa",
            "agent",
            "command",
        ),
        (
            replace(
                _replied_records(),
                receipts=(
                    _observation("pin"),
                    _intent(),
                    _draft(),
                    {
                        "record_type": "qa",
                        "result": "skipped",
                        "codes": [],
                        "note": "Not required.",
                    },
                ),
            ),
            "approve",
            "ved",
            "command",
        ),
    ),
)
def test_evaluate_derives_executable_or_handoff_next_action(
    records: IssueRecords,
    expected_route: str,
    expected_actor: str,
    expected_kind: str,
) -> None:
    result = evaluate(records, (_item(),), _config(), NOW)

    assert result.next is not None
    assert result.next.actor == expected_actor
    assert result.next.kind == expected_kind
    if result.next.kind == "command":
        assert expected_route in result.next.argv
    elif result.next.handoff is not None:
        assert expected_route in str(result.next.handoff.values())


def test_evaluate_plans_first_placement_and_replies_as_next_actions() -> None:
    planned = IssueRecords(
        issue=1,
        plan={"slots": {"featured": ("itm-one",)}},
    )
    packet_out = IssueRecords(
        issue=1,
        plan={"slots": {"featured": ("itm-one",)}},
        packets=(
            {
                "schema_version": "3.0",
                "packet_id": "packet-1",
                "item_id": "itm-one",
                "item_revision": 1,
                "digest": SHA,
            },
        ),
    )

    planned_next = evaluate(planned, (), _config(), NOW).next
    packet_next = evaluate(packet_out, (_item(),), _config(), NOW).next

    assert planned_next is not None and planned_next.argv[3:4] == ("place",)
    assert packet_next is not None and packet_next.handoff is not None
    assert packet_next.handoff["type"] == "reply_search"


def test_evaluate_rejects_intent_identity_different_from_pin() -> None:
    pin_read = {
        "purpose": "pin",
        "pin_epoch": 1,
        "signed_in": {"login": "ACME\\someone-else"},
    }
    records = IssueRecords(
        issue=1,
        reads=(pin_read,),
        receipts=(_observation("pin"), _intent()),
    )

    result = evaluate(records, (), _config(), NOW)

    assert "SAVE NOT READY: intent login does not match the pinned login" in result.blockers


def test_evaluate_rejects_old_epoch_pin_failures_without_reusing_new_epoch() -> None:
    records = IssueRecords(
        issue=1,
        receipts=(
            _observation("pin"),
            _observation(
                "pin",
                pin_epoch=2,
                result="mismatch",
                reasons=["UNRECORDED CHANGE"],
            ),
        ),
    )

    result = evaluate(records, (), _config(), NOW)

    assert result.position["pin_epoch"] == 2
    assert result.position["page"] == "unpinned"
    assert any(
        blocker.startswith("PIN REFUSED: UNRECORDED CHANGE:")
        for blocker in result.blockers
    )


def test_evaluate_names_checked_out_page_refusal() -> None:
    records = IssueRecords(
        issue=1,
        receipts=(
            _observation(
                "pin",
                result="mismatch",
                reasons=["PAGE CHECKED OUT"],
            ),
        ),
    )

    result = evaluate(records, (), _config(), NOW)

    assert "PIN REFUSED: PAGE CHECKED OUT: discard check-out in SharePoint, then re-pin" in result.blockers


def test_evaluate_reports_unclassified_pin_refusal_and_naive_publish() -> None:
    records = IssueRecords(
        issue=1,
        receipts=(
            _observation(
                "pin",
                result="mismatch",
                reasons=["provider rejected"],
            ),
            _observation("publish", observed_at="2026-12-12T10:00:00"),
        ),
        releases=(_release(),),
    )

    result = evaluate(records, (), _config(), NOW)

    assert "PIN REFUSED: provider rejected" in result.blockers
    assert "SEND NOT READY: record a matching publish observation" in result.blockers


@pytest.mark.parametrize(
    ("outcome", "position", "prefix"),
    (
        ("mismatch", "draft_failed", "RELEASE NOT READY:"),
        ("failed", "save_issued", "RELEASE NOT READY:"),
    ),
)
def test_evaluate_refuses_failed_draft_record(
    outcome: str,
    position: str,
    prefix: str,
) -> None:
    records = IssueRecords(
        issue=1,
        receipts=(
            _observation("pin"),
            _intent(),
            _draft(outcome=outcome, projection_match=False),
        ),
    )

    result = evaluate(records, (), _config(), NOW)

    assert result.position["release"] == position
    assert any(blocker.startswith(prefix) for blocker in result.blockers)


def test_evaluate_advances_release_check_publish_and_pending_send_in_order() -> None:
    base = (
        _observation("pin"),
        _intent(),
        _draft(),
    )
    released = IssueRecords(issue=1, receipts=base, releases=(_release(),))
    checked = IssueRecords(
        issue=1,
        receipts=base + (
            _observation("check", observed_at="2026-12-12T10:10:00Z"),
        ),
        releases=(_release(),),
    )
    publish = IssueRecords(
        issue=1,
        receipts=checked.receipts
        + (
            _observation("publish", observed_at="2026-12-12T10:20:00Z"),
        ),
        releases=(_release(),),
    )
    pending = IssueRecords(
        issue=1,
        receipts=publish.receipts
        + (
            {
                "schema_version": "3.0",
                "record_type": "send_attempt",
                "attempt_id": "attempt-1",
                "kind": "issue",
                "arev": 1,
                "observation_id": "read-publish",
                "distribution": "readers@example.test",
                "status": "pending",
                "resolved_at": None,
            },
        ),
        releases=(_release(),),
    )

    assert evaluate(released, (), _config(), NOW).position["release"] == "released"
    assert evaluate(checked, (), _config(), NOW).position["release"] == "ready_to_publish"
    assert evaluate(publish, (), _config(), NOW).position["release"] == "published"
    assert evaluate(pending, (), _config(), NOW).position["release"] == "send_pending"
    pending_result = evaluate(pending, (), _config(), NOW)
    assert pending_result.next is not None
    assert pending_result.next.argv[2] == "send"


@pytest.mark.parametrize(
    ("receipts", "metrics", "expected_position", "expected_route"),
    (
        (
            (
                _observation("pin"),
                _intent(),
                _draft(),
                _observation("check"),
                _observation("publish"),
                {
                    "record_type": "send_attempt",
                    "attempt_id": "attempt-1",
                    "kind": "issue",
                    "arev": 1,
                    "observation_id": "read-publish",
                    "distribution": "readers@example.test",
                    "status": "sent",
                    "resolved_at": "2026-12-12T11:00:00Z",
                },
            ),
            (),
            "sent",
            "read",
        ),
        (
            (
                _observation("pin"),
                _intent(),
                _draft(),
                _observation("check"),
                _observation("publish"),
                {
                    "record_type": "send_attempt",
                    "attempt_id": "attempt-1",
                    "kind": "issue",
                    "arev": 1,
                    "observation_id": "read-publish",
                    "distribution": "readers@example.test",
                    "status": "sent",
                    "resolved_at": "2026-12-12T11:00:00Z",
                },
            ),
            ({"views": 1},),
            "measured",
            "",
        ),
    ),
)
def test_evaluate_tracks_sent_and_measured_release(
    receipts: tuple[dict[str, object], ...],
    metrics: tuple[dict[str, object], ...],
    expected_position: str,
    expected_route: str,
) -> None:
    records = IssueRecords(
        issue=1,
        plan=_replied_records().plan,
        packets=_replied_records().packets,
        replies=_replied_records().replies,
        reply_excerpts=_replied_records().reply_excerpts,
        receipts=receipts,
        releases=(_release(),),
        metrics=metrics,
    )

    result = evaluate(records, (_item(),), _config(), NOW)

    assert result.position["release"] == expected_position
    if expected_route:
        assert result.next is not None and expected_route in result.next.argv
    else:
        assert result.next is None


@pytest.mark.parametrize(
    ("receipts", "expected_route", "expected_kind"),
    (
        (
            (
                _observation("pin"),
                _intent(),
                _draft(),
            ),
            "qa",
            "command",
        ),
        (
            (
                _observation("pin"),
                _intent(),
                _draft(),
                _observation("check"),
            ),
            "ui_action",
            "handoff",
        ),
        (
            (
                _observation("pin"),
                _intent(),
                _draft(),
                _observation("check"),
                _observation("publish"),
            ),
            "send",
            "command",
        ),
    ),
)
def test_evaluate_derives_post_draft_and_publish_actions(
    receipts: tuple[dict[str, object], ...],
    expected_route: str,
    expected_kind: str,
) -> None:
    release = () if len(receipts) == 3 else (_release(),)
    ready = replace(
        _replied_records(),
        receipts=receipts,
        releases=release,
    )

    result = evaluate(ready, (_item(),), _config(), NOW)

    assert result.next is not None
    assert result.next.kind == expected_kind
    if expected_kind == "command":
        assert expected_route in result.next.argv
    else:
        assert result.next.handoff is not None
        assert result.next.handoff["type"] == expected_route


def test_evaluate_blocks_stale_publish_for_send() -> None:
    records = IssueRecords(
        issue=1,
        receipts=(
            _observation("pin"),
            _intent(),
            _draft(),
            _observation("check"),
            _observation(
                "publish",
                observed_at="2026-12-12T09:30:00Z",
            ),
        ),
        releases=(_release(),),
    )

    result = evaluate(records, (), _config(), NOW)

    assert result.position["release"] == "published"
    assert any(blocker.startswith("SEND NOT READY:") for blocker in result.blockers)
    assert result.next is not None
    assert result.next.argv[2] == "read"
    assert "publish" in result.next.argv


@pytest.mark.parametrize(
    "observed_at",
    (
        "2026-12-12T08:59:59Z",
        "2026-12-12T12:00:01Z",
    ),
)
def test_evaluate_prioritizes_publish_read_for_stale_or_future_observation(
    observed_at: str,
) -> None:
    records = IssueRecords(
        issue=1,
        receipts=(
            _observation("pin"),
            _intent(),
            _draft(),
            _observation("check"),
            _observation("publish", observed_at=observed_at),
        ),
        releases=(_release(),),
    )

    result = evaluate(records, (), _config(), NOW)

    assert result.next is not None
    assert result.next.argv[2] == "read"
    assert result.next.argv[result.next.argv.index("--purpose") + 1] == "publish"


def test_evaluate_never_falls_back_from_withdrawn_latest_release() -> None:
    records = IssueRecords(
        issue=1,
        releases=(
            _release(arev=1),
            _release(arev=2, state="withdrawn"),
        ),
    )

    result = evaluate(records, (), _config(), NOW)

    assert result.position["side"] == "withdrawn"
    assert result.position["release"] == "none"
    assert result.blockers == ("NOTHING TO WITHDRAW",)


def test_evaluate_does_not_reuse_release_from_an_older_epoch() -> None:
    records = IssueRecords(
        issue=1,
        receipts=(_observation("pin", pin_epoch=2),),
        releases=(_release(pin_epoch=1),),
    )

    result = evaluate(records, (), _config(), NOW)

    assert result.position["pin_epoch"] == 2
    assert result.position["page"] == "pinned"
    assert result.position["release"] == "none"


def test_load_issue_rejects_release_without_valid_pin_epoch(
    tmp_path: Path,
) -> None:
    root = tmp_path / "acme"
    archive = (
        root
        / "magazine"
        / "archive"
        / "wins"
        / "issue_001"
        / "arev_1"
    )
    archive.mkdir(parents=True)
    (archive / "manifest.json").write_text(
        json.dumps({"schema_version": "3.0", "archive_digest": SHA}),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="pin_epoch"):
        load_issue(root, "wins", 1)


@pytest.mark.parametrize(
    "signed_in",
    (
        {},
        {"id": "", "login": "acme\\ved", "email": "ved@example.test"},
        {"id": "1", "login": "", "email": "ved@example.test"},
        {"id": "1", "login": "acme\\ved", "email": ""},
    ),
)
def test_load_issue_rejects_malformed_read_identity(
    tmp_path: Path,
    signed_in: object,
) -> None:
    root = tmp_path / "acme"
    read_root = (
        root
        / "magazine"
        / "editions"
        / "wins"
        / "issues"
        / "issue_001"
        / "browser"
        / "read-pin"
    )
    read_root.mkdir(parents=True)
    summary = {
        "schema_version": "3.0",
        "read_id": "read-pin",
        "purpose": "pin",
        "pin_epoch": 1,
        "observed_at": "2026-12-12T10:00:00Z",
        "runner": "agent",
        "calls": [],
        "page": {},
        "version": "1.0",
        "versions": ["1.0"],
        "latest_published_version": "1.0",
        "published_at": "2026-12-12T09:00:00Z",
        "promoted_state": 2,
        "moderation": "approved",
        "checkout_user_id": None,
        "signed_in": signed_in,
        "hashes": {"canvas": SHA},
        "summary_digest": SHA,
    }
    (read_root / "summary.json").write_text(json.dumps(summary), encoding="utf-8")

    with pytest.raises(ValueError, match="signed_in"):
        load_issue(root, "wins", 1)


def test_evaluate_does_not_offer_old_epoch_intent_script_after_repin() -> None:
    records = IssueRecords(
        issue=1,
        receipts=(
            _intent(pin_epoch=1),
            _observation("pin", pin_epoch=2),
        ),
    )

    result = evaluate(records, (), _config(), NOW)

    assert result.position["pin_epoch"] == 2
    assert result.position["page"] == "pinned"
    assert result.next is not None
    assert result.next.kind == "handoff"
    assert result.next.handoff is not None
    assert result.next.handoff["type"] == "external_input"
    assert any("unreconciled" in blocker for blocker in result.blockers)


def test_manual_issue_moves_directly_from_pin_to_measured() -> None:
    records = IssueRecords(
        issue=1,
        plan={"publication": "manual"},
        receipts=(_observation("pin"),),
        metrics=(
            {
                "schema_version": "3.0",
                "read_id": "metrics-1",
                "observed_at": "2026-12-12T11:00:00Z",
                "lifetime": True,
                "views": 10,
                "unique_viewers": 4,
                "complete": True,
            },
        ),
    )

    result = evaluate(records, (), _config(), NOW)

    assert result.position["release"] == "measured"


def test_manual_issue_pinned_without_metrics_nexts_to_metrics_read() -> None:
    records = IssueRecords(
        issue=1,
        plan={"publication": "manual"},
        receipts=(_observation("pin"),),
    )

    result = evaluate(records, (), _config(), NOW)

    assert result.position["release"] == "none"
    assert result.next is not None
    assert result.next.argv[2] == "read"
    assert result.next.argv[result.next.argv.index("--purpose") + 1] == "metrics"


@pytest.mark.parametrize(
    ("command", "message"),
    (
        (
            confirm_command,
            "REMOVED: use approve --stage release",
        ),
        (
            attest_command,
            "REMOVED: replies are recorded with replies add and confirmed in approve --stage save",
        ),
    ),
)
def test_removed_commands_have_exact_exit_refusal(
    command: object,
    message: str,
) -> None:
    with pytest.raises(typer.BadParameter) as exc:
        command("acme", "wins", 1) if command is confirm_command else command("acme", "wins")

    assert str(exc.value) == message


def _handler_root(tmp_path: Path) -> tuple[Path, Path]:
    programs_root = tmp_path / "programs"
    program_root = programs_root / "acme"
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "wins"
        / "issues"
        / "issue_001"
    )
    issue_root.mkdir(parents=True)
    (issue_root.parent.parent / "edition.yaml").write_text(
        "schema_version: '1.0'\n",
        encoding="utf-8",
    )
    return programs_root, issue_root


def _handler_config(monkeypatch: pytest.MonkeyPatch) -> None:
    config = SimpleNamespace(
        program_id="acme",
        edition_id="wins",
        audiences=(),
    )
    monkeypatch.setattr(magazine_lifecycle, "load_edition", lambda *_args: config)


def _pending_attempt(**changes: object) -> dict[str, object]:
    row: dict[str, object] = {
        "schema_version": "3.0",
        "record_type": "send_attempt",
        "attempt_id": "attempt-1",
        "kind": "issue",
        "arev": 1,
        "observation_id": "read-publish",
        "distribution": "readers@example.test",
        "status": "pending",
        "resolved_at": None,
    }
    row.update(changes)
    return row


def test_close_save_intent_is_idempotent_and_refuses_without_open_intent(
    tmp_path: Path,
) -> None:
    path = tmp_path / "receipts.jsonl"
    _write_jsonl(path, [_intent()])

    first = close_save_intent(
        path,
        "intent-1",
        outcome="abandoned",
        reason="Lost download.",
        closed_at=NOW,
    )
    before = path.read_bytes()
    second = close_save_intent(
        path,
        "intent-1",
        outcome="abandoned",
        reason="Lost download.",
        closed_at=NOW,
    )

    assert first == second
    assert path.read_bytes() == before
    with pytest.raises(ValueError, match="NO OPEN SAVE"):
        close_save_intent(
            path,
            "missing",
            outcome="abandoned",
            reason="No intent.",
            closed_at=NOW,
        )


def test_append_and_resolve_send_attempt_are_idempotent_and_refuse_unknown(
    tmp_path: Path,
) -> None:
    path = tmp_path / "receipts.jsonl"
    pending = _pending_attempt()

    assert append_send_attempt(path, pending)
    before = path.read_bytes()
    assert not append_send_attempt(path, pending)
    assert path.read_bytes() == before
    assert resolve_send_attempt(
        path,
        "attempt-1",
        status="sent",
        resolved_at=NOW,
    )
    assert resolve_send_attempt(
        path,
        "attempt-1",
        status="sent",
        resolved_at=NOW,
    ) is False
    with pytest.raises(ValueError, match="sent or failed"):
        resolve_send_attempt(
            path,
            "attempt-2",
            status="unknown",
            resolved_at=NOW,
        )


def test_abandon_save_handler_closes_intent_and_deletes_only_its_script(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_jsonl(issue_root / "receipts.jsonl", [_intent()])
    scripts = issue_root / "scripts"
    scripts.mkdir()
    own = scripts / "save-intent-1.js"
    other = scripts / "save-other.js"
    own.write_text("save", encoding="utf-8")
    other.write_text("other", encoding="utf-8")

    result = magazine_lifecycle.approve_command(
        "acme",
        "wins",
        1,
        abandon_save=True,
        reason="Lost download.",
        programs_root=programs_root,
        is_tty=lambda: True,
        prompt=lambda _question: "yes",
        now=lambda: NOW,
    )

    assert result is not None and result["outcome"] == "abandoned"
    assert not own.exists()
    assert other.exists()
    loaded = load_issue(programs_root / "acme", "wins", 1)
    assert loaded.receipts[-1]["outcome"] == "abandoned"


def test_abandon_save_handler_has_exact_no_open_save_refusal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, _issue_root = _handler_root(tmp_path)

    with pytest.raises(ValueError, match="^NO OPEN SAVE$"):
        magazine_lifecycle.approve_command(
            "acme",
            "wins",
            1,
            abandon_save=True,
            reason="Lost download.",
            programs_root=programs_root,
            is_tty=lambda: True,
            prompt=lambda _question: "yes",
            now=lambda: NOW,
        )


def _write_release(
    issue_root: Path,
    *,
    pin_epoch: int = 1,
    arev: int = 1,
) -> Path:
    archive = (
        issue_root.parent.parent.parent.parent
        / "archive"
        / "wins"
        / "issue_001"
        / f"arev_{arev}"
    )
    archive.mkdir(parents=True)
    (archive / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "archive_digest": SHA,
                "binding": {
                    "pin_epoch": pin_epoch,
                    "audience_id": "readers",
                },
            }
        ),
        encoding="utf-8",
    )
    return archive


def test_send_handler_resolves_pending_attempt_before_fresh_checks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_jsonl(issue_root / "receipts.jsonl", [_pending_attempt()])

    result = magazine_lifecycle.send_command(
        "acme",
        "wins",
        1,
        programs_root=programs_root,
        is_tty=lambda: True,
        prompt=lambda _question: "sent",
        now=lambda: NOW,
    )

    assert result["status"] == "sent"
    assert load_issue(programs_root / "acme", "wins", 1).receipts[-1]["status"] == "sent"


def test_send_handler_refuses_unknown_pending_outcome(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_jsonl(issue_root / "receipts.jsonl", [_pending_attempt()])

    with pytest.raises(ValueError, match="SEND NOT READY: outcome must be sent or failed"):
        magazine_lifecycle.send_command(
            "acme",
            "wins",
            1,
            programs_root=programs_root,
            is_tty=lambda: True,
            prompt=lambda _question: "unknown",
            now=lambda: NOW,
        )


def test_interrupted_send_is_resolved_on_restart(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root)
    _write_jsonl(
        issue_root / "receipts.jsonl",
        [
            _observation("pin"),
            _observation("check"),
            _observation("publish", read_id="read-publish"),
        ],
    )
    config = SimpleNamespace(
        program_id="acme",
        edition_id="wins",
        audiences=(
            SimpleNamespace(
                id="readers",
                description="Readers",
                distribution_list="readers@example.test",
            ),
        ),
    )
    monkeypatch.setattr(magazine_lifecycle, "load_edition", lambda *_args: config)
    monkeypatch.setattr(
        magazine_lifecycle,
        "typer",
        SimpleNamespace(echo=lambda _text: None),
    )
    answers = iter(("1", "yes", "yes"))

    def interrupted(_question: str) -> str:
        try:
            return next(answers)
        except StopIteration:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        magazine_lifecycle.send_command(
            "acme",
            "wins",
            1,
            programs_root=programs_root,
            is_tty=lambda: True,
            prompt=interrupted,
            now=lambda: NOW,
        )

    result = magazine_lifecycle.send_command(
        "acme",
        "wins",
        1,
        programs_root=programs_root,
        is_tty=lambda: True,
        prompt=lambda _question: "sent",
        now=lambda: NOW,
    )

    assert result["status"] == "sent"
    assert [
        row["status"]
        for row in load_issue(programs_root / "acme", "wins", 1).receipts
        if row.get("record_type") == "send_attempt"
    ] == ["pending", "sent"]


def test_send_handler_requires_fresh_matching_publish(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root)
    _write_jsonl(
        issue_root / "receipts.jsonl",
        [
            _observation("pin"),
            _observation(
                "publish",
                read_id="read-publish",
                observed_at="2026-12-12T09:59:59Z",
            ),
        ],
    )
    monkeypatch.setattr(
        magazine_lifecycle,
        "load_edition",
        lambda *_args: SimpleNamespace(
            audiences=(
                SimpleNamespace(
                    id="readers",
                    description="Readers",
                    distribution_list="readers@example.test",
                ),
            ),
        ),
    )

    with pytest.raises(ValueError, match="SEND NOT READY:"):
        magazine_lifecycle.send_command(
            "acme",
            "wins",
            1,
            programs_root=programs_root,
            is_tty=lambda: True,
            prompt=lambda _question: "yes",
            now=lambda: NOW,
        )


def test_write_release_tombstone_is_v3_and_idempotent(tmp_path: Path) -> None:
    revision = tmp_path / "arev_1"
    revision.mkdir()
    (revision / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "archive_digest": SHA,
                "binding": {"pin_epoch": 1},
            }
        ),
        encoding="utf-8",
    )

    tombstone = write_release_tombstone(
        revision,
        reason="Correction.",
        withdrawn_at=NOW,
        recorded={"principal": "acme\\ved"},
    )
    before = (revision / "tombstone.json").read_bytes()
    again = write_release_tombstone(
        revision,
        reason="Correction.",
        withdrawn_at=NOW,
        recorded={"principal": "acme\\ved"},
    )

    assert tombstone == again
    assert (revision / "tombstone.json").read_bytes() == before
    assert tombstone["schema_version"] == "3.0"


def test_withdraw_handler_gates_latest_release_and_writes_v3_tombstone(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root, arev=1)
    latest = _write_release(issue_root, arev=2)
    _write_jsonl(issue_root / "receipts.jsonl", [_observation("pin")])
    monkeypatch.setattr(
        magazine_lifecycle,
        "_operator",
        lambda *_args: {"principal": "acme\\ved"},
    )

    with pytest.raises(ValueError, match="NOTHING TO WITHDRAW: latest release"):
        magazine_lifecycle.withdraw_command(
            "acme",
            "wins",
            1,
            1,
            "Correction.",
            programs_root=programs_root,
            is_tty=lambda: True,
            prompt=lambda _question: "yes",
            now=lambda: NOW,
        )

    result = magazine_lifecycle.withdraw_command(
        "acme",
        "wins",
        1,
        2,
        "Correction.",
        programs_root=programs_root,
        is_tty=lambda: True,
        prompt=lambda _question: "yes",
        now=lambda: NOW,
    )

    assert result["arev"] == 2
    tombstone = json.loads(
        (latest / "tombstone.json").read_text(encoding="utf-8")
    )
    assert tombstone["schema_version"] == "3.0"


def test_every_state_changing_handler_evaluates_lifecycle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.magazine.lifecycle import Lifecycle

    programs_root, issue_root = _handler_root(tmp_path)
    config = SimpleNamespace(
        program_id="acme",
        edition_id="wins",
        audiences=(),
    )
    calls: list[str] = []
    results = iter(
        (
            Lifecycle({"release": "save_issued", "page": "pinned"}),
            Lifecycle({"release": "none", "page": "pinned", "content": "replied"}),
            Lifecycle({"release": "draft_verified"}),
            Lifecycle({"release": "send_pending"}),
            Lifecycle(
                {"release": "released", "side": "active"},
            ),
        )
    )

    monkeypatch.setattr(magazine_lifecycle, "load_edition", lambda *_args: config)
    monkeypatch.setattr(
        magazine_lifecycle.lifecycle,
        "evaluate",
        lambda *_args, **_kwargs: calls.append("evaluate") or next(results),
    )
    monkeypatch.setattr(
        "src.core.magazine.approval.approve_save",
        lambda *_args, **_kwargs: {"stage": "save"},
    )
    monkeypatch.setattr(
        "src.core.magazine.approval.approve_release",
        lambda *_args, **_kwargs: {"stage": "release"},
    )

    _write_jsonl(issue_root / "receipts.jsonl", [_intent()])
    magazine_lifecycle.approve_command(
        "acme", "wins", 1,
        abandon_save=True,
        reason="Lost download.",
        programs_root=programs_root,
        is_tty=lambda: True,
        prompt=lambda _question: "yes",
        now=lambda: NOW,
    )
    assert calls == ["evaluate"]

    (issue_root / "receipts.jsonl").unlink()
    magazine_lifecycle.approve_command(
        "acme", "wins", 1, stage="save",
        programs_root=programs_root,
        is_tty=lambda: True,
        prompt=lambda _question: "yes",
        now=lambda: NOW,
    )
    magazine_lifecycle.approve_command(
        "acme", "wins", 1, stage="release",
        programs_root=programs_root,
        is_tty=lambda: True,
        prompt=lambda _question: "yes",
        now=lambda: NOW,
    )
    _write_jsonl(issue_root / "receipts.jsonl", [_pending_attempt()])
    magazine_lifecycle.send_command(
        "acme", "wins", 1,
        programs_root=programs_root,
        is_tty=lambda: True,
        prompt=lambda _question: "sent",
        now=lambda: NOW,
    )
    _write_release(issue_root)
    _write_jsonl(issue_root / "receipts.jsonl", [_observation("pin")])
    monkeypatch.setattr(
        magazine_lifecycle,
        "_operator",
        lambda *_args: {"principal": "acme\\ved"},
    )
    magazine_lifecycle.withdraw_command(
        "acme", "wins", 1, 1, "Correction.",
        programs_root=programs_root,
        is_tty=lambda: True,
        prompt=lambda _question: "yes",
        now=lambda: NOW,
    )

    assert calls == ["evaluate"] * 5
