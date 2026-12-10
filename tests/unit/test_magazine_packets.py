from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timezone
import json
from pathlib import Path

import pytest

from src.core.ledger.source_refs import OperatorAssertionRef
from src.core.magazine.models import Placement
from src.core.magazine.store import load_edition, load_plan, resolve_issue
from src.core.magazine.packets import (
    Attestation,
    Packet,
    append_attestation,
    append_packet,
    current_attestation,
    latest_packet,
    packet_by_id,
)

FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "magazine"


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
        ("schema_version", "2.0", "schema_version"),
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
