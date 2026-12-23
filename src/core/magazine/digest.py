from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, fields, is_dataclass
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Any, Mapping

from .models import (
    Placement,
    RenderManifest,
    ResolvedIssue,
    ResolvedItem,
    validate_placement_section_id,
)
from .primitives import resolve_item_plain_text


def _jsonable(value: object) -> object:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if is_dataclass(value):
        return {
            field.name: _jsonable(getattr(value, field.name))
            for field in fields(value)
        }
    if isinstance(value, Mapping):
        return {str(key): _jsonable(child) for key, child in value.items()}
    if isinstance(value, (tuple, list)):
        return [_jsonable(child) for child in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError(f"Cannot canonicalize magazine value {type(value).__name__}.")


def canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        _jsonable(value),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _sha256(value: object) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def resolve_tile_caption(caption: str, resolved: ResolvedItem, evidence_labels: Mapping[str, str]) -> str:
    value = resolve_item_plain_text(caption, resolved, evidence_labels, show_evidence=False)
    for reference, person in resolved.issue_references.items():
        if reference.startswith("person:"):
            value = value.replace("{{" + reference + "}}", person.display_name)
    return value


def packet_digest(
    resolved: ResolvedItem,
    placement: Placement,
    evidence_labels: Mapping[str, str] | None = None,
    *,
    tiles: tuple[Any, ...],
) -> str:
    validate_placement_section_id(placement.section_id)
    resolved_payload = asdict(resolved)
    resolved_payload.pop("issue_references", None)
    payload: dict[str, object] = {
        "resolved_item": resolved_payload,
        "placement": placement,
    }
    if evidence_labels is not None:
        payload["evidence_labels"] = dict(evidence_labels)
    owned_tiles = [tile for tile in tiles if tile.item_id == resolved.item.id]
    if owned_tiles:
        payload["tiles"] = [
            {"fact_id": tile.fact_id, "caption": resolve_tile_caption(tile.caption, resolved, evidence_labels or {}), "anchor_to": tile.anchor_to}
            for tile in owned_tiles
        ]
    return _sha256(payload)


def input_digest(issue: ResolvedIssue) -> str:
    return _sha256(issue)


def render_digest(manifest: RenderManifest | Mapping[str, Any]) -> str:
    if isinstance(manifest, RenderManifest):
        payload = asdict(manifest)
        payload["rev"] = payload.pop("revision")
        payload.pop("render_digest", None)
        return _sha256(payload)
    payload = dict(manifest)
    payload.pop("render_digest", None)
    return _sha256(payload)
