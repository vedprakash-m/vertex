from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from html import unescape
import hashlib
import json
import os
from pathlib import Path
import re
from typing import TYPE_CHECKING, Any, Mapping

import portalocker

from src.core.archive_store import _to_jsonable
from src.core.ledger.source_refs import OperatorAssertionRef, source_ref_from_dict
from src.core.magazine.receipts import SaveIntent

if TYPE_CHECKING:
    from src.core.magazine.models import PagePin, RenderArtifacts


DRAFT_VISIBILITY_ANSWER = "A draft on this page is visible only to its editors."


@dataclass(frozen=True, slots=True)
class DraftVisibilityApproval:
    approval_id: str
    page_pin: PagePin
    expected_version: str
    render_digest: str
    answer: str
    recorded_at: datetime
    recorded: OperatorAssertionRef


def append_approval(path: Path, approval: DraftVisibilityApproval) -> bool:
    record = {
        **_to_jsonable(approval),
        "schema_version": "3.0",
        "record_type": "draft_visibility",
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with portalocker.Lock(str(path), mode="a+", timeout=5, encoding="utf-8") as handle:
        handle.seek(0)
        for existing in _read_records(handle):
            if existing.get("approval_id") != approval.approval_id:
                continue
            if existing == record:
                return False
            raise ValueError(f"approval_id {approval.approval_id!r} is already bound")
        handle.seek(0, 2)
        handle.write(_canonical_json(record).decode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())
    return True


def current_approval(
    path: Path,
    *,
    page_pin: PagePin,
    expected_version: str,
    render_digest: str,
) -> DraftVisibilityApproval | None:
    if not path.exists():
        return None
    serialized_pin = _to_jsonable(page_pin)
    matches: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for record in _read_records(handle):
            if (
                record.get("page_pin") == serialized_pin
                and record.get("expected_version") == expected_version
                and record.get("render_digest") == render_digest
                and record.get("answer") == DRAFT_VISIBILITY_ANSWER
            ):
                matches.append(record)
    if not matches:
        return None
    latest = matches[-1]
    recorded_payload = latest.get("recorded")
    if not isinstance(recorded_payload, dict):
        raise ValueError("approval record is missing recorded identity")
    try:
        recorded = source_ref_from_dict(recorded_payload)
    except ValueError as error:
        raise ValueError("approval record recorded identity is invalid") from error
    if not isinstance(recorded, OperatorAssertionRef):
        raise ValueError("approval record recorded identity must be an operator assertion")
    return DraftVisibilityApproval(
        approval_id=str(latest["approval_id"]),
        page_pin=page_pin,
        expected_version=expected_version,
        render_digest=render_digest,
        answer=str(latest["answer"]),
        recorded_at=datetime.fromisoformat(str(latest["recorded_at"])),
        recorded=recorded,
    )


def issue_save_bundle(
    artifacts: RenderArtifacts,
    pin: PagePin,
    expected_version: str,
    render_digest: str,
    approval: DraftVisibilityApproval,
) -> bytes:
    _validate_save_approval(artifacts, pin, expected_version, render_digest, approval)
    blocked = {
        "intent_id": "",
        "operation": "blocked",
        "login": "",
        "os_principal": "",
        "principal": "",
        "created_at": "",
        "expires_at": "",
        "pin_epoch": 0,
        "expected_version": expected_version,
        "layout_fingerprint": "",
        "payload_fingerprint": "",
        "render_digest": render_digest,
    }
    return _render_save_bundle(
        pin, expected_version, render_digest, _payload(artifacts), blocked
    )


def _validate_save_approval(
    artifacts: RenderArtifacts,
    pin: PagePin,
    expected_version: str,
    render_digest: str,
    approval: DraftVisibilityApproval,
) -> None:
    if approval.page_pin != pin:
        raise ValueError("approval.page_pin does not match the requested page pin")
    if approval.expected_version != expected_version:
        raise ValueError("approval.expected_version does not match the requested version")
    if approval.render_digest != render_digest:
        raise ValueError("approval.render_digest does not match the requested render")
    if approval.answer != DRAFT_VISIBILITY_ANSWER:
        raise ValueError("approval.answer is not the required affirmative")
    mode = _render_mode(artifacts)
    if mode == "reference_comparison":
        raise ValueError("reference_comparison artifacts cannot issue a save bundle")


def issue_save_script(
    artifacts: RenderArtifacts,
    pin: PagePin,
    expected_version: str,
    render_digest: str,
    intent: SaveIntent,
    approval: DraftVisibilityApproval,
) -> bytes:
    _validate_save_approval(artifacts, pin, expected_version, render_digest, approval)
    if intent.page != pin.identity:
        raise ValueError("intent page does not match the requested page pin")
    if intent.expected_version != expected_version:
        raise ValueError("intent expected_version does not match the requested version")
    if intent.render_digest != render_digest:
        raise ValueError("intent render_digest does not match the requested render")
    if not intent.principal.strip():
        raise ValueError("intent principal is required")
    payload = _sharepoint_payload(_payload(artifacts))
    if _sha256(_compact_json(payload).encode("utf-8")) != intent.payload_fingerprint:
        raise ValueError("intent payload_fingerprint does not match the requested payload")
    serialized = {
        "intent_id": intent.intent_id,
        "operation": intent.operation.value,
        "login": getattr(intent, "login", intent.principal),
        "os_principal": getattr(intent, "os_principal", intent.principal),
        "principal": intent.principal,
        "created_at": intent.created_at.isoformat(),
        "expires_at": intent.expires_at.isoformat(),
        "pin_epoch": intent.pin_epoch,
        "expected_version": intent.expected_version,
        "layout_fingerprint": intent.layout_fingerprint,
        "layout_hash": intent.layout_fingerprint,
        "field_hashes": getattr(intent, "field_hashes", {}),
        "pinned_user_id": getattr(intent, "pinned_user_id", None),
        "payload_fingerprint": intent.payload_fingerprint,
        "render_digest": intent.render_digest,
    }
    return _render_save_bundle(
        pin, expected_version, render_digest, payload, serialized
    )


def _render_save_bundle(
    pin: PagePin,
    expected_version: str,
    render_digest: str,
    payload: Mapping[str, Any],
    intent: Mapping[str, object],
) -> bytes:
    template = (
        Path(__file__).with_name("templates") / "save.js"
    ).read_text(encoding="utf-8")
    replacements = {
        "__VERTEX_PIN__": _compact_json(_to_jsonable(pin.identity)),
        "__VERTEX_EXPECTED_VERSION__": _compact_json(expected_version),
        "__VERTEX_RENDER_DIGEST__": _compact_json(render_digest),
        "__VERTEX_PAYLOAD__": _compact_json(payload),
        "__VERTEX_INTENT__": _compact_json(intent),
    }
    for marker, value in replacements.items():
        if marker not in template:
            raise ValueError(f"save.js is missing required marker {marker}")
        template = template.replace(marker, value)
    return template.encode("utf-8")


def _read_records(handle: Any) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(handle, start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"invalid approval record at line {line_number}") from error
        if not isinstance(record, dict):
            raise ValueError(f"invalid approval record at line {line_number}")
        records.append(record)
    return records


def _payload(artifacts: object) -> dict[str, Any]:
    raw = getattr(artifacts, "payload_json", None)
    if raw is None:
        raw = getattr(artifacts, "payload", None)
    if raw is None:
        raise ValueError("render artifacts do not contain a payload")
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ValueError("render payload is not UTF-8") from error
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as error:
            raise ValueError("render payload is not valid JSON") from error
    if not isinstance(raw, Mapping):
        raise ValueError("render payload must be a JSON object")
    return dict(raw)


def _render_mode(artifacts: object) -> str | None:
    for value in (
        getattr(artifacts, "mode", None),
        getattr(artifacts, "render_mode", None),
        getattr(getattr(artifacts, "manifest", None), "mode", None),
        getattr(getattr(artifacts, "manifest", None), "render_mode", None),
    ):
        if isinstance(value, Enum):
            return str(value.value)
        if value is not None:
            return str(value)
    return None


def _sharepoint_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    from src.core.magazine.canvas import with_description_settings

    if all(
        key in payload
        for key in ("Title", "CanvasContent1", "LayoutWebpartsContent")
    ):
        projected = dict(payload)
        if "BannerImageUrl" not in projected or projected["BannerImageUrl"] is None:
            raise ValueError("approved save payload is missing banner")
        projected["TopicHeader"] = (
            projected["TopicHeader"] if "TopicHeader" in projected
            else _sharepoint_topic(projected["LayoutWebpartsContent"])
        ) or ""
        projected["Description"] = projected.get("Description") or ""
        projected["CanvasContent1"] = with_description_settings(projected["CanvasContent1"])
        return projected
    canvas = payload.get("canvas")
    if canvas is None:
        raise ValueError("render payload does not contain a canvas")
    canvas_value = (
        canvas if isinstance(canvas, str)
        else _compact_json(canvas)
    )
    banner = payload.get("banner")
    banner_url = banner.get("url") if isinstance(banner, Mapping) else None
    if banner_url is None:
        raise ValueError("approved save payload is missing banner")
    if not isinstance(banner_url, str):
        raise TypeError("approved save banner must be a string")
    result: dict[str, Any] = {
        "Title": payload.get("title", ""),
        "BannerImageUrl": banner_url,
        "TopicHeader": payload.get("topic", _sharepoint_topic(payload.get("layout", ""))) or "",
        "CanvasContent1": with_description_settings(canvas_value),
        "LayoutWebpartsContent": payload.get("layout", ""),
        "Description": payload.get("description") or "",
    }
    return result


def _sharepoint_topic(layout: object) -> str:
    if isinstance(layout, str):
        values: list[object] = []
        try:
            values.append(json.loads(layout))
        except json.JSONDecodeError:
            pattern = re.compile(
                r"data-sp-(?:controldata|webpartdata)\s*=\s*"
                r"""(["'])(.*?)\1""",
                re.IGNORECASE | re.DOTALL,
            )
            for match in pattern.finditer(layout):
                encoded = match.group(2)
                decoded = encoded
                for _ in range(4):
                    next_value = unescape(decoded)
                    if next_value == decoded:
                        break
                    decoded = next_value
                candidate: object = decoded
                for _ in range(4):
                    if not isinstance(candidate, str):
                        break
                    try:
                        candidate = json.loads(candidate)
                    except json.JSONDecodeError:
                        candidate = None
                        break
                if candidate is not None:
                    values.append(candidate)
        layout = values
    pending: list[object] = [layout]
    while pending:
        value = pending.pop()
        if isinstance(value, list):
            pending.extend(reversed(value))
            continue
        if not isinstance(value, Mapping):
            continue
        properties = value.get("properties")
        if isinstance(properties, Mapping) and (
            "topicHeader" in properties or "showTopicHeader" in properties
        ):
            topic = properties.get("topicHeader")
            return str(topic) if topic is not None else ""
        pending.extend(reversed(tuple(value.values())))
    return ""


def _compact_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _canonical_json(value: Any) -> bytes:
    return (_compact_json(value) + "\n").encode("utf-8")
