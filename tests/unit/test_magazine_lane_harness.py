from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest
from typer.testing import CliRunner

SCRIPTS_ROOT = Path(__file__).resolve().parents[1] / "scripts"
E2E_ROOT = Path(__file__).resolve().parents[1] / "e2e"
sys.path.insert(0, str(SCRIPTS_ROOT))
sys.path.insert(0, str(E2E_ROOT))

from src.commands import (  # noqa: E402
    magazine,
    magazine_authoring,
    magazine_lifecycle,
    magazine_reads,
)
from magazine_harness import (  # noqa: E402
    _approval_input,
    _simulate_outlook_handoff,
    _simulate_reply_search_handoff,
    execute_next_action,
    run_status_in_process,
    seed_segment_workspace,
    status_action_signature,
    validate_status_action,
)
from test_magazine_lane import _stage_program  # noqa: E402


def test_mail_handoffs_yield_replies_add_commands(tmp_path: Path) -> None:
    program_root = tmp_path / "program_b"
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "program_b_notes"
        / "issues"
        / "issue_001"
    )
    packets_dir = issue_root / "packets"
    packets_dir.mkdir(parents=True)
    (program_root / "people_directory.yaml").write_text(
        "schema_version: \"1.0\"\n"
        "people:\n"
        "  - entity_id: person_c\n"
        "    aliases: [person_c]\n"
        "    email: person-c@example.invalid\n",
        encoding="utf-8",
    )
    (issue_root / "packets.jsonl").write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "packet_id": "pkt-001",
                "program_id": "program_b",
                "edition_id": "program_b_notes",
                "issue": 1,
                "item_id": "itm-local",
                "item_revision": 2,
                "owner_entity_id": "person_c",
                "digest": "a" * 64,
                "reply_code": "A1-aaaaaa",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    transcript = tmp_path / "lane.tsv"
    outlook_action = {
        "actor": "ved",
        "kind": "handoff",
        "inputs": {},
        "handoff": {
            "type": "outlook",
            "artifact": str(packets_dir),
            "expect": "owner replies arrive",
        },
        "why": "Synthetic mailbox send.",
    }

    sent = _simulate_outlook_handoff(outlook_action, transcript=transcript)
    search = _simulate_reply_search_handoff(
        {
            "actor": "agent",
            "kind": "handoff",
            "inputs": {},
            "handoff": {
                "type": "reply_search",
                "artifact": None,
                "expect": "owner replies with source excerpts",
            },
            "why": "Synthetic mailbox search.",
        },
        transcript=transcript,
    )

    assert sent.returncode == 0
    assert len(sent.commands) == 1
    assert len(search.commands) == 1
    command = search.commands[0]
    assert status_action_signature(command) == "replies:add"
    assert command["argv"][
        command["argv"].index("--verdict") + 1
    ] == "edit"
    assert command["argv"][-2:] == [
        "--message-id",
        "message-pkt-001",
    ]
    assert (tmp_path / "reply-fixtures" / "pkt-001.txt").is_file()


def test_lifecycle_seed_materializes_accepted_intake_item(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _stage_program(tmp_path, [1])
    for module in (
        magazine,
        magazine_authoring,
        magazine_lifecycle,
        magazine_reads,
    ):
        monkeypatch.setattr(module, "PROGRAMS_ROOT", program_root.parent)

    seed_segment_workspace(
        program_root,
        segment="lifecycle_records",
        edition="program_b_notes",
        issue=1,
        downloads_dir=tmp_path / "downloads",
    )

    item_path = (
        program_root / "magazine" / "items" / "itm-intake-1.yaml"
    )
    assert item_path.is_file()
    action = validate_status_action(
        run_status_in_process(
            CliRunner(),
            [
                "status",
                "--program",
                "program_b",
                "--edition",
                "program_b_notes",
                "--issue",
                "1",
                "--json",
            ],
        )
    )
    assert status_action_signature(action) == "approve:save"


def test_page_read_handoff_emits_recordable_pin_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _stage_program(tmp_path, [1])
    for module in (
        magazine,
        magazine_authoring,
        magazine_lifecycle,
        magazine_reads,
    ):
        monkeypatch.setattr(module, "PROGRAMS_ROOT", program_root.parent)
    seed_segment_workspace(
        program_root,
        segment="lifecycle_records",
        edition="program_b_notes",
        issue=1,
        downloads_dir=tmp_path / "downloads",
    )
    action = {
        "actor": "agent",
        "kind": "command",
        "argv": [
            "vertex",
            "magazine",
            "read",
            "--program",
            "program_b",
            "--edition",
            "program_b_notes",
            "--issue",
            "1",
            "--purpose",
            "pin",
            "--page-url",
            (
                "https://program-b.invalid/teams/notes/"
                "SitePages/synthetic-newsletter.aspx"
            ),
        ],
        "inputs": {},
        "handoff": None,
        "why": "Start a correction epoch.",
    }

    result = execute_next_action(
        action,
        issue=1,
        transcript=tmp_path / "exception.tsv",
        cwd=Path.cwd(),
        runner=CliRunner(),
        env={
            "VERTEX_PROGRAMS_ROOT": str(program_root.parent),
            "VERTEX_MAGAZINE_TEST_HARNESS": "1",
        },
    )

    assert result.returncode == 0
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "program_b_notes"
        / "issues"
        / "issue_001"
    )
    summaries = list(issue_root.glob("browser/*/summary.json"))
    assert len(summaries) == 1
    next_action = validate_status_action(
        run_status_in_process(
            CliRunner(),
            [
                "status",
                "--program",
                "program_b",
                "--edition",
                "program_b_notes",
                "--issue",
                "1",
                "--json",
            ],
        )
    )
    assert status_action_signature(next_action) == "read:intake-index"


def test_exception_tty_inputs_cover_human_only_actions() -> None:
    actions = {
        "approve:save": ["approve", "--stage", "save"],
        "approve:release": ["approve", "--stage", "release"],
        "withdraw": ["withdraw", "--arev", "1"],
        "send": ["send"],
    }
    for signature, tail in actions.items():
        action = {
            "actor": "ved",
            "kind": "command",
            "argv": ["vertex", "magazine", *tail, "--issue", "1"],
            "inputs": {},
            "handoff": None,
            "why": "Synthetic human-only action.",
        }
        value = _approval_input(status_action_signature(action), 1)
        assert value.endswith("\n")
        assert "1" in value


def test_save_handoff_yields_record_draft_command(tmp_path: Path) -> None:
    program_root = tmp_path / "programs" / "program_b"
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "program_b_notes"
        / "issues"
        / "issue_001"
    )
    bundle = issue_root / "render" / "bundle" / "save.js"
    bundle.parent.mkdir(parents=True)
    revision = issue_root / "render" / "rev_1"
    revision.mkdir(parents=True)
    (revision / "manifest.json").write_text(
        json.dumps({"render_digest": "d" * 64}),
        encoding="utf-8",
    )
    (revision / "payload.json").write_text(
        json.dumps(
            {
                "Title": "Synthetic newsletter",
                "BannerImageUrl": "/banner.png",
                "CanvasContent1": '[{"controlType":4,"innerHTML":"<p>Saved draft</p>"}]',
                "LayoutWebpartsContent": "<div>saved</div>",
            }
        ),
        encoding="utf-8",
    )
    intent = {
        "intent_id": "intent-save-1",
        "pin_epoch": 1,
        "page": {
            "site": "https://program-b.invalid/teams",
            "list_id": "program-b-list",
            "item_id": "101",
            "file_name": "synthetic-newsletter.aspx",
        },
        "expected_version": "1.0",
        "payload_fingerprint": "p" * 64,
        "render_digest": "d" * 64,
        "login": "operator@example.invalid",
        "pinned_user_id": "7",
        "layout_fingerprint": "l" * 64,
        "field_hashes": {
            "title": "old-title",
        },
    }
    bundle.write_text(
        "\n".join(
            (
                f"const PIN = {json.dumps(intent['page'])};",
                'const EXPECTED_VERSION = "1.0";',
                f'const RENDER_DIGEST = "{intent["render_digest"]}";',
                "const PAYLOAD = {};",
                f"const INTENT = {json.dumps(intent)};",
            )
        ),
        encoding="utf-8",
    )
    downloads = tmp_path / "downloads"
    action = {
        "actor": "ved",
        "kind": "handoff",
        "argv": [],
        "inputs": {},
        "handoff": {
            "type": "run_script",
            "artifact": "scripts/save-intent-save-1.js",
            "expect": "vertex-save-intent-save-1.json",
        },
        "why": "Run the issued save script, then record its result.",
    }

    result = execute_next_action(
        action,
        issue=1,
        transcript=tmp_path / "lane.tsv",
        cwd=tmp_path,
        env={
            "VERTEX_PROGRAMS_ROOT": str(program_root.parent),
            "VERTEX_MAGAZINE_DOWNLOADS_DIR": str(downloads),
        },
    )

    assert result.returncode == 0
    assert len(result.commands) == 1
    command = result.commands[0]
    assert status_action_signature(command) == "record:draft"
    download = downloads / "vertex-save-intent-save-1.json"
    assert download.is_file()
    assert command["argv"][-2:] == ["--file", str(download)]
    observation = json.loads(download.read_text(encoding="utf-8"))
    assert observation["intent_id"] == "intent-save-1"
    assert observation["checkout_version"] == "1.1"
    assert observation["version"] == "1.1"
    assert observation["checked_out"] is False
    assert observation["checkout_user_id"] is None
    assert '"writes": [' in result.output
