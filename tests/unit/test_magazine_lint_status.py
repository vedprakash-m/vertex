from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil

import pytest
import yaml

from src.core.config_loader import EditorialRules, VerbositySettings
from src.core.ledger.source_refs import OperatorAssertionRef
from src.core.magazine.digest import packet_digest
from src.core.magazine.lint import run_lint
from src.core.magazine.models import PageIdentity
from src.core.magazine.approvals import OwnerApproval, append_owner_approval
from src.core.magazine.packets import Packet, append_packet
from src.core.magazine.replies import ReplyRecord, append_reply
from src.core.magazine.receipts import IntentOperation, SaveIntent, record_intent
from src.core.magazine.status import (
    IssueStatus,
    NextAction,
    StatusTrail,
    issue_status,
    next_action,
)
from src.core.magazine.store import load_edition, load_plan, resolve_issue


FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "magazine"


def _editorial_rules() -> EditorialRules:
    return EditorialRules(
        schema_version="1.0",
        stale_warn_days=14,
        stale_block_days=30,
        banned_phrases=(),
        banned_openings=(),
        verbosity=VerbositySettings(None, None, None, None, None),
    )


def _program_root(tmp_path: Path) -> Path:
    program_root = tmp_path / "programs" / "acme"
    shutil.copytree(FIXTURE_ROOT / "acme", program_root)
    return program_root


def _populate_packets(program_root: Path) -> None:
    edition = load_edition(program_root, "acme_wins")
    plan = load_plan(program_root, "acme_wins", 1)
    issue = resolve_issue(program_root, edition, plan)
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    for index, resolved in enumerate(issue.items):
        packet = Packet(
            packet_id=f"packet-{index}",
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            item_id=resolved.item.id,
            item_revision=resolved.item.revision,
            owner_entity_id=resolved.owner.entity_id,
            digest=packet_digest(
                resolved,
                resolved.placement,
                evidence_labels=edition.evidence_labels,
            ),
            resolved_item=resolved,
            created_at=datetime(2026, 11, 1, 10, index, tzinfo=timezone.utc),
            reply_code=(
                f"{chr(65 + index)}{index + 1}-"
                f"{packet_digest(resolved, resolved.placement, evidence_labels=edition.evidence_labels)[:6]}"
            ),
        )
        append_packet(issue_root / "packets.jsonl", packet)
        reply = ReplyRecord(
            reply_id=f"reply-{index}",
            code=packet.reply_code,
            packet_id=packet.packet_id,
            item_id=packet.item_id,
            item_revision=packet.item_revision,
            digest=packet.digest,
            owner_entity_id=packet.owner_entity_id,
            verdict="yes",
            sender=f"{packet.owner_entity_id}@example.test",
            sender_not_owner=False,
            received_at=datetime(
                2026, 11, 1, 11, index, tzinfo=timezone.utc
            ),
            message_id=f"message-{index}",
            recorded_at=datetime(
                2026, 11, 1, 11, 1, index, tzinfo=timezone.utc
            ),
        )
        append_reply(issue_root / "replies.jsonl", reply)
        append_owner_approval(
            issue_root / "approvals.jsonl",
            OwnerApproval(
                approval_id=f"approval-{index}",
                item_id=packet.item_id,
                item_revision=packet.item_revision,
                digest=packet.digest,
                reply_id=reply.reply_id,
                approved_by_os_principal=r"EXAMPLE\operator",
                approved_at=datetime(
                    2026, 11, 1, 12, tzinfo=timezone.utc
                ),
                rejected_reply_ids=(),
            ),
        )


def test_lint_marks_owner_reply_pending_and_never_invents_sources(
    tmp_path: Path,
) -> None:
    program_root = _program_root(tmp_path)
    item_path = program_root / "magazine" / "items" / "itm-featured.yaml"
    item_path.write_text(
        item_path.read_text(encoding="utf-8").replace(
            "A review workflow now produces a useful starting point.",
            "A review workflow now produces a useful starting point for 3 workflows.",
        ),
        encoding="utf-8",
    )

    report = run_lint(
        program_root=program_root,
        edition_id="acme_wins",
        issue=1,
        editorial_rules=_editorial_rules(),
        registry_names=(),
    )

    assert report.proposals_path.is_file()
    assert any(
        result.gate_id == "MG-2"
        and result.passed
        and any("pending" in diagnostic.casefold() for diagnostic in result.diagnostics)
        for result in report.gate_results
    )
    assert report.proposals
    serialized = yaml.safe_load(report.proposals_path.read_text(encoding="utf-8"))
    assert serialized["schema_version"] == "1.0"
    assert "3 workflows" in str(serialized["proposals"])
    assert "sources" not in str(serialized["proposals"])
    fact_proposals = [
        proposal
        for proposal in serialized["proposals"]
        if "sourced fact" in proposal["reason"]
    ]
    assert fact_proposals[0]["proposal_id"] == "itm-featured-f1"
    assert "{{fact:itm-featured-f1}}" in fact_proposals[0]["replacement"]
    repeated = run_lint(
        program_root=program_root,
        edition_id="acme_wins",
        issue=1,
        editorial_rules=_editorial_rules(),
        registry_names=(),
    )
    assert repeated.proposals == report.proposals


def test_lint_does_not_propose_exempt_identifier_digits(
    tmp_path: Path,
) -> None:
    program_root = _program_root(tmp_path)
    item_path = program_root / "magazine" / "items" / "itm-featured.yaml"
    item_path.write_text(
        item_path.read_text(encoding="utf-8").replace(
            "A review workflow now produces a useful starting point.",
            "ADO 123 delayed 5 workflows.",
        ),
        encoding="utf-8",
    )

    report = run_lint(
        program_root=program_root,
        edition_id="acme_wins",
        issue=1,
        editorial_rules=_editorial_rules(),
        registry_names=(),
    )

    replacements = [
        proposal.replacement
        for proposal in report.proposals
        if "sourced fact" in proposal.reason
    ]
    assert replacements
    assert all("ADO 123" in replacement for replacement in replacements)
    assert any("{{fact:itm-featured-f1}}" in replacement for replacement in replacements)


def test_next_action_follows_publish_and_send_sequence() -> None:
    status = IssueStatus(
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        trail=(
            StatusTrail(None, "lint", "passed", "Gates passed."),
            StatusTrail(None, "render", "rendered", "Preview rendered."),
            StatusTrail(None, "pin", "current", "Pinned."),
            StatusTrail(None, "draft", "matched", "Draft matched."),
            StatusTrail(None, "release", "confirmed", "Release confirmed."),
            StatusTrail(None, "pre_publish_check", "missing", "No check."),
        ),
    )

    action = next_action(status)

    assert action.command == (
        "vertex magazine record --program acme --edition acme_wins "
        "--issue 1 --check --readback <file>"
    )
    assert "check" in action.reason.casefold()

    published = replace(
        status,
        trail=status.trail[:-1]
        + (
            StatusTrail(None, "pre_publish_check", "matched", "Check matched."),
            StatusTrail(None, "publish", "missing", "Not published."),
        ),
    )
    assert next_action(published).command.startswith(
        "vertex magazine record --program acme --edition acme_wins "
        "--issue 1 --publish"
    )

    sent = replace(
        published,
        trail=published.trail[:-1]
        + (
            StatusTrail(None, "publish", "matched", "Published."),
            StatusTrail(None, "send", "missing", "Not sent."),
        ),
    )
    assert next_action(sent) == NextAction(
        command="vertex magazine send --program acme --edition acme_wins --issue 1",
        reason="Record the human send decision after the release is published.",
    )


def test_issue_status_reports_real_state_without_intake_rows(tmp_path: Path) -> None:
    program_root = _program_root(tmp_path)

    status = issue_status(
        program_root=program_root,
        edition_id="acme_wins",
        issue=1,
    )

    steps = {row.step for row in status.trail}
    assert "setup" in steps
    assert "packet" in steps
    assert "approval" in steps
    assert "pin" in steps
    assert "release" in steps
    assert all(not row.step.startswith("intake") for row in status.trail)
    assert next_action(status).command == (
        "vertex magazine lint --program acme --edition acme_wins --issue 1"
    )


def test_lint_renders_clean_preview_and_tracks_current_packets(
    tmp_path: Path,
) -> None:
    program_root = _program_root(tmp_path)
    _populate_packets(program_root)
    (program_root / "program.yaml").write_text(
        "ado:\n  organization: acme\n  project: example\n",
        encoding="utf-8",
    )

    report = run_lint(
        program_root=program_root,
        edition_id="acme_wins",
        issue=1,
        editorial_rules=_editorial_rules(),
        registry_names=(),
    )

    assert report.proposals == ()
    assert all(result.passed for result in report.gate_results)
    assert next(
        result for result in report.gate_results if result.gate_id == "QG-4"
    ).passed


def test_lint_proposes_registered_name_and_typed_label_fixes(
    tmp_path: Path,
) -> None:
    program_root = _program_root(tmp_path)
    item_path = program_root / "magazine" / "items" / "itm-featured.yaml"
    item_path.write_text(
        item_path.read_text(encoding="utf-8").replace(
            "A review workflow now produces a useful starting point.",
            "Person A approved (reported) the useful starting point.",
        ),
        encoding="utf-8",
    )

    report = run_lint(
        program_root=program_root,
        edition_id="acme_wins",
        issue=1,
        editorial_rules=_editorial_rules(),
        registry_names=("Person A",),
    )

    assert any("person placeholder" in proposal.reason for proposal in report.proposals)
    assert any("evidence label" in proposal.reason for proposal in report.proposals)


def test_lint_rejects_an_invalid_editorial_rules_object(tmp_path: Path) -> None:
    program_root = _program_root(tmp_path)
    with pytest.raises(TypeError, match="EditorialRules"):
        run_lint(
            program_root=program_root,
            edition_id="acme_wins",
            issue=1,
            editorial_rules=object(),
            registry_names=(),
        )


def _satisfied_status() -> IssueStatus:
    return IssueStatus(
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        trail=(
            StatusTrail(None, "setup", "ready", "Ready."),
            StatusTrail(None, "lint", "passed", "Passed."),
            StatusTrail(None, "render", "rendered", "Rendered."),
            StatusTrail(None, "pin", "matched", "Pinned."),
            StatusTrail(None, "open_intent", "none", "No intent."),
            StatusTrail(None, "draft", "matched", "Matched."),
            StatusTrail(None, "release", "confirmed", "Confirmed."),
            StatusTrail(None, "pre_publish_check", "matched", "Matched."),
            StatusTrail(None, "publish", "matched", "Matched."),
            StatusTrail(None, "send", "sent", "Sent."),
            StatusTrail(None, "metrics", "recorded", "Recorded."),
        ),
    )


@pytest.mark.parametrize(
    ("mutation", "route"),
    [
        (lambda rows: [replace(rows[0], state="blocked"), *rows[1:]], "render"),
        (lambda rows: [rows[0], replace(rows[1], state="failed"), *rows[2:]], "lint"),
        (lambda rows: [*rows, StatusTrail("itm-a", "packet", "missing", "Missing.")], "packets"),
        (
            lambda rows: [
                *rows,
                StatusTrail("itm-a", "reply", "missing", "Blocked."),
            ],
            "replies",
        ),
        (lambda rows: [*rows[:2], replace(rows[2], state="missing"), *rows[3:]], "render"),
        (lambda rows: [*rows[:3], replace(rows[3], state="missing"), *rows[4:]], "record"),
        (
            lambda rows: [
                *rows[:4],
                replace(rows[4], state="blocked"),
                *rows[5:],
            ],
            "record",
        ),
        (lambda rows: [*rows[:5], replace(rows[5], state="missing"), *rows[6:]], "approve"),
        (lambda rows: [*rows[:6], replace(rows[6], state="missing"), *rows[7:]], "approve"),
        (lambda rows: [*rows[:10], replace(rows[10], state="missing")], "record"),
    ],
)
def test_next_action_covers_each_blocked_transition(mutation, route: str) -> None:
    satisfied = _satisfied_status()
    status = replace(satisfied, trail=tuple(mutation(list(satisfied.trail))))

    assert next_action(status).command.startswith(f"vertex magazine {route}")


def test_next_action_reports_complete_after_metrics() -> None:
    assert next_action(_satisfied_status()).command == "none"


def test_issue_status_derives_receipts_intents_screens_and_metrics(
    tmp_path: Path,
) -> None:
    program_root = _program_root(tmp_path)
    _populate_packets(program_root)
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    (issue_root / "lint").mkdir()
    (issue_root / "lint" / "proposals.yaml").write_text(
        "schema_version: '1.0'\nproposals: []\n",
        encoding="utf-8",
    )
    (issue_root / "screens").mkdir()
    (issue_root / "screens" / "screen.png").write_bytes(b"png")
    recorded = {
        "ref_type": "operator_assertion",
        "asserted_by": "person_a",
        "asserted_at": "2026-01-01T00:00:00+00:00",
        "context": "Status test.",
        "vault_hash": None,
        "principal": None,
        "machine": None,
        "session": None,
    }
    page = {
        "site": "https://acme.invalid",
        "list_id": "site-pages",
        "item_id": "page-1",
        "file_name": "Example.aspx",
    }
    receipts = [
        {
            "schema_version": "1.0",
            "mode": mode,
            "result": result,
            "observation_id": f"{mode}-1",
            "observed_at": f"2026-01-0{index}T00:00:00+00:00",
            "page": page,
            "page_version": "1.0",
            "render_digest": "a" * 64,
            "archive_digest": None,
            "audience_id": None,
            "publish_observation_id": None,
            "active_minutes": None,
            "recorded": recorded,
        }
        for index, (mode, result) in enumerate(
            (
                ("pin", "match"),
                ("draft", "fail"),
                ("check", "match"),
                ("publish", "match"),
                ("send", "unknown"),
            ),
            start=1,
        )
    ]
    (issue_root / "receipts.jsonl").write_text(
        "\n".join(json.dumps(row) for row in receipts) + "\n\n",
        encoding="utf-8",
    )
    now = datetime.now(timezone.utc)
    record_intent(
        issue_root / "receipts.jsonl",
        SaveIntent(
            schema_version="2.0",
            intent_id="intent-1",
            operation=IntentOperation.SAVE,
            principal="operator",
            created_at=now,
            expires_at=now + timedelta(minutes=1),
            page=PageIdentity(**page),
            pin_epoch=1,
            expected_version="1.0",
            layout_fingerprint="b" * 64,
            payload_fingerprint="c" * 64,
            render_digest="d" * 64,
            recorded=OperatorAssertionRef(
                asserted_by="person_a",
                asserted_at=now,
                context="Status test.",
            ),
        ),
    )
    (issue_root / "metrics.jsonl").write_text("{}\n", encoding="utf-8")

    status = issue_status(
        program_root=program_root,
        edition_id="acme_wins",
        issue=1,
    )
    states = {(row.item_id, row.step): row.state for row in status.trail}

    assert states[(None, "lint")] == "passed"
    assert states[(None, "pin")] == "matched"
    assert states[(None, "open_intent")] == "blocked"
    assert states[(None, "draft")] == "failed"
    assert states[(None, "screenshots")] == "present"
    assert states[(None, "pre_publish_check")] == "matched"
    assert states[(None, "send")] == "unknown"
    assert states[(None, "metrics")] == "recorded"
    assert any(
        state == "yes"
        for (item_id, step), state in states.items()
        if step == "approval"
    )
