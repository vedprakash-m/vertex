"""Row serialization and datetime helpers for the channel registry store."""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timezone
from typing import Any

from src.core.integration_types import (
    ChannelRegistration,
    DiscoveryCompleteness,
    RegistrationBinding,
    RegistrationStatus,
    RegistryDelta,
    ScopeState,
    ScopeStatus,
    ScopeStatusKind,
)

_LOG = logging.getLogger(__name__)


def _registration_from_row(row: sqlite3.Row) -> ChannelRegistration:
    metadata = json.loads(row["metadata_json"] or "{}")
    watermarks = _parse_hydration_watermarks(metadata)
    if isinstance(metadata, dict):
        metadata = {key: value for key, value in metadata.items() if key != "ado_hydration_watermarks"}
    return ChannelRegistration(
        channel=str(row["channel"]),
        program_id=str(row["program_id"]),
        provider_instance_id=str(row["provider_instance_id"]),
        ref_id=str(row["ref_id"]),
        ref_kind=str(row["ref_kind"]),
        status=RegistrationStatus(str(row["status"])),
        first_discovered_at=_parse_datetime(str(row["first_discovered_at"])) or datetime.now(timezone.utc),
        last_seen_at=_parse_datetime(str(row["last_seen_at"])) or datetime.now(timezone.utc),
        last_verified_at=_parse_datetime(row["last_verified_at"]),
        retired_at=_parse_datetime(row["retired_at"]),
        consecutive_hydration_failures=int(row["consecutive_hydration_failures"]),
        confidence=float(row["confidence"]),
        confidence_source=str(row["confidence_source"]),
        pm_confirmed=bool(row["pm_confirmed"]),
        promoted=bool(row["promoted"]),
        signal_yield_last_3=(int(row["signal_yield_0"]), int(row["signal_yield_1"]), int(row["signal_yield_2"])),
        ref_title=row["ref_title"],
        metadata=metadata,
        work_item_ids=_parse_work_item_ids_json(row["work_item_ids_json"]),
        hydration_watermarks=watermarks,
    )


def _binding_from_row(row: sqlite3.Row) -> RegistrationBinding:
    return RegistrationBinding(
        workstream_id=row["workstream_id"],
        scope_id=str(row["scope_id"]),
        source_type=str(row["source_type"]),
        confidence=float(row["confidence"]),
        confidence_source=str(row["confidence_source"]),
        pm_confirmed=bool(row["pm_confirmed"]),
        promoted=bool(row["promoted"]),
        status=RegistrationStatus(str(row["status"])),
        signal_yield_last_3=(int(row["signal_yield_0"]), int(row["signal_yield_1"]), int(row["signal_yield_2"])),
    )


def _delta_from_row(row: sqlite3.Row) -> RegistryDelta:
    detail = _parse_delta_detail(row["detail_json"])
    added_count = int(row["added_count"])
    removed_count = int(row["removed_count"])
    updated_count = int(row["updated_count"])
    computed_at = _parse_datetime(str(row["computed_at"])) or datetime.now(timezone.utc)
    return RegistryDelta(
        channel=str(row["channel"]),
        program_id=str(row["program_id"]),
        computed_at=computed_at,
        previous_discovery_at=None,
        completeness=DiscoveryCompleteness(str(row["completeness"])),
        added=tuple(_registration_from_detail(entry, row, computed_at=computed_at) for entry in detail.get("added", [])[:added_count]),
        removed=tuple(_registration_from_detail(entry, row, computed_at=computed_at) for entry in detail.get("removed", [])[:removed_count]),
        updated=tuple(_registration_from_detail(entry, row, computed_at=computed_at) for entry in detail.get("updated", [])[:updated_count]),
        unchanged_count=int(row["unchanged_count"]),
        failed_scopes=_failed_scopes_from_detail(detail.get("failed_scopes")),
        shrinkage_pct=float(row["shrinkage_pct"]),
    )


def _registration_from_detail(entry: Any, row: sqlite3.Row, *, computed_at: datetime) -> ChannelRegistration:
    if not isinstance(entry, dict):
        return _placeholder_registration(row, computed_at=computed_at)
    status_raw = str(entry.get("status") or RegistrationStatus.ACTIVE.value)
    try:
        status = RegistrationStatus(status_raw)
    except ValueError:
        status = RegistrationStatus.ACTIVE
    last_seen_at = _parse_datetime(entry.get("last_seen_at")) or computed_at
    return ChannelRegistration(
        channel=str(row["channel"]),
        program_id=str(row["program_id"]),
        provider_instance_id=str(entry.get("provider_instance_id") or row["provider_instance_id"]),
        ref_id=str(entry.get("ref_id") or "_delta_placeholder"),
        ref_kind=str(entry.get("ref_kind") or "delta_placeholder"),
        status=status,
        first_discovered_at=computed_at,
        last_seen_at=last_seen_at,
        confidence=float(entry.get("confidence") or 1.0),
        ref_title=str(entry.get("ref_title") or "") or None,
        workstream_ids=tuple(str(value) for value in entry.get("workstream_ids", []) if str(value).strip()),
        work_item_ids=tuple(
            int(value)
            for value in entry.get("work_item_ids", [])
            if isinstance(value, int)
        ),
    )


def _placeholder_registration(row: sqlite3.Row, *, computed_at: datetime) -> ChannelRegistration:
    return ChannelRegistration(
        channel=str(row["channel"]),
        program_id=str(row["program_id"]),
        provider_instance_id=str(row["provider_instance_id"]),
        ref_id="_delta_placeholder",
        ref_kind="delta_placeholder",
        status=RegistrationStatus.ACTIVE,
        first_discovered_at=computed_at,
        last_seen_at=computed_at,
    )


def _parse_delta_detail(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _failed_scopes_from_detail(raw: Any) -> dict[str, ScopeStatus]:
    if not isinstance(raw, dict):
        return {}
    failed_scopes: dict[str, ScopeStatus] = {}
    for scope_id, payload in raw.items():
        if not isinstance(payload, dict):
            continue
        status_raw = str(payload.get("status") or "").strip()
        completeness_raw = str(payload.get("completeness") or DiscoveryCompleteness.PARTIAL.value).strip()
        if not status_raw:
            continue
        try:
            failed_scopes[str(scope_id)] = ScopeStatus(
                scope_id=str(scope_id),
                status=ScopeStatusKind(status_raw),
                completeness=DiscoveryCompleteness(completeness_raw),
                item_count=int(payload.get("item_count") or 0),
                error_message=str(payload.get("error_message") or "") or None,
            )
        except (TypeError, ValueError):
            continue
    return failed_scopes


def _scope_state_from_row(row: sqlite3.Row) -> ScopeState:
    return ScopeState(
        scope_id=str(row["scope_id"]),
        cursor_value=row["cursor_value"],
        watermark_at=_parse_datetime(row["watermark_at"]),
        last_success_at=_parse_datetime(row["last_success_at"]),
        tombstone_ids=tuple(json.loads(row["tombstone_ids_json"] or "[]")),
    )


def _registration_detail(registration: ChannelRegistration) -> dict[str, Any]:
    return {
        "channel": registration.channel,
        "provider_instance_id": registration.provider_instance_id,
        "ref_id": registration.ref_id,
        "ref_kind": registration.ref_kind,
        "ref_title": registration.ref_title,
        "status": registration.status.value,
        "confidence": registration.confidence,
        "last_seen_at": _format_datetime(registration.last_seen_at),
        "workstream_ids": list(registration.workstream_ids),
        "work_item_ids": list(registration.work_item_ids),
    }


def _ensure_registrations_additive_columns(conn: sqlite3.Connection) -> None:
    columns = {
        str(row["name"])
        for row in conn.execute("PRAGMA table_info(registrations)").fetchall()
    }
    if "work_item_ids_json" not in columns:
        conn.execute("ALTER TABLE registrations ADD COLUMN work_item_ids_json TEXT")


def _parse_work_item_ids_json(value: Any) -> tuple[int, ...]:
    if not isinstance(value, str) or not value.strip():
        return ()
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return ()
    if not isinstance(parsed, list):
        return ()
    return tuple(int(item) for item in parsed if isinstance(item, int))


def _parse_hydration_watermarks(metadata: Any) -> tuple[tuple[str, datetime], ...]:
    if not isinstance(metadata, dict):
        return ()
    raw = metadata.get("ado_hydration_watermarks")
    if not isinstance(raw, dict):
        return ()
    result: list[tuple[str, datetime]] = []
    for key, value in sorted(raw.items()):
        if not isinstance(key, str) or key not in {"item", "revisions", "comments", "relations", "attachment_meta"}:
            continue
        try:
            parsed = _parse_datetime(value)
        except (ValueError, OverflowError):
            parsed = None
        if parsed is None:
            _LOG.warning("ADO hydration watermark for %s is invalid; treating it as unknown.", key)
        else:
            result.append((key, parsed))
    return tuple(result)


def _format_datetime(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc).isoformat()


def _parse_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)
