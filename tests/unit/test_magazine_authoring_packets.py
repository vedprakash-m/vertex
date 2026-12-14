from __future__ import annotations

from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from html import unescape
import json
from pathlib import Path
import re
import shutil

import pytest
import yaml

import src.commands.magazine_authoring as authoring
from src.core.magazine.packets import _owner_emails, latest_packet
from src.core.magazine.replies import ReplyRecord, append_reply
from src.core.magazine.store import load_edition, load_plan, resolve_issue


FIXTURE_ROOT = (
    Path(__file__).resolve().parents[1] / "fixtures" / "magazine" / "acme"
)
PROGRAM_B_FIXTURE_ROOT = (
    Path(__file__).resolve().parents[1] / "fixtures" / "magazine" / "program_b"
)


def _program(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    programs_root = tmp_path / "programs"
    program_root = programs_root / "acme"
    shutil.copytree(FIXTURE_ROOT, program_root)
    (program_root / "people_directory.yaml").write_text(
        "schema_version: \"1.0\"\n"
        "people:\n"
        "  - entity_id: person_a\n"
        "    display_name: Person A\n"
        "    aliases: [person_a]\n"
        "    email: person-a@example.test\n"
        "  - entity_id: person_b\n"
        "    display_name: Person B\n"
        "    aliases: [person_b]\n"
        "    email: person-b@example.test\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(authoring, "PROGRAMS_ROOT", programs_root)
    return program_root


def test_program_b_lane_fixture_is_packet_delivery_ready() -> None:
    edition = load_edition(PROGRAM_B_FIXTURE_ROOT, "program_b_notes")

    assert edition.packet_email["subject"]
    assert edition.packet_email["from_email"]
    assert edition.packet_email["intro"]
    assert edition.packet_email["instructions"]
    assert edition.packet_email["closing"]
    assert _owner_emails(PROGRAM_B_FIXTURE_ROOT) == {
        "person_c": "person-c@example.invalid"
    }


def test_packets_command_calls_generator_and_writes_unsent_owner_drafts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    program_root = _program(tmp_path, monkeypatch)
    called = False
    original = authoring.generate_packets

    def wrapped(*args, **kwargs):
        nonlocal called
        called = True
        return original(*args, **kwargs)

    monkeypatch.setattr(authoring, "generate_packets", wrapped)

    authoring.packets_command(
        program="acme",
        edition="acme_wins",
        issue=1,
    )

    assert called is True
    packet_dir = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "packets"
    )
    messages = {
        path.name: BytesParser(policy=policy.default).parsebytes(path.read_bytes())
        for path in packet_dir.glob("*.eml")
    }
    assert set(messages) == {"person_a.eml", "person_b.eml"}
    assert all(message["X-Unsent"] == "1" for message in messages.values())
    handoff_lines = [
        line
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("HANDOFF ")
    ]
    assert len(handoff_lines) == 1
    handoff = json.loads(handoff_lines[0].removeprefix("HANDOFF "))
    assert handoff["actor"] == "ved"
    assert handoff["kind"] == "handoff"
    assert handoff["handoff"] == {
        "type": "outlook",
        "artifact": str(packet_dir),
        "expect": "owner replies arrive",
    }
    assert handoff["inputs"] == {}


def test_rendered_packet_is_reader_ready(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _program(tmp_path, monkeypatch)
    item_path = program_root / "magazine" / "items" / "itm-featured.yaml"
    item = yaml.safe_load(item_path.read_text(encoding="utf-8"))
    item["title"] = "DRAFT FOR VED REVIEW: {{fact:first-pass-time}}"
    item["summary"] = "Use {{fact:first-pass-time}} in the reader copy."
    item_path.write_text(yaml.safe_dump(item, sort_keys=False), encoding="utf-8")
    edition_path = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "edition.yaml"
    )
    edition_payload = yaml.safe_load(edition_path.read_text(encoding="utf-8"))
    edition_payload["packet_email"]["subject"] = (
        "DRAFT FOR VED REVIEW: Review Acme Wins"
    )
    edition_path.write_text(
        yaml.safe_dump(edition_payload, sort_keys=False),
        encoding="utf-8",
    )

    authoring.packets_command(
        program="acme",
        edition="acme_wins",
        issue=1,
    )

    packet_path = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "packets"
        / "person_a.eml"
    )
    message = BytesParser(policy=policy.default).parsebytes(
        packet_path.read_bytes()
    )
    bodies = (
        str(message.get_body(preferencelist=("plain",)).get_content()),
        str(message.get_body(preferencelist=("html",)).get_content()),
    )

    assert "DRAFT FOR VED REVIEW:" not in str(message["Subject"])
    for body in bodies:
        readable_body = unescape(body)
        assert "{{" not in body
        assert "DRAFT FOR VED REVIEW:" not in body
        assert "90-130 sec (reported)" in body
        assert "vault_hash" not in body
        assert "asserted_by" not in body
        assert "asserted_at" not in body
        assert "ref_type" not in body
        assert re.search(r"\b[0-9a-f]{64}\b", body) is None
        assert readable_body.count(
            "Reply with the code and Yes, Edit <changes>, or No."
        ) == 1
        assert "—" not in body
        assert "Validation note, result summary" in body
        assert "Digest:" not in body


def test_packet_reminders_include_only_unanswered_current_codes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    program_root = _program(tmp_path, monkeypatch)
    authoring.packets_command(
        program="acme",
        edition="acme_wins",
        issue=1,
    )
    capsys.readouterr()
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    edition = load_edition(program_root, "acme_wins")
    resolved = resolve_issue(
        program_root,
        edition,
        load_plan(program_root, "acme_wins", 1),
    )
    answered = latest_packet(
        issue_root / "packets.jsonl",
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        item_id=resolved.items[0].item.id,
    )
    assert answered is not None
    append_reply(
        issue_root / "replies.jsonl",
        ReplyRecord(
            reply_id="rpl-answered",
            code=answered.reply_code,
            packet_id=answered.packet_id,
            item_id=answered.item_id,
            item_revision=answered.item_revision,
            digest=answered.digest,
            owner_entity_id=answered.owner_entity_id,
            verdict="yes",
            sender="person-a@example.test",
            sender_not_owner=False,
            received_at=datetime(2027, 1, 12, 17, tzinfo=timezone.utc),
            message_id="message-1",
            recorded_at=datetime(2027, 1, 12, 17, 1, tzinfo=timezone.utc),
        ),
    )

    authoring.packets_command(
        program="acme",
        edition="acme_wins",
        issue=1,
        reminders=True,
    )

    packet_dir = issue_root / "packets"
    person_a_message = BytesParser(policy=policy.default).parsebytes(
        (packet_dir / "person_a.eml").read_bytes()
    )
    assert answered.reply_code not in person_a_message.as_string()
    unanswered_person_a = next(
        packet
        for packet in (
            latest_packet(
                issue_root / "packets.jsonl",
                program_id="acme",
                edition_id="acme_wins",
                issue=1,
                item_id=item.item.id,
            )
            for item in resolved.items
            if item.owner.entity_id == "person_a"
            and item.item.id != answered.item_id
        )
        if packet is not None
    )
    assert unanswered_person_a.reply_code in person_a_message.as_string()
    assert (packet_dir / "person_b.eml").is_file()
    handoffs = [
        json.loads(line.removeprefix("HANDOFF "))
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("HANDOFF ")
    ]
    assert len(handoffs) == 1
    assert handoffs[0]["handoff"]["type"] == "outlook"


def test_packet_reissue_declares_reminder_command_without_outlook(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    program_root = _program(tmp_path, monkeypatch)
    authoring.packets_command(
        program="acme",
        edition="acme_wins",
        issue=1,
    )
    capsys.readouterr()
    edition = load_edition(program_root, "acme_wins")
    resolved = resolve_issue(
        program_root,
        edition,
        load_plan(program_root, "acme_wins", 1),
    )
    changed = resolved.items[0]
    item_path = (
        program_root
        / "magazine"
        / "items"
        / f"{changed.item.id}.yaml"
    )
    payload = yaml.safe_load(item_path.read_text(encoding="utf-8"))
    payload["revision"] = changed.item.revision + 1
    item_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    authoring.packets_command(
        program="acme",
        edition="acme_wins",
        issue=1,
    )

    lines = capsys.readouterr().out.splitlines()
    actions = [
        json.loads(line.removeprefix("ACTION "))
        for line in lines
        if line.startswith("ACTION ")
    ]
    assert not any(line.startswith("HANDOFF ") for line in lines)
    assert len(actions) == 1
    assert actions[0]["argv"] == [
        "vertex",
        "magazine",
        "packets",
        "--program",
        "acme",
        "--edition",
        "acme_wins",
        "--issue",
        "1",
        "--reminders",
    ]


def test_packets_command_reports_missing_email_fields(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _program(tmp_path, monkeypatch)
    edition_path = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "edition.yaml"
    )
    edition_path.write_text(
        edition_path.read_text(encoding="utf-8").replace(
            "packet_email:\n", "missing_packet_email:\n", 1
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="packet_email"):
        authoring.packets_command(
            program="acme",
            edition="acme_wins",
            issue=1,
        )


def test_packets_command_blocks_content_gate_before_writing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _program(tmp_path, monkeypatch)
    item_path = (
        program_root / "magazine" / "items" / "itm-featured.yaml"
    )
    payload = yaml.safe_load(item_path.read_text(encoding="utf-8"))
    payload["summary"] = "A 99 step workflow."
    item_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match="PACKETS BLOCKED.*MG-4"):
        authoring.packets_command(
            program="acme",
            edition="acme_wins",
            issue=1,
        )

    assert not (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "packets"
    ).exists()
