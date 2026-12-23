from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
import json
from pathlib import Path
import shutil

import pytest

from src.core.ledger.source_refs import OperatorAssertionRef
from src.core.magazine.models import Placement
from src.core.magazine.digest import packet_digest
from src.core.magazine.models import ActionLink, TileConfig
from src.core.magazine.store import load_edition, load_plan, resolve_issue
from src.core.magazine.packets import (
    Attestation,
    Packet,
    append_attestation,
    append_packet,
    current_attestation,
    generate_packets,
    latest_packet,
    packet_by_id,
)

FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "magazine"


def test_packet_includes_card_claims_and_tile_captions_in_digest() -> None:
    from src.core.magazine.packets import _render_owner_packet
    root = FIXTURE_ROOT / "acme"
    edition = load_edition(root, "acme_wins")
    plan = load_plan(root, "acme_wins", 1)
    plan = replace(plan, tiles=(TileConfig("itm-featured", "first-pass-time", "A tile caption"),))
    resolved = resolve_issue(root, edition, plan).items[0]
    item = replace(resolved.item, eyebrow="Featured claim", status_line="Running claim", stat_pair=("first-pass-time",), started_as="Old claim", today="New claim", how_it_works="Method claim", try_it="Try claim", footer_links=(ActionLink("Guide", "https://acme.invalid/guide"),))
    resolved = replace(resolved, item=item)
    packet = replace(_packet(), resolved_item=resolved)
    plain, html = _render_owner_packet((packet,), resolved_by_item={item.id: resolved}, intro=None, instructions=None, closing=None, evidence_labels={}, tiles=plan.tiles)
    for claim in ("Featured claim", "Running claim", "Old claim", "New claim", "Method claim", "Try claim", "Guide", "https://acme.invalid/guide", "A tile caption"):
        assert claim in plain and claim in html
    original = packet_digest(resolved, resolved.placement, tiles=plan.tiles)
    assert original != packet_digest(resolved, resolved.placement, tiles=(replace(plan.tiles[0], caption="Changed"),))
    assert packet_digest(resolved, resolved.placement, tiles=()) == packet_digest(resolved, resolved.placement, tiles=(replace(plan.tiles[0], item_id="itm-local"),))


def test_tile_person_changes_packet_digest_but_tokenless_digest_is_stable() -> None:
    from src.core.magazine.packets import _render_owner_packet
    root = FIXTURE_ROOT / "acme"
    edition = load_edition(root, "acme_wins")
    plan = load_plan(root, "acme_wins", 1)
    plan = replace(plan, tiles=(TileConfig("itm-featured", "first-pass-time", "A {{person:person_b}} caption"),))
    issue = resolve_issue(root, edition, plan)
    resolved = issue.items[0]
    packet = replace(_packet(), resolved_item=resolved)
    plain, html = _render_owner_packet((packet,), resolved_by_item={resolved.item.id: resolved}, intro=None, instructions=None, closing=None, evidence_labels={}, tiles=plan.tiles)
    assert "A Person B caption" in plain and "A Person B caption" in html
    original = packet_digest(resolved, resolved.placement, tiles=plan.tiles)
    changed = replace(resolved, issue_references={**resolved.issue_references, "person:person_b": replace(resolved.issue_references["person:person_b"], display_name="Different Person")})
    assert original != packet_digest(changed, changed.placement, tiles=plan.tiles)
    plain, _ = _render_owner_packet((packet,), resolved_by_item={changed.item.id: changed}, intro=None, instructions=None, closing=None, evidence_labels={}, tiles=plan.tiles)
    assert "A Different Person caption" in plain
    tokenless = (replace(plan.tiles[0], caption="A stable caption"),)
    assert packet_digest(resolved, resolved.placement, tiles=tokenless) == "322d7c070f8e8eedb9561d3ead055e5e173a0d94aabad77f2d3f86a762990625"
    assert packet_digest(resolved, resolved.placement, tiles=tokenless) == packet_digest(changed, changed.placement, tiles=tokenless)


def test_packet_includes_contact_and_status_note() -> None:
    from src.core.magazine.models import ContactLine, ItemStatus
    from src.core.magazine.packets import _render_owner_packet
    root = FIXTURE_ROOT / "acme"
    edition = load_edition(root, "acme_wins")
    plan = load_plan(root, "acme_wins", 1)
    resolved = resolve_issue(root, edition, plan).items[0]
    item = replace(resolved.item, contact=ContactLine("Contact", "person:person_a", "https://acme.invalid/contact"), status=ItemStatus("Active", "green", "Status note"))
    resolved = replace(resolved, item=item)
    packet = replace(_packet(), resolved_item=resolved)
    plain, _ = _render_owner_packet((packet,), resolved_by_item={item.id: resolved}, intro=None, instructions=None, closing=None, evidence_labels={})
    assert "Contact: Contact" in plain and "https://acme.invalid/contact" in plain and "Status note" in plain


def test_packet_handles_optional_story_status_and_titleless_items() -> None:
    from src.core.magazine.packets import _render_owner_packet
    root = FIXTURE_ROOT / "acme"
    edition = load_edition(root, "acme_wins")
    plan = load_plan(root, "acme_wins", 1)
    resolved = resolve_issue(root, edition, plan)
    rows = []
    for item in resolved.items:
        if hasattr(item.item, "status"):
            item = replace(item, item=replace(item.item, status=None, status_line=None))
        rows.append(replace(_packet(item_id=item.item.id), resolved_item=item))
    plain, _ = _render_owner_packet(tuple(rows), resolved_by_item={row.resolved_item.item.id: row.resolved_item for row in rows},
                                    intro=None, instructions=None, closing=None, evidence_labels={})
    assert "Status: " not in plain


def _packet(
    *,
    packet_id: str = "packet-1",
    issue: int = 1,
    item_id: str = "itm-featured",
    owner_entity_id: str = "person_a",
    digest: str = "a" * 64,
) -> Packet:
    program_root = FIXTURE_ROOT / "acme"
    edition = load_edition(program_root, "acme_wins")
    plan = load_plan(program_root, "acme_wins", 1)
    resolved = next(
        item for item in resolve_issue(program_root, edition, plan).items if item.item.id == item_id
    )
    return Packet(
        packet_id=packet_id,
        program_id="acme",
        edition_id="acme_wins",
        issue=issue,
        item_id=item_id,
        item_revision=resolved.item.revision,
        owner_entity_id=owner_entity_id,
        digest=digest,
        resolved_item=resolved,
        created_at=datetime(2026, 11, 1, 12, tzinfo=timezone.utc),
    )


def _attestation(
    *,
    packet: Packet,
    verdict: str = "yes",
    asserted_at: datetime = datetime(2026, 11, 1, 13, tzinfo=timezone.utc),
) -> Attestation:
    return Attestation(
        packet_id=packet.packet_id,
        item_id=packet.item_id,
        digest=packet.digest,
        attester_entity_id=packet.owner_entity_id,
        verdict=verdict,
        recorded=OperatorAssertionRef(
            asserted_by=packet.owner_entity_id,
            asserted_at=asserted_at,
            context="Owner confirmed the packet.",
            principal="ACME\\operator",
            machine="example-host",
            session="session-1",
        ),
    )


def test_packet_is_frozen_and_slotted() -> None:
    packet = _packet()

    with pytest.raises(FrozenInstanceError):
        packet.digest = "b" * 64  # type: ignore[misc]
    with pytest.raises(AttributeError):
        packet.__dict__


@pytest.mark.parametrize(
    ("field", "value", "message"),
    (
        ("packet_id", "", "packet_id"),
        ("issue", 0, "issue"),
        ("item_revision", True, "item_revision"),
        ("digest", "not-a-digest", "digest"),
        ("resolved_item", {}, "resolved_item"),
        ("created_at", datetime(2026, 11, 1, 12), "created_at"),
    ),
)
def test_packet_rejects_invalid_fields(field: str, value: object, message: str) -> None:
    with pytest.raises((TypeError, ValueError), match=message):
        replace(_packet(), **{field: value})


def test_append_packet_is_idempotent_and_latest_is_scoped(tmp_path: Path) -> None:
    path = tmp_path / "packets.jsonl"
    older = _packet(packet_id="packet-1")
    newer = _packet(packet_id="packet-2", digest="b" * 64)
    other_issue = _packet(packet_id="packet-other", issue=2)

    assert append_packet(path, older) is True
    assert append_packet(path, older) is False
    assert append_packet(path, newer) is True
    assert append_packet(path, other_issue) is True
    assert all(
        json.loads(line)["schema_version"] == "3.0"
        for line in path.read_text(encoding="utf-8").splitlines()
    )

    assert latest_packet(
        path,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        item_id="itm-featured",
    ) == newer
    assert latest_packet(
        path,
        program_id="acme",
        edition_id="acme_wins",
        issue=2,
        item_id="itm-featured",
    ) == other_issue
    assert latest_packet(
        path,
        program_id="acme",
        edition_id="acme_wins",
        issue=3,
        item_id="itm-featured",
    ) is None


def test_packet_by_id_loads_typed_packet(tmp_path: Path) -> None:
    path = tmp_path / "packets.jsonl"
    packet = _packet()
    append_packet(path, packet)

    assert packet_by_id(path, "packet-1") == packet
    assert packet_by_id(path, "packet-missing") is None


def test_about_only_packet_round_trips_with_attestation(tmp_path: Path) -> None:
    program_root = FIXTURE_ROOT / "acme"
    edition = load_edition(program_root, "acme_wins")
    plan = load_plan(program_root, "acme_wins", 1)
    plan = replace(
        plan,
        slots={**plan.slots, "adoption": ()},
        about_latest={"team-a": "itm-update"},
    )
    issue = resolve_issue(program_root, edition, plan)
    resolved = next(
        item for item in issue.items if item.item.id == "itm-update"
    )
    packet = Packet(
        packet_id="packet-about",
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        item_id=resolved.item.id,
        item_revision=resolved.item.revision,
        owner_entity_id=resolved.owner.entity_id,
        digest="a" * 64,
        resolved_item=resolved,
        created_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
    )
    packets_path = tmp_path / "packets.jsonl"
    attestations_path = tmp_path / "attestations.jsonl"
    attestation = _attestation(packet=packet)

    assert packet.resolved_item.placement == Placement("about:team-a", 1)
    assert append_packet(packets_path, packet)
    assert packet_by_id(packets_path, "packet-about") == packet
    assert append_attestation(attestations_path, attestation)
    assert current_attestation(attestations_path, packet) == attestation


def test_append_packet_refuses_reused_packet_id(tmp_path: Path) -> None:
    path = tmp_path / "packets.jsonl"
    packet = _packet()
    append_packet(path, packet)

    with pytest.raises(ValueError, match="packet_id"):
        append_packet(path, _packet(digest="b" * 64))


def test_attestation_requires_current_packet_digest_and_owner(tmp_path: Path) -> None:
    path = tmp_path / "attestations.jsonl"
    current = _packet()
    stale = _packet(packet_id="packet-stale", digest="b" * 64)
    changed_owner = _packet(
        packet_id="packet-owner",
        owner_entity_id="person:person-b",
    )
    wrong_owner = Attestation(
        packet_id=current.packet_id,
        item_id=current.item_id,
        digest=current.digest,
        attester_entity_id="person:person-b",
        verdict="yes",
        recorded=_attestation(packet=current).recorded,
    )
    yes = _attestation(packet=current)
    no = _attestation(
        packet=current,
        verdict="no",
        asserted_at=datetime(2026, 11, 1, 14, tzinfo=timezone.utc),
    )

    assert append_attestation(path, yes) is True
    assert append_attestation(path, yes) is False
    assert append_attestation(path, wrong_owner) is True
    assert current_attestation(path, current) is None
    assert current_attestation(path, stale) is None
    assert current_attestation(path, changed_owner) is None

    assert append_attestation(path, no) is True
    assert current_attestation(path, current) == no
    assert all(
        json.loads(line)["schema_version"] == "3.0"
        for line in path.read_text(encoding="utf-8").splitlines()
    )


def test_attestation_rejects_unknown_verdict() -> None:
    packet = _packet()
    with pytest.raises(ValueError, match="verdict"):
        Attestation(
            packet_id=packet.packet_id,
            item_id=packet.item_id,
            digest=packet.digest,
            attester_entity_id=packet.owner_entity_id,
            verdict="maybe",  # type: ignore[arg-type]
            recorded=_attestation(packet=packet).recorded,
        )


def test_attestation_rejects_invalid_identity_record() -> None:
    packet = _packet()
    attestation = _attestation(packet=packet)
    with pytest.raises(ValueError, match="attester"):
        replace(attestation, attester_entity_id="")
    with pytest.raises(TypeError, match="OperatorAssertionRef"):
        replace(attestation, recorded={})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("field", "value", "message"),
    (
        ("schema_version", "1.0", "schema_version"),
        ("created_at", 12, "created_at"),
        ("created_at", "2026-11-01T12:00:00", "timezone"),
    ),
)
def test_latest_packet_rejects_invalid_wire_record(
    tmp_path: Path,
    field: str,
    value: object,
    message: str,
) -> None:
    path = tmp_path / "packets.jsonl"
    append_packet(path, _packet())
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload[field] = value
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        latest_packet(
            path,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            item_id="itm-featured",
        )


@pytest.mark.parametrize("schema_version", ("1.0", "1.1", "2.0", "3.1", "4.0"))
def test_packet_and_attestation_loaders_reject_non_v3_records(
    tmp_path: Path,
    schema_version: str,
) -> None:
    packets_path = tmp_path / "packets.jsonl"
    attestations_path = tmp_path / "attestations.jsonl"
    append_packet(packets_path, _packet())
    append_attestation(attestations_path, _attestation(packet=_packet()))
    packet_payload = json.loads(packets_path.read_text(encoding="utf-8"))
    attestation_payload = json.loads(
        attestations_path.read_text(encoding="utf-8")
    )
    packet_payload["schema_version"] = schema_version
    attestation_payload["schema_version"] = schema_version
    packets_path.write_text(
        json.dumps(packet_payload) + "\n",
        encoding="utf-8",
    )
    attestations_path.write_text(
        json.dumps(attestation_payload) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="schema_version"):
        packet_by_id(packets_path, "packet-1")
    with pytest.raises(ValueError, match="schema_version"):
        current_attestation(attestations_path, _packet())


def test_packet_and_attestation_appends_reject_existing_non_v3_records(
    tmp_path: Path,
) -> None:
    packet = _packet()
    packets_path = tmp_path / "packets.jsonl"
    append_packet(packets_path, packet)
    packet_payload = json.loads(packets_path.read_text(encoding="utf-8"))
    packet_payload["schema_version"] = "1.0"
    packets_path.write_text(
        json.dumps(packet_payload) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="schema_version"):
        append_packet(packets_path, _packet(packet_id="packet-2", digest="b" * 64))

    attestations_path = tmp_path / "attestations.jsonl"
    append_attestation(attestations_path, _attestation(packet=packet))
    attestation_payload = json.loads(
        attestations_path.read_text(encoding="utf-8")
    )
    attestation_payload["schema_version"] = "1.0"
    attestations_path.write_text(
        json.dumps(attestation_payload) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="schema_version"):
        append_attestation(
            attestations_path,
            _attestation(
                packet=packet,
                verdict="no",
                asserted_at=datetime(2026, 11, 1, 14, tzinfo=timezone.utc),
            ),
        )


def test_latest_packet_rejects_missing_field(tmp_path: Path) -> None:
    path = tmp_path / "packets.jsonl"
    append_packet(path, _packet())
    payload = json.loads(path.read_text(encoding="utf-8"))
    del payload["created_at"]
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="created_at"):
        latest_packet(
            path,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            item_id="itm-featured",
        )


@pytest.mark.parametrize(
    ("recorded", "message"),
    (
        ("not-an-object", "recorded"),
        (
            {
                "ref_type": "ado_work_item",
                "org": "acme",
                "project": "example",
                "work_item_id": 1,
                "revision": 1,
            },
            "operator_assertion",
        ),
    ),
)
def test_current_attestation_rejects_wrong_recorded_shape(
    tmp_path: Path,
    recorded: object,
    message: str,
) -> None:
    path = tmp_path / "attestations.jsonl"
    append_attestation(path, _attestation(packet=_packet()))
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["recorded"] = recorded
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        current_attestation(path, _packet())


@pytest.mark.parametrize("section_id", ["about:", "about:Bad Id", "other:x"])
def test_packet_reload_rejects_invalid_placement(
    tmp_path: Path,
    section_id: str,
) -> None:
    path = tmp_path / "packets.jsonl"
    append_packet(path, _packet())
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["resolved_item"]["placement"]["section_id"] = section_id
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="section id"):
        packet_by_id(path, "packet-1")


def test_attestation_returns_none_for_superseded_packet(tmp_path: Path) -> None:
    packets_path = tmp_path / "packets.jsonl"
    attestations_path = tmp_path / "attestations.jsonl"
    superseded = _packet(packet_id="packet-old")
    current = _packet(packet_id="packet-new", digest="b" * 64)

    append_packet(packets_path, superseded)
    append_packet(packets_path, current)
    append_attestation(attestations_path, _attestation(packet=superseded))

    assert latest_packet(
        packets_path,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        item_id="itm-featured",
    ) == current
    assert current_attestation(attestations_path, current) is None


def _program_with_emails(tmp_path: Path) -> tuple[Path, object]:
    program_root = tmp_path / "programs" / "acme"
    shutil.copytree(FIXTURE_ROOT / "acme", program_root)
    directory = program_root / "people_directory.yaml"
    payload = {
        "schema_version": "1.0",
        "people": [
            {
                "entity_id": "person_a",
                "display_name": "Person A",
                "aliases": ["person_a"],
                "email": "person-a@example.test",
            },
            {
                "entity_id": "person_b",
                "display_name": "Person B",
                "aliases": ["person_b"],
                "email": "person-b@example.test",
            },
        ],
    }
    directory.write_text(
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
    edition = load_edition(program_root, "acme_wins")
    plan = load_plan(program_root, "acme_wins", 1)
    return program_root, resolve_issue(program_root, edition, plan)


def _packet_email() -> dict[str, str]:
    return {
        "subject": "Review Acme Wins issue {issue}",
        "from_display_name": "Newsletter Operator",
        "from_email": "operator@example.test",
        "intro": "Review each item below.",
        "instructions": "Reply with the code and Yes, Edit <changes>, or No.",
        "closing": "Thank you.",
    }


def test_generate_packets_writes_one_eml_per_owner_with_unique_codes(
    tmp_path: Path,
) -> None:
    program_root, resolved = _program_with_emails(tmp_path)

    packets = generate_packets(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        resolved_items=resolved.items,
        packet_email=_packet_email(),
        now=datetime(2026, 11, 1, 12, tzinfo=timezone.utc),
    )

    assert len(packets) == len(resolved.items)
    assert len({packet.reply_code for packet in packets}) == len(packets)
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
    assert messages["person_a.eml"]["To"] == "person-a@example.test"
    assert messages["person_b.eml"]["To"] == "person-b@example.test"
    assert all(packet.reply_code in path.read_text(errors="ignore") for packet in packets for path in packet_dir.glob("*.eml") if packet.owner_entity_id in path.stem)
    assert all(packet.reply_code in messages["person_a.eml"].as_string() or packet.reply_code in messages["person_b.eml"].as_string() for packet in packets)


def test_generate_packets_reissues_changed_items_and_unanswered_existing_items(
    tmp_path: Path,
) -> None:
    program_root, resolved = _program_with_emails(tmp_path)
    first = generate_packets(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        resolved_items=resolved.items,
        packet_email=_packet_email(),
        now=datetime(2026, 11, 1, 12, tzinfo=timezone.utc),
    )
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    attestations_path = issue_root / "attestations.jsonl"
    unanswered = next(packet for packet in first if packet.item_id == "itm-practice")
    for packet in first:
        if packet == unanswered:
            continue
        append_attestation(attestations_path, _attestation(packet=packet))
    changed_item = next(
        resolved_item
        for resolved_item in resolved.items
        if resolved_item.item.id == "itm-featured"
    )
    changed_item = replace(
        changed_item,
        item=replace(
            changed_item.item,
            revision=2,
            title="A faster, checked first pass",
        ),
    )
    changed_items = tuple(
        changed_item if item.item.id == "itm-featured" else item
        for item in resolved.items
    )

    second = generate_packets(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        resolved_items=changed_items,
        packet_email=_packet_email(),
        now=datetime(2026, 11, 2, 12, tzinfo=timezone.utc),
    )

    assert [packet.item_id for packet in second] == ["itm-featured"]
    reissued = (
        issue_root / "packets" / "person_a.eml"
    ).read_text(encoding="utf-8")
    assert second[0].reply_code in reissued
    assert unanswered.reply_code in reissued
    assert "itm-featured" not in (issue_root / "packets" / "person_b.eml").read_text(encoding="utf-8")
    assert len((issue_root / "packets.jsonl").read_text(encoding="utf-8").splitlines()) == len(first) + 1


def test_generate_packets_excludes_restricted_items(
    tmp_path: Path,
) -> None:
    program_root, resolved = _program_with_emails(tmp_path)
    restricted = next(
        item for item in resolved.items if item.item.id == "itm-featured"
    )
    items = tuple(
        replace(
            restricted,
            item=replace(restricted.item, sensitivity="restricted"),
        )
        if item.item.id == "itm-featured"
        else item
        for item in resolved.items
    )

    packets = generate_packets(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        resolved_items=items,
        packet_email=_packet_email(),
        now=datetime(2026, 11, 1, 12, tzinfo=timezone.utc),
    )
    assert all(packet.item_id != restricted.item.id for packet in packets)
    assert (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "packets.jsonl"
    ).is_file()


def test_generate_packets_rejects_unknown_packet_email_keys(
    tmp_path: Path,
) -> None:
    program_root, resolved = _program_with_emails(tmp_path)
    config = {**_packet_email(), "unvalidated": "value"}

    with pytest.raises(ValueError, match="unknown keys.*unvalidated"):
        generate_packets(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            resolved_items=resolved.items,
            packet_email=config,
            now=datetime(2026, 11, 1, 12, tzinfo=timezone.utc),
        )


def test_generate_packets_rewrites_email_after_owner_change(
    tmp_path: Path,
) -> None:
    program_root, resolved = _program_with_emails(tmp_path)
    first = generate_packets(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        resolved_items=resolved.items,
        packet_email=_packet_email(),
        now=datetime(2026, 11, 1, 12, tzinfo=timezone.utc),
    )
    old_featured = next(packet for packet in first if packet.item_id == "itm-featured")
    person_b = next(
        item.owner
        for item in resolved.items
        if item.owner.entity_id == "person_b"
    )
    changed_items = tuple(
        replace(
            item,
            item=replace(item.item, owner="person:person_b"),
            owner=person_b,
        )
        if item.item.id == "itm-featured"
        else item
        for item in resolved.items
    )

    second = generate_packets(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        resolved_items=changed_items,
        packet_email=_packet_email(),
        now=datetime(2026, 11, 2, 12, tzinfo=timezone.utc),
    )

    packet_dir = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "packets"
    )
    old_owner_email = (packet_dir / "person_a.eml").read_text(encoding="utf-8")
    new_owner_email = (packet_dir / "person_b.eml").read_text(encoding="utf-8")
    assert old_featured.reply_code not in old_owner_email
    assert second[0].reply_code in new_owner_email


def test_generate_packets_rejects_file_alias_collisions(
    tmp_path: Path,
) -> None:
    program_root, resolved = _program_with_emails(tmp_path)
    items = tuple(
        replace(item, item=replace(item.item, owner="a/b"))
        if item.item.owner == "person:person_a"
        else (
            replace(item, item=replace(item.item, owner="a?b"))
            if item.item.owner == "person:person_b"
            else item
        )
        for item in resolved.items
    )

    with pytest.raises(ValueError, match="shared by multiple owners"):
        generate_packets(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            resolved_items=items,
            packet_email=_packet_email(),
            now=datetime(2026, 11, 1, 12, tzinfo=timezone.utc),
        )


@pytest.mark.parametrize(
    ("program_id", "edition_id", "issue"),
    (
        ("../acme", "acme_wins", 1),
        ("acme", "../acme_wins", 1),
        ("acme", "acme_wins", 0),
    ),
)
def test_generate_packets_rejects_invalid_issue_identity(
    tmp_path: Path,
    program_id: str,
    edition_id: str,
    issue: int,
) -> None:
    program_root, resolved = _program_with_emails(tmp_path)

    with pytest.raises(ValueError):
        generate_packets(
            program_root,
            program_id=program_id,
            edition_id=edition_id,
            issue=issue,
            resolved_items=resolved.items,
            packet_email=_packet_email(),
            now=datetime(2026, 11, 1, 12, tzinfo=timezone.utc),
        )


def test_generate_packets_rejects_empty_wrong_program_and_bad_revision(
    tmp_path: Path,
) -> None:
    program_root, resolved = _program_with_emails(tmp_path)
    wrong_program = replace(
        resolved.items[0],
        item=replace(resolved.items[0].item, program_id="other"),
    )
    bad_revision = replace(
        resolved.items[0],
        item=replace(resolved.items[0].item, revision=0),
    )

    for items, message in (
        ((), "No items"),
        ((wrong_program, *resolved.items[1:]), "another program"),
        ((bad_revision, *resolved.items[1:]), "invalid revision"),
    ):
        with pytest.raises(ValueError, match=message):
            generate_packets(
                program_root,
                program_id="acme",
                edition_id="acme_wins",
                issue=1,
                resolved_items=items,
                packet_email=_packet_email(),
                now=datetime(2026, 11, 1, 12, tzinfo=timezone.utc),
            )


def test_generate_packets_refuses_missing_owner_email(
    tmp_path: Path,
) -> None:
    program_root, resolved = _program_with_emails(tmp_path)
    (program_root / "people_directory.yaml").write_text(
        "schema_version: '1.0'\n"
        "people:\n"
        "  - entity_id: person_a\n"
        "    display_name: Person A\n"
        "    aliases: [person_a]\n"
        "  - entity_id: person_b\n"
        "    display_name: Person B\n"
        "    aliases: [person_b]\n"
        "    email: person-b@example.test\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="registered delivery email"):
        generate_packets(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            resolved_items=resolved.items,
            packet_email=_packet_email(),
            now=datetime(2026, 11, 1, 12, tzinfo=timezone.utc),
        )


def test_generate_packets_noops_when_all_packets_are_current(
    tmp_path: Path,
) -> None:
    program_root, resolved = _program_with_emails(tmp_path)
    generate_packets(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        resolved_items=resolved.items,
        packet_email=_packet_email(),
        now=datetime(2026, 11, 1, 12, tzinfo=timezone.utc),
    )

    assert generate_packets(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        resolved_items=resolved.items,
        packet_email=_packet_email(),
        now=datetime(2026, 11, 2, 12, tzinfo=timezone.utc),
    ) == ()


def test_packet_rejects_invalid_reply_code() -> None:
    with pytest.raises(ValueError, match="reply_code"):
        replace(_packet(), reply_code="not-a-code")


def test_generate_packets_removes_email_when_owner_has_no_remaining_items(
    tmp_path: Path,
) -> None:
    program_root, resolved = _program_with_emails(tmp_path)
    generate_packets(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        resolved_items=resolved.items,
        packet_email=_packet_email(),
        now=datetime(2026, 11, 1, 12, tzinfo=timezone.utc),
    )
    person_b = next(
        item.owner
        for item in resolved.items
        if item.owner.entity_id == "person_b"
    )
    changed_items = tuple(
        replace(
            item,
            item=replace(item.item, owner="person:person_b"),
            owner=person_b,
        )
        if item.owner.entity_id == "person_a"
        else item
        for item in resolved.items
    )

    generate_packets(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        resolved_items=changed_items,
        packet_email=_packet_email(),
        now=datetime(2026, 11, 2, 12, tzinfo=timezone.utc),
    )

    assert not (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "packets"
        / "person_a.eml"
    ).exists()
