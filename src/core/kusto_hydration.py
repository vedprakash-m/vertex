from __future__ import annotations

import asyncio
import concurrent.futures
import operator as _operator
import threading
import time as monotonic_time
from dataclasses import dataclass, fields
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any, Callable, Literal

from src.core.config_loader import PROGRAMS_ROOT
from src.core.exceptions import AuthError, ConfigError, QueryError
from src.core.failure_taxonomy import (
    FailureCategory,
    classify_exception,
    safe_failure_suffix,
)
from src.core.integration_types import (
    ChannelConfig,
    ChannelRegistration,
    DiscoveryCompleteness,
    HydrationMode,
    HydrationResult,
    IntegrationError,
    KustoHydrationOutput,
    KustoResultSchema,
    KustoResultSet,
    ProviderCapability,
)
from src.core.kusto_client import build_live_kusto_query_executor
from src.core.kusto_query_loader import load_kpi_queries
from src.core.kusto_result_contract import admit_kusto_execution
from src.core.kusto_declared import check_local_limits, declared_freshness, declared_metric_result_error as kusto_metric_result_error
from src.core.kusto_templates import KustoTemplateContext, render_kusto_query
from src.core.metric_binding_validator import coerce_metric_value
from src.core.models_v2 import KustoQuery, Program, Workstream


@dataclass(frozen=True, slots=True)
class _QueryExecution:
    rows: list[dict[str, Any]] | None
    error: str | None
    timed_out: bool = False
    cancelled: bool = False
    cancellation_incomplete: bool = False
    schema: KustoResultSchema | None = None
    retryable: bool = True
    failure_category: FailureCategory | None = None
    not_started: bool = False


@dataclass(slots=True)
class _QueryTiming:
    submitted: float
    started: float | None = None
    completion: tuple[float, _QueryExecution | BaseException] | None = None


@dataclass(frozen=True, slots=True)
class _DeclaredKustoResultSet(KustoResultSet):
    freshness_warning: str | None = None
    admitted_rows: tuple[dict[str, Any], ...] | None = None


@dataclass(frozen=True, slots=True)
class KustoNotStartedError(IntegrationError):
    outcome: Literal["not_started"] = "not_started"


class KustoCancellationToken:
    """Local cooperative cancellation only.

    A token can stop an executor that explicitly checks it. It does not cancel
    an already-issued Azure SDK/server transport request.
    """

    def __init__(self) -> None:
        self._event = threading.Event()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        self._event.set()

    def wait(self, timeout: float | None = None) -> bool:
        return self._event.wait(timeout)


@dataclass(frozen=True, slots=True)
class KustoHydrationConfig:
    programs_root: Path = PROGRAMS_ROOT
    include_unvalidated: bool = False
    area_paths: tuple[str, ...] = ()
    date_window_days: int | None = None
    # ADF-W1.6 (Section 8.5.3): bounded query concurrency; 1 = sequential
    # (unchanged pre-ADF-W1.6 behavior). Only raised once Phase-0/ADF-W0.6
    # ratifies parallelism from the benchmark artifact.
    max_concurrency: int = 1
    per_query_timeout_seconds: int = 60


class KustoHydrationProvider:
    def __init__(
        self,
        executor: Callable[[KustoQuery], list[dict[str, Any]] | KustoResultSet] | None = None,
        query_loader=load_kpi_queries,
        *,
        cancellable_executor: Callable[
            [KustoQuery, KustoCancellationToken],
            list[dict[str, Any]] | KustoResultSet,
        ] | None = None,
    ):
        self._executor = executor or build_live_kusto_query_executor(typed=True)
        self._query_loader = query_loader
        self._cancellable_executor = cancellable_executor

    @classmethod
    def from_program(
        cls,
        program: Program,
        channel_config: ChannelConfig,
        workstreams: tuple[Workstream, ...],
        *,
        programs_root: Path = PROGRAMS_ROOT,
    ) -> tuple["KustoHydrationProvider", KustoHydrationConfig]:
        del workstreams
        if program.kusto is None or not program.kusto.enabled:
            raise ValueError(f"Program '{program.id}' has no Kusto config")
        return cls(), KustoHydrationConfig(
            programs_root=programs_root,
            include_unvalidated=bool((channel_config.extra or {}).get("include_unvalidated", False)),
            area_paths=program.ado.area_paths if program.ado is not None else (),
            date_window_days=program.ado.date_window_days if program.ado is not None else None,
            max_concurrency=max(1, program.kusto.max_concurrency),
        )

    @property
    def channel(self) -> str:
        return "kusto"

    @property
    def capability(self) -> ProviderCapability:
        return ProviderCapability(
            channel="kusto",
            discovery_modes=(DiscoveryCompleteness.FULL,),
            hydration_modes=(HydrationMode.FULL,),
            supports_since=False,
            max_batch_size=100,
            rate_limit_rpm=None,
            retry_max_attempts=2,
            retry_backoff_seconds=0.5,
            privacy_class="internal_content",
            timeout_seconds=60,
        )

    def hydrate(
        self,
        registrations: tuple[ChannelRegistration, ...],
        since: datetime,
        program_id: str,
        config: KustoHydrationConfig,
        mode: HydrationMode = HydrationMode.FULL,
        run_ctx: object = None,
    ) -> HydrationResult[KustoHydrationOutput]:
        del mode, run_ctx
        queries_by_id = {
            query.id: query
            for query in self._query_loader(program_id, programs_root=config.programs_root)
            if query.engine == "kusto" and (config.include_unvalidated or query.validated)
        }

        # ADF-W1.6 (Section 8.5.3): the work-item order is the sole source of
        # deterministic output ordering (by query_id / registration order),
        # honored identically whether execution below is sequential or
        # bounded-parallel.
        work_items: list[tuple[ChannelRegistration, KustoQuery | None]] = [
            (registration, queries_by_id.get(registration.ref_id))
            for registration in registrations
            if registration.ref_kind == "kusto_query"
        ]
        runnable = [(registration, query) for registration, query in work_items if query is not None]

        if config.max_concurrency <= 1:
            executions = self._execute_sequential(runnable, program_id, config)
        else:
            executions = self._execute_parallel(runnable, program_id, config)

        result_sets: list[KustoResultSet] = []
        hydrated_ref_ids: list[tuple[str, str]] = []
        failed_ref_ids: list[tuple[str, str]] = []
        errors: list[IntegrationError] = []
        api_call_count = 0
        observed_at = datetime.now(timezone.utc)

        for registration, query in work_items:
            if query is None:
                failed_ref_ids.append((registration.ref_id, registration.ref_kind))
                errors.append(
                    IntegrationError(
                        source="kusto",
                        stage="hydration",
                        retryable=False,
                        message=f"Unknown Kusto query id '{registration.ref_id}'",
                        ref_id=registration.ref_id,
                        ref_kind=registration.ref_kind,
                        failure_category=FailureCategory.CONFIG,
                    )
                )
                continue
            execution = executions[registration.ref_id]
            if execution.error is not None:
                failed_ref_ids.append((registration.ref_id, registration.ref_kind))
                error_type = KustoNotStartedError if execution.not_started else IntegrationError
                errors.append(
                    error_type(
                        source="kusto",
                        stage="hydration",
                        retryable=execution.retryable,
                        message=execution.error,
                        ref_id=registration.ref_id,
                        ref_kind=registration.ref_kind,
                        failure_category=execution.failure_category,
                    )
                )
                continue
            api_call_count += 1
            failure: _QueryExecution | None = None
            try:
                cardinality_error = kusto_metric_result_error(query, execution.rows or ())
            except asyncio.CancelledError as error:
                failure = _failed_query_execution(registration.ref_id, error)
            except Exception as error:
                if not _is_expected_query_failure(error):
                    raise
                failure = _failed_query_execution(registration.ref_id, error)
            if failure is not None:
                failed_ref_ids.append((registration.ref_id, registration.ref_kind))
                errors.append(
                    IntegrationError(
                        source="kusto",
                        stage="hydration",
                        retryable=failure.retryable,
                        message=failure.error or "Kusto result processing failed.",
                        ref_id=registration.ref_id,
                        ref_kind=registration.ref_kind,
                        failure_category=failure.failure_category,
                    )
                )
                continue
            if cardinality_error is not None:
                failed_ref_ids.append((registration.ref_id, registration.ref_kind))
                classification = classify_exception(cardinality_error)
                errors.append(
                    IntegrationError(
                        source="kusto",
                        stage="hydration",
                        retryable=classification.retryable,
                        message=cardinality_error,
                        ref_id=registration.ref_id,
                        ref_kind=registration.ref_kind,
                        failure_category=classification.category,
                    )
                )
                continue
            failure = None
            try:
                execution_rows = execution.rows or ()
                source_column = query.evidence_contract.source_time_column if query.evidence_contract is not None else None
                admitted_rows = tuple(dict(row) for row in execution_rows) if source_column is not None else None
                freshness_warning = declared_freshness(execution_rows, query.evidence_contract, since)[1]
                if query.evidence_contract is not None and source_column is not None:
                    from src.core.kusto_declared import safe_text_rows
                    execution_rows = safe_text_rows(execution_rows, query.evidence_contract)
                normalized_rows = tuple(_normalize_kusto_row(row, source_column) for row in execution_rows)
                observed_value = (
                    _extract_observed_value(normalized_rows, query.result_column)
                    if query.metric_id is not None
                    else None
                )
                if query.evidence_contract is not None and query.evidence_contract.delta_metric and query.unit and normalized_rows:
                    from src.core.kusto_declared import raw_metric
                    observed_value = raw_metric(normalized_rows[0].get(query.result_column) if query.result_column else None, query.unit)
                result_set = KustoResultSet(
                        query_id=registration.ref_id,
                        rows=normalized_rows,
                        observed_at=observed_at,
                        workstream_ids=registration.workstream_ids,
                        # ADF-W2.3 (Section 8.5.1): populated only when the query
                        # declares semantic config (metric_id/result_column/...);
                        # a query without it keeps every field at its None default,
                        # unchanged from before this item.
                        metric_id=query.metric_id,
                        result_column=query.result_column,
                        unit=query.unit,
                        slo_target=query.slo_target,
                        comparison=query.comparison,
                        observed_value=observed_value,
                        is_breach=compute_kusto_slo_breach(observed_value, query.slo_target, query.comparison),
                        row_count=len(normalized_rows),
                        schema=execution.schema,
                        evidence_contract=query.evidence_contract,
                )
                if query.evidence_contract is not None and source_column is not None:
                    values = {field.name: getattr(result_set, field.name) for field in fields(result_set)}
                    values["observed_at"] = since
                    result_set = _DeclaredKustoResultSet(**values, freshness_warning=freshness_warning,
                                                         admitted_rows=admitted_rows)
                result_sets.append(result_set)
            except asyncio.CancelledError as error:
                failure = _failed_query_execution(registration.ref_id, error)
            except Exception as error:
                if not _is_expected_query_failure(error):
                    raise
                failure = _failed_query_execution(registration.ref_id, error)
            if failure is not None:
                failed_ref_ids.append((registration.ref_id, registration.ref_kind))
                errors.append(
                    IntegrationError(
                        source="kusto",
                        stage="hydration",
                        retryable=failure.retryable,
                        message=failure.error or "Kusto result processing failed.",
                        ref_id=registration.ref_id,
                        ref_kind=registration.ref_kind,
                        failure_category=failure.failure_category,
                    )
                )
                continue
            hydrated_ref_ids.append((registration.ref_id, registration.ref_kind))

        return HydrationResult(
            channel="kusto",
            resources=KustoHydrationOutput(result_sets=tuple(result_sets)),
            api_call_count=api_call_count,
            errors=tuple(errors),
            hydrated_ref_ids=tuple(hydrated_ref_ids),
            failed_ref_ids=tuple(failed_ref_ids),
        )

    def _execute_sequential(
        self,
        runnable: list[tuple[ChannelRegistration, KustoQuery]],
        program_id: str,
        config: KustoHydrationConfig,
    ) -> dict[str, _QueryExecution]:
        """Run one query at a time while enforcing an isolated local budget."""
        executions: dict[str, _QueryExecution] = {}
        for index, (registration, query) in enumerate(runnable):
            execution = self._run_one_with_timeout(
                registration,
                query,
                program_id,
                config,
            )
            executions[registration.ref_id] = execution
            if execution.timed_out and execution.cancellation_incomplete:
                for blocked_registration, _blocked_query in runnable[index + 1:]:
                    executions[blocked_registration.ref_id] = _QueryExecution(
                        rows=None,
                        error=(
                            f"Kusto query '{blocked_registration.ref_id}' was not started "
                            "after an incomplete cancellation in this sequential channel cycle."
                        ),
                        cancelled=True,
                        cancellation_incomplete=True,
                        retryable=False,
                        failure_category=FailureCategory.QUERY_TIMEOUT,
                    )
                break
        return executions

    def _run_one_with_timeout(
        self,
        registration: ChannelRegistration,
        query: KustoQuery,
        program_id: str,
        config: KustoHydrationConfig,
    ) -> _QueryExecution:
        executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="kusto-query",
        )
        token = KustoCancellationToken()
        future = executor.submit(
            self._run_one,
            registration,
            query,
            program_id,
            config,
            token,
        )
        try:
            return future.result(timeout=config.per_query_timeout_seconds)
        except concurrent.futures.CancelledError as error:
            token.cancel()
            return _failed_query_execution(registration.ref_id, error, cancellation=token)
        except concurrent.futures.TimeoutError:
            token.cancel()
            cancellation_completed = future.cancel()
            return self._timeout_execution(
                registration.ref_id,
                config,
                token,
                cancellation_incomplete=not cancellation_completed,
            )
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    def _execute_parallel(
        self,
        runnable: list[tuple[ChannelRegistration, KustoQuery]],
        program_id: str,
        config: KustoHydrationConfig,
    ) -> dict[str, _QueryExecution]:
        """ADF-W1.6 (Section 8.5.3): bounded concurrency, per-query timeout,
        no cross-cancellation -- one query's failure or timeout never
        affects any other query's independent execution or result.

        Worker start/finish times enforce deadlines independently of the
        registration order and queued work has a bounded start deadline. On timeout the
        executor is shut down without waiting (matching
        ``channel_execution_policy.run_under_channel_budget``'s documented
        thread-abandonment trade-off) so a hung query cannot block the
        caller past its own budget.
        """
        executions: dict[str, _QueryExecution] = {}
        if not runnable:
            return executions
        max_workers = min(config.max_concurrency, len(runnable))
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="kusto-query")
        future_to_ref_id: dict[concurrent.futures.Future[None], str] = {}
        future_to_token: dict[concurrent.futures.Future[None], KustoCancellationToken] = {}
        timings: dict[concurrent.futures.Future[None], _QueryTiming] = {}
        timing_condition = threading.Condition()

        def run_timed(
            registration: ChannelRegistration, query: KustoQuery, token: KustoCancellationToken,
            timing: _QueryTiming,
        ) -> None:
            with timing_condition:
                now = monotonic_time.monotonic()
                if token.cancelled or now - timing.submitted >= config.per_query_timeout_seconds:
                    timing.completion = now, self._not_started_execution(registration.ref_id, config)
                    timing_condition.notify_all()
                    return
                timing.started = now
                timing_condition.notify_all()
            try:
                outcome: _QueryExecution | BaseException = self._run_one(
                    registration, query, program_id, config, token,
                )
            except BaseException as error:
                outcome = error
            timing.completion = monotonic_time.monotonic(), outcome
            with timing_condition:
                timing_condition.notify_all()

        for registration, query in runnable:
            token = KustoCancellationToken()
            timing = _QueryTiming(monotonic_time.monotonic())
            future = executor.submit(
                run_timed,
                registration,
                query,
                token,
                timing,
            )
            future_to_ref_id[future] = registration.ref_id
            future_to_token[future] = token
            timings[future] = timing
        try:
            pending = dict(future_to_ref_id)
            while pending:
                for future, ref_id in tuple(pending.items()):
                    token = future_to_token[future]
                    timing = timings[future]
                    with timing_condition:
                        now = monotonic_time.monotonic()
                        completion = timing.completion
                        start = timing.started if timing.started is not None else timing.submitted
                        deadline = start + config.per_query_timeout_seconds
                        if completion is not None:
                            finished, outcome = completion
                            if timing.started is not None and finished > deadline:
                                token.cancel()
                                executions[ref_id] = self._timeout_execution(
                                    ref_id, config, token, cancellation_incomplete=False, completed_late=True,
                                )
                            elif isinstance(outcome, BaseException):
                                raise outcome
                            else:
                                executions[ref_id] = outcome
                            del pending[future]
                        elif future.cancelled():
                            token.cancel()
                            executions[ref_id] = _failed_query_execution(
                                ref_id, concurrent.futures.CancelledError(), cancellation=token,
                            )
                            del pending[future]
                        elif now >= deadline:
                            token.cancel()
                            if timing.started is None:
                                future.cancel()
                                executions[ref_id] = self._not_started_execution(ref_id, config)
                            else:
                                cancellation_completed = future.cancel()
                                executions[ref_id] = self._timeout_execution(
                                    ref_id, config, token, cancellation_incomplete=not cancellation_completed,
                                )
                            del pending[future]
                if pending:
                    with timing_condition:
                        deadlines = []
                        for future in pending:
                            timing = timings[future]
                            start = timing.started if timing.started is not None else timing.submitted
                            deadlines.append(start + config.per_query_timeout_seconds)
                        remaining = min(deadlines) - monotonic_time.monotonic()
                        if remaining > 0:
                            timing_condition.wait(timeout=min(remaining, 0.05))
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
        return {ref_id: executions[ref_id] for ref_id in future_to_ref_id.values()}

    @staticmethod
    def _not_started_execution(ref_id: str, config: KustoHydrationConfig) -> _QueryExecution:
        return _QueryExecution(
            rows=None,
            error=f"Kusto query '{ref_id}' was not started within its {config.per_query_timeout_seconds}s local queue budget.",
            timed_out=True,
            not_started=True,
            retryable=False,
            failure_category=FailureCategory.QUERY_TIMEOUT,
        )

    @staticmethod
    def _timeout_execution(
        ref_id: str,
        config: KustoHydrationConfig,
        token: KustoCancellationToken,
        cancellation_incomplete: bool,
        completed_late: bool = False,
    ) -> _QueryExecution:
        cancellation_status = (
            "worker finished after its deadline."
            if completed_late else
            "cancellation incomplete; subsequent sequential queries will not be started."
            if cancellation_incomplete else "local future cancellation completed."
        )
        return _QueryExecution(
            rows=None,
            error=(
                f"Kusto query '{ref_id}' exceeded its "
                f"{config.per_query_timeout_seconds}s local per-query budget; "
                "local cancellation was requested; provider/server transport "
                f"cancellation is unclaimed; {cancellation_status} "
                "The result was withheld."
            ),
            timed_out=True,
            cancelled=token.cancelled,
            cancellation_incomplete=cancellation_incomplete,
            retryable=not cancellation_incomplete,
            failure_category=FailureCategory.QUERY_TIMEOUT,
        )

    def _run_one(
        self,
        registration: ChannelRegistration,
        query: KustoQuery,
        program_id: str,
        config: KustoHydrationConfig,
        cancellation: KustoCancellationToken | None = None,
    ) -> _QueryExecution:
        try:
            rendered_query = render_kusto_query(
                query,
                context=KustoTemplateContext(
                    program_id=program_id,
                    area_paths=config.area_paths,
                    date_window_days=config.date_window_days,
                ),
            )
        except (ConfigError, ValueError) as error:
            return _failed_query_execution(
                registration.ref_id,
                error,
                cancellation=cancellation,
            )

        try:
            if cancellation is not None and cancellation.cancelled:
                raise TimeoutError("Kusto query was locally cancelled before execution.")
            execution = (
                self._cancellable_executor(rendered_query, cancellation or KustoCancellationToken())
                if self._cancellable_executor is not None
                else self._executor(rendered_query)
            )
            if cancellation is not None and cancellation.cancelled:
                raise TimeoutError("Kusto query was locally cancelled; result was withheld.")
        except asyncio.CancelledError as error:
            return _failed_query_execution(
                registration.ref_id,
                error,
                cancellation=cancellation,
            )
        except Exception as error:
            if not _is_expected_query_failure(error):
                raise
            return _failed_query_execution(
                registration.ref_id,
                error,
                cancellation=cancellation,
            )

        try:
            if rendered_query.evidence_contract is not None:
                check_local_limits(execution.rows if isinstance(execution, KustoResultSet) else execution, rendered_query.evidence_contract)
            rows, schema = admit_kusto_execution(
                execution,
                query_id=rendered_query.id,
                expected_cardinality=rendered_query.expected_cardinality,
                result_limits=rendered_query.result_limits,
            )
        except asyncio.CancelledError as error:
            return _failed_query_execution(
                registration.ref_id,
                error,
                cancellation=cancellation,
            )
        except Exception as error:
            if not _is_expected_query_failure(error):
                raise
            return _failed_query_execution(
                registration.ref_id,
                error,
                cancellation=cancellation,
                preserve_message=isinstance(error, QueryError),
            )
        return _QueryExecution(rows=rows, error=None, schema=schema)


def _failed_query_execution(
    ref_id: str,
    error: BaseException,
    *,
    cancellation: KustoCancellationToken | None = None,
    preserve_message: bool = False,
) -> _QueryExecution:
    classification = classify_exception(error)
    cancelled = (
        cancellation is not None
        and cancellation.cancelled
        or type(error).__name__ == "CancelledError"
    )
    message = str(error) or type(error).__name__
    if cancelled:
        message = (
            f"Kusto query '{ref_id}' was locally cancelled; result was withheld."
        )
    elif preserve_message:
        message = str(error)
    else:
        message = f"Kusto query failed{safe_failure_suffix(error)}."
    return _QueryExecution(
        rows=None,
        error=message,
        cancelled=cancelled,
        retryable=classification.retryable,
        failure_category=classification.category,
    )


def _is_expected_query_failure(error: BaseException) -> bool:
    return isinstance(
        error,
        (
            AuthError,
            ConfigError,
            OSError,
            QueryError,
            RuntimeError,
            TypeError,
            ValueError,
            concurrent.futures.CancelledError,
        ),
    ) or type(error).__module__.startswith("azure.kusto.")


def _normalize_kusto_row(row: dict[str, Any], source_time_column: str | None = None) -> dict[str, str | int | float | bool | None]:
    normalized: dict[str, str | int | float | bool | None] = {}
    for key, value in row.items():
        if not isinstance(key, str) or not key.strip():
            continue
        if key == source_time_column and isinstance(value, date) and not isinstance(value, datetime):
            normalized[key] = datetime.combine(value, time.min, timezone.utc).isoformat()
        else:
            normalized[key] = _normalize_kusto_value(value)
    return normalized


def _normalize_kusto_value(value: Any) -> str | int | float | bool | None:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat() if value.tzinfo is not None else value.replace(tzinfo=timezone.utc).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


#: ADF-W2.3 (Section 8.5.1): the same five comparators the spec's SLO
#: examples use. Unrecognized comparison strings degrade to "no verdict"
#: (None) rather than raising -- a query author typo must not crash gather.
_COMPARISON_OPERATORS: dict[str, Callable[[float, float], bool]] = {
    ">=": _operator.ge,
    "<=": _operator.le,
    "==": _operator.eq,
    ">": _operator.gt,
    "<": _operator.lt,
}


def _extract_observed_value(
    rows: tuple[dict[str, str | int | float | bool | None], ...],
    result_column: str | None,
) -> float | None:
    """Section 8.5.1: the scalar the semantic signal is judged on. Kusto
    scalar/SLO queries return exactly one row; only the first row is
    consulted. Returns None (not 0.0) when the column is absent/non-numeric
    so callers can distinguish "no semantic value" from "value is zero"."""
    if not result_column or not rows:
        return None
    return coerce_metric_value(rows[0].get(result_column))


def compute_kusto_slo_breach(observed_value: float | None, slo_target: float | None, comparison: str | None) -> bool | None:
    """Section 8.5.1/8.5.2: None when there is no SLO configured or no
    observed value to judge (an unconfigured query stays silent, not
    falsely "OK"); True/False only when a real verdict can be reached."""
    if observed_value is None or slo_target is None or comparison is None:
        return None
    comparator = _COMPARISON_OPERATORS.get(comparison)
    if comparator is None:
        return None
    return not comparator(observed_value, slo_target)