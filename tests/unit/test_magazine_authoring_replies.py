from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

import pytest
import yaml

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
        now=datetime(2027, 1, 10, 12, tzinfo=UTC),
        evidence_labels=edition.evidence_labels,
        tiles=resolved.plan.tiles,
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


def test_tiled_reply_and_save_approval_follow_caption_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.ledger.source_refs import OperatorAssertionRef
    from src.core.magazine import approval
    from src.core.magazine.approvals import load_owner_approvals
    from src.core.magazine.bundle import DRAFT_VISIBILITY_ANSWER
    from src.core.magazine.models import PageIdentity
    from src.core.magazine.normalize import PageObservation, Projection
    from src.core.magazine.packets import latest_packet
    from src.core.magazine.receipts import record_pin
    from src.core.magazine.status import issue_status

    program_root, _ = _program(tmp_path, monkeypatch)
    plan_path = program_root / "magazine/editions/acme_wins/issues/issue_001/plan.yaml"
    def caption(value: str) -> None:
        raw = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
        raw["tiles"] = [{"item_id": "itm-featured", "fact_id": "first-pass-time", "caption": value}]
        plan_path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    caption("A useful result.")
    authoring.packets_command("acme", "acme_wins", 1)
    resolved = resolve_issue(program_root, load_edition(program_root, "acme_wins"), load_plan(program_root, "acme_wins", 1))
    for item in resolved.items:
        current = latest_packet(plan_path.parent / "packets.jsonl", program_id="acme", edition_id="acme_wins", issue=1, item_id=item.item.id)
        assert current is not None
        _add(tmp_path, current, message_id=f"message-{item.item.id}")
    packet = latest_packet(plan_path.parent / "packets.jsonl", program_id="acme", edition_id="acme_wins", issue=1, item_id="itm-featured")
    assert packet is not None
    admitted = approval._admit_replies(
        current_replies(load_replies(plan_path.parent / "replies.jsonl")),
        program_root, "acme", "acme_wins", 1,
        resolve_issue(program_root, load_edition(program_root, "acme_wins"), load_plan(program_root, "acme_wins", 1)),
        plan_path.parent / "packets.jsonl",
    )
    assert any(row.packet_id == packet.packet_id for row, _ in admitted)
    assert any(row.step == "packet_code" and row.state in {"current", packet.reply_code} for row in issue_status(program_root=program_root, edition_id="acme_wins", issue=1).trail)
    now = datetime(2027, 1, 12, 18, tzinfo=UTC)
    recorded = OperatorAssertionRef(asserted_by="operator", asserted_at=now, context="Synthetic approval.",
                                    principal="EXAMPLE\\operator", machine="example-host", session="session-1")
    page = PageIdentity("https://acme.invalid/teams/example", "site-pages", "42", "Acme-Issue-001.aspx")
    projection = Projection("Example", "Example", "Example", "https://acme.invalid/banner.png", "Example", ())
    record_pin(plan_path.parent / "receipts.jsonl",
        PageObservation("pin-1", now, page, "3.0", False, {}, projection, {}),
        expected_page=page, recorded=recorded)
    receipts_path = plan_path.parent / "receipts.jsonl"
    pin = json.loads(receipts_path.read_text(encoding="utf-8"))
    pin.update({"schema_version": "3.0", "kind": "pin", "read_id": "pin-1", "version": "3.0",
                "result": "match", "reasons": [], "layout_fingerprint": "a" * 64,
                "signed_in": {"id": "17", "login": "operator@example.test"}, "field_hashes": {}})
    receipts_path.write_text(json.dumps(pin) + "\n", encoding="utf-8")
    monkeypatch.setattr(approval, "_operator_assertion", lambda *_: recorded)
    monkeypatch.setattr(approval, "_utcnow", lambda: now)
    approve_save = authoring.approve_save
    def prompt(question: str) -> str:
        if "Reject reply row numbers" in question:
            return "none"
        if "Is this you" in question:
            return "yes"
        if "Type issue number" in question:
            return "1"
        if "draft visibility approval" in question:
            return DRAFT_VISIBILITY_ANSWER
        raise AssertionError(question)
    monkeypatch.setattr(authoring, "approve_save", lambda root, **kwargs: approve_save(
        root, **{**kwargs, "is_tty": lambda: True, "prompt": prompt}))
    authoring.approve_command("acme", "acme_wins", 1, stage="save")
    assert any(row.item_id == "itm-featured" for row in load_owner_approvals(plan_path.parent / "approvals.jsonl"))
    bundle = (plan_path.parent / "render" / "bundle" / "save.js").read_text(encoding="utf-8")
    assert "const PAYLOAD = " in bundle
    assert "const INTENT = " in bundle
    intent = next(json.loads(line) for line in receipts_path.read_text(encoding="utf-8").splitlines()
                  if json.loads(line).get("record_type") == "intent")
    payload = next(json.loads(line.removeprefix("const PAYLOAD = ").removesuffix(";"))
                   for line in bundle.splitlines() if line.startswith("const PAYLOAD = "))
    assert set(payload) == {"Title", "CanvasContent1", "LayoutWebpartsContent"}
    assert payload["LayoutWebpartsContent"] == "[]"
    assert intent["payload_fingerprint"] == sha256(json.dumps(
        payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True,
    ).encode("utf-8")).hexdigest()
    assert any(row.get("pageSettingsSlice", {}).get("isDefaultDescription") is True
               for row in json.loads(payload["CanvasContent1"]))
    caption("A changed result.")
    assert any(row.step == "packet_code" and row.state == "stale" for row in issue_status(program_root=program_root, edition_id="acme_wins", issue=1).trail)
    with pytest.raises(ValueError, match="stale"):
        _add(tmp_path, packet, message_id="changed")
    with pytest.raises(ValueError, match="stale"):
        authoring.approve_command("acme", "acme_wins", 1, stage="save")
