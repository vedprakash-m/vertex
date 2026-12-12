from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any, Literal, Mapping

from src.core.jsonl_utils import append_jsonl_line, read_jsonl_records
from src.core.ledger.source_refs import OperatorAssertionRef, source_ref_from_dict, source_ref_to_dict
from src.core.magazine.models import (
    Placement,
    ResolvedItem,
    validate_placement_section_id,
)
from src.core.magazine.store import resolved_item_from_payload, resolved_item_to_payload


_SCHEMA_VERSION = "1.0"
_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")


@dataclass(frozen=True, slots=True)
class Packet:
    packet_id: str
    program_id: str
    edition_id: str
    issue: int
    item_id: str
    item_revision: int
    owner_entity_id: str
    digest: str
    resolved_item: ResolvedItem
    created_at: datetime

    def __post_init__(self) -> None:
        _require_text(self.packet_id, "packet_id")
        _require_text(self.program_id, "program_id")
        _require_text(self.edition_id, "edition_id")
        _require_positive_int(self.issue, "issue")
        _require_text(self.item_id, "item_id")
        _require_positive_int(self.item_revision, "item_revision")
        _require_text(self.owner_entity_id, "owner_entity_id")
        _require_digest(self.digest)
        if not isinstance(self.resolved_item, ResolvedItem):
            raise TypeError("resolved_item must be a ResolvedItem.")
        validate_placement_section_id(self.resolved_item.placement.section_id)
        _require_utc(self.created_at, "created_at")


@dataclass(frozen=True, slots=True)
class Attestation:
    packet_id: str
    item_id: str
    digest: str
    attester_entity_id: str
    verdict: Literal["yes", "no", "edit"]
    recorded: OperatorAssertionRef

    def __post_init__(self) -> None:
        _require_text(self.packet_id, "packet_id")
        _require_text(self.item_id, "item_id")
        _require_digest(self.digest)
        _require_text(self.attester_entity_id, "attester_entity_id")
        if self.verdict not in {"yes", "no", "edit"}:
            raise ValueError("verdict must be one of: yes, no, edit.")
        if not isinstance(self.recorded, OperatorAssertionRef):
            raise TypeError("recorded must be an OperatorAssertionRef.")


def append_packet(path: Path, packet: Packet) -> bool:
    payload = _packet_to_dict(packet)
    records = _read_records(path)
    if _same_record_exists(records, payload):
        return False
    if any(record.get("packet_id") == packet.packet_id for record in records):
        raise ValueError(f"packet_id {packet.packet_id!r} is already in use.")
    append_jsonl_line(path, _json_line(payload))
    return True


def latest_packet(
    path: Path,
    *,
    program_id: str,
    edition_id: str,
    issue: int,
    item_id: str,
) -> Packet | None:
    matches = (
        record
        for record in _read_records(path)
        if record.get("program_id") == program_id
        and record.get("edition_id") == edition_id
        and record.get("issue") == issue
        and record.get("item_id") == item_id
    )
    latest = None
    for record in matches:
        latest = _packet_from_dict(record)
    return latest


def packet_by_id(path: Path, packet_id: str) -> Packet | None:
    found = None
    for record in _read_records(path):
        if record.get("packet_id") == packet_id:
            found = _packet_from_dict(record)
    return found


def generate_packets(
    program_root: Path,
    *,
    program_id: str,
    edition_id: str,
    issue: int,
    resolved_items: tuple[ResolvedItem, ...],
    packet_email: Mapping[str, str],
    now: datetime | None = None,
) -> tuple[Packet, ...]:
    """Issue changed-only owner EML packets and return the resulting packets."""
    ...


def append_attestation(path: Path, attestation: Attestation) -> bool:
    payload = _attestation_to_dict(attestation)
    if _same_record_exists(_read_records(path), payload):
        return False
    append_jsonl_line(path, _json_line(payload))
    return True


def current_attestation(path: Path, packet: Packet) -> Attestation | None:
    latest = None
    for record in _read_records(path):
        if record.get("item_id") == packet.item_id:
            latest = _attestation_from_dict(record)
    if latest is None:
        return None
    if (
        latest.packet_id != packet.packet_id
        or latest.digest != packet.digest
        or latest.attester_entity_id != packet.owner_entity_id
    ):
        return None
    return latest


def _read_records(path: Path) -> tuple[dict[str, Any], ...]:
    return read_jsonl_records(path, repair_corruption=False)


def _packet_to_dict(packet: Packet) -> dict[str, Any]:
    validate_placement_section_id(packet.resolved_item.placement.section_id)
    return {
        "schema_version": _SCHEMA_VERSION,
        "packet_id": packet.packet_id,
        "program_id": packet.program_id,
        "edition_id": packet.edition_id,
        "issue": packet.issue,
        "item_id": packet.item_id,
        "item_revision": packet.item_revision,
        "owner_entity_id": packet.owner_entity_id,
        "digest": packet.digest,
        "resolved_item": resolved_item_to_payload(packet.resolved_item),
        "created_at": _datetime_to_wire(packet.created_at),
    }


def _packet_from_dict(payload: dict[str, Any]) -> Packet:
    _require_schema(payload)
    try:
        return Packet(
            packet_id=payload["packet_id"],
            program_id=payload["program_id"],
            edition_id=payload["edition_id"],
            issue=payload["issue"],
            item_id=payload["item_id"],
            item_revision=payload["item_revision"],
            owner_entity_id=payload["owner_entity_id"],
            digest=payload["digest"],
            resolved_item=_resolved_item_from_packet_payload(payload["resolved_item"]),
            created_at=_parse_datetime(payload["created_at"], "created_at"),
        )
    except KeyError as error:
        raise ValueError(f"packet record is missing {error.args[0]!r}.") from error


def _resolved_item_from_packet_payload(payload: object) -> ResolvedItem:
    if not isinstance(payload, dict):
        raise ValueError("resolved_item must be an object.")
    placement_payload = payload.get("placement")
    if not isinstance(placement_payload, dict):
        raise ValueError("resolved_item.placement must be an object.")
    section_id = validate_placement_section_id(placement_payload.get("section_id"))
    if not section_id.startswith("about:"):
        return resolved_item_from_payload(payload)
    group_id = section_id.removeprefix("about:")
    decoded_payload = {
        **payload,
        "placement": {**placement_payload, "section_id": group_id},
    }
    decoded = resolved_item_from_payload(decoded_payload)
    return replace(
        decoded,
        placement=Placement(
            section_id=section_id,
            issue=decoded.placement.issue,
        ),
    )


def _attestation_to_dict(attestation: Attestation) -> dict[str, Any]:
    return {
        "schema_version": _SCHEMA_VERSION,
        "packet_id": attestation.packet_id,
        "item_id": attestation.item_id,
        "digest": attestation.digest,
        "attester_entity_id": attestation.attester_entity_id,
        "verdict": attestation.verdict,
        "recorded": source_ref_to_dict(attestation.recorded),
    }


def _attestation_from_dict(payload: dict[str, Any]) -> Attestation:
    _require_schema(payload)
    try:
        recorded_payload = payload["recorded"]
        if not isinstance(recorded_payload, dict):
            raise ValueError("attestation recorded must be an object.")
        recorded = source_ref_from_dict(recorded_payload)
        if not isinstance(recorded, OperatorAssertionRef):
            raise ValueError("attestation recorded must be an operator_assertion.")
        return Attestation(
            packet_id=payload["packet_id"],
            item_id=payload["item_id"],
            digest=payload["digest"],
            attester_entity_id=payload["attester_entity_id"],
            verdict=payload["verdict"],
            recorded=recorded,
        )
    except KeyError as error:
        raise ValueError(f"attestation record is missing {error.args[0]!r}.") from error


def _same_record_exists(records: tuple[dict[str, Any], ...], payload: dict[str, Any]) -> bool:
    candidate = _canonical_json(payload)
    return any(_canonical_json(record) == candidate for record in records)


def _json_line(payload: dict[str, Any]) -> str:
    return _canonical_json(payload) + "\n"


def _canonical_json(payload: object) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _datetime_to_wire(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime must include a timezone.")
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse_datetime(value: Any, field_name: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field_name} must include a timezone.")
    return parsed.astimezone(timezone.utc)


def _require_schema(payload: dict[str, Any]) -> None:
    schema_version = payload.get("schema_version")
    if not isinstance(schema_version, str) or not schema_version.startswith("1."):
        raise ValueError("Unsupported packet schema_version.")


def _require_text(value: object, field_name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string.")


def _require_positive_int(value: object, field_name: str) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ValueError(f"{field_name} must be a positive integer.")


def _require_digest(value: object) -> None:
    if not isinstance(value, str) or _SHA256_RE.fullmatch(value) is None:
        raise ValueError("digest must be a lowercase SHA-256 hex value.")


def _require_utc(value: object, field_name: str) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must include a timezone.")


__all__ = [
    "Attestation",
    "Packet",
    "append_attestation",
    "append_packet",
    "current_attestation",
    "generate_packets",
    "latest_packet",
    "packet_by_id",
]
