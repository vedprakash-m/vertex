from __future__ import annotations

import json
from pathlib import Path
import sys


SCRIPTS_ROOT = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_ROOT))

from magazine_harness import (  # noqa: E402
    _simulate_outlook_handoff,
    _simulate_reply_search_handoff,
    execute_next_action,
    status_action_signature,
)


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
                "CanvasContent1": "<p>Saved draft</p>",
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
    assert observation["version"] == "1.1"
    assert '"writes": [' in result.output
