from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import shutil

import pytest

import src.commands.magazine_authoring as authoring
from src.core.magazine.packets import generate_packets
from src.core.magazine.replies import current_replies, load_replies
from src.core.magazine.store import load_edition, load_plan, resolve_issue


FIXTURE_ROOT = (
    Path(__file__).resolve().parents[1] / "fixtures" / "magazine" / "acme"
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
    edition = load_edition(program_root, "acme_wins")
    resolved = resolve_issue(
        program_root,
        edition,
        load_plan(program_root, "acme_wins", 1),
    )
    packets = generate_packets(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        resolved_items=resolved.items,
        packet_email={
            "subject": "Review issue {issue}",
            "from_display_name": "Newsletter Operator",
            "from_email": "operator@example.test",
            "intro": "Review the items.",
            "instructions": "Reply with the code and Yes, Edit <changes>, or No.",
            "closing": "Thank you.",
        },
        now=datetime(2027, 1, 10, 12, tzinfo=timezone.utc),
        evidence_labels=edition.evidence_labels,
    )
    return program_root, packets


def _add(
    tmp_path: Path,
    packet,
    *,
    verdict: str = "yes",
    sender: str | None = None,
    message_id: str | None = "message-1",
    text: str = "Yes, this is accurate.",
) -> None:
    excerpt = tmp_path / f"{packet.reply_code}.txt"
    excerpt.write_text(text, encoding="utf-8")
    authoring.replies_add_command(
        program="acme",
        edition="acme_wins",
        issue=1,
        code=packet.reply_code,
        verdict=verdict,
        sender=sender or (
            "person-a@example.test"
            if packet.owner_entity_id == "person_a"
            else "person-b@example.test"
        ),
        received="2027-01-12T17:04:00Z",
        excerpt_file=excerpt,
        message_id=message_id,
    )


def test_replies_add_records_each_code_and_flags_unregistered_sender(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root, packets = _program(tmp_path, monkeypatch)
    first = packets[0]
    second = packets[1]

    _add(tmp_path, first)
    _add(tmp_path, second, sender="forwarded@example.test")

    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    rows = load_replies(issue_root / "replies.jsonl")
    assert len(rows) == 2
    assert rows[0].message_id == rows[1].message_id == "message-1"
    assert rows[0].sender_not_owner is False
    assert rows[1].sender_not_owner is True
    assert (issue_root / "reply_excerpts.jsonl").is_file()


def test_replies_add_duplicate_is_noop_and_later_no_overrides_yes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root, packets = _program(tmp_path, monkeypatch)
    packet = packets[0]

    _add(tmp_path, packet)
    _add(tmp_path, packet)
    _add(
        tmp_path,
        packet,
        verdict="no",
        message_id="message-2",
        text="No, do not use this wording.",
    )

    path = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "replies.jsonl"
    )
    rows = load_replies(path)
    assert len(rows) == 2
    assert current_replies(rows)[0].verdict == "no"


def test_replies_add_rejects_unknown_code_and_missing_excerpt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root, packets = _program(tmp_path, monkeypatch)
    empty = tmp_path / "empty.txt"
    empty.write_text(" \n", encoding="utf-8")

    with pytest.raises(ValueError, match="REPLY REJECTED"):
        authoring.replies_add_command(
            program="acme",
            edition="acme_wins",
            issue=1,
            code="missing-code",
            verdict="yes",
            sender="owner@example.test",
            received="2027-01-12T17:04:00Z",
            excerpt_file=empty,
            message_id=None,
        )
    with pytest.raises(ValueError, match="REPLY REJECTED"):
        _add(tmp_path, packets[0], text="")

    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    assert not (issue_root / "replies.jsonl").exists()


def test_replies_add_rejects_stale_packet_binding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root, packets = _program(tmp_path, monkeypatch)
    packet = packets[0]
    item_path = program_root / "magazine" / "items" / f"{packet.item_id}.yaml"
    item_path.write_text(
        item_path.read_text(encoding="utf-8").replace("revision: 1", "revision: 2"),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="stale"):
        _add(tmp_path, packet)
