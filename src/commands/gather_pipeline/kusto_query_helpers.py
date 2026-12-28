from __future__ import annotations

from datetime import datetime, time, timezone
import json
import logging
from time import perf_counter
from typing import Any, Callable
from uuid import NAMESPACE_URL, uuid5

import typer

from src.commands.gather_pipeline.ado_pipeline_stage import _parse_datetime
from src.commands.gather_pipeline.support import (
    coerce_datetime_or_none,
    confidence_from_string,
    kusto_event_timestamp,
    kusto_kpi_value,
    parse_date,
    roll_query_value_history,
)
from src.commands.gather_workiq_helpers import _truncate_signal_text
from src.core.exceptions import QueryError
from src.core.failure_taxonomy import FailureCategory, classify_category, classify_exception, safe_failure_suffix
from src.core.gather_channel_support import build_integration_error
from src.core.integration_types import KustoResultSchema, KustoResultSet
from src.core.kusto_hydration import compute_kusto_slo_breach
from src.core.kusto_ref_utils import extract_kusto_entity_refs as _extract_kusto_entity_refs
from src.core.kusto_query_loader import query_history_contract_identity
from src.core.kusto_result_contract import admit_kusto_execution, build_kusto_result_schema
from src.core.kusto_declared import apply_freshness, check_local_limits, declared_freshness, declared_metric_result_error, raw_metric, semantic_kind, semantic_rows, semantic_text, source_timestamp
from src.core.kusto_signal_extractor import format_kusto_result_text
from src.core.metric_binding_validator import coerce_metric_value
from src.core.models_v2 import IntegrationError, KustoQuery, Signal
from src.core.signal_ref_utils import merge_entity_refs

KustoQueryExecutor = Callable[
    [KustoQuery], list[dict[str, Any]] | tuple[dict[str, Any], ...] | KustoResultSet
]

_DEFAULT_KUSTO_EXPECTED_MAX_AGE_HOURS = 24
_log = logging.getLogger(__name__)


def build_kusto_signals(
    *,
    queries: tuple[KustoQuery, ...],
    program_id: str,
    as_of: datetime,
    executor: KustoQueryExecutor,
    query_state_sink: dict[str, dict[str, Any]] | None = None,
    previous_query_states: dict[str, dict[str, Any]] | None = None,
) -> tuple[Signal, ...]:
    signals: list[Signal] = []
    for query in queries:
        started_at = perf_counter()
        execution_error: str | None = None
        result_schema: KustoResultSchema | None = None
        execution: (
            list[dict[str, Any]]
            | tuple[dict[str, Any], ...]
            | KustoResultSet
            | None
        ) = None
        provider_failed = False
        failure_category = None
        rows: list[dict[str, Any]]
        try:
            execution = executor(query)
        except QueryError as exc:
            provider_failed = True
            execution_error = f"Kusto query failed{safe_failure_suffix(exc)}."
            rows = []
        except Exception as exc:
            provider_failed = True
            failure_category = classify_exception(exc).category
            execution_error = f"Kusto query failed{safe_failure_suffix(exc)}."
            rows = []
        if not provider_failed:
            assert execution is not None
            try:
                if query.evidence_contract is not None:
                    check_local_limits(execution.rows if isinstance(execution, KustoResultSet) else execution, query.evidence_contract)
                rows, admitted_schema = admit_kusto_execution(
                    execution,
                    query_id=query.id,
                    expected_cardinality=query.expected_cardinality,
                    result_limits=query.result_limits,
                )
                if isinstance(execution, KustoResultSet):
                    result_schema = admitted_schema
            except QueryError as exc:
                rows = (
                    [dict(row) for row in execution.rows]
                    if isinstance(execution, KustoResultSet)
                    else [
                        dict(row)
                        for row in execution
                        if isinstance(execution, (list, tuple))
                        and isinstance(row, dict)
                    ]
                    if isinstance(execution, (list, tuple))
                    else []
                )
                execution_error = str(exc)
        record_kusto_query_state(
            query_state_sink,
            query,
            rows=rows,
            as_of=as_of,
            duration_ms=int(round((perf_counter() - started_at) * 1000)),
            previous_state=(previous_query_states or {}).get(query.id),
            error=execution_error,
            result_schema=result_schema,
        )
        if failure_category is not None and query_state_sink is not None:
            query_state_sink[query.id]["failure_category"] = failure_category.value
        signal = (
            None
            if execution_error is not None
            else build_kusto_signal(
                query=query,
                rows=rows,
                program_id=program_id,
                as_of=as_of,
                result_schema=result_schema,
            )
        )
        if signal is not None:
            signals.append(signal)
    return tuple(signals)


def report_kusto_query_failures(
    *,
    query_states: dict[str, dict[str, Any]],
    as_of: datetime,
    integration_errors: list[IntegrationError],
    error_start: int,
    skipped_queries: dict[str, str],
    failed_query_ids: set[str],
    uil: bool,
    has_signals: bool,
) -> str | None:
    for query_id, reason in skipped_queries.items():
        if query_id in query_states:
            query_states[query_id]["last_error"] = reason
    current_errors = [
        (query_id, str(state["last_error"]), state)
        for query_id, state in query_states.items()
        if state.get("last_attempted_at") == as_of and state.get("last_error")
    ]
    reported: set[int] = set()
    for query_id, error, state in current_errors:
        if query_id in skipped_queries:
            continue
        if uil:
            match = next((index for index, item in enumerate(integration_errors)
                          if index >= error_start and index not in reported and item.source == "kusto"
                          and item.stage == "hydration" and item.message == error), None)
            if match is not None:
                reported.add(match)
                continue
        if query_id in failed_query_ids and any(item.source == "kusto" for item in integration_errors[error_start:]):
            continue
        expired = state.get("failure_exception") == "CredentialExpired" or "credential expired" in error.lower()
        if expired:
            typer.echo("[ACTION REQUIRED] A credential for Kusto gathering expired. "
                       "Renew the token and re-run gather. Run: vertex doctor --adapter-cert", err=True)
        category = next((item for item in FailureCategory if item.value == state.get("failure_category")), None)
        classification = classify_category(category) if category is not None else None
        action = ("Renew the token and re-run gather. Run: vertex doctor --adapter-cert" if expired
                  else classification.next_command if classification is not None
                  and category not in {FailureCategory.TRANSIENT_AUTH, FailureCategory.UNKNOWN} else None)
        integration_errors.append(build_integration_error(
            source="kusto", stage="gather", error=f"Kusto query {query_id} failed: {error}",
            failure_category=category, operator_action=action,
        ))
        _log.warning("Kusto gather failed")
    if (
        (current_errors or any(item.source == "kusto" for item in integration_errors[error_start:]))
        and not has_signals and not any(state.get("last_attempted_at") == as_of
                                       and state.get("last_cycle_succeeded") is True
                                       for state in query_states.values())
    ):
        return next((item.message for item in integration_errors[error_start:]
                     if item.source == "kusto"), "Kusto gather failed")
    return None


def record_kusto_query_state(
    query_state_sink: dict[str, dict[str, Any]] | None,
    query: KustoQuery,
    *,
    rows: list[dict[str, Any]],
    as_of: datetime,
    duration_ms: int,
    error: str | None = None,
    previous_state: dict[str, Any] | None = None,
    result_schema: KustoResultSchema | None = None,
) -> None:
    if query_state_sink is None:
        return
    if error is None:
        error = declared_metric_result_error(query, rows)
    elif not error:
        error = "Kusto query failed."
    timestamp = as_of.astimezone(timezone.utc)
    max_data_timestamp = (
        None if query.evidence_contract is not None and query.evidence_contract.source_time_column is not None
        else extract_kusto_max_data_timestamp(rows) if error is None else None
    )
    numeric_value = extract_kusto_query_numeric_value(query, rows) if error is None else None
    previous = previous_state or {}
    identity = previous.get("history_contract_identity")
    break_reason = previous.get("history_break_reason")
    history_state = previous_state
    if numeric_value is not None:
        current_identity = query_history_contract_identity(query)
        if identity != current_identity:
            history_state = None
            break_reason = "contract_changed" if identity is not None else "legacy_unverified"
        identity = current_identity
    value_last_4 = roll_query_value_history(history_state, numeric_value)
    state: dict[str, Any] = {
        "last_attempted_at": timestamp,
        "last_succeeded_at": timestamp if error is None and rows else coerce_datetime_or_none(previous.get("last_succeeded_at")),
        "row_count": len(rows),
        "duration_ms": duration_ms,
        "last_cycle_succeeded": error is None,
        "zero_rows_ok": query.expected_cardinality == "zero_ok",
        "last_error": error,
        "expected_max_age_hours": _DEFAULT_KUSTO_EXPECTED_MAX_AGE_HOURS,
        # WS-1 PB-4: a query-state sink that records an error MUST also
        # set is_degraded=True so downstream readers (report, doctor,
        # scorecard) can render the data as degraded rather than as
        # `row_count=0` (which is misleadingly normal-looking).
        "is_degraded": error is not None,
    }
    if result_schema is not None:
        state["result_kind"] = result_schema.kind.value
        state["result_columns"] = [
            {"name": column.name, "type_name": column.type_name}
            for column in result_schema.columns
        ]
    if identity is not None:
        state["history_contract_identity"] = identity
    if break_reason is not None:
        state["history_break_reason"] = break_reason
    if max_data_timestamp is not None:
        data_age_hours = round((timestamp - max_data_timestamp).total_seconds() / 3600.0, 2)
        state["max_data_timestamp"] = max_data_timestamp
        state["data_age_hours"] = data_age_hours
        state["data_freshness_ok"] = data_age_hours <= _DEFAULT_KUSTO_EXPECTED_MAX_AGE_HOURS
    if value_last_4:
        state["value_last_4"] = value_last_4
        state["value_frozen_warning"] = bool(
            numeric_value is not None
            and len(value_last_4) == 4
            and len({float(value) for value in value_last_4}) == 1
        )
    query_state_sink[query.id] = state
    if query.evidence_contract is not None:
        apply_freshness(state, rows, query.evidence_contract, timestamp, previous_state)


def extract_kusto_max_data_timestamp(rows: list[dict[str, Any]]) -> datetime | None:
    candidates: list[datetime] = []
    for row in rows:
        for key, value in row.items():
            normalized = key.strip().lower().replace("_", "")
            if normalized not in {"timestamp", "date", "eventtimestamp", "createdate", "resolveddate", "snapshot", "maxts", "maxdatatimestamp"}:
                continue
            parsed = _parse_datetime(value)
            if parsed is not None:
                candidates.append(parsed)
                continue
            parsed_date = parse_date(value)
            if parsed_date is not None:
                candidates.append(datetime.combine(parsed_date, time.min, tzinfo=timezone.utc))
    if not candidates:
        return None
    return max(candidates)


def extract_kusto_query_numeric_value(query: KustoQuery, rows: list[dict[str, Any]]) -> float | None:
    if not rows or declared_metric_result_error(query, rows):
        return None
    if query.engine == "kusto" and query.metric_id is None:
        if len(rows) != 1 or query.result_column is None:
            return None
    value = kusto_kpi_value(query, rows[0])
    if query.metric_id is not None:
        if query.evidence_contract is not None and query.evidence_contract.delta_metric and query.unit:
            return raw_metric(value, query.unit)
        return coerce_metric_value(value)
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def build_kusto_signal(
    *,
    query: KustoQuery,
    rows: list[dict[str, Any]],
    program_id: str,
    as_of: datetime,
    result_schema: KustoResultSchema | None = None,
) -> Signal | None:
    if query.evidence_contract is not None:
        try:
            check_local_limits(rows, query.evidence_contract)
        except QueryError:
            return None
    if not rows or declared_metric_result_error(query, rows):
        return None

    timestamp = (source_timestamp(rows, query.evidence_contract, as_of)
                 if query.evidence_contract is not None and query.evidence_contract.source_time_column is not None
                 else kusto_event_timestamp(rows, as_of=as_of))
    # BL-F2 (D-19) real fan-out fix, 2026-07-25: previously `None` whenever a
    # query was genuinely shared (len > 1), which meant a shared query's
    # signal matched NO section's workstream filter, not just "every other"
    # section -- a real bug, not the documented "one section gets it"
    # behavior. workstream_id (scalar) keeps the first entry as the primary
    # for backward-compat readers; workstream_ids (plural) carries the full
    # configured set so every associated workstream can see this signal via
    # the now-set-aware read paths (report_ai.py, summarize.py, etc.).
    workstream_id = query.workstream_ids[0] if query.workstream_ids else None
    entity_refs = merge_entity_refs(
        provider_refs=_extract_kusto_entity_refs(rows),
        workstream_id=workstream_id,
    )
    event_timestamp = timestamp.isoformat()
    raw_ref = f"kusto:{query.id}:{event_timestamp}"
    supplied_schema = result_schema
    schema = supplied_schema or build_kusto_result_schema(
        rows, expected_cardinality=query.expected_cardinality,
    )
    return Signal(
        id=str(uuid5(NAMESPACE_URL, f"{program_id}|{raw_ref}|{query.id}")),
        timestamp=timestamp,
        source="kusto",
        program_id=program_id,
        workstream_id=workstream_id,
        workstream_ids=query.workstream_ids,
        entity_refs=entity_refs,
        text=summarize_kusto_rows(
            query, rows, as_of=as_of, result_schema=supplied_schema,
        ),
        raw_ref=raw_ref,
        confidence=confidence_from_string(query.confidence),
        metadata={
            "query_id": query.id,
            "cluster": query.cluster,
            "database": query.database,
            "validated": query.validated,
            "event_timestamp": event_timestamp,
            "row_count": len(rows),
            "result_kind": semantic_kind(query.evidence_contract, schema.kind.value),
            **(
                {
                    "result_columns": [
                        {"name": column.name, "type_name": column.type_name}
                        for column in schema.columns
                    ]
                }
                if supplied_schema is not None
                else {}
            ),
        },
    )


def build_kusto_kpi_signal(
    *,
    query: KustoQuery,
    rows: list[dict[str, Any]],
    program_id: str,
    as_of: datetime,
    entity_refs: tuple[str, ...] | None = None,
    result_schema: KustoResultSchema | None = None,
) -> Signal | None:
    if query.evidence_contract is not None:
        try:
            check_local_limits(rows, query.evidence_contract)
        except QueryError:
            return None
    if not rows or declared_metric_result_error(query, rows):
        return None
    timestamp = (source_timestamp(rows, query.evidence_contract, as_of)
                 if query.evidence_contract is not None and query.evidence_contract.source_time_column is not None
                 else kusto_event_timestamp(rows, as_of=as_of))
    event_timestamp = timestamp.isoformat()
    raw_ref = f"kusto_kpi:{query.id}:{event_timestamp}"
    first_row = semantic_rows(rows, query.evidence_contract)[0]
    unbound = query.engine == "kusto" and query.metric_id is None
    result_value = (
        None
        if unbound and (len(rows) != 1 or query.result_column is None)
        else kusto_kpi_value(query, first_row)
    )
    observed_value = (raw_metric(result_value, query.unit) if query.evidence_contract is not None
                      and query.evidence_contract.delta_metric and query.unit else coerce_metric_value(result_value)) if not unbound else None
    supplied_schema = result_schema
    schema = supplied_schema or build_kusto_result_schema(
        rows, expected_cardinality=query.expected_cardinality,
    )
    if query.engine == "kusto":
        text = format_kusto_result_text(KustoResultSet(
            query_id=query.id,
            rows=tuple(semantic_rows(rows, query.evidence_contract)),
            observed_at=as_of,
            metric_id=query.metric_id,
            result_column=query.result_column,
            unit=query.unit,
            slo_target=query.slo_target,
            comparison=query.comparison,
            observed_value=observed_value,
            is_breach=compute_kusto_slo_breach(
                observed_value, query.slo_target, query.comparison,
            ),
            row_count=len(rows),
            schema=supplied_schema,
            evidence_contract=query.evidence_contract,
        ))
        extra = semantic_text(rows, query.evidence_contract, metric_id=query.metric_id, unit=query.unit,
                              result_column=query.result_column)
        if extra and extra not in text:
            text = f"{text} {extra}"
    else:
        label = query.label or query.section or query.id
        text = f"KPI {label}: {result_value if result_value is not None else 'rows available'}"
    workstream_id = query.workstream_ids[0] if query.workstream_ids else None
    signal_entity_refs = merge_entity_refs(
        provider_refs=entity_refs if entity_refs is not None else _extract_kusto_entity_refs(rows),
        workstream_id=workstream_id,
    )
    warning = declared_freshness(rows, query.evidence_contract, as_of)[1]
    if warning:
        text = f"{text.replace(warning, '').strip()} {warning}"
    if warning and len(" ".join(text.split())) > 240:
        text = f"{_truncate_signal_text(text.removesuffix(f' {warning}'), limit=240 - len(warning) - 1)} {warning}"
    else:
        text = _truncate_signal_text(text)
    return Signal(
        id=str(uuid5(NAMESPACE_URL, f"{program_id}|{raw_ref}|{query.id}")),
        timestamp=timestamp,
        source="kusto_kpi",
        program_id=program_id,
        workstream_id=workstream_id,
        workstream_ids=query.workstream_ids,
        entity_refs=signal_entity_refs,
        text=text,
        raw_ref=raw_ref,
        confidence=confidence_from_string(query.confidence),
        metadata={
            "query_id": query.id,
            "cluster": query.cluster,
            "database": query.database,
            "engine": query.engine,
            "validated": query.validated,
            "event_timestamp": event_timestamp,
            "row_count": len(rows),
            "label": query.label,
            "result_column": query.result_column,
            "result_value": result_value,
            "unit": query.unit,
            "result_kind": semantic_kind(query.evidence_contract, schema.kind.value),
            **(
                {
                    "result_columns": [
                        {"name": column.name, "type_name": column.type_name}
                        for column in schema.columns
                    ]
                }
                if supplied_schema is not None
                else {}
            ),
            "result_json": (
                json.dumps(first_row, default=str, sort_keys=True)
                if not unbound or len(rows) == 1 else None
            ),
        },
    )


def summarize_kusto_rows(
    query: KustoQuery,
    rows: list[dict[str, Any]],
    *,
    as_of: datetime,
    result_schema: KustoResultSchema | None = None,
) -> str:
    observed_value = extract_kusto_query_numeric_value(query, rows)
    text = format_kusto_result_text(KustoResultSet(
        query_id=query.id,
        rows=tuple(semantic_rows(rows, query.evidence_contract)),
        observed_at=as_of,
        metric_id=query.metric_id,
        result_column=query.result_column,
        unit=query.unit,
        slo_target=query.slo_target,
        comparison=query.comparison,
        observed_value=observed_value,
        is_breach=compute_kusto_slo_breach(observed_value, query.slo_target, query.comparison),
        row_count=len(rows),
        schema=result_schema,
        evidence_contract=query.evidence_contract,
    ))
    extra = semantic_text(rows, query.evidence_contract, metric_id=query.metric_id, unit=query.unit,
                          result_column=query.result_column)
    return f"{text} {extra}" if extra and extra not in text else text
