from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from pathlib import Path
from types import SimpleNamespace

import click
import pytest
import typer
import yaml
from typer.testing import CliRunner

from cli import app
from src.commands import magazine_lifecycle
from src.commands.magazine_intake import write_intake_status_script
from src.commands.magazine_lifecycle import attest_command, confirm_command
from src.core.magazine import status as magazine_status
from src.core.magazine.intake import (
    decide_intake_rows,
    import_intake_read,
    import_intake_status_result,
)
from src.core.magazine.lifecycle import evaluate, evaluate_edition
from src.core.magazine.records import (
    EditionRecords,
    active_release,
    append_send_attempt,
    close_save_intent,
    load_edition,
    load_issue,
    receipt_matches_release,
    resolve_send_attempt,
    write_release_tombstone,
)
from src.core.magazine.records import (
    LoadedIssueRecords as IssueRecords,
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
    if kind == "publish":
        row.update(
            page_layout_type="Article",
            page={"page_url": "https://acme.invalid/published"},
        )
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


def test_load_issue_reads_schema_v3_qa_records_only_from_receipts(
    tmp_path: Path,
) -> None:
    root = tmp_path / "acme"
    issue = root / "magazine" / "editions" / "wins" / "issues" / "issue_001"
    qa = {
        "schema_version": "3.0",
        "record_type": "qa",
        "observed_at": "2026-12-12T18:00:00+00:00",
        "draft_observation_id": "draft-1",
        "render_digest": SHA,
        "pin_epoch": 1,
        "result": "skipped",
        "codes": [],
        "note": "Not required.",
    }
    _write_jsonl(issue / "receipts.jsonl", [qa])

    assert load_issue(root, "wins", 1).qa == (qa,)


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
        (
            "receipts.jsonl",
            {
                **_draft(),
                "checked_out": True,
            },
        ),
        (
            "receipts.jsonl",
            {
                "schema_version": "3.0",
                "record_type": "ved_minutes",
                "step": "send",
                "elapsed_seconds": 60,
                "recorded_at": "2026-12-12T12:00:00",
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


def test_load_edition_round_trips_ain_writer_intake_receipts(
    tmp_path: Path,
) -> None:
    root = tmp_path / "acme"
    list_id = "11111111-1111-1111-1111-111111111111"
    intake_root = root / "magazine" / "intake" / list_id
    signed_in = {
        "id": "operator",
        "login": "operator@example.invalid",
        "email": "operator@example.invalid",
    }
    submission = {
        "Title": "Submission 1",
        "Owner": "owner@example.invalid",
        "Team": "One",
        "Kind": "story",
        "Problem": "Problem",
        "What changed": "Change",
        "Before and after": "After",
        "Evidence": "Evidence",
        "Try it": "Try it",
        "Restricted content": "no",
    }
    fingerprint = hashlib.sha256(
        json.dumps(
            submission,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    index = {
        "schema_version": "3.0",
        "read_id": "index-1",
        "purpose": "intake-index",
        "observed_at": "2026-12-12T10:00:00Z",
        "list_id": list_id,
        "complete": True,
        "count": 1,
        "signed_in": signed_in,
        "rows": [
            {
                "id": "1",
                "etag": '"1"',
                "modified": "2026-12-12T09:00:00Z",
                "content_sha256": fingerprint,
            }
        ],
    }
    content = {
        "schema_version": "3.0",
        "read_id": "content-1",
        "purpose": "intake-content",
        "observed_at": "2026-12-12T10:00:00Z",
        "list_id": list_id,
        "rows": [
            {
                "id": "1",
                "etag": '"1"',
                "content": submission,
                "content_sha256": fingerprint,
                "status": "New",
                "status_note": "",
                "issue": "",
            }
        ],
    }
    import_intake_read(intake_root, index)
    import_intake_read(intake_root, content)
    content_read = (
        intake_root / "reads" / "content-1" / "summary.json"
    )
    content_read.parent.mkdir(parents=True)
    content_read.write_text(json.dumps(content), encoding="utf-8")
    status_rows = decide_intake_rows(
        intake_root,
        (
            {
                "id": "1",
                "decision": "Accepted",
                "note": "Accepted.",
            },
        ),
        login={"login": "operator@example.invalid"},
        decided_at=NOW,
    )
    script = write_intake_status_script(
        intake_root,
        config={
            "site": "https://acme.invalid",
            "list_id": list_id,
            "columns": {
                "status": "Status",
                "status_note": "Status note",
                "issue": "Issue",
            },
        },
        rows=status_rows,
        intent_id="status-1",
        login="operator@example.invalid",
        os_principal=r"ACME\ved",
    )
    assert script.is_file()
    intent = next(
        row
        for row in reversed(
            [
                json.loads(line)
                for line in (
                    intake_root / "receipts.jsonl"
                ).read_text(encoding="utf-8").splitlines()
            ]
        )
        if row.get("record_type") == "intent"
    )
    import_intake_status_result(
        intake_root,
        {
            "schema_version": "3.0",
            "intent_id": "status-1",
            "payload_fingerprint": intent["payload_fingerprint"],
            "rows": [
                {
                    "id": "1",
                    "etag": '"1"',
                    "outcome": "closed",
                    "code": 204,
                }
            ],
        },
    )

    records = load_edition(root, "wins")

    assert [row["record_type"] for row in records.receipts] == [
        "intake_read",
        "intake_read",
        "intake_decision",
        "intent",
        "intake_status_result",
    ]
    assert {str(row["read_id"]) for row in records.reads} == {
        "index-1",
        "content-1",
    }
    assert all("pin_epoch" not in row for row in records.reads)
    assert records.decisions[0]["item_id"] == "1"
    assert evaluate_edition(records, _config(), NOW).next is None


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

    with pytest.raises(ValueError, match="intake summary purpose"):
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
        "checked_out": False,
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


def test_load_issue_accepts_metrics_summary_without_signed_in(
    tmp_path: Path,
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
        / "read-metrics"
    )
    read_root.mkdir(parents=True)
    (read_root / "summary.json").write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "read_id": "read-metrics",
                "purpose": "metrics",
                "pin_epoch": 1,
                "observed_at": "2026-12-12T10:00:00Z",
                "runner": "agent",
                "calls": [],
                "page": {},
                "lifetime": None,
                "daily": None,
                "window_aggregates": None,
                "summary_digest": SHA,
            }
        ),
        encoding="utf-8",
    )

    records = load_issue(root, "wins", 1)

    assert records.reads[0]["purpose"] == "metrics"
    assert "signed_in" not in records.reads[0]


@pytest.mark.parametrize(
    "receipt",
    (
        {
            "schema_version": "3.0",
            "record_type": "qa",
            "observed_at": "2026-12-12T18:00:00+00:00",
            "draft_observation_id": "draft-1",
            "render_digest": SHA,
            "pin_epoch": 1,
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
                "checked_out": False,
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


def test_load_issue_accepts_legacy_v3_sitepage_state_without_checkout_fields(
    tmp_path: Path,
) -> None:
    root = tmp_path / "acme"
    issue_root = (
        root
        / "magazine"
        / "editions"
        / "wins"
        / "issues"
        / "issue_001"
    )
    issue_root.mkdir(parents=True)
    (issue_root / "receipts.jsonl").write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "record_type": "observation",
                "kind": "draft",
                "intent_id": "legacy-intent",
                "pin_epoch": 1,
                "observed_at": "2026-12-12T10:00:00Z",
                "outcome": "match",
                "version": "1.1",
                "field_hashes": {"layout": SHA},
                "projection_match": True,
                "download_sha256": SHA,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    read_root = issue_root / "browser" / "read-legacy"
    read_root.mkdir(parents=True)
    summary = {
        "schema_version": "3.0",
        "read_id": "read-legacy",
        "purpose": "check",
        "pin_epoch": 1,
        "observed_at": "2026-12-12T10:01:00Z",
        "runner": "agent",
        "calls": [],
        "page": {},
        "version": "1.1",
        "versions": ["1.1"],
        "latest_published_version": "1.0",
        "published_at": "2026-12-12T09:00:00Z",
        "promoted_state": 2,
        "moderation": "approved",
        "checkout_user_id": None,
        "signed_in": {
            "id": "1",
            "login": "acme\\ved",
            "email": "ved@example.test",
        },
        "hashes": {"layout": SHA},
        "summary_digest": SHA,
    }
    (read_root / "summary.json").write_text(json.dumps(summary), encoding="utf-8")

    loaded = load_issue(root, "wins", 1)

    assert loaded.receipts[0]["outcome"] == "match"
    assert loaded.reads == (summary,)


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


def test_evaluate_edition_imports_open_status_result_before_metrics() -> None:
    result = evaluate_edition(
        EditionRecords(
            reads=(
                {
                    "purpose": "intake-index",
                    "complete": True,
                    "rows": [{"id": "12", "content_sha256": SHA}],
                },
            ),
            decisions=(
                {
                    "item_id": "12",
                    "decided_fingerprint": SHA,
                },
            ),
            receipts=(
                {
                    "record_type": "intent",
                    "operation": "intake_status",
                    "intent_id": "intent-status-1",
                    "outcome": "open",
                },
            ),
        ),
        _config(),
        NOW,
    )

    assert result.position == {"intake": "vetted"}
    assert result.next is not None
    assert result.next.actor == "agent"
    assert "--status-result" in result.next.argv
    assert result.next.argv[-1] == "intent-status-1"


def test_lifecycle_next_actions_declare_every_argv_placeholder() -> None:
    actions = (
        evaluate(IssueRecords(), (), _config(), NOW).next,
        evaluate(
            IssueRecords(plan={"slots": {"section": ()}}),
            (),
            _config(),
            NOW,
        ).next,
        evaluate(
            IssueRecords(
                plan={
                    "slots": {"section": ("itm-one",)},
                },
            ),
            (_item(),),
            _config(),
            NOW,
        ).next,
    )

    for action in actions:
        assert action is not None
        placeholders = {
            token
            for argument in action.argv
            for token in re.findall(r"<([^<>]+)>", argument)
        }
        assert placeholders <= set(action.inputs)


def test_lifecycle_next_rejects_undeclared_argv_placeholder() -> None:
    with pytest.raises(
        ValueError,
        match="undeclared argv placeholder: date",
    ):
        magazine_lifecycle.lifecycle.LifecycleNext(
            actor="agent",
            kind="command",
            argv=("vertex", "magazine", "plan", "new", "--date", "<date>"),
            why="Create plan.",
        )


def test_lifecycle_actions_match_registered_magazine_cli_flags() -> None:
    records = IssueRecords(
        program_id="acme",
        edition_id="wins",
        issue=1,
        plan={"slots": {"section": ("itm-one",)}},
    )
    config = _config()
    base = {
        "records": records,
        "config": config,
        "position": {
            "side": "active",
            "page": "unpinned",
            "release": "none",
        },
        "selected": {"itm-one": object()},
        "open_intents": (),
        "old_intents": (),
        "abandoned": False,
        "pending_attempt": None,
        "latest_release": None,
        "content": "replied",
        "blockers": (),
        "check": None,
        "publish": None,
        "publish_stale": False,
    }

    cases = (
        {**base, "content": "none"},
        {**base, "content": "planned"},
        {**base, "content": "authoring"},
        base,
        {
            **base,
            "position": {
                **base["position"],
                "page": "pinned",
            },
        },
        {
            **base,
            "position": {
                **base["position"],
                "page": "pinned",
                "release": "draft_verified",
            },
        },
        {
            **base,
            "records": replace(
                records,
                receipts=({"record_type": "qa"},),
            ),
            "position": {
                **base["position"],
                "page": "pinned",
                "release": "draft_verified",
            },
        },
        {
            **base,
            "position": {
                **base["position"],
                "page": "pinned",
                "release": "released",
            },
        },
        {
            **base,
            "position": {
                **base["position"],
                "page": "pinned",
                "release": "published",
            },
        },
        {
            **base,
            "position": {
                **base["position"],
                "page": "pinned",
                "release": "sent",
            },
        },
    )
    edition_actions = (
        evaluate_edition(EditionRecords(), config, NOW).next,
        evaluate_edition(
            EditionRecords(
                reads=(
                    {
                        "purpose": "intake-index",
                        "complete": True,
                        "rows": [{"id": "1", "content_sha256": SHA}],
                    },
                ),
                decisions=(
                    {"item_id": "1", "decided_fingerprint": SHA},
                ),
                receipts=(
                    {
                        "record_type": "intent",
                        "operation": "intake_status",
                        "intent_id": "intent-1",
                        "outcome": "open",
                    },
                ),
            ),
            config,
            NOW,
        ).next,
    )
    actions = [
        *(magazine_lifecycle.lifecycle._next_issue_action(**case) for case in cases),
        *edition_actions,
    ]
    runner = CliRunner()
    for action in actions:
        if action is None or not action.argv:
            continue
        argv = [
            "fixture" if value.startswith("<") and value.endswith(">") else value
            for value in action.argv[1:]
        ]
        result = runner.invoke(app, [*argv, "--help"])
        assert result.exit_code == 0, (
            f"{' '.join(action.argv)}\n{result.output}"
        )


def test_evaluate_allows_new_save_after_intent_expiry() -> None:
    records = IssueRecords(issue=1, receipts=(_observation("pin"), _intent()))

    result = evaluate(
        records,
        (),
        _config(),
        NOW + timedelta(hours=3),
    )

    assert result.position["page"] == "pinned"
    assert result.position["release"] == "none"
    assert not any(blocker.startswith("SAVE NOT READY:") for blocker in result.blockers)


def test_evaluate_closes_intent_only_when_matching_draft_is_recorded() -> None:
    records = IssueRecords(
        issue=1,
        receipts=(_observation("pin"), _intent(), _draft()),
    )

    result = evaluate(records, (), _config(), NOW)

    assert result.position["release"] == "draft_verified"
    assert not any("open save intent" in blocker for blocker in result.blockers)


@pytest.mark.parametrize("outcome", ("failed", "fail", "no_change"))
def test_evaluate_allows_retry_after_failed_draft_observation(
    outcome: str,
) -> None:
    records = replace(
        _replied_records(),
        receipts=(
            _observation("pin"),
            _intent(),
            _draft(outcome=outcome, projection_match=False),
        ),
    )

    result = evaluate(records, (_item(),), _config(), NOW)

    assert result.position["release"] == "none"
    assert not any("save intent is open" in blocker for blocker in result.blockers)
    assert result.next is not None
    assert result.next.kind == "command"
    assert result.next.argv[-2:] == ("--stage", "save")


def test_evaluate_closes_abandoned_intent_before_repin() -> None:
    records = IssueRecords(
        issue=1,
        receipts=(
            _observation("pin"),
            _intent(),
            _draft(outcome="abandoned", projection_match=False),
        ),
    )

    result = evaluate(records, (_item(),), _config(), NOW)

    assert result.position["release"] == "none"
    assert not any("save intent is open" in blocker for blocker in result.blockers)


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
            "approve",
            "ved",
            "command",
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
                        "pin_epoch": 1,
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


def test_evaluate_routes_current_edit_reply_to_item_edit() -> None:
    records = IssueRecords(
        issue=1,
        program_id="acme",
        edition_id="wins",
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
        replies=(_reply(verdict="edit"),),
        reply_excerpts=(
            {
                "schema_version": "3.0",
                "reply_id": "reply-1",
                "text": "Revise this item.",
            },
        ),
    )

    action = evaluate(records, (_item(),), _config(), NOW).next

    assert action is not None
    assert action.actor == "agent"
    assert action.kind == "command"
    assert action.argv[1:4] == ("magazine", "item", "edit")
    assert tuple(action.argv)[-2:] == ("--expect-revision", "1")
    assert "--issue" not in action.argv
    assert "--item" in action.argv
    assert "itm-one" in action.argv
    assert "<file>" in action.argv
    assert "file" in action.inputs


def test_evaluate_routes_post_publish_content_change_to_repin() -> None:
    records = replace(
        _replied_records(),
        program_id="acme",
        edition_id="wins",
        receipts=(
            _observation("pin"),
            _observation("check"),
            _observation("publish"),
            {
                "schema_version": "3.0",
                "record_type": "send_attempt",
                "attempt_id": "send-1",
                "kind": "issue",
                "arev": 1,
                "observation_id": "read-publish",
                "distribution": {"recipients": 1},
                "status": "sent",
                "resolved_at": "2026-12-12T10:10:00Z",
            },
        ),
        releases=(_release(binding={"pin_epoch": 1}),),
    )

    action = evaluate(records, (_item(revision=2),), _config(), NOW).next

    assert action is not None
    assert action.actor == "agent"
    assert action.kind == "command"
    assert action.argv[2:3] == ("read",)
    purpose = action.argv.index("--purpose")
    assert action.argv[purpose + 1] == "pin"
    assert "<page_url>" in action.argv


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
        ("failed", "draft_failed", "RELEASE NOT READY:"),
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

    assert result.position["release"] == ("none" if outcome == "failed" else position)
    if outcome == "failed":
        assert not any(blocker.startswith(prefix) for blocker in result.blockers)
    else:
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
            ({"read_id": "read-metrics-current", "views": 1},),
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
        reads=(
            (
                {
                    "read_id": "read-metrics-current",
                    "purpose": "metrics",
                    "pin_epoch": 1,
                },
            )
            if metrics
            else ()
        ),
        metrics=metrics,
    )

    result = evaluate(records, (_item(),), _config(), NOW)

    assert result.position["release"] == expected_position
    if expected_route:
        assert result.next is not None and expected_route in result.next.argv
    else:
        assert result.next is None


def test_evaluate_requires_metrics_from_the_current_pin_epoch() -> None:
    records = IssueRecords(
        issue=1,
        plan=_replied_records().plan,
        packets=_replied_records().packets,
        replies=_replied_records().replies,
        reply_excerpts=_replied_records().reply_excerpts,
        receipts=(
            _observation("pin", pin_epoch=2),
            _intent(pin_epoch=2),
            _draft(pin_epoch=2),
            _observation("check", pin_epoch=2),
            _observation("publish", pin_epoch=2),
            {
                "record_type": "send_attempt",
                "attempt_id": "attempt-2",
                "kind": "issue",
                "arev": 2,
                "observation_id": "read-publish",
                "distribution": "readers@example.test",
                "status": "sent",
                "resolved_at": "2026-12-12T11:00:00Z",
            },
        ),
        releases=(_release(arev=2, binding={"pin_epoch": 2}),),
        reads=(
            {
                "read_id": "read-metrics-old",
                "purpose": "metrics",
                "pin_epoch": 1,
            },
        ),
        metrics=(
            {
                "read_id": "read-metrics-old",
                "metric": "views_daily",
            },
        ),
    )

    result = evaluate(records, (_item(),), _config(), NOW)

    assert result.position["release"] == "sent"
    assert result.next is not None
    assert "metrics" in result.next.argv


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


def test_evaluate_retries_withdrawn_release_after_content_correction() -> None:
    records = replace(
        _replied_records(),
        receipts=(_observation("pin"),),
        releases=(_release(arev=1, state="withdrawn"),),
    )

    result = evaluate(records, (_item(revision=2),), _config(), NOW)

    assert result.position["side"] == "withdrawn"
    assert result.position["content"] == "authoring"
    assert result.next is not None
    assert result.next.argv[2] == "read"
    assert result.next.argv[result.next.argv.index("--purpose") + 1] == "pin"


def test_evaluate_resumes_withdrawn_release_after_new_pin_epoch() -> None:
    records = replace(
        _replied_records(),
        receipts=(_observation("pin", pin_epoch=3),),
        releases=(
            _release(
                arev=1,
                state="withdrawn",
                binding={"pin_epoch": 2},
            ),
        ),
    )

    result = evaluate(records, (_item(),), _config(), NOW)

    assert result.position["side"] == "withdrawn"
    assert result.position["content"] == "replied"
    assert result.next is not None
    assert result.next.argv[2] == "approve"
    assert "--stage" in result.next.argv
    assert result.next.argv[-1] == "save"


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
        "checked_out": False,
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
        reads=(
            {
                "read_id": "metrics-1",
                "purpose": "metrics",
                "pin_epoch": 1,
            },
        ),
    )

    result = evaluate(records, (), _config(), NOW)

    assert result.position["release"] == "none"
    assert result.position["metrics"] == "measured"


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


def test_manual_issue_with_replies_and_current_metrics_never_offers_save() -> None:
    base = _replied_records()
    records = replace(base, plan={"publication": "manual", "slots": {"featured": ("itm-one",)}},
                      receipts=(_observation("pin"),),
                      reads=({"read_id": "metrics-1", "purpose": "metrics", "pin_epoch": 1},),
                      metrics=({"read_id": "metrics-1", "views": 1},))
    result = evaluate(records, {"itm-one": _item()}, _config(), NOW)
    assert result.position["release"] == "none"
    assert result.position["metrics"] == "measured"
    assert result.next is None
    stale = replace(records, reads=({"read_id": "metrics-1", "purpose": "metrics", "pin_epoch": 2},))
    result = evaluate(stale, {"itm-one": _item()}, _config(), NOW)
    assert result.next is not None and "--purpose" in result.next.argv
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


def test_record_mutation_apis_reject_invalid_and_conflicting_rows(
    tmp_path: Path,
) -> None:
    path = tmp_path / "receipts.jsonl"
    with pytest.raises(ValueError, match="closure outcome"):
        close_save_intent(
            path,
            "intent-1",
            outcome="unknown",
            reason="Reason.",
            closed_at=NOW,
        )
    with pytest.raises(ValueError, match="reason is required"):
        close_save_intent(
            path,
            "intent-1",
            outcome="abandoned",
            reason=" ",
            closed_at=NOW,
        )
    with pytest.raises(ValueError, match="must be pending"):
        append_send_attempt(path, _pending_attempt(status="sent"))
    _write_jsonl(path, [_pending_attempt()])
    with pytest.raises(ValueError, match="already bound"):
        append_send_attempt(
            path,
            _pending_attempt(distribution="other@example.test"),
        )
    with pytest.raises(ValueError, match="NO PENDING SEND"):
        resolve_send_attempt(
            path,
            "missing",
            status="sent",
            resolved_at=NOW,
        )
    resolve_send_attempt(
        path,
        "attempt-1",
        status="sent",
        resolved_at=NOW,
    )
    with pytest.raises(ValueError, match="resolved differently"):
        resolve_send_attempt(
            path,
            "attempt-1",
            status="failed",
            resolved_at=NOW,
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


def test_send_attempt_writer_preserves_optional_sent_time_and_old_records(tmp_path: Path) -> None:
    path = tmp_path / "receipts.jsonl"
    _write_jsonl(path, [_pending_attempt()])
    actual = NOW - timedelta(minutes=15)
    with pytest.raises(ValueError, match="Failed send cannot have a sent time"):
        resolve_send_attempt(path, "attempt-1", status="failed", resolved_at=NOW, sent_at=actual)
    assert resolve_send_attempt(path, "attempt-1", status="sent", resolved_at=NOW, sent_at=actual)
    assert not resolve_send_attempt(path, "attempt-1", status="sent", resolved_at=NOW, sent_at=actual)
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert rows[-1]["sent_at"] == "2026-12-12T11:45:00Z"
    assert rows[-1]["resolved_at"] == "2026-12-12T12:00:00Z"
    assert "sent_at" not in rows[0]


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
    assert [
        row
        for row in loaded.receipts
        if row.get("record_type") == "intent"
    ][-1]["outcome"] == "abandoned"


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
    binding: dict[str, object] | None = None,
) -> Path:
    archive = (
        issue_root.parent.parent.parent.parent
        / "archive"
        / "wins"
        / "issue_001"
        / f"arev_{arev}"
    )
    archive.mkdir(parents=True)
    preview = "<html><body>Release preview</body></html>\n".encode()
    (archive / "preview.html").write_bytes(preview)
    manifest: dict[str, object] = {
        "schema_version": "3.0",
        "binding": {
            "pin_epoch": pin_epoch,
            "audience_id": "readers",
            **(binding or {}),
        },
        "files": {
            "preview.html": hashlib.sha256(preview).hexdigest(),
        },
    }
    manifest["archive_digest"] = hashlib.sha256(
        json.dumps(
            manifest,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        + b"\n"
    ).hexdigest()
    (archive / "manifest.json").write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )
    return archive


@pytest.mark.parametrize("mismatch", ("none", "draft", "render", "archive", "revision", "version", "epoch"))
def test_send_command_requires_publish_bound_to_active_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mismatch: str,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    archive = _write_release(issue_root, binding={
        "draft_observation_id": "draft-7.1", "page_version": "7.1", "render_digest": "b" * 64,
    })
    archive_digest = json.loads((archive / "manifest.json").read_text(encoding="utf-8"))["archive_digest"]
    publish = _observation("publish", read_id="read-publish", observed_at="2026-12-12T11:00:00Z",
                           draft_observation_id="draft-7.1", render_digest="b" * 64,
                           archive_digest=archive_digest, release_revision=1, draft_version="7.1")
    if mismatch == "draft":
        publish["draft_observation_id"] = "draft-7.2"
    elif mismatch == "render":
        publish["render_digest"] = "c" * 64
    elif mismatch == "archive":
        publish["archive_digest"] = "c" * 64
    elif mismatch == "revision":
        publish["release_revision"] = 2
    elif mismatch == "version":
        publish["draft_version"] = "7.2"
    elif mismatch == "epoch":
        publish["pin_epoch"] = 2
    check = _observation("check", draft_observation_id="draft-7.1", render_digest="b" * 64,
                         archive_digest=archive_digest, release_revision=1, draft_version="7.1")
    _write_jsonl(issue_root / "receipts.jsonl", [_observation("pin"), _draft(intent_id="draft-7.1", version="7.1"),
                                                check, publish])
    monkeypatch.setattr(magazine_lifecycle, "load_edition", lambda *_: SimpleNamespace(
        audiences=(SimpleNamespace(id="readers", description="Readers",
                                   distribution_list="readers@example.test"),),
    ))
    answers = iter(("1", "yes", "none", "yes", "sent"))
    if mismatch != "none":
        with pytest.raises(ValueError, match="publish.*release|release.*publish"):
            magazine_lifecycle.send_command("acme", "wins", 1, programs_root=programs_root,
                                            is_tty=lambda: True, prompt=lambda _: next(answers),
                                            now=lambda: NOW)
    else:
        result = magazine_lifecycle.send_command("acme", "wins", 1, programs_root=programs_root,
                                                  is_tty=lambda: True, prompt=lambda _: next(answers),
                                                  now=lambda: NOW)
        assert result["status"] == "sent"


def test_send_refuses_newer_draft_with_binding_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root, binding={"draft_observation_id": "draft-7.1",
                                        "page_version": "7.1", "render_digest": "b" * 64})
    _write_jsonl(issue_root / "receipts.jsonl", [
        _observation("pin"), _draft(intent_id="draft-7.1", version="7.1"),
        _draft(intent_id="draft-7.2", version="7.2", observed_at="2026-12-12T10:10:00Z"),
    ])
    with pytest.raises(ValueError, match="draft changed after approval; a new release approval is required"):
        magazine_lifecycle.send_command("acme", "wins", 1, programs_root=programs_root,
                                        is_tty=lambda: True, now=lambda: NOW)


def test_correction_requires_new_bound_check_and_publish() -> None:
    def release(revision: int, draft: str, version: str) -> dict[str, object]:
        return _release(arev=revision, binding={"pin_epoch": 1, "draft_observation_id": draft,
                                                "page_version": version, "render_digest": "a" * 64})
    first, second = release(1, "draft-1", "7.1"), release(2, "draft-2", "7.2")
    check = _observation("check", release_revision=1, draft_observation_id="draft-1",
                         draft_version="7.1", render_digest="a" * 64, archive_digest=SHA)
    publish = _observation("publish", release_revision=1, draft_observation_id="draft-1",
                           draft_version="7.1", render_digest="a" * 64, archive_digest=SHA)
    base = [_observation("pin"), _draft(intent_id="draft-1", version="7.1"),
            _draft(intent_id="draft-2", version="7.2"), check, publish]
    records = replace(_replied_records(), receipts=tuple(base), releases=(first, second))
    assert evaluate(records, (_item(),), _config(), NOW).position["release"] == "released"
    new_check = {**check, "release_revision": 2, "draft_observation_id": "draft-2", "draft_version": "7.2"}
    new_publish = {**publish, "release_revision": 2, "draft_observation_id": "draft-2", "draft_version": "7.2"}
    records = replace(records, receipts=(*base, new_check, new_publish))
    assert evaluate(records, (_item(),), _config(), NOW).position["release"] == "published"


def test_newer_verified_draft_requires_release_approval_in_status() -> None:
    receipts = (
        _observation("pin"),
        _draft(intent_id="draft-7.1", version="7.1"),
        _draft(intent_id="draft-7.2", version="7.2", observed_at="2026-12-12T10:10:00Z"),
        {"schema_version": "3.0", "record_type": "qa", "pin_epoch": 1},
    )
    release = _release(binding={"pin_epoch": 1, "draft_observation_id": "draft-7.1",
                                "page_version": "7.1", "render_digest": "a" * 64},
                       publisher_approval={"asserted_at": "2026-12-12T10:06:00Z"})
    derived = evaluate(replace(_replied_records(), receipts=receipts, releases=(release,)), (_item(),), _config(), NOW)
    assert derived.position["release"] == "draft_verified"
    assert derived.next is not None
    assert derived.next.argv[-2:] == ("--stage", "release")
    older = _draft(intent_id="draft-older", version="7.0", observed_at="2026-12-12T10:04:00Z")
    earlier = evaluate(replace(_replied_records(), receipts=receipts[:2] + (older, receipts[-1]),
                               releases=(release,)), (_item(),), _config(), NOW)
    assert earlier.position["release"] == "released"


@pytest.mark.parametrize(
    ("case", "expected"),
    (("normal", None), ("late-7.2", "draft changed"), ("out-of-order-7.2", "draft changed"),
     ("open-save", "draft changed"), ("unknown-save", "draft changed"), ("re-pin", "re-pinned"),
     ("old-failed", None), ("old-unconfirmed", None), ("new-failed", "draft changed"),
     ("new-unconfirmed", "draft changed"), ("old-version-new-observation", "draft changed"),
     ("withdrawn", "withdrawn"), ("no-release", "no approved"), ("bad-binding", "binding is missing")),
)
def test_release_binding_table(case: str, expected: str | None) -> None:
    release = _release(binding={"pin_epoch": 1, "draft_observation_id": "draft-7.1",
                                "page_version": "7.1", "render_digest": "a" * 64},
                       publisher_approval={"asserted_at": "2026-12-12T10:06:00Z"})
    receipts = [_observation("pin"), _draft(intent_id="draft-7.1", version="7.1")]
    if case == "late-7.2":
        receipts.insert(1, _draft(intent_id="draft-7.2", version="7.2",
                                  observed_at="2026-12-12T10:10:00Z"))
    if case == "out-of-order-7.2":
        receipts.insert(0, _draft(intent_id="draft-7.2", version="7.2",
                                  observed_at="2026-12-12T10:04:00Z"))
    if case == "open-save":
        receipts.append(_intent(intent_id="new", issued_at="2026-12-12T10:10:00Z"))
    if case == "unknown-save":
        receipts.append(_draft(intent_id="unknown", version="7.2", outcome="unknown",
                               observed_at="2026-12-12T10:04:00Z", draft_committed=None))
    if case in {"old-failed", "old-unconfirmed", "new-failed", "new-unconfirmed", "old-version-new-observation"}:
        failed = case in {"old-failed", "new-failed"}
        old = case in {"old-failed", "old-unconfirmed"}
        candidate = _draft(intent_id="candidate", version="7.0" if old or case == "old-version-new-observation" else "7.2",
                           outcome="failed" if failed else "match",
                           observed_at="2026-12-12T10:04:00Z" if old else "2026-12-12T10:10:00Z")
        if case in {"old-unconfirmed", "new-unconfirmed"}:
            candidate.pop("draft_committed", None)
        receipts.append(candidate)
    if case == "re-pin":
        receipts.append(_observation("pin", pin_epoch=2))
    if case == "withdrawn":
        release["state"] = "withdrawn"
    if case == "bad-binding":
        release["binding"] = "invalid"
    records = IssueRecords(issue=1, receipts=tuple(receipts), releases=() if case == "no-release" else (release,))
    state = active_release(records)
    assert (state.refusal is None) if expected is None else (expected in str(state.refusal))
    bound = {"result": "match", **state.fields()}
    if case == "normal":
        assert receipt_matches_release(bound, state)
        assert not receipt_matches_release({key: value for key, value in bound.items() if key != "release_revision"}, state)
        assert not receipt_matches_release({**bound, "draft_version": "7.2"}, state)
    if case == "withdrawn":
        retained = active_release(records, revision=1, allow_withdrawn=True)
        assert retained.refusal is None
        assert receipt_matches_release({"result": "match", **retained.fields()}, retained)


def test_send_handler_resolves_pending_attempt_before_fresh_checks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_jsonl(
        issue_root / "receipts.jsonl",
        [
            _pending_attempt(
                draft_path="send/issue_001.eml",
                draft_sha256=SHA,
            )
        ],
    )
    monkeypatch.setattr(
        magazine_lifecycle,
        "verify_send_draft",
        lambda _draft: None,
    )
    monkeypatch.setattr(
        magazine_lifecycle,
        "_verify_send_draft_inputs",
        lambda *_args, **_kwargs: None,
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
        row
        for row in load_issue(programs_root / "acme", "wins", 1).receipts
        if row.get("record_type") == "send_attempt"
    ][-1]["status"] == "sent"


@pytest.mark.parametrize("later", ("release", "repin"))
def test_send_recovery_uses_its_own_revision_epoch_and_publish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, later: str,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    old_archive = _write_release(issue_root, binding={
        "draft_observation_id": "draft-1", "page_version": "7.1", "render_digest": "b" * 64,
    })
    old_digest = json.loads((old_archive / "manifest.json").read_text(encoding="utf-8"))["archive_digest"]
    old = _observation("publish", read_id="read-old", observed_at="2026-12-12T11:00:00Z",
                       release_revision=1, draft_observation_id="draft-1", draft_version="7.1",
                       render_digest="b" * 64, archive_digest=old_digest)
    rows = [_observation("pin"), _draft(intent_id="draft-1", version="7.1"), old]
    if later == "release":
        _write_release(issue_root, arev=2, binding={
            "draft_observation_id": "draft-2", "page_version": "7.2", "render_digest": "c" * 64,
        })
        rows.append(_draft(intent_id="draft-2", version="7.2"))
        rows.append(_observation("publish", read_id="read-new", observed_at="2026-12-12T11:30:00Z",
                                 release_revision=2, draft_observation_id="draft-2", draft_version="7.2"))
    else:
        rows.append(_observation("pin", pin_epoch=2, read_id="pin-2"))
        rows.append(_observation("publish", read_id="read-new", pin_epoch=2,
                                 observed_at="2026-12-12T11:30:00Z"))
    rows.append(_pending_attempt(method="sharepoint_send_as_email", cc="", observation_id="read-old",
                                 started_at="2026-12-12T11:30:00Z"))
    _write_jsonl(issue_root / "receipts.jsonl", rows)
    monkeypatch.setattr(magazine_lifecycle, "load_edition", lambda *_: SimpleNamespace(
        audiences=(SimpleNamespace(id="readers", description="Readers",
                                   distribution_list="readers@example.test"),),
    ))
    result = magazine_lifecycle.send_command(
        "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
        prompt=lambda _: "sent", now=lambda: NOW,
    )
    assert result["status"] == "sent"
    assert result["observation_id"] == "read-old"
    assert result["arev"] == 1


def test_send_attempt_persists_sharepoint_method_without_draft_path(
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
    answers = iter(("1", "yes", "none", "yes", "sent"))

    magazine_lifecycle.send_command(
        "acme",
        "wins",
        1,
        programs_root=programs_root,
        is_tty=lambda: True,
        prompt=lambda _question: next(answers),
        now=lambda: NOW,
    )

    pending = [
        row
        for row in load_issue(programs_root / "acme", "wins", 1).receipts
        if row.get("record_type") == "send_attempt"
        and row.get("status") == "pending"
    ]
    assert pending[-1]["method"] == "sharepoint_send_as_email"
    assert pending[-1]["cc"] == ""
    assert "draft_path" not in pending[-1]
    assert "draft_sha256" not in pending[-1]
    assert not (issue_root / "send").exists()


@pytest.mark.parametrize(
    "draft_ref",
    (
        "../outside.eml",
        "send/../../outside.eml",
        str(Path("Q:/machine/specific/send/issue_001.eml")),
    ),
)
def test_recorded_send_draft_rejects_traversal_and_absolute_paths(
    tmp_path: Path,
    draft_ref: str,
) -> None:
    issue_root = tmp_path / "programs" / "acme" / "magazine" / "issue_001"
    issue_root.mkdir(parents=True)
    record = _pending_attempt(
        draft_path=draft_ref,
        draft_sha256=SHA,
    )

    with pytest.raises(ValueError, match="stable draft path|send/issue_001.eml"):
        magazine_lifecycle._recorded_send_draft(record, issue_root=issue_root)


def test_send_draft_rejects_path_resolving_outside_issue_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    issue_root = tmp_path / "issue_001"
    issue_root.mkdir()
    monkeypatch.setattr(Path, "is_relative_to", lambda *_args: False)

    with pytest.raises(ValueError, match="remain under the issue root"):
        magazine_lifecycle.resolve_send_draft_path(
            issue_root,
            "send/issue_001.eml",
            issue=1,
        )


@pytest.mark.parametrize("recipient", ("", " readers@example.test"))
def test_write_send_draft_rejects_invalid_audience(
    tmp_path: Path,
    recipient: str,
) -> None:
    issue_root = tmp_path / "issue_001"
    release_root = tmp_path / "release"
    release_root.mkdir()
    (release_root / "preview.html").write_text(
        "<html>preview</html>",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="distribution_list is invalid"):
        magazine_lifecycle.write_send_draft(
            issue_root,
            release_root,
            edition_title="wins",
            issue=1,
            recipient=recipient,
            generated_at=NOW,
        )


def test_write_send_draft_requires_timezone(
    tmp_path: Path,
) -> None:
    release_root = tmp_path / "release"
    release_root.mkdir()
    (release_root / "preview.html").write_text(
        "<html>preview</html>",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="include a timezone"):
        magazine_lifecycle.write_send_draft(
            tmp_path / "issue_001",
            release_root,
            edition_title="wins",
            issue=1,
            recipient="readers@example.test",
            generated_at=NOW.replace(tzinfo=None),
        )


@pytest.mark.parametrize("preview", ("missing", "unreadable"))
def test_write_send_draft_requires_readable_preview(
    tmp_path: Path,
    preview: str,
) -> None:
    release_root = tmp_path / "release"
    release_root.mkdir()
    if preview == "unreadable":
        (release_root / "preview.html").write_bytes(b"\xff")

    with pytest.raises(ValueError, match="preview is missing or unreadable"):
        magazine_lifecycle.write_send_draft(
            tmp_path / "issue_001",
            release_root,
            edition_title="wins",
            issue=1,
            recipient="readers@example.test",
            generated_at=NOW,
        )


def test_verify_send_draft_rejects_missing_file(
    tmp_path: Path,
) -> None:
    draft = magazine_lifecycle.SendDraft(
        path=tmp_path / "missing.eml",
        recipient="readers@example.test",
        digest=SHA,
    )

    with pytest.raises(ValueError, match="missing or unreadable"):
        magazine_lifecycle.verify_send_draft(draft)


@pytest.mark.parametrize(
    ("mutation", "message"),
    (
        ("digest", "changed after its recipient confirmation"),
        ("recipient", "To header does not match"),
        ("cc", "Cc and Bcc headers must be empty"),
        ("bcc", "Cc and Bcc headers must be empty"),
        ("unsent", "not marked unsent"),
    ),
)
def test_verify_send_draft_rejects_invalid_eml(
    tmp_path: Path,
    mutation: str,
    message: str,
) -> None:
    release_root = tmp_path / "release"
    release_root.mkdir()
    (release_root / "preview.html").write_text(
        "<html>preview</html>",
        encoding="utf-8",
    )
    draft = magazine_lifecycle.write_send_draft(
        tmp_path / "issue_001",
        release_root,
        edition_title="wins",
        issue=1,
        recipient="readers@example.test",
        generated_at=NOW,
    )
    parsed = BytesParser(policy=policy.default).parsebytes(draft.path.read_bytes())
    recipient = draft.recipient
    digest = draft.digest
    if mutation == "digest":
        digest = "b" * 64
    elif mutation == "recipient":
        recipient = "other@example.test"
    elif mutation == "cc":
        parsed["Cc"] = "copy@example.test"
        draft.path.write_bytes(parsed.as_bytes(policy=policy.default))
        digest = hashlib.sha256(draft.path.read_bytes()).hexdigest()
    elif mutation == "bcc":
        parsed["Bcc"] = "blind@example.test"
        draft.path.write_bytes(parsed.as_bytes(policy=policy.default))
        digest = hashlib.sha256(draft.path.read_bytes()).hexdigest()
    else:
        parsed.replace_header("X-Unsent", "0")
        draft.path.write_bytes(parsed.as_bytes(policy=policy.default))
        digest = hashlib.sha256(draft.path.read_bytes()).hexdigest()

    with pytest.raises(ValueError, match=message):
        magazine_lifecycle.verify_send_draft(
            replace(draft, recipient=recipient, digest=digest)
        )


def test_recorded_send_draft_rejects_missing_recipient(
    tmp_path: Path,
) -> None:
    issue_root = tmp_path / "issue_001"
    issue_root.mkdir()
    record = _pending_attempt(
        draft_path="send/issue_001.eml",
        draft_sha256=SHA,
        distribution=123,
    )

    with pytest.raises(ValueError, match="pending draft recipient is invalid"):
        magazine_lifecycle._recorded_send_draft(record, issue_root=issue_root)


@pytest.mark.parametrize(
    ("attempt_changes", "config_distribution", "message"),
    (
        ({"arev": 2}, "readers@example.test", "release revision changed"),
        (
            {"observation_id": "read-old"},
            "readers@example.test",
            "publish check changed",
        ),
        (
            {"distribution": 123},
            "readers@example.test",
            "pending draft recipient is invalid",
        ),
        (
            {"distribution": "readers@example.test"},
            "changed@example.test",
            "release audience changed",
        ),
    ),
)
def test_verify_send_attempt_inputs_rejects_drift(
    attempt_changes: dict[str, object],
    config_distribution: str,
    message: str,
) -> None:
    release = _release(binding={"pin_epoch": 1, "audience_id": "readers"})
    records = IssueRecords(
        receipts=(_observation("publish", read_id="read-publish"),),
        releases=(release,),
    )
    config = SimpleNamespace(
        audiences=(
            SimpleNamespace(
                id="readers",
                distribution_list=config_distribution,
            ),
        ),
    )
    attempt: dict[str, object] = {
        "arev": 1,
        "observation_id": "read-publish",
        "distribution": "readers@example.test",
    }
    attempt.update(attempt_changes)

    with pytest.raises(ValueError, match=message):
        magazine_lifecycle._verify_send_attempt_inputs(
            attempt,
            records,
            config,
        )


def test_ved_send_action_card_uses_release_audience() -> None:
    records = SimpleNamespace(
        reads=(),
        releases=(
            _release(
                binding={"pin_epoch": 1, "audience_id": "readers"}
            ),
        ),
    )
    config = SimpleNamespace(
        sharepoint=SimpleNamespace(site="https://acme.invalid"),
        audiences=(
            SimpleNamespace(
                id="readers",
                distribution_list="readers@example.test",
            ),
        ),
    )

    card = magazine_lifecycle._ved_action_card(
        {
            "actor": "ved",
            "kind": "command",
            "argv": ["vertex", "magazine", "send"],
            "handoff": None,
        },
        records,
        config,
    )

    assert card is not None
    assert "Confirm To is readers@example.test" in card


def test_issue_send_card_names_published_url_sharepoint_action_and_cc() -> None:
    records = SimpleNamespace(
        reads=({"page": {"page_url": "https://acme.invalid/old"}},),
        releases=(_release(binding={"pin_epoch": 1, "audience_id": "readers"}),),
    )
    config = SimpleNamespace(
        sharepoint=SimpleNamespace(site="https://acme.invalid"),
        audiences=(
            SimpleNamespace(id="readers", distribution_list="readers@example.test"),
        ),
    )
    action = {
        "actor": "ved", "kind": "command", "argv": ["vertex", "magazine", "send"],
    }
    card = magazine_lifecycle._ved_action_card(action, records, config)
    assert card is not None
    assert "https://acme.invalid/old" in card
    assert "Share > Send as email" in card
    assert "Cc" in card
    assert "draft EML" not in card
    publish = magazine_lifecycle._ved_action_card(
        {"actor": "ved", "handoff": {"type": "ui_action"}}, records, config,
    )
    assert publish is not None
    assert "do not save the page in the SharePoint editor" in publish


def test_published_page_url_uses_matching_read_or_config_and_refuses_missing() -> None:
    config = SimpleNamespace(
        sharepoint=SimpleNamespace(site="https://acme.invalid/sites/wins/"),
        page=SimpleNamespace(file_name="issue-{issue:03d}.aspx"),
    )
    records = SimpleNamespace(
        issue=1,
        reads=(
            {"read_id": "other", "page": {"url": "https://acme.invalid/other"}},
            {"read_id": "publish", "page": {"url": "https://acme.invalid/read"}},
        ),
    )
    assert magazine_lifecycle._published_page_url(
        {"read_id": "publish"}, records, config,
    ) == "https://acme.invalid/read"
    assert magazine_lifecycle._published_page_url(
        {"page_url": "https://acme.invalid/direct"}, records, config,
    ) == "https://acme.invalid/direct"
    assert magazine_lifecycle._published_page_url(
        {"read_id": "unknown"}, records, config,
    ) == "https://acme.invalid/sites/wins/SitePages/issue-001.aspx"
    assert magazine_lifecycle._published_page_url(
        {"page": {"site": "https://acme.invalid/sites/wins/", "file_name": "page.aspx"}},
        records, config,
    ) == "https://acme.invalid/sites/wins/SitePages/page.aspx"
    with pytest.raises(ValueError, match="published page URL is missing"):
        magazine_lifecycle._published_page_url(
            {"read_id": "unknown"}, SimpleNamespace(issue=1), SimpleNamespace(),
        )


def test_status_send_card_prefers_published_receipt_url() -> None:
    records = SimpleNamespace(
        receipts=(
            {"kind": "pin", "page": {"url": "https://acme.invalid/pin"}},
            {"kind": "publish", "page": {"url": "https://acme.invalid/published"}},
        ),
        reads=({"page": {"url": "https://acme.invalid/read"}},),
    )
    assert magazine_lifecycle._latest_page_url(
        records, "https://acme.invalid/fallback",
    ) == "https://acme.invalid/published"
    assert magazine_lifecycle._latest_page_url(
        SimpleNamespace(receipts=({"kind": "publish", "page_url": "https://acme.invalid/direct"},)),
        "https://acme.invalid/fallback",
    ) == "https://acme.invalid/direct"
    assert magazine_lifecycle._latest_page_url(
        SimpleNamespace(receipts=(None,)),
        "https://acme.invalid/fallback",
    ) == "https://acme.invalid/fallback"


def test_publish_card_warning_is_not_repeated(monkeypatch: pytest.MonkeyPatch) -> None:
    warning = "do not save the page in the SharePoint editor"
    original = magazine_lifecycle.publish_card(page_url="https://acme.invalid/page")
    monkeypatch.setattr(
        magazine_lifecycle, "publish_card",
        lambda **_kwargs: replace(original, steps=(*original.steps, warning)),
    )
    card = magazine_lifecycle._publish_action_card("https://acme.invalid/page")
    assert card.steps[-1] == warning
    assert warning not in card.expect


@pytest.mark.parametrize("layout", (None, "Home", "article"))
def test_issue_send_requires_exact_article_publish_layout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, layout: str | None,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root)
    observation = _observation(
        "publish", read_id="read-publish", observed_at="2026-12-12T11:00:00Z",
    )
    if layout is None:
        observation.pop("page_layout_type")
    else:
        observation["page_layout_type"] = layout
    _write_jsonl(
        issue_root / "receipts.jsonl",
        [_observation("pin"), _observation("check"), observation],
    )
    monkeypatch.setattr(
        magazine_lifecycle, "load_edition",
        lambda *_args: SimpleNamespace(audiences=(
            SimpleNamespace(id="readers", distribution_list="readers@example.test"),
        )),
    )
    with pytest.raises(ValueError, match="publish.*page_layout_type.*Article"):
        magazine_lifecycle.send_command(
            "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
            prompt=lambda _question: pytest.fail("send prompted before Article gate"),
            now=lambda: NOW,
        )
    assert not (issue_root / "send").exists()


def test_issue_send_records_sharepoint_method_and_cc_without_eml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root)
    _write_jsonl(
        issue_root / "receipts.jsonl",
        [
            _observation("pin"), _observation("check"),
            _observation(
                "publish", read_id="read-publish", page_layout_type="Article",
                page={"page_url": "https://acme.invalid/published"},
                observed_at="2026-12-12T11:00:00Z",
            ),
        ],
    )
    monkeypatch.setattr(
        magazine_lifecycle, "load_edition",
        lambda *_args: SimpleNamespace(audiences=(
            SimpleNamespace(id="readers", description="Readers",
                            distribution_list="readers@example.test"),
        )),
    )
    monkeypatch.setattr(
        magazine_lifecycle, "write_send_draft",
        lambda *_args, **_kwargs: pytest.fail("issue send must not create an EML"),
    )
    answers = iter(("1", "yes", "copy@example.test", "yes", "sent"))
    result = magazine_lifecycle.send_command(
        "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
        prompt=lambda _question: next(answers), now=lambda: NOW,
    )
    assert result["method"] == "sharepoint_send_as_email"
    assert result["cc"] == "copy@example.test"
    assert "draft_path" not in result
    assert "draft_sha256" not in result
    assert not (issue_root / "send").exists()
    rows = [
        row for row in load_issue(programs_root / "acme", "wins", 1).receipts
        if row.get("record_type") == "send_attempt"
    ]
    assert [row["status"] for row in rows] == ["pending", "sent"]
    assert all(row["method"] == "sharepoint_send_as_email" for row in rows)
    assert all(row["cc"] == "copy@example.test" for row in rows)
    card = capsys.readouterr().out
    assert "https://acme.invalid/published" in card
    assert "Share > Send as email" in card
    assert "do not save the page in the SharePoint editor" in card


def test_interrupted_sharepoint_send_resolves_without_eml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_jsonl(issue_root / "receipts.jsonl", [
        _observation("publish", read_id="read-publish"),
        _pending_attempt(method="sharepoint_send_as_email", cc="copy@example.test"),
    ])
    monkeypatch.setattr(
        magazine_lifecycle, "verify_send_draft",
        lambda *_args, **_kwargs: pytest.fail("SharePoint attempt has no EML"),
    )
    result = magazine_lifecycle.send_command(
        "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
        prompt=lambda _question: "sent", now=lambda: NOW,
    )
    assert result["method"] == "sharepoint_send_as_email"
    assert result["cc"] == "copy@example.test"
    assert result["status"] == "sent"
    assert not (issue_root / "send").exists()


@pytest.mark.parametrize("publish", (None, "Home"))
def test_interrupted_sharepoint_send_refuses_missing_or_non_article_publish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, publish: str | None,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    rows = [_pending_attempt(method="sharepoint_send_as_email", cc="")]
    if publish is not None:
        rows.insert(0, _observation(
            "publish", read_id="read-publish", page_layout_type=publish,
        ))
    _write_jsonl(issue_root / "receipts.jsonl", rows)
    with pytest.raises(ValueError, match="SEND NOT READY:.*publish"):
        magazine_lifecycle.send_command(
            "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
            prompt=lambda _question: "sent", now=lambda: NOW,
        )
    assert [
        row["status"] for row in load_issue(programs_root / "acme", "wins", 1).receipts
        if row.get("record_type") == "send_attempt"
    ] == ["pending"]


def test_issue_send_blocks_newer_publish_mismatch_despite_older_article(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root)
    _write_jsonl(issue_root / "receipts.jsonl", [
        _observation("pin"), _observation("check"),
        _observation("publish", read_id="older-article",
                     observed_at="2026-12-12T11:00:00Z"),
        _observation("publish", read_id="newer-mismatch", result="mismatch",
                     observed_at="2026-12-12T11:30:00Z"),
    ])
    with pytest.raises(ValueError, match="matching publish read is required"):
        magazine_lifecycle.send_command(
            "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
            prompt=lambda _question: pytest.fail("mismatch must block fresh send"),
            now=lambda: NOW,
        )


@pytest.mark.parametrize("interrupted", (False, True))
def test_send_orders_publish_by_observation_time_not_import_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, interrupted: bool,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root)
    rows = [
        _observation("pin"), _observation("check"),
        _observation("publish", read_id="newer-mismatch", result="mismatch",
                     observed_at="2026-12-12T11:30:00Z"),
        _observation("publish", read_id="read-publish",
                     observed_at="2026-12-12T11:00:00Z"),
    ]
    if interrupted:
        rows.append(_pending_attempt(method="sharepoint_send_as_email", cc=""))
    _write_jsonl(issue_root / "receipts.jsonl", rows)
    with pytest.raises(ValueError, match="matching publish read is required"):
        magazine_lifecycle.send_command(
            "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
            prompt=lambda _question: "sent", now=lambda: NOW,
        )


def test_publish_equal_observed_times_use_last_imported_row() -> None:
    rows = (
        _observation("publish", read_id="first", result="mismatch",
                     observed_at="2026-12-12T11:00:00Z"),
        _observation("publish", read_id="second",
                     observed_at="2026-12-12T12:00:00+01:00"),
    )
    assert magazine_lifecycle._latest_publish(rows, 1)["read_id"] == "second"


@pytest.mark.parametrize("interrupted", (False, True))
def test_send_never_holds_lease_across_any_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, interrupted: bool,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root)
    rows = [
        _observation("pin"), _observation("check"),
        _observation("publish", read_id="read-publish",
                     observed_at="2026-12-12T11:00:00Z"),
    ]
    if interrupted:
        rows.append(_pending_attempt(
            method="sharepoint_send_as_email", cc="", started_at="2026-12-12T11:30:00Z",
        ))
    _write_jsonl(issue_root / "receipts.jsonl", rows)
    monkeypatch.setattr(
        magazine_lifecycle, "load_edition",
        lambda *_args: SimpleNamespace(audiences=(
            SimpleNamespace(id="readers", description="Readers",
                            distribution_list="readers@example.test"),
        )),
    )
    acquired = 0
    original_acquire = magazine_lifecycle.acquire_lease
    original_release = magazine_lifecycle.release_lease

    def acquire(*args: object, **kwargs: object) -> object:
        nonlocal acquired
        acquired += 1
        return original_acquire(*args, **kwargs)

    def release(*args: object, **kwargs: object) -> None:
        nonlocal acquired
        acquired -= 1
        original_release(*args, **kwargs)

    monkeypatch.setattr(magazine_lifecycle, "acquire_lease", acquire)
    monkeypatch.setattr(magazine_lifecycle, "release_lease", release)
    current = NOW - timedelta(minutes=30)
    answers = iter(("sent", "2026-12-12T12:00:00Z") if interrupted else (
        "1", "yes", "none", "yes", "sent", "2026-12-12T12:00:00Z",
    ))

    def prompt(question: str) -> str:
        nonlocal current
        assert acquired == 0, question
        if question in {"Send outcome: sent or failed", "Resolve interrupted send: sent or failed"}:
            current = NOW + timedelta(days=1)
        return next(answers)

    result = magazine_lifecycle.send_command(
        "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
        prompt=prompt, now=lambda: current,
    )
    assert result["status"] == "sent"
    assert acquired == 0


@pytest.mark.parametrize("outcome", ("sent", "failed"))
def test_pending_send_reloads_after_outcome_prompt_and_failed_still_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outcome: str,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root)
    rows = [
        _observation("publish", read_id="read-publish",
                     observed_at="2026-12-12T11:00:00Z"),
        _pending_attempt(method="sharepoint_send_as_email", cc="",
                         started_at="2026-12-12T11:30:00Z"),
    ]
    _write_jsonl(issue_root / "receipts.jsonl", rows)
    monkeypatch.setattr(
        magazine_lifecycle, "load_edition",
        lambda *_args: SimpleNamespace(audiences=(
            SimpleNamespace(id="readers", description="Readers",
                            distribution_list="readers@example.test"),
        )),
    )

    def prompt(question: str) -> str:
        if question.startswith("Resolve"):
            _write_jsonl(issue_root / "receipts.jsonl", [
                *rows, _observation("publish", read_id="newer", result="mismatch",
                                    observed_at="2026-12-12T11:45:00Z"),
            ])
            return outcome
        pytest.fail(question)

    if outcome == "failed":
        assert magazine_lifecycle.send_command(
            "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
            prompt=prompt, now=lambda: NOW,
        )["status"] == "failed"
    else:
        with pytest.raises(ValueError, match="matching publish|publish check changed"):
            magazine_lifecycle.send_command(
                "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
                prompt=prompt, now=lambda: NOW,
            )


@pytest.mark.parametrize("interrupted", (False, True))
def test_send_reloads_publish_after_actual_time_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, interrupted: bool,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root)
    rows = [
        _observation("pin"), _observation("check"),
        _observation("publish", read_id="read-publish",
                     observed_at="2026-12-12T11:00:00Z"),
    ]
    if interrupted:
        rows.append(_pending_attempt(method="sharepoint_send_as_email", cc="",
                                     started_at="2026-12-12T11:30:00Z"))
    _write_jsonl(issue_root / "receipts.jsonl", rows)
    monkeypatch.setattr(
        magazine_lifecycle, "load_edition",
        lambda *_args: SimpleNamespace(audiences=(
            SimpleNamespace(id="readers", description="Readers",
                            distribution_list="readers@example.test"),
        )),
    )
    current = NOW + timedelta(days=1) if interrupted else NOW - timedelta(minutes=30)
    answers = iter(("sent", "2026-12-12T12:00:00Z") if interrupted else (
        "1", "yes", "none", "yes", "sent", "2026-12-12T12:00:00Z",
    ))

    def prompt(question: str) -> str:
        nonlocal current
        if question == "Send outcome: sent or failed":
            current = NOW + timedelta(days=1)
        if "Actual send time" in question:
            existing = [
                json.loads(line)
                for line in (issue_root / "receipts.jsonl").read_text().splitlines()
            ]
            _write_jsonl(issue_root / "receipts.jsonl", [
                *existing, _observation("publish", read_id="newer", result="mismatch",
                                        observed_at="2026-12-12T11:45:00Z"),
            ])
        return next(answers)

    with pytest.raises(ValueError, match="matching publish|publish check changed|INPUTS CHANGED"):
        magazine_lifecycle.send_command(
            "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
            prompt=prompt, now=lambda: current,
        )


def test_pending_send_refuses_same_read_changed_while_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root)
    rows = [
        _observation("publish", read_id="read-publish",
                     observed_at="2026-12-12T11:00:00Z"),
        _pending_attempt(method="sharepoint_send_as_email", cc="",
                         started_at="2026-12-12T11:30:00Z"),
    ]
    _write_jsonl(issue_root / "receipts.jsonl", rows)
    monkeypatch.setattr(
        magazine_lifecycle, "load_edition",
        lambda *_args: SimpleNamespace(audiences=(
            SimpleNamespace(id="readers", description="Readers",
                            distribution_list="readers@example.test"),
        )),
    )

    def prompt(question: str) -> str:
        if question.startswith("Resolve"):
            return "sent"
        changed = _observation("publish", read_id="read-publish",
                               observed_at="2026-12-12T11:00:00Z",
                               page={"page_url": "https://acme.invalid/changed"})
        _write_jsonl(issue_root / "receipts.jsonl", [changed, rows[1]])
        return "2026-12-12T12:00:00Z"

    with pytest.raises(ValueError, match="publish observation changed while waiting"):
        magazine_lifecycle.send_command(
            "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
            prompt=prompt, now=lambda: NOW + timedelta(days=1),
        )


@pytest.mark.parametrize("interrupted", (False, True))
@pytest.mark.parametrize("phase", ("outcome", "lease"))
@pytest.mark.parametrize("outcome", ("before", "equal", "after", "failed"))
def test_send_requires_active_release_at_actual_time_when_withdrawn_while_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    interrupted: bool, phase: str, outcome: str,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    archive = _write_release(issue_root)
    rows = [
        _observation("pin"), _observation("check"),
        _observation("publish", read_id="read-publish",
                     observed_at="2026-12-12T11:00:00Z"),
    ]
    if interrupted:
        rows.append(_pending_attempt(method="sharepoint_send_as_email", cc="",
                                     started_at="2026-12-12T11:30:00Z"))
    _write_jsonl(issue_root / "receipts.jsonl", rows)
    monkeypatch.setattr(
        magazine_lifecycle, "load_edition",
        lambda *_args: SimpleNamespace(audiences=(
            SimpleNamespace(id="readers", description="Readers",
                            distribution_list="readers@example.test"),
        )),
    )
    current = NOW - timedelta(minutes=30)
    held = 0
    withdrawn = False
    original_acquire = magazine_lifecycle.acquire_lease
    original_release = magazine_lifecycle.release_lease

    def withdraw() -> None:
        nonlocal withdrawn
        if not withdrawn:
            write_release_tombstone(
                archive, reason="Correction.", withdrawn_at=NOW - timedelta(minutes=15),
                recorded={"principal": "acme\\ved"},
            )
            withdrawn = True

    def acquire(*args: object, **kwargs: object) -> object:
        nonlocal held
        handle = original_acquire(*args, **kwargs)
        held += 1
        if phase == "lease" and str(args[1]).startswith(("magazine-send-outcome-", "magazine-send-resolve-")):
            withdraw()
        return handle

    def release(*args: object, **kwargs: object) -> None:
        nonlocal held
        held -= 1
        original_release(*args, **kwargs)

    monkeypatch.setattr(magazine_lifecycle, "acquire_lease", acquire)
    monkeypatch.setattr(magazine_lifecycle, "release_lease", release)
    answers = iter(("sent",) if interrupted else ("1", "yes", "none", "yes", "sent"))
    questions: list[str] = []

    def prompt(question: str) -> str:
        nonlocal current
        questions.append(question)
        assert held == 0, question
        if question in {"Send outcome: sent or failed", "Resolve interrupted send: sent or failed"}:
            current = NOW
            if phase == "outcome":
                withdraw()
            return "failed" if outcome == "failed" else next(answers)
        if "Actual send time" in question:
            return {
                "before": "2026-12-12T11:40:00Z",
                "equal": "2026-12-12T11:45:00Z",
                "after": "2026-12-12T11:50:00Z",
            }[outcome]
        return next(answers)

    if outcome in {"before", "failed"}:
        result = magazine_lifecycle.send_command(
            "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
            prompt=prompt, now=lambda: current,
        )
        assert result["status"] == ("failed" if outcome == "failed" else "sent")
        if outcome == "before":
            assert result["sent_at"] == "2026-12-12T11:40:00Z"
        else:
            assert "sent_at" not in result
    else:
        with pytest.raises(ValueError, match="before.*withdrawal"):
            magazine_lifecycle.send_command(
                "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
                prompt=prompt, now=lambda: current,
            )
    assert any("Actual send time" in question for question in questions) is (outcome != "failed")
    assert held == 0
    attempts = [
        row for row in load_issue(programs_root / "acme", "wins", 1).receipts
        if row.get("record_type") == "send_attempt"
    ]
    assert attempts[-1]["status"] == (
        "failed" if outcome == "failed" else "sent" if outcome == "before" else "pending"
    )


@pytest.mark.parametrize("phase", ("initial", "confirmation", "lease"))
def test_withdrawn_release_never_starts_new_send(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, phase: str,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    archive = _write_release(issue_root)
    _write_jsonl(issue_root / "receipts.jsonl", [
        _observation("pin"), _observation("check"),
        _observation("publish", read_id="read-publish",
                     observed_at="2026-12-12T11:00:00Z"),
    ])
    monkeypatch.setattr(
        magazine_lifecycle, "load_edition",
        lambda *_args: SimpleNamespace(audiences=(
            SimpleNamespace(id="readers", description="Readers",
                            distribution_list="readers@example.test"),
        )),
    )
    answers = iter(("1", "yes", "none", "yes"))

    def withdraw() -> None:
        write_release_tombstone(
            archive, reason="Correction.", withdrawn_at=NOW,
            recorded={"principal": "acme\\ved"},
        )

    if phase == "initial":
        withdraw()
    if phase == "lease":
        original_acquire = magazine_lifecycle.acquire_lease

        def acquire(*args: object, **kwargs: object) -> object:
            handle = original_acquire(*args, **kwargs)
            if str(args[1]).startswith("magazine-send-pending-"):
                withdraw()
            return handle

        monkeypatch.setattr(magazine_lifecycle, "acquire_lease", acquire)

    def prompt(question: str) -> str:
        if phase != "confirmation":
            pytest.fail("withdrawn release must not prompt")
        if question.startswith("To is exactly"):
            withdraw()
        return next(answers)

    with pytest.raises(ValueError, match="no active release|withdrawn|INPUTS CHANGED"):
        magazine_lifecycle.send_command(
            "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
            prompt=prompt, now=lambda: NOW,
        )
    assert not any(
        row.get("record_type") == "send_attempt"
        for row in load_issue(programs_root / "acme", "wins", 1).receipts
    )


@pytest.mark.parametrize("raw", (None, "not-a-time"))
def test_send_refuses_invalid_withdrawal_time_but_failed_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raw: str | None,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    archive = _write_release(issue_root)
    _write_jsonl(issue_root / "receipts.jsonl", [
        _observation("publish", read_id="read-publish",
                     observed_at="2026-12-12T11:00:00Z"),
        _pending_attempt(method="sharepoint_send_as_email", cc="",
                         started_at="2026-12-12T11:30:00Z"),
    ])
    write_release_tombstone(
        archive, reason="Correction.", withdrawn_at=NOW - timedelta(minutes=15),
        recorded={"principal": "acme\\ved"},
    )
    path = archive / "tombstone.json"
    tombstone = json.loads(path.read_text(encoding="utf-8"))
    tombstone["withdrawn_at"] = raw
    path.write_text(json.dumps(tombstone), encoding="utf-8")
    with pytest.raises(ValueError, match="withdrawal time is missing or invalid"):
        magazine_lifecycle.send_command(
            "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
            prompt=lambda _question: "sent", now=lambda: NOW,
        )
    result = magazine_lifecycle.send_command(
        "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
        prompt=lambda _question: "failed", now=lambda: NOW,
    )
    assert result["status"] == "failed"
    assert "sent_at" not in result


@pytest.mark.parametrize("interrupted", (False, True))
def test_send_refuses_changed_withdrawal_during_actual_time_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, interrupted: bool,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    archive = _write_release(issue_root)
    rows = [
        _observation("pin"), _observation("check"),
        _observation("publish", read_id="read-publish",
                     observed_at="2026-12-12T11:00:00Z"),
    ]
    if interrupted:
        rows.append(_pending_attempt(method="sharepoint_send_as_email", cc="",
                                     started_at="2026-12-12T11:30:00Z"))
    _write_jsonl(issue_root / "receipts.jsonl", rows)
    monkeypatch.setattr(
        magazine_lifecycle, "load_edition",
        lambda *_args: SimpleNamespace(audiences=(
            SimpleNamespace(id="readers", description="Readers",
                            distribution_list="readers@example.test"),
        )),
    )
    answers = iter(("sent",) if interrupted else ("1", "yes", "none", "yes", "sent"))
    current = NOW - timedelta(minutes=30)

    def prompt(question: str) -> str:
        nonlocal current
        if question.startswith(("Send outcome", "Resolve interrupted")):
            current = NOW
            write_release_tombstone(
                archive, reason="Correction.", withdrawn_at=NOW - timedelta(minutes=15),
                recorded={"principal": "acme\\ved"},
            )
        if "Actual send time" in question:
            path = archive / "tombstone.json"
            tombstone = json.loads(path.read_text(encoding="utf-8"))
            tombstone["withdrawn_at"] = "2026-12-12T11:46:00Z"
            path.write_text(json.dumps(tombstone), encoding="utf-8")
            return "2026-12-12T11:40:00Z"
        return next(answers)

    with pytest.raises(ValueError, match="release withdrawal changed while waiting"):
        magazine_lifecycle.send_command(
            "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
            prompt=prompt, now=lambda: current,
        )


def test_send_refuses_pending_attempt_removed_during_outcome(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root)
    rows = [
        _observation("pin"), _observation("check"),
        _observation("publish", read_id="read-publish",
                     observed_at="2026-12-12T11:00:00Z"),
    ]
    _write_jsonl(issue_root / "receipts.jsonl", rows)
    monkeypatch.setattr(
        magazine_lifecycle, "load_edition",
        lambda *_args: SimpleNamespace(audiences=(
            SimpleNamespace(id="readers", description="Readers",
                            distribution_list="readers@example.test"),
        )),
    )
    answers = iter(("1", "yes", "none", "yes", "failed"))

    def prompt(question: str) -> str:
        if question.startswith("Send outcome"):
            _write_jsonl(issue_root / "receipts.jsonl", rows)
        return next(answers)

    with pytest.raises(ValueError, match="INPUTS CHANGED: rerun send"):
        magazine_lifecycle.send_command(
            "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
            prompt=prompt, now=lambda: NOW,
        )


@pytest.mark.parametrize(
    ("observation", "attempt", "actual", "message"),
    (
        ({}, {}, NOW, "within 120 minutes of publish"),
        ({"observed_at": "2026-12-12T11:00:00Z"}, {}, NOW, "between the attempt start and now"),
        ({"observed_at": "2026-12-12T11:00:00Z"},
         {"started_at": "2026-12-12T11:30:00Z"}, NOW + timedelta(minutes=1),
         "between the attempt start and now"),
    ),
)
def test_validate_send_time_rechecks_age_and_explicit_bounds(
    observation: dict[str, object], attempt: dict[str, object],
    actual: datetime, message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        magazine_lifecycle._validate_send_time(attempt, observation, actual, NOW, True)


@pytest.mark.parametrize("interrupted", (False, True))
@pytest.mark.parametrize(
    ("actual", "accepted"),
    (
        ("2026-12-12T12:00:00Z", True),
        ("2026-12-12T11:29:59Z", False),
        ("2026-12-12T13:00:01Z", False),
        ("2026-12-13T11:30:00Z", False),
        ("not-a-time", False),
    ),
)
def test_sharepoint_send_outside_window_requires_actual_time_in_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    interrupted: bool, actual: str, accepted: bool,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root)
    rows = [
        _observation("pin"), _observation("check"),
        _observation("publish", read_id="read-publish",
                     observed_at="2026-12-12T11:00:00Z"),
    ]
    if interrupted:
        rows.append(_pending_attempt(
            method="sharepoint_send_as_email", cc="",
            started_at="2026-12-12T11:30:00Z",
        ))
    _write_jsonl(issue_root / "receipts.jsonl", rows)
    monkeypatch.setattr(
        magazine_lifecycle, "load_edition",
        lambda *_args: SimpleNamespace(audiences=(
            SimpleNamespace(id="readers", description="Readers",
                            distribution_list="readers@example.test"),
        )),
    )
    current = NOW - timedelta(minutes=30)
    answers = iter(("sent", actual) if interrupted else ("1", "yes", "none", "yes", "sent", actual))
    questions: list[str] = []

    def prompt(question: str) -> str:
        nonlocal current
        questions.append(question)
        if question == "Send outcome: sent or failed" or (
            interrupted and question == "Resolve interrupted send: sent or failed"
        ):
            current = NOW + timedelta(days=1)
        return next(answers)

    if accepted:
        result = magazine_lifecycle.send_command(
            "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
            prompt=prompt, now=lambda: current,
        )
        assert result["status"] == "sent"
        assert result["sent_at"] == actual
        assert result["resolved_at"] == "2026-12-13T12:00:00Z"
    else:
        with pytest.raises(ValueError, match="actual send time"):
            magazine_lifecycle.send_command(
                "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
                prompt=prompt, now=lambda: current,
            )
    assert any("actual send time" in question.lower() for question in questions)
    attempts = [
        row for row in load_issue(programs_root / "acme", "wins", 1).receipts
        if row.get("record_type") == "send_attempt"
    ]
    if accepted:
        assert attempts[-1]["sent_at"] == actual
        assert attempts[-1]["resolved_at"] == "2026-12-13T12:00:00Z"
    else:
        assert attempts[-1]["status"] == "pending"


@pytest.mark.parametrize("refreshed", (False, True))
def test_failed_pending_sharepoint_send_closes_without_publish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, refreshed: bool,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root)
    rows = [_pending_attempt(
        method="sharepoint_send_as_email", cc="", started_at="2026-12-12T11:30:00Z",
    )]
    if refreshed:
        rows[:0] = [
            _observation("publish", read_id="read-publish"),
            _observation("publish", read_id="newer", result="mismatch",
                         observed_at="2026-12-12T11:30:00Z"),
        ]
    _write_jsonl(issue_root / "receipts.jsonl", rows)
    result = magazine_lifecycle.send_command(
        "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
        prompt=lambda question: "failed" if question.startswith("Resolve") else pytest.fail(question),
        now=lambda: NOW,
    )
    assert result["status"] == "failed"
    assert "sent_at" not in result
    attempts = [
        row for row in load_issue(programs_root / "acme", "wins", 1).receipts
        if row.get("record_type") == "send_attempt"
    ]
    assert [row["status"] for row in attempts] == ["pending", "failed"]
    assert "sent_at" not in attempts[-1]


def test_interrupted_sharepoint_sent_refuses_newer_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root)
    _write_jsonl(issue_root / "receipts.jsonl", [
        _observation("publish", read_id="read-publish"),
        _pending_attempt(method="sharepoint_send_as_email", cc="",
                         started_at="2026-12-12T11:30:00Z"),
        _observation("publish", read_id="newer", result="mismatch",
                     observed_at="2026-12-12T11:30:00Z"),
    ])
    with pytest.raises(ValueError, match="matching publish|publish check changed"):
        magazine_lifecycle.send_command(
            "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
            prompt=lambda _question: "sent", now=lambda: NOW,
        )


@pytest.mark.parametrize("release", (False, True))
def test_attempt_publish_refuses_a_newer_matching_read_id(release: bool) -> None:
    records = IssueRecords(
        receipts=(
            _observation("publish", read_id="read-publish"),
            _observation("publish", read_id="newer",
                         observed_at="2026-12-12T11:30:00Z"),
        ),
        releases=(_release(binding={"pin_epoch": 1}),) if release else (),
    )
    with pytest.raises(ValueError, match="publish check changed"):
        magazine_lifecycle._attempt_publish(_pending_attempt(), records)


@pytest.mark.parametrize(
    ("observation", "attempt", "message"),
    (
        ({}, {}, "0 to 120 minutes old"),
        ({"observed_at": "2026-12-12T13:00:00Z"}, {}, "0 to 120 minutes old"),
        ({"observed_at": "2026-12-12T09:00:00Z"}, {}, "without the attempt start"),
    ),
)
def test_send_time_refuses_invalid_observation_or_missing_start(
    observation: dict[str, object], attempt: dict[str, object], message: str,
) -> None:
    with pytest.raises(ValueError, match=message) as error:
        magazine_lifecycle._send_time(
            attempt, observation, lambda _question: pytest.fail("must not prompt"), NOW,
        )
    if "0 to 120 minutes old" in message:
        assert "record a fresh publish check of the published page, then run send again" in str(error.value)


def test_forced_send_time_prompts_before_refusing_missing_start_or_publish() -> None:
    with pytest.raises(ValueError, match="without the attempt start"):
        magazine_lifecycle._send_time(
            {}, {}, lambda _question: "2026-12-12T11:40:00Z", NOW, force=True,
        )
    with pytest.raises(ValueError, match="matching publish must be 0 to 120 minutes old"):
        magazine_lifecycle._send_time(
            {"started_at": "2026-12-12T11:30:00Z"}, {},
            lambda _question: "2026-12-12T11:40:00Z", NOW, force=True,
        )


def test_fresh_failed_send_closes_after_publish_refresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root)
    rows = [
        _observation("pin"), _observation("check"),
        _observation("publish", read_id="read-publish",
                     observed_at="2026-12-12T11:00:00Z"),
    ]
    _write_jsonl(issue_root / "receipts.jsonl", rows)
    monkeypatch.setattr(
        magazine_lifecycle, "load_edition",
        lambda *_args: SimpleNamespace(audiences=(
            SimpleNamespace(id="readers", description="Readers",
                            distribution_list="readers@example.test"),
        )),
    )
    answers = iter(("1", "yes", "none", "yes"))

    def prompt(question: str) -> str:
        if question == "Send outcome: sent or failed":
            existing = [
                json.loads(line)
                for line in (issue_root / "receipts.jsonl").read_text().splitlines()
            ]
            _write_jsonl(issue_root / "receipts.jsonl", [
                *existing, _observation("publish", read_id="newer", result="mismatch"),
            ])
            return "failed"
        return next(answers)

    result = magazine_lifecycle.send_command(
        "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
        prompt=prompt, now=lambda: NOW,
    )
    assert result["status"] == "failed"
    assert "sent_at" not in result


@pytest.mark.parametrize("phase", ("lease", "confirmation"))
def test_fresh_send_refuses_new_matching_publish_read_during_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, phase: str,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root)
    rows = [
        _observation("pin"), _observation("check"),
        _observation("publish", read_id="read-publish",
                     observed_at="2026-12-12T11:00:00Z"),
    ]
    _write_jsonl(issue_root / "receipts.jsonl", rows)
    monkeypatch.setattr(
        magazine_lifecycle, "load_edition",
        lambda *_args: SimpleNamespace(audiences=(
            SimpleNamespace(id="readers", description="Readers",
                            distribution_list="readers@example.test"),
        )),
    )

    def refresh() -> None:
        _write_jsonl(issue_root / "receipts.jsonl", [
            *rows, _observation("publish", read_id="newer",
                                observed_at="2026-12-12T11:30:00Z"),
        ])

    original_acquire = magazine_lifecycle.acquire_lease

    def acquire(*args: object, **kwargs: object) -> object:
        if phase == "lease":
            refresh()
        return original_acquire(*args, **kwargs)

    monkeypatch.setattr(magazine_lifecycle, "acquire_lease", acquire)
    answers = iter(("1", "yes", "none", "yes"))

    def prompt(question: str) -> str:
        if phase == "confirmation" and question.startswith("To is exactly"):
            refresh()
        return next(answers)

    with pytest.raises(ValueError, match="INPUTS CHANGED: rerun send"):
        magazine_lifecycle.send_command(
            "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
            prompt=prompt, now=lambda: NOW,
        )


def test_pending_correction_notice_keeps_draft_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_jsonl(issue_root / "receipts.jsonl", [_pending_attempt(
        kind="correction_notice", draft_path="send/issue_001.eml", draft_sha256=SHA,
    )])
    monkeypatch.setattr(magazine_lifecycle, "verify_send_draft", lambda _draft: None)
    result = magazine_lifecycle.send_command(
        "acme", "wins", 1, programs_root=programs_root, is_tty=lambda: True,
        prompt=lambda _question: "sent", now=lambda: NOW,
    )
    assert result["kind"] == "correction_notice"
    assert result["draft_path"] == "send/issue_001.eml"
    assert "method" not in result


def test_send_handler_refuses_unbound_pending_attempt_as_sent_without_eml(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_jsonl(issue_root / "receipts.jsonl", [_pending_attempt()])
    monkeypatch.setattr(
        magazine_lifecycle,
        "write_send_draft",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("recovery must not generate an EML")
        ),
    )
    monkeypatch.setattr(
        magazine_lifecycle,
        "verify_send_draft",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("recovery must not consume an unbound EML")
        ),
    )
    prompt = iter(("sent",))

    with pytest.raises(click.ClickException, match="TERMINAL REQUIRED"):
        magazine_lifecycle.send_command(
            "acme",
            "wins",
            1,
            programs_root=programs_root,
            is_tty=lambda: False,
            prompt=lambda _question: next(prompt),
            now=lambda: NOW,
        )
    with pytest.raises(
        ValueError,
        match="bound verified draft.*rerun send",
    ):
        magazine_lifecycle.send_command(
            "acme",
            "wins",
            1,
            programs_root=programs_root,
            is_tty=lambda: True,
            prompt=lambda _question: next(prompt),
            now=lambda: NOW,
        )

    assert not (issue_root / "send" / "issue_001.eml").exists()
    assert [
        row["status"]
        for row in load_issue(programs_root / "acme", "wins", 1).receipts
        if row.get("record_type") == "send_attempt"
    ] == ["pending"]

    result = magazine_lifecycle.send_command(
        "acme",
        "wins",
        1,
        programs_root=programs_root,
        is_tty=lambda: True,
        prompt=lambda _question: "failed",
        now=lambda: NOW,
    )

    assert result["status"] == "failed"
    assert [
        row["status"]
        for row in load_issue(programs_root / "acme", "wins", 1).receipts
        if row.get("record_type") == "send_attempt"
    ] == ["pending", "failed"]
    assert not (issue_root / "send" / "issue_001.eml").exists()


@pytest.mark.parametrize("damage", ("missing", "corrupt"))
def test_send_handler_refuses_unverified_archive_preview_without_eml(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    damage: str,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    archive = _write_release(issue_root)
    if damage == "missing":
        (archive / "preview.html").unlink()
    else:
        (archive / "preview.html").write_text(
            "<html><body>Changed preview</body></html>\n",
            encoding="utf-8",
        )
    (issue_root / "render").mkdir()
    (issue_root / "render" / "preview.html").write_text(
        "<html><body>Mutable issue preview</body></html>\n",
        encoding="utf-8",
    )
    _write_jsonl(
        issue_root / "receipts.jsonl",
        [
            _observation("pin"),
            _observation("check"),
            _observation("publish", read_id="read-publish"),
        ],
    )
    config = SimpleNamespace(
        audiences=(
            SimpleNamespace(
                id="readers",
                description="Readers",
                distribution_list="readers@example.test",
            ),
        ),
    )
    monkeypatch.setattr(magazine_lifecycle, "load_edition", lambda *_args: config)
    draft_path = issue_root / "send" / "issue_001.eml"

    with pytest.raises(ValueError, match="verified release|archive revision"):
        magazine_lifecycle.send_command(
            "acme",
            "wins",
            1,
            programs_root=programs_root,
            is_tty=lambda: True,
            prompt=lambda _question: (_ for _ in ()).throw(
                AssertionError("prompted before archive verification")
            ),
            now=lambda: NOW,
        )

    assert not draft_path.exists()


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
    answers = iter(("1", "yes", "none", "yes"))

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
    assert result["distribution"] == "readers@example.test"
    assert result["cc"] == ""
    assert not (issue_root / "send").exists()


@pytest.mark.parametrize("damage", ("missing", "corrupt"))
def test_interrupted_failed_send_closes_after_eml_damage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    damage: str,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    archive = _write_release(issue_root)
    _write_jsonl(
        issue_root / "receipts.jsonl",
        [
            _observation("pin"),
            _observation("check"),
            _observation("publish", read_id="read-publish"),
        ],
    )
    config = SimpleNamespace(
        audiences=(
            SimpleNamespace(
                id="readers",
                description="Readers",
                distribution_list="readers@example.test",
            ),
        ),
    )
    monkeypatch.setattr(magazine_lifecycle, "load_edition", lambda *_args: config)
    draft = magazine_lifecycle.write_send_draft(
        issue_root,
        archive,
        edition_title="wins",
        issue=1,
        recipient="readers@example.test",
        generated_at=NOW,
    )
    _write_jsonl(
        issue_root / "receipts.jsonl",
        [
            _observation("pin"),
            _observation("check"),
            _observation("publish", read_id="read-publish"),
            _pending_attempt(
                attempt_id="interrupted-damaged",
                draft_path="send/issue_001.eml",
                draft_sha256=draft.digest,
            ),
        ],
    )
    if damage == "missing":
        draft.path.unlink()
    else:
        draft.path.write_bytes(b"damaged eml")

    result = magazine_lifecycle.send_command(
        "acme",
        "wins",
        1,
        programs_root=programs_root,
        is_tty=lambda: True,
        prompt=lambda _question: "failed",
        now=lambda: NOW,
    )

    assert result["status"] == "failed"
    rows = [
        row
        for row in load_issue(programs_root / "acme", "wins", 1).receipts
        if row.get("record_type") == "send_attempt"
    ]
    assert [row["status"] for row in rows] == ["pending", "failed"]


@pytest.mark.parametrize("damage", ("missing", "corrupt"))
def test_fresh_failed_send_closes_without_relying_on_eml(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    damage: str,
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
        audiences=(
            SimpleNamespace(
                id="readers",
                description="Readers",
                distribution_list="readers@example.test",
            ),
        ),
    )
    monkeypatch.setattr(magazine_lifecycle, "load_edition", lambda *_args: config)
    answers = iter(("1", "yes", "none", "yes"))
    draft_path = issue_root / "send" / "issue_001.eml"

    def fresh_prompt(question: str) -> str:
        if question.startswith("Send outcome:"):
            if damage == "missing":
                assert not draft_path.exists()
            else:
                draft_path.parent.mkdir()
                draft_path.write_bytes(b"damaged eml")
            return "failed"
        return next(answers)

    result = magazine_lifecycle.send_command(
        "acme",
        "wins",
        1,
        programs_root=programs_root,
        is_tty=lambda: True,
        prompt=fresh_prompt,
        now=lambda: NOW,
    )

    assert result["status"] == "failed"
    rows = [
        row
        for row in load_issue(programs_root / "acme", "wins", 1).receipts
        if row.get("record_type") == "send_attempt"
    ]
    assert [row["status"] for row in rows] == ["pending", "failed"]


def test_send_handler_rechecks_pending_attempt_after_lease(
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
        "release_lease",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        magazine_lifecycle,
        "typer",
        SimpleNamespace(echo=lambda _text: None),
    )
    monkeypatch.setattr(
        magazine_lifecycle,
        "write_send_draft",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("pending attempt must be observed before draft write")
        ),
    )
    concurrent_attempt = _pending_attempt(attempt_id="attempt-racing")
    original_acquire = magazine_lifecycle.acquire_lease

    def acquire_after_preflight(
        *_args: object, **_kwargs: object
    ) -> object:
        lease = original_acquire(*_args, **_kwargs)
        append_send_attempt(issue_root / "receipts.jsonl", concurrent_attempt)
        return lease

    monkeypatch.setattr(
        magazine_lifecycle,
        "acquire_lease",
        acquire_after_preflight,
    )

    with pytest.raises(
        ValueError,
        match="resolve the pending send attempt",
    ):
        magazine_lifecycle.send_command(
            "acme",
            "wins",
            1,
            programs_root=programs_root,
            is_tty=lambda: True,
            prompt=lambda question: (
                "1"
                if "Type issue number" in question
                else "yes"
                if "Page access" in question or "Open draft" in question
                else "failed"
            ),
            now=lambda: NOW,
        )

    pending = [
        row
        for row in load_issue(programs_root / "acme", "wins", 1).receipts
        if row.get("record_type") == "send_attempt"
        and row.get("status") == "pending"
    ]
    assert [row["attempt_id"] for row in pending] == ["attempt-racing"]


def test_send_handler_blocks_append_when_lease_renewal_is_stale(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.workspace_lease import LeaseFencingTokenStale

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
    events: list[str] = []

    class StaleHeartbeat:
        def __init__(self, handle: object, **_kwargs: object) -> None:
            self.handle = handle

        def start(self) -> None:
            events.append("started")

        def stop(self) -> None:
            events.append("stopped")

        def renew_now(self) -> object:
            events.append("renewed")
            raise LeaseFencingTokenStale(1, 2)

    monkeypatch.setattr(
        magazine_lifecycle,
        "LeaseRenewalHeartbeat",
        StaleHeartbeat,
    )
    original_release = magazine_lifecycle.release_lease

    def release(handle: object, **kwargs: object) -> None:
        events.append("released")
        assert handle is not None
        original_release(handle, **kwargs)

    monkeypatch.setattr(magazine_lifecycle, "release_lease", release)
    answers = iter(("1", "yes", "none", "yes"))

    with pytest.raises(LeaseFencingTokenStale):
        magazine_lifecycle.send_command(
            "acme",
            "wins",
            1,
            programs_root=programs_root,
            is_tty=lambda: True,
            prompt=lambda _question: next(answers),
            now=lambda: NOW,
        )

    send_rows = [
        row
        for row in load_issue(programs_root / "acme", "wins", 1).receipts
        if row.get("record_type") == "send_attempt"
    ]
    assert send_rows == []
    assert not (issue_root / "send").exists()
    assert events == ["released", "started", "renewed", "stopped", "released"]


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


def test_write_release_tombstone_refuses_blank_and_conflicting_withdrawal(
    tmp_path: Path,
) -> None:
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
    with pytest.raises(ValueError, match="reason is required"):
        write_release_tombstone(
            revision,
            reason=" ",
            withdrawn_at=NOW,
            recorded={},
        )
    write_release_tombstone(
        revision,
        reason="Correction.",
        withdrawn_at=NOW,
        recorded={"principal": "acme\\ved"},
    )
    with pytest.raises(ValueError, match="already withdrawn"):
        write_release_tombstone(
            revision,
            reason="Different reason.",
            withdrawn_at=NOW,
            recorded={"principal": "acme\\ved"},
        )
    with pytest.raises(ValueError, match="UTC offset"):
        naive_path = tmp_path / "naive.jsonl"
        _write_jsonl(naive_path, [_intent()])
        close_save_intent(
            naive_path,
            "intent-1",
            outcome="closed",
            reason="",
            closed_at=datetime(2026, 12, 12, 12),
        )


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
            prompt=lambda _question: "1",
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
        prompt=lambda question: (
            "1" if question.startswith("Type issue number") else "yes"
        ),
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
        prompt=lambda _question: "failed",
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
        prompt=lambda question: (
            "1" if question.startswith("Type issue number") else "yes"
        ),
        now=lambda: NOW,
    )

    assert calls == ["evaluate"] * 5
    timings = [
        row
        for row in load_issue(programs_root / "acme", "wins", 1).receipts
        if row.get("record_type") == "ved_minutes"
    ]
    assert [row["step"] for row in timings] == ["withdraw"]


def test_withdraw_refuses_mismatched_typed_issue_before_derivation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root, _ = _handler_root(tmp_path)
    monkeypatch.setattr(
        magazine_lifecycle,
        "_derive_issue",
        lambda *_args: pytest.fail("lifecycle derivation must not run"),
    )

    with pytest.raises(
        ValueError,
        match=r"Typed issue number did not match --issue\.",
    ):
        magazine_lifecycle.withdraw_command(
            "acme",
            "wins",
            1,
            1,
            "Correction.",
            programs_root=programs_root,
            is_tty=lambda: True,
            prompt=lambda _question: "2",
            now=lambda: NOW,
        )


def test_terminal_command_records_ved_wall_time(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.magazine.lifecycle import Lifecycle

    _handler_config(monkeypatch)
    programs_root, _ = _handler_root(tmp_path)
    monkeypatch.setattr(
        magazine_lifecycle.lifecycle,
        "evaluate",
        lambda *_args, **_kwargs: Lifecycle(
            {"release": "none", "page": "pinned", "content": "replied"}
        ),
    )
    monkeypatch.setattr(
        "src.core.magazine.approval.approve_save",
        lambda *_args, **_kwargs: {"stage": "save"},
    )
    ticks = iter((10.0, 70.0))

    magazine_lifecycle.approve_command(
        "acme",
        "wins",
        1,
        stage="save",
        programs_root=programs_root,
        is_tty=lambda: True,
        prompt=lambda _question: "yes",
        now=lambda: NOW,
        clock=lambda: next(ticks),
    )

    timing = [
        row
        for row in load_issue(
            programs_root / "acme", "wins", 1
        ).receipts
        if row.get("record_type") == "ved_minutes"
    ]
    assert timing == [
        {
            "schema_version": "3.0",
            "record_type": "ved_minutes",
            "step": "approve-save",
            "elapsed_seconds": 60,
            "recorded_at": "2026-12-12T12:00:00Z",
        }
    ]


@pytest.mark.parametrize(
    ("value", "expected"),
    (
        ("ready", "ready"),
        ({"state": "ready"}, "ready"),
        ({"position": "planned"}, "planned"),
        ({"phase": "sent"}, "sent"),
        ({"other": 1}, "present"),
        (None, "present"),
    ),
)
def test_status_trail_state_and_lifecycle_rows(
    value: object,
    expected: str,
) -> None:
    assert magazine_status._trail_state(value) == expected
    rows = magazine_status._lifecycle_trail(
        {"release": value, "items": {"itm-one": "replied"}}
    )
    assert rows[0].state == expected
    assert rows[1].item_id == "itm-one"


def test_status_action_and_json_contracts_cover_complete_and_pending() -> None:
    action = magazine_lifecycle.lifecycle.LifecycleNext(
        actor="ved",
        kind="handoff",
        inputs={"read_id": "read-1"},
        handoff={"type": "run_script", "artifact": "save.js", "expect": "download"},
        why="Run save.",
    )
    pending = magazine_status.IssueStatus(
        "acme",
        "wins",
        1,
        (),
        {"release": "save_issued"},
        ("SAVE NOT READY: open",),
        action,
    )
    complete = magazine_status.IssueStatus(
        "acme",
        "wins",
        1,
        (),
        {"release": "measured"},
    )

    pending_action = magazine_status.next_action(pending)
    assert pending_action.handoff == action.handoff
    pending_json = magazine_status.status_json(pending, {"console": 4})
    assert pending_json["ved_minutes"] == {"console": 4}
    assert pending_json["next"]["inputs"] == {"read_id": "read-1"}
    complete_action = magazine_status.next_action(complete)
    assert complete_action.argv[1] == "doctor"
    assert magazine_status.status_json(complete)["next"]["argv"] == list(
        complete_action.argv
    )


def test_status_record_trail_covers_current_stale_and_missing_records(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    item = SimpleNamespace(
        id="itm-one",
        revision=1,
    )
    resolved = SimpleNamespace(
        item=item,
        placement=object(),
    )
    labels = {"measured": "observed", "reported": "reported", "estimated": "estimated"}
    digest_calls: list[dict[str, object]] = []

    def _packet_digest(*_args: object, **kwargs: object) -> str:
        digest_calls.append(kwargs)
        return SHA

    monkeypatch.setattr(magazine_status, "packet_digest", _packet_digest)
    records = IssueRecords(
        plan={"intake": "list"},
        packets=(
            {
                "packet_id": "packet-1",
                "item_id": "itm-one",
                "item_revision": 1,
                "digest": SHA,
                "code": "A1-a1b2c3",
            },
        ),
        replies=(
            _reply(sender_not_owner=True),
        ),
        approvals=(
            {
                "approval_id": "approval-1",
                "item_id": "itm-one",
                "item_revision": 1,
                "digest": SHA,
                "reply_id": "reply-1",
            },
        ),
        receipts=(
            _observation("pin"),
            _intent(),
            _draft(),
            {"record_type": "qa", "result": "skipped"},
            _observation("check"),
            _observation("publish"),
            _pending_attempt(),
        ),
        releases=(_release(),),
        metrics=({"views": 1},),
    )

    rows = magazine_status._record_trail(
        records, (resolved,), evidence_labels=labels
    )
    by_step = {row.step: row for row in rows}
    assert by_step["packet_code"].state == "A1-a1b2c3"
    assert "(sender mismatch)" in by_step["reply"].detail
    assert by_step["approval"].state == "approved"
    assert by_step["intake_binding"].state == "bound"
    assert by_step["metrics"].state == "recorded"
    assert by_step["intents"].state == "closed"
    assert "failed" not in by_step["intents"].detail
    assert all(call == {"evidence_labels": labels, "tiles": ()} for call in digest_calls)

    stale = replace(records, replies=(), approvals=())
    stale_rows = magazine_status._record_trail(
        stale, (resolved,), evidence_labels=labels
    )
    assert {row.step: row.state for row in stale_rows}["reply"] == "missing"

    failed = replace(
        records,
        receipts=(_intent(), _draft(outcome="failed")),
    )
    failed_rows = magazine_status._record_trail(
        failed, (resolved,), evidence_labels=labels
    )
    failed_intent = next(
        row for row in failed_rows if row.step == "intents"
    )
    assert failed_intent.state == "closed"
    assert "failed" in failed_intent.detail


def test_issue_status_uses_single_lifecycle_derivation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    resolved = SimpleNamespace(items=())
    records = IssueRecords()
    derived = magazine_lifecycle.lifecycle.Lifecycle(
        {"release": "none"},
        ("blocked",),
        magazine_lifecycle.lifecycle.LifecycleNext(
            actor="agent",
            kind="command",
            argv=("vertex", "magazine", "read"),
            why="Read.",
        ),
    )
    config = SimpleNamespace(program_id="acme")
    monkeypatch.setattr(magazine_status, "load_edition", lambda *_args: config)
    monkeypatch.setattr(
        magazine_status, "load_plan", lambda *_args: object()
    )
    monkeypatch.setattr(
        magazine_status, "resolve_issue", lambda *_args: resolved
    )
    monkeypatch.setattr(
        magazine_status.lifecycle_records, "load_issue",
        lambda *_args: records,
    )
    monkeypatch.setattr(
        magazine_status.lifecycle, "evaluate",
        lambda *_args: derived,
    )

    result = magazine_status.issue_status(
        program_root=tmp_path,
        edition_id="wins",
        issue=1,
        now=NOW,
    )

    assert result.position == {"release": "none"}
    assert result.blockers == ("blocked",)
    assert result.lifecycle_next is derived.next
    assert any(row.step == "blocker" for row in result.trail)


def test_issue_status_gates_missing_plan_on_enabled_edition_intake(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    edition_root = tmp_path / "magazine" / "editions" / "wins"
    edition_root.mkdir(parents=True)
    (edition_root / "edition.yaml").write_text(
        "intake:\n  enabled: true\n",
        encoding="utf-8",
    )
    config = SimpleNamespace(program_id="acme")
    intake_next = magazine_lifecycle.lifecycle.LifecycleNext(
        actor="agent",
        kind="command",
        argv=("vertex", "magazine", "read", "--purpose", "intake-index"),
        why="Read intake.",
    )
    intake = magazine_lifecycle.lifecycle.EditionLifecycle(
        {"intake": "none"},
        (),
        intake_next,
    )
    monkeypatch.setattr(magazine_status, "load_edition", lambda *_args: config)
    monkeypatch.setattr(
        magazine_status.lifecycle_records,
        "load_issue",
        lambda *_args: IssueRecords(),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle_records,
        "load_edition",
        lambda *_args: EditionRecords(),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle,
        "evaluate_edition",
        lambda *_args: intake,
    )
    monkeypatch.setattr(
        magazine_status.lifecycle,
        "evaluate",
        lambda *_args: magazine_lifecycle.lifecycle.Lifecycle(
            {"content": "none"},
            next=magazine_lifecycle.lifecycle.LifecycleNext(
                actor="agent",
                kind="command",
                argv=("vertex", "magazine", "plan", "new"),
                why="Create plan.",
            ),
        ),
    )

    result = magazine_status.issue_status(
        program_root=tmp_path,
        edition_id="wins",
        issue=1,
        now=NOW,
    )

    assert result.position == {"intake": "none"}
    assert result.lifecycle_next is intake_next


def test_issue_status_without_plan_or_enabled_intake_returns_plan_new(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    edition_root = tmp_path / "magazine" / "editions" / "wins"
    edition_root.mkdir(parents=True)
    (edition_root / "edition.yaml").write_text(
        "intake:\n  enabled: false\n",
        encoding="utf-8",
    )
    config = SimpleNamespace(program_id="acme", edition_id="wins")
    plan_new = magazine_lifecycle.lifecycle.Lifecycle(
        {"content": "none"},
        next=magazine_lifecycle.lifecycle.LifecycleNext(
            actor="agent",
            kind="command",
            argv=("vertex", "magazine", "plan", "new"),
            why="Create plan.",
        ),
    )
    monkeypatch.setattr(magazine_status, "load_edition", lambda *_args: config)
    monkeypatch.setattr(
        magazine_status.lifecycle_records,
        "load_issue",
        lambda *_args: IssueRecords(),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle, "evaluate", lambda *_args: plan_new
    )
    monkeypatch.setattr(
        magazine_status.lifecycle,
        "evaluate_edition",
        lambda *_args: pytest.fail("disabled intake must not gate"),
    )

    result = magazine_status.issue_status(
        program_root=tmp_path,
        edition_id="wins",
        issue=1,
        now=NOW,
    )

    assert result.position == {"content": "none"}
    assert result.lifecycle_next is plan_new.next


def test_issue_status_does_not_gate_non_list_plan_intake(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    resolved = SimpleNamespace(items=())
    records = IssueRecords(plan={"intake": "email"})
    derived = magazine_lifecycle.lifecycle.Lifecycle({"content": "replied"})
    config = SimpleNamespace(program_id="acme")
    monkeypatch.setattr(magazine_status, "load_edition", lambda *_args: config)
    monkeypatch.setattr(magazine_status, "load_plan", lambda *_args: object())
    monkeypatch.setattr(
        magazine_status, "resolve_issue", lambda *_args: resolved
    )
    monkeypatch.setattr(
        magazine_status.lifecycle_records, "load_issue",
        lambda *_args: records,
    )
    monkeypatch.setattr(
        magazine_status.lifecycle, "evaluate", lambda *_args: derived
    )
    monkeypatch.setattr(
        magazine_status.lifecycle,
        "evaluate_edition",
        lambda *_args: pytest.fail("email intake must not gate"),
    )

    result = magazine_status.issue_status(
        program_root=tmp_path,
        edition_id="wins",
        issue=1,
        now=NOW,
    )

    assert result.lifecycle_next is derived.next


def test_issue_status_prefers_agent_intake_action_to_issue_metrics(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    edition_root = tmp_path / "magazine" / "editions" / "wins"
    edition_root.mkdir(parents=True)
    (edition_root / "edition.yaml").write_text(
        "intake:\n  enabled: true\n",
        encoding="utf-8",
    )
    config = SimpleNamespace(program_id="acme", edition_id="wins")
    intake_next = magazine_lifecycle.lifecycle.LifecycleNext(
        actor="agent",
        kind="command",
        argv=(
            "vertex", "magazine", "intake", "import",
            "--status-result", "--intent", "intent-1",
        ),
        why="Import intake status.",
    )
    metrics_next = magazine_lifecycle.lifecycle.LifecycleNext(
        actor="agent",
        kind="command",
        argv=("vertex", "magazine", "read", "--purpose", "metrics"),
        why="Read metrics.",
    )
    monkeypatch.setattr(magazine_status, "load_edition", lambda *_args: config)
    monkeypatch.setattr(magazine_status, "load_plan", lambda *_args: object())
    monkeypatch.setattr(
        magazine_status, "resolve_issue", lambda *_args: SimpleNamespace(items=())
    )
    monkeypatch.setattr(
        magazine_status.lifecycle_records,
        "load_issue",
        lambda *_args: IssueRecords(plan={}),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle_records,
        "load_edition",
        lambda *_args: EditionRecords(),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle,
        "evaluate_edition",
        lambda *_args: magazine_lifecycle.lifecycle.EditionLifecycle(
            {"intake": "vetted"}, next=intake_next
        ),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle,
        "evaluate",
        lambda *_args: magazine_lifecycle.lifecycle.Lifecycle(
            {"release": "sent"}, next=metrics_next
        ),
    )

    result = magazine_status.issue_status(
        program_root=tmp_path,
        edition_id="wins",
        issue=1,
        now=NOW,
    )

    assert result.lifecycle_next is intake_next


def test_issue_status_prefers_issue_metrics_to_completed_issue_doctor(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    edition_root = tmp_path / "magazine" / "editions" / "wins"
    edition_root.mkdir(parents=True)
    (edition_root / "edition.yaml").write_text(
        "intake:\n  enabled: true\n",
        encoding="utf-8",
    )
    config = SimpleNamespace(program_id="acme", edition_id="wins")
    doctor_next = magazine_lifecycle.lifecycle.LifecycleNext(
        actor="agent",
        kind="command",
        argv=(
            "vertex",
            "doctor",
            "--edition",
            "wins",
            "--magazine",
            "--format",
            "json",
        ),
        why="Run doctor.",
    )
    metrics_next = magazine_lifecycle.lifecycle.LifecycleNext(
        actor="agent",
        kind="command",
        argv=("vertex", "magazine", "read", "--purpose", "metrics"),
        why="Read metrics.",
    )
    monkeypatch.setattr(magazine_status, "load_edition", lambda *_args: config)
    monkeypatch.setattr(magazine_status, "load_plan", lambda *_args: object())
    monkeypatch.setattr(
        magazine_status,
        "resolve_issue",
        lambda *_args: SimpleNamespace(items=()),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle_records,
        "load_issue",
        lambda *_args: IssueRecords(plan={}),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle_records,
        "load_edition",
        lambda *_args: EditionRecords(),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle,
        "evaluate_edition",
        lambda *_args: magazine_lifecycle.lifecycle.EditionLifecycle(
            {"intake": "status_written"},
            next=doctor_next,
        ),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle,
        "evaluate",
        lambda *_args: magazine_lifecycle.lifecycle.Lifecycle(
            {"release": "sent"},
            next=metrics_next,
        ),
    )

    result = magazine_status.issue_status(
        program_root=tmp_path,
        edition_id="wins",
        issue=1,
        now=NOW,
    )

    assert result.lifecycle_next is metrics_next


def test_issue_status_prefers_agent_issue_action_to_ved_intake(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    edition_root = tmp_path / "magazine" / "editions" / "wins"
    edition_root.mkdir(parents=True)
    (edition_root / "edition.yaml").write_text(
        "intake:\n  enabled: true\n",
        encoding="utf-8",
    )
    config = SimpleNamespace(program_id="acme", edition_id="wins")
    intake_next = magazine_lifecycle.lifecycle.LifecycleNext(
        actor="ved",
        kind="command",
        argv=("vertex", "magazine", "intake", "vet"),
        why="Vet intake.",
    )
    issue_next = magazine_lifecycle.lifecycle.LifecycleNext(
        actor="agent",
        kind="command",
        argv=("vertex", "magazine", "plan", "new"),
        why="Create plan.",
    )
    monkeypatch.setattr(magazine_status, "load_edition", lambda *_args: config)
    monkeypatch.setattr(magazine_status, "load_plan", lambda *_args: object())
    monkeypatch.setattr(
        magazine_status, "resolve_issue", lambda *_args: SimpleNamespace(items=())
    )
    monkeypatch.setattr(
        magazine_status.lifecycle_records,
        "load_issue",
        lambda *_args: IssueRecords(plan={}),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle_records,
        "load_edition",
        lambda *_args: EditionRecords(),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle,
        "evaluate_edition",
        lambda *_args: magazine_lifecycle.lifecycle.EditionLifecycle(
            {"intake": "read"}, next=intake_next
        ),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle,
        "evaluate",
        lambda *_args: magazine_lifecycle.lifecycle.Lifecycle(
            {"content": "none"}, next=issue_next
        ),
    )

    result = magazine_status.issue_status(
        program_root=tmp_path,
        edition_id="wins",
        issue=1,
        now=NOW,
    )

    # Tech Spec 6.2 gives the agent issue action precedence over Ved intake.
    assert result.lifecycle_next is issue_next


@pytest.mark.parametrize("include_intake_plan", (False, True))
def test_issue_status_advances_outstanding_page_read_plans(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    include_intake_plan: bool,
) -> None:
    edition_root = tmp_path / "magazine" / "editions" / "wins"
    edition_root.mkdir(parents=True)
    (edition_root / "edition.yaml").write_text(
        "intake:\n  enabled: true\n",
        encoding="utf-8",
    )
    issue_plan_root = (
        edition_root / "issues" / "issue_001" / "browser" / "read-pin"
    )
    issue_plan_root.mkdir(parents=True)
    plan = {
        "schema_version": "3.0",
        "read_id": "read-pin",
        "program_id": "acme",
        "edition_id": "wins",
        "purpose": "pin",
        "pin_epoch": 1,
        "issued_at": "2026-12-12T12:00:00Z",
        "expires_at": "2026-12-12T14:00:00Z",
        "runner": "console",
        "urls": [],
        "target": {},
    }
    (issue_plan_root / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    if include_intake_plan:
        intake_plan_root = (
            tmp_path
            / "magazine"
            / "intake"
            / "list-1"
            / "reads"
            / "read-intake"
        )
        intake_plan_root.mkdir(parents=True)
        plan.update(
            read_id="read-intake",
            purpose="intake-index",
            pin_epoch=0,
        )
        (intake_plan_root / "plan.json").write_text(
            json.dumps(plan),
            encoding="utf-8",
        )
        (intake_plan_root / "summary.json").write_text(
            "{}",
            encoding="utf-8",
        )
    config = SimpleNamespace(program_id="acme", edition_id="wins")
    page_next = magazine_lifecycle.lifecycle.LifecycleNext(
        actor="agent",
        kind="command",
        argv=("vertex", "magazine", "read", "--purpose", "pin"),
        why="Pin page.",
    )
    monkeypatch.setattr(magazine_status, "load_edition", lambda *_args: config)
    monkeypatch.setattr(magazine_status, "load_plan", lambda *_args: object())
    monkeypatch.setattr(
        magazine_status, "resolve_issue", lambda *_args: SimpleNamespace(items=())
    )
    monkeypatch.setattr(
        magazine_status.lifecycle_records,
        "load_issue",
        lambda *_args: IssueRecords(plan={}),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle_records,
        "load_edition",
        lambda *_args: EditionRecords(),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle,
        "evaluate_edition",
        lambda *_args: magazine_lifecycle.lifecycle.EditionLifecycle(
            {"intake": "status_written"},
            next=magazine_lifecycle.lifecycle.LifecycleNext(
                actor="agent",
                kind="command",
                argv=(
                    "vertex",
                    "magazine",
                    "intake",
                    "vet",
                    "--propose",
                ),
                why="Prepare intake proposals.",
            ),
        ),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle,
        "evaluate",
        lambda *_args: magazine_lifecycle.lifecycle.Lifecycle(
            {"content": "replied", "page": "unpinned"}, next=page_next
        ),
    )
    monkeypatch.setattr(
        magazine_status,
        "_new_intake_item_action",
        lambda *_args: magazine_lifecycle.lifecycle.LifecycleNext(
            actor="agent",
            kind="command",
            argv=("vertex", "magazine", "item", "new"),
            why="Create accepted intake item.",
        ),
    )

    result = magazine_status.issue_status(
        program_root=tmp_path,
        edition_id="wins",
        issue=1,
        now=NOW,
    )

    assert result.lifecycle_next is not None
    if include_intake_plan:
        assert result.lifecycle_next.argv[2] == "record"
        assert result.lifecycle_next.argv[-1] == "read-intake"
    else:
        assert result.lifecycle_next.argv[2] == "read"
        assert "--purpose" in result.lifecycle_next.argv
        assert "intake-index" in result.lifecycle_next.argv


def test_issue_status_records_outstanding_metrics_read_plan(
    tmp_path: Path,
) -> None:
    edition_root = tmp_path / "magazine" / "editions" / "wins"
    read_root = (
        edition_root
        / "issues"
        / "issue_001"
        / "browser"
        / "read-metrics"
    )
    read_root.mkdir(parents=True)
    plan = {
        "schema_version": "3.0",
        "read_id": "read-metrics",
        "purpose": "metrics",
        "pin_epoch": 1,
        "issued_at": "2026-12-12T12:00:00Z",
        "expires_at": "2026-12-12T14:00:00Z",
        "runner": "agent",
        "urls": [],
        "target": {},
    }
    (read_root / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    (read_root / "summary.json").write_text("{}", encoding="utf-8")
    action = magazine_lifecycle.lifecycle.LifecycleNext(
        actor="agent",
        kind="command",
        argv=(
            "vertex", "magazine", "read",
            "--program", "acme",
            "--edition", "wins",
            "--issue", "1",
            "--purpose", "metrics",
        ),
        why="Read metrics.",
    )

    progress = magazine_status._read_progress_action(
        tmp_path,
        SimpleNamespace(program_id="acme", edition_id="wins"),
        1,
        action,
        list_intake=True,
    )

    assert progress is not None
    assert progress.argv[2] == "record"
    assert progress.argv[-1] == "read-metrics"


def test_issue_status_does_not_reopen_intake_authoring_after_release(
    tmp_path: Path,
) -> None:
    action = magazine_status._new_intake_item_action(
        tmp_path,
        "wins",
        IssueRecords(
            issue=1,
            plan={"intake": "list"},
            releases=(_release(),),
        ),
    )

    assert action is None


def test_issue_status_records_completed_intake_before_approval(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    edition_root = tmp_path / "magazine" / "editions" / "wins"
    edition_root.mkdir(parents=True)
    (edition_root / "edition.yaml").write_text(
        "intake:\n  enabled: true\n",
        encoding="utf-8",
    )
    page_plan = (
        edition_root / "issues" / "issue_001" / "browser" / "read-pin"
    )
    intake_plan = (
        tmp_path
        / "magazine"
        / "intake"
        / "list-1"
        / "reads"
        / "read-intake"
    )
    payload = {
        "schema_version": "3.0",
        "read_id": "read-pin",
        "program_id": "acme",
        "edition_id": "wins",
        "purpose": "pin",
        "pin_epoch": 1,
        "issued_at": "2026-12-12T12:00:00Z",
        "expires_at": "2026-12-12T14:00:00Z",
        "runner": "console",
        "urls": [],
        "target": {},
    }
    page_plan.mkdir(parents=True)
    (page_plan / "plan.json").write_text(json.dumps(payload), encoding="utf-8")
    (page_plan / "summary.json").write_text("{}", encoding="utf-8")
    intake_plan.mkdir(parents=True)
    payload.update(
        read_id="read-intake",
        purpose="intake-index",
        pin_epoch=0,
        issued_at="2026-12-12T12:01:00Z",
    )
    (intake_plan / "plan.json").write_text(json.dumps(payload), encoding="utf-8")
    (intake_plan / "summary.json").write_text("{}", encoding="utf-8")
    config = SimpleNamespace(program_id="acme", edition_id="wins")
    page_next = magazine_lifecycle.lifecycle.LifecycleNext(
        actor="ved",
        kind="command",
        argv=("vertex", "magazine", "approve", "--stage", "save"),
        why="Approve save.",
    )
    monkeypatch.setattr(magazine_status, "load_edition", lambda *_args: config)
    monkeypatch.setattr(magazine_status, "load_plan", lambda *_args: object())
    monkeypatch.setattr(
        magazine_status,
        "resolve_issue",
        lambda *_args: SimpleNamespace(items=()),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle_records,
        "load_issue",
        lambda *_args: IssueRecords(plan={}),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle_records,
        "load_edition",
        lambda *_args: EditionRecords(),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle,
        "evaluate_edition",
        lambda *_args: magazine_lifecycle.lifecycle.EditionLifecycle(
            {"intake": "status_written"}
        ),
    )
    monkeypatch.setattr(
        magazine_status.lifecycle,
        "evaluate",
        lambda *_args: magazine_lifecycle.lifecycle.Lifecycle(
            {"page": "pinned"},
            next=page_next,
        ),
    )
    result = magazine_status.issue_status(
        program_root=tmp_path,
        edition_id="wins",
        issue=1,
        now=NOW,
    )
    assert result.lifecycle_next is not None
    assert result.lifecycle_next.argv[2] == "record"
    assert result.lifecycle_next.argv[-1] == "read-intake"


def test_draft_record_action_uses_configured_downloads_without_env(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    intent = _intent()
    (downloads / f"vertex-save-{intent['intent_id']}.json").write_text(
        "{}\n",
        encoding="utf-8",
    )
    edition_path = (
        tmp_path
        / "magazine"
        / "editions"
        / "wins"
        / "edition.yaml"
    )
    edition_path.parent.mkdir(parents=True)
    edition_path.write_text(
        yaml.safe_dump(
            {
                "schema_version": "3.0",
                "magazine": {"downloads_dir": str(downloads)},
            }
        ),
        encoding="utf-8",
    )
    action = magazine_status._draft_record_action(
        tmp_path,
        IssueRecords(receipts=(intent,)),
        program_id="acme",
        edition_id="wins",
        edition=SimpleNamespace(
            downloads_dir=downloads,
        ),
        issue=1,
    )

    assert action is not None
    assert action.argv[2] == "record"
    assert "--draft" in action.argv
    assert action.argv[-4:] == ("--intent", "intent-1", "--issue", "1")


@pytest.mark.parametrize(
    ("intake", "issue", "json_output"),
    (
        (True, None, True),
        (True, None, False),
        (False, 1, True),
        (False, 1, False),
    ),
)
def test_status_command_covers_intake_issue_and_text_json_branches(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    intake: bool,
    issue: int | None,
    json_output: bool,
) -> None:
    config = SimpleNamespace(program_id="acme")
    action = magazine_lifecycle.lifecycle.LifecycleNext(
        actor="agent",
        kind="command",
        argv=("vertex", "magazine", "read"),
        why="Read.",
    )
    monkeypatch.setattr(
        magazine_lifecycle, "resolve_program_root",
        lambda *_args: tmp_path,
    )
    monkeypatch.setattr(
        magazine_lifecycle, "load_edition",
        lambda *_args: config,
    )
    monkeypatch.setattr(
        magazine_lifecycle.lifecycle_records, "load_edition",
        lambda *_args: EditionRecords(),
    )
    monkeypatch.setattr(
        magazine_lifecycle.lifecycle, "evaluate_edition",
        lambda *_args: magazine_lifecycle.lifecycle.EditionLifecycle(
            {"intake": "none"}, next=action
        ),
    )
    monkeypatch.setattr(
        magazine_lifecycle,
        "issue_status",
        lambda **_kwargs: magazine_status.IssueStatus(
            "acme", "wins", 1,
            (magazine_status.StatusTrail("itm-one", "reply", "yes", "Yes."),),
            {"release": "none"},
            (),
            action,
        ),
    )
    monkeypatch.setattr(
        magazine_lifecycle,
        "next_action",
        lambda _status: magazine_status.NextAction(
            "vertex magazine read",
            "Read.",
        ),
    )
    monkeypatch.setattr(
        magazine_lifecycle,
        "status_json",
        lambda _status, _ved_minutes=None: {"position": {}, "next": {}},
    )

    magazine_lifecycle.status_command(
        " acme ",
        " wins ",
        issue=issue,
        intake=intake,
        json_output=json_output,
    )

    assert capsys.readouterr().out


def test_status_command_rejects_ambiguous_selector_and_uses_environment_root(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    with pytest.raises(typer.BadParameter):
        magazine_lifecycle.status_command(
            "acme", "wins", issue=1, intake=True
        )
    monkeypatch.setenv("VERTEX_PROGRAMS_ROOT", str(tmp_path))
    roots: list[Path] = []
    monkeypatch.setattr(
        magazine_lifecycle,
        "resolve_program_root",
        lambda root, _program: roots.append(root) or tmp_path,
    )
    monkeypatch.setattr(
        magazine_lifecycle, "load_edition",
        lambda *_args: SimpleNamespace(program_id="acme"),
    )
    monkeypatch.setattr(
        magazine_lifecycle,
        "issue_status",
        lambda **_kwargs: magazine_status.IssueStatus(
            "acme", "wins", 1, ()
        ),
    )
    monkeypatch.setattr(
        magazine_lifecycle,
        "next_action",
        lambda _status: magazine_status.NextAction("vertex doctor", "Done."),
    )
    magazine_lifecycle.status_command("acme", "wins", issue=1)
    assert roots == [tmp_path]


@pytest.mark.parametrize(
    ("value", "expected"),
    ((1, 1), (0, 0), (-1, 0), (True, 0), ("1", 0), (None, 0)),
)
def test_lifecycle_handler_positive_int_helper(
    value: object,
    expected: int,
) -> None:
    assert magazine_lifecycle._positive_int(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    (
        (None, None),
        ("invalid", None),
        ("2026-12-12T12:00:00", None),
        ("2026-12-12T12:00:00Z", NOW),
    ),
)
def test_lifecycle_handler_timestamp_helper(
    value: object,
    expected: datetime | None,
) -> None:
    assert magazine_lifecycle._timestamp(value) == expected


def test_lifecycle_handler_payload_helpers_cover_none_and_filtering() -> None:
    no_action = magazine_lifecycle._next_payload(None)
    assert no_action["argv"] == []
    assert magazine_lifecycle._next_label(
        {"argv": "not-a-list", "why": "Fallback."}
    ) == "none - Fallback."
    receipts = (
        object(),
        {"record_type": "intent", "intent_id": "intent-1", "outcome": "open"},
        {
            "record_type": "send_attempt",
            "attempt_id": "attempt-1",
            "status": "pending",
        },
        {
            "record_type": "observation",
            "kind": "publish",
            "pin_epoch": 1,
            "result": "match",
            "read_id": "read-1",
        },
    )
    assert magazine_lifecycle._open_intent(receipts)["intent_id"] == "intent-1"  # type: ignore[index]
    assert magazine_lifecycle._pending_send(receipts)["attempt_id"] == "attempt-1"  # type: ignore[index]
    assert magazine_lifecycle._latest_publish(receipts, 1)["read_id"] == "read-1"  # type: ignore[index]
    assert magazine_lifecycle._latest_release(
        (object(), {"arev": True}, {"arev": 2})
    ) == {"arev": 2}


def test_lifecycle_handler_tty_exact_and_operator_helpers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(
        click.ClickException,
        match=r"TERMINAL REQUIRED: send",
    ):
        magazine_lifecycle._require_tty(lambda: False, "send")
    magazine_lifecycle._require_exact(lambda _question: "yes", "Confirm", "yes")
    with pytest.raises(ValueError, match="did not match"):
        magazine_lifecycle._require_exact(lambda _question: "no", "Confirm", "yes")
    identity = SimpleNamespace(
        actor="ved",
        principal="acme\\ved",
        machine="host",
        session="session",
    )
    monkeypatch.setattr(
        magazine_lifecycle, "capture_operator_identity",
        lambda *_args, **_kwargs: identity,
    )
    assert magazine_lifecycle._operator("withdraw")["principal"] == "acme\\ved"


def test_status_reports_recorded_ved_minutes(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    monkeypatch.setattr(
        magazine_lifecycle,
        "issue_status",
        lambda **_kwargs: magazine_status.IssueStatus(
            "acme",
            "wins",
            1,
            (),
            {"release": "none"},
            (),
            None,
        ),
    )
    _write_jsonl(
        issue_root / "receipts.jsonl",
        [
            {
                "schema_version": "3.0",
                "record_type": "ved_minutes",
                "step": "approve-save",
                "elapsed_seconds": 121,
                "recorded_at": "2026-12-12T12:00:00Z",
            },
            {
                "schema_version": "3.0",
                "record_type": "ved_minutes",
                "step": "approve-save",
                "elapsed_seconds": 59,
                "recorded_at": "2026-12-12T12:04:00Z",
            },
            {
                "schema_version": "3.0",
                "record_type": "ved_minutes",
                "step": "send",
                "elapsed_seconds": 60,
                "recorded_at": "2026-12-12T12:10:00Z",
            },
        ],
    )

    magazine_lifecycle.status_command(
        "acme",
        "wins",
        1,
        json_output=True,
        programs_root=programs_root,
    )

    payload = json.loads(capsys.readouterr().out)
    assert payload["ved_minutes"] == {
        "approve-save": 3,
        "send": 1,
    }
    assert magazine_lifecycle._wire_time(NOW) == "2026-12-12T12:00:00Z"


@pytest.mark.parametrize(
    ("stage", "abandon", "reason", "is_tty", "match"),
    (
        ("save", True, "Lost.", True, "cannot be combined"),
        (None, True, " ", True, "reason is required"),
        (None, False, None, False, "TERMINAL REQUIRED"),
        (None, False, None, True, "Specify --stage"),
    ),
)
def test_approve_handler_usage_refusals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stage: str | None,
    abandon: bool,
    reason: str | None,
    is_tty: bool,
    match: str,
) -> None:
    _handler_config(monkeypatch)
    programs_root, _ = _handler_root(tmp_path)
    with pytest.raises((ValueError, typer.BadParameter, click.ClickException), match=match):
        magazine_lifecycle.approve_command(
            "acme",
            "wins",
            1,
            stage=stage,  # type: ignore[arg-type]
            abandon_save=abandon,
            reason=reason,
            programs_root=programs_root,
            is_tty=lambda: is_tty,
            prompt=lambda _question: "yes",
            now=lambda: NOW,
        )


@pytest.mark.parametrize(
    ("stage", "position", "blockers", "match"),
    (
        (
            "save",
            {"content": "authoring", "page": "pinned", "release": "none"},
            (),
            "SAVE NOT READY",
        ),
        (
            "release",
            {"release": "none"},
            ("RELEASE NOT READY: no draft",),
            "RELEASE NOT READY",
        ),
    ),
)
def test_approve_handler_refuses_derived_preconditions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stage: str,
    position: dict[str, object],
    blockers: tuple[str, ...],
    match: str,
) -> None:
    _handler_config(monkeypatch)
    programs_root, _ = _handler_root(tmp_path)
    monkeypatch.setattr(
        magazine_lifecycle,
        "_derive_issue",
        lambda *_args: (
            IssueRecords(plan={"slots": {"featured": ("itm-one",)}}),
            SimpleNamespace(),
            magazine_lifecycle.lifecycle.Lifecycle(position, blockers),
        ),
    )
    with pytest.raises(ValueError, match=match):
        magazine_lifecycle.approve_command(
            "acme",
            "wins",
            1,
            stage=stage,  # type: ignore[arg-type]
            programs_root=programs_root,
            is_tty=lambda: True,
            now=lambda: NOW,
        )


def test_approve_handler_delegates_save_and_release(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.magazine import approval

    _handler_config(monkeypatch)
    programs_root, _ = _handler_root(tmp_path)
    states = iter(
        (
            magazine_lifecycle.lifecycle.Lifecycle(
                {
                    "content": "replied",
                    "page": "pinned",
                    "release": "none",
                }
            ),
            magazine_lifecycle.lifecycle.Lifecycle(
                {"release": "draft_verified"}
            ),
        )
    )
    monkeypatch.setattr(
        magazine_lifecycle,
        "_derive_issue",
        lambda *_args: (
            IssueRecords(),
            SimpleNamespace(),
            next(states),
        ),
    )
    monkeypatch.setattr(
        approval,
        "approve_save",
        lambda *_args, **_kwargs: {"stage": "save"},
    )
    monkeypatch.setattr(
        approval,
        "approve_release",
        lambda *_args, **_kwargs: {"stage": "release"},
    )
    assert magazine_lifecycle.approve_command(
        "acme", "wins", 1, stage="save",
        programs_root=programs_root, is_tty=lambda: True,
    ) == {"stage": "save"}
    assert magazine_lifecycle.approve_command(
        "acme", "wins", 1, stage="release",
        programs_root=programs_root, is_tty=lambda: True,
    ) == {"stage": "release"}


def test_send_handler_refuses_missing_release_binding_publish_and_audience(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, _ = _handler_root(tmp_path)
    cases = (
        (IssueRecords(), "no active release"),
        (IssueRecords(releases=(_release(binding={"pin_epoch": 0}),)), "pin_epoch"),
        (
            IssueRecords(
                releases=(_release(),),
                receipts=(),
            ),
            "matching publish",
        ),
    )
    for loaded, match in cases:
        monkeypatch.setattr(
            magazine_lifecycle,
            "_derive_issue",
            lambda *_args, loaded=loaded: (
                loaded,
                SimpleNamespace(audiences=()),
                magazine_lifecycle.lifecycle.Lifecycle(
                    {"release": "published"}
                ),
            ),
        )
        with pytest.raises(ValueError, match=match):
            magazine_lifecycle.send_command(
                "acme", "wins", 1,
                programs_root=programs_root,
                is_tty=lambda: True,
                now=lambda: NOW,
            )


def test_send_handler_detects_input_changes_and_unknown_fresh_outcome(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, issue_root = _handler_root(tmp_path)
    _write_release(issue_root)
    loaded = IssueRecords(
        releases=(_release(binding={"pin_epoch": 1, "audience_id": "readers"}),),
        receipts=(
            _observation("pin"),
            _observation("check"),
            _observation(
                "publish",
                read_id="read-publish",
                observed_at="2026-12-12T11:00:00Z",
            ),
        ),
    )
    config = SimpleNamespace(
        audiences=(
            SimpleNamespace(
                id="readers",
                description="Readers",
                distribution_list="readers@example.test",
            ),
        )
    )
    monkeypatch.setattr(
        magazine_lifecycle,
        "_derive_issue",
        lambda *_args: (
            loaded,
            config,
            magazine_lifecycle.lifecycle.Lifecycle(
                {"release": "published"}
            ),
        ),
    )
    monkeypatch.setattr(
        magazine_lifecycle.lifecycle_records,
        "load_issue",
        lambda *_args: IssueRecords(),
    )
    with pytest.raises(ValueError, match="INPUTS CHANGED"):
        magazine_lifecycle.send_command(
            "acme", "wins", 1,
            programs_root=programs_root,
            is_tty=lambda: True,
            prompt=lambda question: (
                "1" if "Type issue number" in question else "yes"
            ),
            now=lambda: NOW,
        )


def test_withdraw_handler_refuses_derived_state_and_input_changes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _handler_config(monkeypatch)
    programs_root, _ = _handler_root(tmp_path)
    monkeypatch.setattr(
        magazine_lifecycle,
        "_derive_issue",
        lambda *_args: (
            IssueRecords(),
            SimpleNamespace(),
            magazine_lifecycle.lifecycle.Lifecycle(
                {"release": "none", "side": "active"},
                ("no release",),
            ),
        ),
    )
    with pytest.raises(ValueError, match="NOTHING TO WITHDRAW"):
        magazine_lifecycle.withdraw_command(
            "acme", "wins", 1, 1, "Correction.",
            programs_root=programs_root,
            is_tty=lambda: True,
            prompt=lambda _question: "1",
            now=lambda: NOW,
        )


@pytest.mark.parametrize(
    ("position", "extra", "expected_route"),
    (
        ({"side": "withdrawn", "page": "pinned", "release": "none"}, {}, None),
        (
            {"side": "active", "page": "pinned", "release": "draft_failed"},
            {},
            None,
        ),
        (
            {"side": "active", "page": "pinned", "release": "ready_to_publish"},
            {},
            None,
        ),
        (
            {"side": "active", "page": "pinned", "release": "published"},
            {},
            "send",
        ),
        (
            {"side": "active", "page": "pinned", "release": "sent"},
            {},
            "read",
        ),
    ),
)
def test_lifecycle_next_covers_late_handoff_and_terminal_positions(
    position: dict[str, object],
    extra: dict[str, object],
    expected_route: str | None,
) -> None:
    action = magazine_lifecycle.lifecycle._next_issue_action(
        records=IssueRecords(),
        config=_config(),
        position=position,
        selected={"itm-one": _item()},
        open_intents=(),
        old_intents=(),
        abandoned=False,
        pending_attempt=None,
        latest_release=None,
        content="replied",
        blockers=(),
        check=None,
        publish=None,
        publish_stale=False,
    )
    assert action is not None
    if expected_route is None:
        assert action.kind == "handoff"
    else:
        assert expected_route in action.argv


def test_lifecycle_private_record_compatibility_helpers() -> None:
    records = IssueRecords()
    assert magazine_lifecycle.lifecycle._issue_plan(records) == {}
    assert magazine_lifecycle.lifecycle._issue_reads(records) == ()
    assert magazine_lifecycle.lifecycle._issue_packets(records) == ()
    replacement = SimpleNamespace(plan=[], reads=[], packets=[])
    assert magazine_lifecycle.lifecycle._issue_plan(replacement) == {}  # type: ignore[arg-type]
    assert magazine_lifecycle.lifecycle._issue_reads(replacement) == ()  # type: ignore[arg-type]
    assert magazine_lifecycle.lifecycle._issue_packets(replacement) == ()  # type: ignore[arg-type]
