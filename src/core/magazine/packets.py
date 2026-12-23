from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from typing import Any, Literal, Mapping, Sequence
from uuid import uuid4

import portalocker

from src.core.ban_list_validator import find_ban_list_violations
from src.core.config_loader import EditorialRules
from src.core.eml_writer import build_eml_bytes, write_eml_atomic
from src.core.jsonl_utils import read_jsonl_records
from src.core.knowledge_store import get_shared_knowledge_root
from src.core.ledger.source_refs import (
    OperatorAssertionRef,
    source_ref_from_dict,
    source_ref_to_dict,
)
from src.core.magazine.digest import packet_digest
from src.core.magazine.models import (
    Placement,
    ResolvedItem,
    validate_placement_section_id,
)
from src.core.magazine.primitives import resolve_item_plain_text
from src.core.magazine.replies import current_replies, load_replies
from src.core.magazine.store import resolved_item_from_payload, resolved_item_to_payload
from src.core.people_directory_schema import (
    ContactKind,
    ContactStatus,
    load_people_directory,
)
from src.core.people_namespace_bridge import reject_header_injection_risk

_SCHEMA_VERSION = "3.0"
_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
_DRAFT_REVIEW_PREFIX_RE = re.compile(
    r"DRAFT FOR VED REVIEW:\s*",
    re.IGNORECASE,
)
REPLY_INSTRUCTION = "Reply with the code and Yes, Edit <changes>, or No."
_PACKET_EMAIL_KEYS = frozenset(
    {
        "subject",
        "from_display_name",
        "from_email",
        "intro",
        "introduction",
        "instructions",
        "closing",
    }
)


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
    reply_code: str = ""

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
        if self.reply_code and _reply_code(self.reply_code) != self.reply_code:
            raise ValueError("reply_code is invalid.")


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
    return _append_locked(
        path,
        payload,
        reject_id=("packet_id", packet.packet_id),
    )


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
    reminders: bool = False,
    evidence_labels: Mapping[str, str] | None = None,
    editorial_rules: EditorialRules | None = None,
    edition_title: str | None = None,
    tiles: tuple[Any, ...] = (),
) -> tuple[Packet, ...]:
    """Issue changed-only owner EML packets and return the resulting packets."""
    _require_identity(program_id, edition_id, issue)
    if not resolved_items:
        raise ValueError("No items are placed in this issue.")
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now must include a timezone.")

    packetable_items = tuple(
        resolved
        for resolved in resolved_items
        if str(resolved.item.sensitivity).casefold() != "restricted"
    )
    for resolved in packetable_items:
        if resolved.item.program_id != program_id:
            raise ValueError(
                f"Item {resolved.item.id} belongs to another program."
            )
        if resolved.item.revision <= 0:
            raise ValueError(f"Item {resolved.item.id} has an invalid revision.")
    owner_emails = _owner_emails(program_root)
    email_config = _packet_email_config(
        packet_email,
        issue,
        edition_title or edition_id,
    )

    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / edition_id
        / "issues"
        / f"issue_{issue:03d}"
    )
    packets_path = issue_root / "packets.jsonl"
    existing = _load_packets(packets_path)
    owner_aliases = _owner_aliases(
        (*packetable_items, *(record.resolved_item for record in existing))
    )
    used_codes = {
        packet.reply_code
        for packet in existing
        if packet.reply_code
    }
    current_by_item: dict[str, Packet] = {}
    for packet in existing:
        if (
            packet.program_id == program_id
            and packet.edition_id == edition_id
            and packet.issue == issue
        ):
            current_by_item[packet.item_id] = packet

    generated: list[Packet] = []
    changed_owners: set[str] = set()
    resolved_by_item = {
        resolved.item.id: resolved for resolved in packetable_items
    }
    for index, resolved in enumerate(packetable_items, start=1):
        digest = packet_digest(
            resolved, resolved.placement, evidence_labels=evidence_labels, tiles=tiles
        )
        current = current_by_item.get(resolved.item.id)
        if reminders or (
            current is not None
            and current.digest == digest
            and current.item_revision == resolved.item.revision
            and current.owner_entity_id == resolved.owner.entity_id
            and current.reply_code
        ):
            continue
        if current is not None:
            changed_owners.add(current.owner_entity_id)
        reply_code = _new_reply_code(index, digest, used_codes)
        packet = Packet(
            packet_id=f"pkt-{uuid4().hex}",
            program_id=program_id,
            edition_id=edition_id,
            issue=issue,
            item_id=resolved.item.id,
            item_revision=resolved.item.revision,
            owner_entity_id=resolved.owner.entity_id,
            digest=digest,
            resolved_item=resolved,
            created_at=now,
            reply_code=reply_code,
        )
        generated.append(packet)
        current_by_item[packet.item_id] = packet
        used_codes.add(reply_code)
        changed_owners.add(packet.owner_entity_id)

    if not reminders and not generated:
        return ()

    answered_packet_ids = {
        reply.packet_id
        for reply in current_replies(
            load_replies(issue_root / "replies.jsonl")
        )
    }
    packets_dir = issue_root / "packets"
    packets_for_email: dict[str, list[Packet]] = defaultdict(list)
    for resolved in packetable_items:
        packet = current_by_item[resolved.item.id]
        if packet.owner_entity_id != resolved.owner.entity_id:
            raise ValueError(
                f"Packet owner no longer matches item {resolved.item.id}."
            )
        if reminders and packet.packet_id not in answered_packet_ids:
            packets_for_email[packet.owner_entity_id].append(packet)
        elif not reminders and (
            packet.owner_entity_id in changed_owners
            and (
                packet in generated
                or packet.packet_id not in answered_packet_ids
            )
        ):
            packets_for_email[packet.owner_entity_id].append(packet)

    rendered_emails: list[tuple[Path, bytes]] = []
    email_owners = (
        set(packet.owner_entity_id for packets in packets_for_email.values() for packet in packets)
        if reminders
        else changed_owners
    )
    for owner_entity_id in sorted(email_owners):
        owner_packets = tuple(packets_for_email[owner_entity_id])
        if not owner_packets:
            continue
        recipient = owner_emails.get(owner_entity_id)
        if recipient is None:
            raise ValueError(
                f"Owner {owner_entity_id!r} has no registered delivery email."
            )
        alias = owner_aliases[owner_entity_id]
        plain_body, html_body = _render_owner_packet(
            owner_packets,
            resolved_by_item=resolved_by_item,
            intro=email_config["intro"],
            instructions=email_config["instructions"],
            closing=email_config["closing"],
            evidence_labels=evidence_labels or {},
            tiles=tiles,
        )
        if editorial_rules is not None:
            violations = find_ban_list_violations(
                {"magazine_packet": plain_body},
                editorial_rules,
            )
            if violations:
                violation = violations[0]
                raise ValueError(
                    "PACKETS BLOCKED: packet email contains banned "
                    f"{violation.phrase!r}."
                )
        eml_bytes = build_eml_bytes(
            to=(recipient,),
            cc=(),
            subject=str(email_config["subject"]),
            html_body=html_body,
            text_body=plain_body,
            from_display_name=email_config["from_display_name"],
            from_email=email_config["from_email"],
            generated_at=now,
        )
        rendered_emails.append(
            (packets_dir / f"{alias}.eml", eml_bytes)
        )

    written_owners = {
        next(
            owner
            for owner, alias in owner_aliases.items()
            if alias == path.stem
        )
        for path, _eml_bytes in rendered_emails
    }
    for path, eml_bytes in rendered_emails:
        write_eml_atomic(path, eml_bytes=eml_bytes)
    if reminders:
        written_paths = {path for path, _payload in rendered_emails}
        for existing_path in packets_dir.glob("*.eml"):
            if existing_path not in written_paths:
                existing_path.unlink()
    else:
        for owner in changed_owners - written_owners:
            (packets_dir / f"{owner_aliases[owner]}.eml").unlink(missing_ok=True)
    for packet in generated:
        append_packet(packets_path, packet)
    if reminders:
        return tuple(
            packet
            for packets in packets_for_email.values()
            for packet in packets
        )
    return tuple(generated)


def append_attestation(path: Path, attestation: Attestation) -> bool:
    payload = _attestation_to_dict(attestation)
    return _append_locked(path, payload)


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
    records = read_jsonl_records(path, repair_corruption=False)
    for record in records:
        _require_schema(record)
    return records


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
        "reply_code": packet.reply_code,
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
            reply_code=str(payload.get("reply_code", "")),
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


def _append_locked(
    path: Path,
    payload: dict[str, Any],
    *,
    reject_id: tuple[str, str] | None = None,
) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    with portalocker.Lock(
        str(path), mode="a+", timeout=5, encoding="utf-8"
    ) as handle:
        handle.seek(0)
        records = _records_from_handle(handle)
        if _same_record_exists(records, payload):
            return False
        if reject_id is not None and any(
            record.get(reject_id[0]) == reject_id[1] for record in records
        ):
            raise ValueError(
                f"{reject_id[0]} {reject_id[1]!r} is already in use."
            )
        handle.seek(0, os.SEEK_END)
        handle.write(_json_line(payload))
        handle.flush()
        os.fsync(handle.fileno())
    return True


def _records_from_handle(handle: Any) -> tuple[dict[str, Any], ...]:
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(handle, start=1):
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(
                f"invalid JSONL record at line {line_number}"
            ) from error
        if not isinstance(payload, dict):
            raise ValueError(f"JSONL record at line {line_number} is not an object.")
        _require_schema(payload)
        records.append(payload)
    return tuple(records)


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
    if schema_version != _SCHEMA_VERSION:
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


def _require_identity(program_id: object, edition_id: object, issue: object) -> None:
    if not isinstance(program_id, str) or not re.fullmatch(
        r"[a-z][a-z0-9_]{1,39}", program_id
    ):
        raise ValueError("program_id is invalid.")
    if not isinstance(edition_id, str) or not re.fullmatch(
        r"[a-z][a-z0-9_]{1,39}", edition_id
    ):
        raise ValueError("edition_id is invalid.")
    if not isinstance(issue, int) or isinstance(issue, bool) or issue <= 0:
        raise ValueError("issue must be a positive integer.")


def _reply_code(value: object) -> str:
    if not isinstance(value, str) or re.fullmatch(
        r"[A-Z]+\d+-[0-9a-f]{6}", value
    ) is None:
        raise ValueError("reply_code is invalid.")
    return value


def _reply_code_prefix(index: int) -> str:
    result = ""
    value = index
    while value > 0:
        value, remainder = divmod(value - 1, 26)
        result = chr(ord("A") + remainder) + result
    return result


def _new_reply_code(
    index: int,
    digest: str,
    used_codes: set[str],
) -> str:
    code = f"{_reply_code_prefix(index)}{index}-{digest[:6]}"
    if code in used_codes:
        raise ValueError(f"Reply code collision for {code!r}.")
    return code


def _load_packets(path: Path) -> tuple[Packet, ...]:
    return tuple(_packet_from_dict(record) for record in _read_records(path))


def _owner_aliases(
    resolved_items: Sequence[ResolvedItem],
) -> dict[str, str]:
    result: dict[str, str] = {}
    owners_by_alias: dict[str, str] = {}
    for resolved in resolved_items:
        alias = re.sub(
            r"[^a-zA-Z0-9._-]+",
            "_",
            resolved.item.owner.rsplit(":", 1)[-1],
        ).strip("._-")
        if not alias:
            raise ValueError(
                f"Owner {resolved.owner.entity_id!r} has no packet file alias."
            )
        existing = result.setdefault(resolved.owner.entity_id, alias)
        if existing != alias:
            raise ValueError(
                f"Owner {resolved.owner.entity_id!r} has conflicting packet aliases."
            )
        alias_owner = owners_by_alias.setdefault(alias, resolved.owner.entity_id)
        if alias_owner != resolved.owner.entity_id:
            raise ValueError(
                f"Packet alias {alias!r} is shared by multiple owners."
            )
    return result


def _owner_emails(program_root: Path) -> dict[str, str]:
    directory_path = program_root / "people_directory.yaml"
    if not directory_path.is_file():
        directory_path = (
            get_shared_knowledge_root(program_root.parent)
            / "people_directory.yaml"
        )
    result = load_people_directory(directory_path)
    if result is None:
        raise ValueError("Registered people directory is unavailable.")
    emails: dict[str, str] = {}
    for person in result.people:
        candidates = tuple(
            contact.value
            for contact in person.contacts
            if contact.kind in {ContactKind.PRIMARY_EMAIL, ContactKind.ALTERNATE_EMAIL}
            and contact.status is ContactStatus.ACTIVE
            and contact.delivery_eligible
        )
        if not candidates:
            continue
        if len(set(candidates)) != 1:
            raise ValueError(
                f"Owner {person.entity_id!r} has multiple registered emails."
            )
        email = candidates[0].strip()
        reject_header_injection_risk(email, field_name="email")
        emails[person.entity_id] = email
    return emails


def _packet_email_config(
    packet_email: Mapping[str, str],
    issue: int,
    edition_id: str,
) -> dict[str, str | None]:
    unknown = set(packet_email) - _PACKET_EMAIL_KEYS
    if unknown:
        raise ValueError(
            "packet_email contains unknown keys: "
            + ", ".join(sorted(str(key) for key in unknown))
        )

    def value(key: str, *, optional: bool = False) -> str | None:
        raw = packet_email.get(key)
        if raw is None:
            if optional:
                return None
            raise ValueError(f"packet_email.{key} is required.")
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError(f"packet_email.{key} must be non-empty text.")
        return raw.strip()

    subject = _packet_text(str(value("subject")).format(
        edition_title=edition_id,
        issue=issue,
    ))
    from_email = value("from_email", optional=True)
    if from_email:
        reject_header_injection_risk(from_email, field_name="from_email")
    return {
        "subject": subject,
        "from_display_name": (
            _packet_text(str(display_name))
            if (display_name := value("from_display_name", optional=True))
            else None
        ),
        "from_email": from_email,
        "intro": _packet_text(str(
            value("intro", optional=True)
            or value("introduction")
        )),
        "instructions": _packet_reply_instruction(
            value("instructions", optional=True)
        ),
        "closing": _packet_text(str(value("closing"))),
    }


def _packet_text(value: str) -> str:
    return _DRAFT_REVIEW_PREFIX_RE.sub("", value).replace("—", "-")


def _packet_reply_instruction(value: str | None) -> str:
    instruction = _packet_text(value or REPLY_INSTRUCTION)
    if instruction != REPLY_INSTRUCTION:
        raise ValueError(
            "packet_email.instructions must be "
            f"{REPLY_INSTRUCTION!r}."
        )
    return instruction


def _render_owner_packet(
    packets: Sequence[Packet],
    *,
    resolved_by_item: Mapping[str, ResolvedItem],
    intro: str | None,
    instructions: str | None,
    closing: str | None,
    evidence_labels: Mapping[str, str],
    tiles: tuple[Any, ...] = (),
) -> tuple[str, str]:
    sections = [text for text in (intro, instructions) if text]
    html_sections = [f"<p>{escape(text)}</p>" for text in sections]
    for packet in packets:
        resolved = resolved_by_item[packet.item_id]
        title = _packet_text(
            resolve_item_plain_text(
                getattr(resolved.item, "title", resolved.item.summary),
                resolved,
                evidence_labels,
            )
        )
        summary = _packet_text(
            resolve_item_plain_text(
                resolved.item.summary,
                resolved,
                evidence_labels,
            )
        )
        facts = []
        for fact in getattr(resolved.item, "facts", ()):
            rendered_fact = resolve_item_plain_text(
                f"{{{{fact:{fact.id}}}}}",
                resolved,
                evidence_labels,
            )
            caption = resolve_item_plain_text(
                fact.caption,
                resolved,
                evidence_labels,
            )
            locator = resolve_item_plain_text(
                fact.locator,
                resolved,
                evidence_labels,
            )
            facts.append(
                f"{_packet_text(rendered_fact)} - "
                f"{_packet_text(caption)}; Source: {_packet_text(locator)}"
            )
        lines = [
            f"{packet.reply_code}: {title}",
            f"Owner: {_packet_text(resolved.owner.display_name)}",
        ]
        if summary:
            lines.append(f"Summary: {summary}")
        for field, label in (("eyebrow", "Eyebrow"), ("status_line", "Status"), ("started_as", "Started as"), ("today", "Today"), ("how_it_works", "How it works"), ("try_it", "Try it")):
            value = getattr(resolved.item, field, None)
            if not value:
                if field == "status_line":
                    status = getattr(resolved.item, "status", None)
                    status_text = getattr(status, "text", None)
                    if isinstance(status_text, str):
                        value = status_text
                elif field in {"started_as", "today"}:
                    value = getattr(resolved.item, "kind_fields", {}).get("before" if field == "started_as" else "after")
                elif field in {"how_it_works", "try_it"}:
                    value = getattr(resolved.item, "kind_fields", {}).get(field)
            if value:
                lines.append(f"{label}: {_packet_text(resolve_item_plain_text(value, resolved, evidence_labels))}")
        for fact_id in getattr(resolved.item, "stat_pair", ()) or getattr(resolved.item, "headline", ()):
            fact = next((fact for fact in resolved.item.facts if fact.id == fact_id), None)
            if fact:
                lines.append(f"Statistic: {_packet_text(resolve_item_plain_text(fact.display, resolved, evidence_labels))} - {_packet_text(resolve_item_plain_text(fact.caption, resolved, evidence_labels))}")
        for link in getattr(resolved.item, "footer_links", ()):
            lines.append(f"Link: {_packet_text(resolve_item_plain_text(link.label, resolved, evidence_labels))} - {_packet_text(link.url)}")
        cta = getattr(resolved.item, "cta", None)
        if cta is not None:
            lines.append(f"Action: {_packet_text(resolve_item_plain_text(cta.label, resolved, evidence_labels))} - {_packet_text(cta.url)}")
        contact = getattr(resolved.item, "contact", None)
        if contact is not None:
            if contact.label:
                lines.append(f"Contact: {_packet_text(contact.label)}")
            if contact.url:
                lines.append(f"Contact link: {_packet_text(contact.url)}")
        status = getattr(resolved.item, "status", None)
        if status is not None and status.note:
            lines.append(f"Status note: {_packet_text(resolve_item_plain_text(status.note, resolved, evidence_labels))}")
        for tile in tiles:
            if tile.item_id == resolved.item.id:
                lines.append(f"Tile caption: {_packet_text(resolve_item_plain_text(tile.caption, resolved, evidence_labels, show_evidence=False))}")
        lines.extend(f"Evidence: {fact}" for fact in facts)
        sections.append("\n".join(lines))
        html_sections.append(
            "<div>"
            + "<br>".join(escape(line) for line in lines)
            + "</div>"
        )
    if closing:
        sections.append(closing)
        html_sections.append(f"<p>{escape(closing)}</p>")
    return (
        "\n\n".join(sections),
        "<html><body>" + "".join(html_sections) + "</body></html>",
    )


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
