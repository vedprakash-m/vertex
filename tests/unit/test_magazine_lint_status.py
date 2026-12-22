from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import shutil

import pytest
import yaml

from src.core.config_loader import EditorialRules, VerbositySettings
from src.core.ledger.source_refs import OperatorAssertionRef
from src.core.magazine.digest import packet_digest
from src.core.magazine.lifecycle import LifecycleNext
from src.core.magazine.lint import run_lint
from src.core.magazine.packets import Packet, Attestation, append_attestation, append_packet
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
            digest=packet_digest(resolved, resolved.placement, tiles=plan.tiles),
            resolved_item=resolved,
            created_at=datetime(2026, 11, 1, 10, index, tzinfo=timezone.utc),
        )
        append_packet(issue_root / "packets.jsonl", packet)
        append_attestation(
            issue_root / "attestations.jsonl",
            Attestation(
                packet_id=packet.packet_id,
                item_id=packet.item_id,
                digest=packet.digest,
                attester_entity_id=packet.owner_entity_id,
                verdict="yes",
                recorded=OperatorAssertionRef(
                    asserted_by=packet.owner_entity_id,
                    asserted_at=datetime(2026, 11, 1, 11, tzinfo=timezone.utc),
                    context="Owner approved.",
                ),
            ),
        )


def test_lint_marks_attestation_pending_and_never_invents_sources(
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


def test_next_action_follows_publish_and_send_sequence() -> None:
    action = LifecycleNext(
        actor="ved",
        kind="command",
        argv=(
            "vertex",
            "magazine",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
            "send",
        ),
        why="Send the freshly published release.",
    )
    status = IssueStatus(
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        trail=(),
        lifecycle_next=action,
    )

    assert next_action(status) == NextAction(
        command=" ".join(action.argv),
        reason=action.why,
        actor=action.actor,
        kind=action.kind,
        argv=action.argv,
    )


def test_issue_status_reports_real_state_without_intake_rows(tmp_path: Path) -> None:
    program_root = _program_root(tmp_path)

    status = issue_status(
        program_root=program_root,
        edition_id="acme_wins",
        issue=1,
    )

    steps = {row.step for row in status.trail}
    assert {"content", "page", "release", "side"} <= steps
    assert status.position["content"]
    assert status.lifecycle_next is not None
    assert next_action(status).argv == status.lifecycle_next.argv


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


def test_next_action_reports_complete_after_metrics() -> None:
    action = next_action(_satisfied_status())
    assert action.command == (
        "vertex doctor --edition acme_wins --magazine --format json"
    )
    assert "completed-issue" in action.reason


def test_issue_status_derives_receipts_intents_screens_and_metrics(
    tmp_path: Path,
) -> None:
    program_root = _program_root(tmp_path)
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    (issue_root / "receipts.jsonl").write_text(
        json.dumps(
            {
                "schema_version": "2.0",
                "record_type": "observation",
                "kind": "pin",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match=r"^LEGACY RECORDS:"):
        issue_status(
            program_root=program_root,
            edition_id="acme_wins",
            issue=1,
        )
