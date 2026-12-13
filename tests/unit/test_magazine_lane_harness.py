from __future__ import annotations

import json
from pathlib import Path
import sys


SCRIPTS_ROOT = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_ROOT))

from magazine_harness import (  # noqa: E402
    _simulate_outlook_handoff,
    _simulate_reply_search_handoff,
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
