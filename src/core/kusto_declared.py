from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import TYPE_CHECKING, Any

from src.core.exceptions import ConfigError, QueryError

if TYPE_CHECKING:
    from src.core.models_v2 import KustoQuery


@dataclass(frozen=True, slots=True)
class KustoEvidenceContract:
    source_time_column: str | None = None
    time_order: str | None = None
    max_local_rows: int | None = None
    max_local_bytes: int | None = None
    entity_identity_column: str | None = None
    delta_metric: str | None = None
    delta_unit: str | None = None
    delta_window: str | None = None
    impact_column: str | None = None


def parse_declaration(value: object) -> KustoEvidenceContract | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ConfigError("Kusto evidence_contract must be a mapping.")
    allowed = {"source_time_column", "time_order", "max_local_rows", "max_local_bytes", "entity_identity_column",
               "delta_metric", "delta_unit", "delta_window", "impact_column"}
    if set(value) - allowed:
        raise ConfigError("Kusto evidence_contract contains unknown fields.")
    for key in ("source_time_column", "entity_identity_column", "delta_metric", "delta_unit", "delta_window", "impact_column"):
        field = value.get(key)
        if field is not None and (not isinstance(field, str) or not field.strip()):
            raise ConfigError(f"Kusto evidence_contract.{key} must be a nonblank string.")
    for key, minimum in (("max_local_rows", 1), ("max_local_bytes", 2)):
        limit = value.get(key)
        if limit is not None and (type(limit) is not int or limit < minimum):
            raise ConfigError(f"Kusto evidence_contract.{key} must be an integer of at least {minimum}.")
    order = value.get("time_order")
    if order is not None and order not in ("ascending", "descending"):
        raise ConfigError("Kusto evidence_contract.time_order must be ascending or descending.")
    if order is not None and value.get("source_time_column") is None:
        raise ConfigError("Kusto evidence_contract.time_order requires source_time_column.")
    return KustoEvidenceContract(**value)


def check_local_limits(rows: Sequence[Mapping[str, Any]], contract: KustoEvidenceContract | None) -> None:
    if contract is None:
        return
    if contract.time_order is not None and contract.source_time_column is not None:
        previous: datetime | None = None
        for row in rows:
            current = _source_time(row.get(contract.source_time_column))
            if current is None:
                raise QueryError("Kusto declared result contract: source time is unparseable.")
            if previous is not None and ((contract.time_order == "ascending" and current < previous)
                                         or (contract.time_order == "descending" and current > previous)):
                raise QueryError("Kusto declared result contract: source time is out of order.")
            previous = current
    if contract.max_local_rows is None and contract.max_local_bytes is None:
        return
    if not isinstance(rows, (list, tuple)):
        return
    if contract.max_local_rows is not None and len(rows) > contract.max_local_rows:
        raise QueryError("Kusto local admission exceeds the declared row limit.")
    if contract.max_local_bytes is None:
        return
    try:
        size = len(json.dumps([dict(row) for row in rows], ensure_ascii=False, separators=(",", ":"),
                              allow_nan=False, default=_encode).encode("utf-8"))
    except (TypeError, ValueError, UnicodeError) as exc:
        raise QueryError("Kusto local admission bytes could not be measured.") from exc
    if size > contract.max_local_bytes:
        raise QueryError("Kusto local admission exceeds the declared decoded-byte limit.")


def _encode(value: object) -> str:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError("Unsupported Kusto value.")


def _source_time(value: object) -> datetime | None:
    try:
        if isinstance(value, datetime):
            parsed = value
        elif isinstance(value, date):
            parsed = datetime.combine(value, time.min, UTC)
        elif isinstance(value, str):
            parsed = datetime.fromisoformat(value)
        else:
            return None
        return parsed.astimezone(UTC) if parsed.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None


def source_timestamp(rows: Sequence[Mapping[str, Any]], contract: KustoEvidenceContract | None,
                     fallback: datetime) -> datetime:
    if contract is None or contract.source_time_column is None:
        return fallback
    values = [_source_time(row.get(contract.source_time_column)) for row in rows]
    return max((value for value in values if value is not None and value <= fallback), default=fallback)


def safe_text_rows(rows: Sequence[Mapping[str, Any]], contract: KustoEvidenceContract | None) -> list[dict[str, Any]]:
    if contract is None or contract.source_time_column is None:
        return [dict(row) for row in rows]
    return [{key: (None if key == contract.source_time_column and _source_time(value) is None else value)
             for key, value in row.items()} for row in rows]


def declared_freshness(rows: Sequence[Mapping[str, Any]], contract: KustoEvidenceContract | None,
                       as_of: datetime) -> tuple[datetime | None, str | None]:
    if contract is None or contract.source_time_column is None:
        return None, None
    parsed = [_source_time(row.get(contract.source_time_column)) for row in rows]
    if not parsed or any(value is None for value in parsed):
        return None, "Kusto source time is unknown or malformed; rows retained."
    latest = max(value for value in parsed if value is not None)
    if latest > as_of:
        return latest, "Kusto source time is in the future; rows retained."
    if (as_of - latest).total_seconds() / 3600.0 > 24:
        return latest, "Kusto source time is stale (>24 hours); rows retained."
    return latest, None


def apply_freshness(state: dict[str, Any], rows: Sequence[Mapping[str, Any]], contract: KustoEvidenceContract | None,
                    as_of: datetime, previous: Mapping[str, Any] | None) -> None:
    if contract is None or contract.source_time_column is None:
        return
    old = _source_time((previous or {}).get("watermark_at"))
    if old is not None:
        state["watermark_at"] = old
    if state.get("last_error") is not None:
        return
    latest, warning = declared_freshness(rows, contract, as_of)
    if warning:
        state["freshness_warning"] = warning
    if latest is None or latest > as_of:
        state["data_freshness_ok"] = None
        return
    state["max_data_timestamp"] = latest
    state["data_age_hours"] = round((as_of - latest).total_seconds() / 3600.0, 2)
    state["data_freshness_ok"] = warning is None
    state["watermark_at"] = max(old, latest) if old is not None else latest


def _scrub(value: object) -> object:
    from src.core.rev.privacy import scrub_pii
    if isinstance(value, str):
        return scrub_pii(value)
    if isinstance(value, dict):
        return {key: _scrub(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_scrub(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_scrub(item) for item in value)
    return value


def semantic_rows(rows: Sequence[Mapping[str, Any]], contract: KustoEvidenceContract | None) -> list[dict[str, Any]]:
    if contract is None or (not contract.impact_column and not contract.delta_metric and not contract.entity_identity_column):
        return [dict(row) for row in rows]
    return [{name: _scrub(value) for name, value in row.items()} for row in rows]


def semantic_kind(contract: KustoEvidenceContract | None, fallback: str) -> str:
    return "entity_set" if contract is not None and contract.entity_identity_column else fallback


def _row_key(row: Mapping[str, Any], name: str) -> str | None:
    return next((key for key in row if key.lower().replace("_", "") == name.lower()), None)


def _row_keys(row: Mapping[str, Any], name: str) -> list[str]:
    return [key for key in row if key.lower().replace("_", "") == name.lower()]


def _window_label(value: object) -> str | None:
    return value.strip().casefold() if isinstance(value, str) and value.strip() else None


def _row_window(row: Mapping[str, Any], name: str) -> tuple[list[str], str | None]:
    keys = _row_keys(row, name)
    labels = {_window_label(row[key]) for key in keys}
    return keys, next(iter(labels)) if len(labels) == 1 else None


def declared_metric_result_error(query: KustoQuery, rows: Sequence[Mapping[str, Any]]) -> str | None:
    from src.core.metric_binding_validator import kusto_metric_result_error
    contract = query.evidence_contract
    validation_rows = rows
    if (contract is not None and contract.delta_metric == query.metric_id and query.metric_id is not None
            and contract.delta_unit == query.unit and query.unit is not None and len(rows) == 1):
        value = rows[0].get(query.result_column) if query.result_column else None
        metric = raw_metric(value, query.unit)
        if query.result_column:
            # Keep invalid declared evidence for semantic_text while preserving the other metric guards.
            validation_rows = [{**rows[0], query.result_column: metric if metric is not None else 0}]
    error = kusto_metric_result_error(
        query.id, query.expected_cardinality, validation_rows, metric_id=query.metric_id, result_column=query.result_column,
        slo_target=query.slo_target, comparison=query.comparison,
        result_limits=query.result_limits if validation_rows is rows else None,
    )
    if error is None and validation_rows is not rows and query.result_limits is not None:
        return kusto_metric_result_error(query.id, query.expected_cardinality, rows, result_limits=query.result_limits)
    return error


def semantic_text(rows: Sequence[Mapping[str, Any]], contract: KustoEvidenceContract | None, *,
                  metric_id: str | None = None, unit: str | None = None, result_column: str | None = None) -> str | None:
    if contract is None:
        return None
    if contract.entity_identity_column:
        column = contract.entity_identity_column
        if not rows:
            return f"Kusto entity set warning: missing identity in {column}; omitted_facts=0."
        identities = []
        for row in rows:
            if column not in row or row[column] is None or isinstance(row[column], bool) or not str(row[column]).strip():
                return f"Kusto entity set warning: missing identity in {column}; omitted_facts={len(rows)}."
            identities.append(str(row[column]).strip())
        if len(set(identities)) != len(identities):
            return f"Kusto entity set warning: duplicate identity in {column}; omitted_facts={len(rows)}."
        facts = [json.dumps({key: value for key, value in row.items() if key != column}, default=str,
                            ensure_ascii=False, separators=(",", ":")) for row in semantic_rows(rows, contract)]
        prefix = f"Kusto entity set: entities={len(rows)}; facts="
        suffix = f"; omitted_facts={len(rows)}."
        shown: list[str] = []
        for fact in facts[:3]:
            candidate = [*shown, fact]
            if len(prefix) + len(repr(candidate)) + len(suffix) > 500:
                continue
            shown = candidate
        return f"{prefix}{shown!r}; omitted_facts={len(rows)-len(shown)}."
    if not (contract.delta_metric or contract.delta_unit or contract.delta_window):
        return None
    if not (contract.delta_metric and contract.delta_unit and contract.delta_window and metric_id == contract.delta_metric
            and unit == contract.delta_unit and len(rows) == 1 and result_column):
        return None
    row = semantic_rows(rows, contract)[0]
    current_value = row.get(result_column)
    current = raw_metric(current_value, unit)
    previous_key = _row_key(row, "previousvalue")
    previous_value = row.get(previous_key) if previous_key else None
    previous = raw_metric(previous_value, unit) if previous_key else None
    current_window_keys, current_window = _row_window(row, "currentwindow")
    previous_window_keys, previous_window = _row_window(row, "previouswindow")
    comparable = current_window is not None and current_window == previous_window == _window_label(contract.delta_window)
    parts = []
    if comparable and current is not None and previous is not None and _raw_unit(current_value) == _raw_unit(previous_value):
        delta = current - previous
        if math.isfinite(delta):
            parts.append(f"Delta = {delta:g}")
        else:
            comparable = False
    elif previous_key is not None:
        comparable = False
    if not comparable and (previous_key is not None or current_window_keys or previous_window_keys):
        raw = {result_column: current_value}
        if previous_key is not None:
            raw[previous_key] = previous_value
        raw.update({key: row[key] for key in current_window_keys} if current_window_keys else {"CurrentWindow": None})
        raw.update({key: row[key] for key in previous_window_keys} if previous_window_keys else {"PreviousWindow": None})
        parts.append(f"raw evidence={json.dumps(raw, ensure_ascii=False, default=str, separators=(',', ':'))}")
    impact_key = contract.impact_column or "Impact"
    impact = row.get(impact_key)
    if isinstance(impact, str) and impact.strip():
        parts.append(f"impact = {' '.join(str(_scrub(impact)).split())}")
    return "; ".join(parts) if parts else None


def raw_metric(value: object, unit: str) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            number = float(value)
        except OverflowError:
            return None
        return number if math.isfinite(number) else None
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([A-Za-z%]+)?", value.strip())
    if not match or (match.group(2) is not None and match.group(2) != unit):
        return None
    number = float(match.group(1))
    return number if math.isfinite(number) else None


def _raw_unit(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\s*([A-Za-z%]+)?", value.strip())
    return match.group(1) if match else None
