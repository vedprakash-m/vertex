from __future__ import annotations

import asyncio
import concurrent.futures
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.core.exceptions import AuthError, ConfigError, QueryError
from src.core.failure_taxonomy import FailureCategory
from src.core.integration_types import ChannelRegistration, HydrationMode, RegistrationStatus
from src.core.kusto_hydration import KustoHydrationConfig, KustoHydrationProvider
from src.core.models_v2 import KustoQuery


def test_kusto_hydration_executes_registered_queries_and_normalizes_rows(tmp_path: Path) -> None:
    query = KustoQuery(
        id="query-a",
        cluster="https://cluster",
        database="db",
        kql="StormEvents | take 1",
        section="A",
        render_as="table",
        confidence="high",
        workstream_ids=("ws-a",),
        validated=True,
    )
    provider = KustoHydrationProvider(
        executor=lambda rendered_query: [{"Value": 1, "Name": "Row"}],
        query_loader=lambda program_id, programs_root: (query,),
    )
    registration = ChannelRegistration(
        channel="kusto",
        program_id="demo",
        provider_instance_id="default",
        ref_id="query-a",
        ref_kind="kusto_query",
        status=RegistrationStatus.ACTIVE,
        first_discovered_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
        last_seen_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
        workstream_ids=("ws-a",),
    )

    result = provider.hydrate(
        (registration,),
        datetime(2026, 5, 24, tzinfo=timezone.utc),
        "demo",
        KustoHydrationConfig(programs_root=tmp_path),
        mode=HydrationMode.FULL,
    )

    assert result.api_call_count == 1
    assert result.hydrated_ref_ids == (("query-a", "kusto_query"),)
    assert result.resources.result_sets[0].query_id == "query-a"
    assert result.resources.result_sets[0].rows[0] == {"Value": 1, "Name": "Row"}


def test_kusto_hydration_tracks_missing_queries_as_failures(tmp_path: Path) -> None:
    provider = KustoHydrationProvider(executor=lambda rendered_query: [], query_loader=lambda program_id, programs_root: ())
    registration = ChannelRegistration(
        channel="kusto",
        program_id="demo",
        provider_instance_id="default",
        ref_id="missing",
        ref_kind="kusto_query",
        status=RegistrationStatus.ACTIVE,
        first_discovered_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
        last_seen_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
    )

    result = provider.hydrate(
        (registration,),
        datetime(2026, 5, 24, tzinfo=timezone.utc),
        "demo",
        KustoHydrationConfig(programs_root=tmp_path),
    )

    assert result.failed_ref_ids == (("missing", "kusto_query"),)
    assert result.errors[0].ref_id == "missing"
    assert result.errors[0].failure_category is FailureCategory.CONFIG


def test_kusto_hydration_populates_semantic_fields_and_computes_breach(tmp_path: Path) -> None:
    """ADF-W2.3 (Section 8.5.1): a query with semantic config gets a fully
    populated KustoResultSet, not just raw rows."""
    query = KustoQuery(
        id="acme-safety-pass-rate",
        cluster="https://cluster",
        database="db",
        kql="SafetyPassRate | take 1",
        section="A",
        render_as="table",
        confidence="high",
        validated=True,
        metric_id="Safety pass rate",
        result_column="PassRate",
        unit="%",
        slo_target=95.0,
        comparison=">=",
    )
    provider = KustoHydrationProvider(
        executor=lambda rendered_query: [{"PassRate": 92.3}],
        query_loader=lambda program_id, programs_root: (query,),
    )
    registration = ChannelRegistration(
        channel="kusto",
        program_id="demo",
        provider_instance_id="default",
        ref_id="acme-safety-pass-rate",
        ref_kind="kusto_query",
        status=RegistrationStatus.ACTIVE,
        first_discovered_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
        last_seen_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
    )

    result = provider.hydrate(
        (registration,),
        datetime(2026, 5, 24, tzinfo=timezone.utc),
        "demo",
        KustoHydrationConfig(programs_root=tmp_path),
    )

    result_set = result.resources.result_sets[0]
    assert result_set.metric_id == "Safety pass rate"
    assert result_set.result_column == "PassRate"
    assert result_set.unit == "%"
    assert result_set.slo_target == 95.0
    assert result_set.comparison == ">="
    assert result_set.observed_value == 92.3
    assert result_set.is_breach is True
    assert result_set.row_count == 1


def test_kusto_hydration_rejects_bound_metric_when_result_column_missing(tmp_path: Path) -> None:
    query = KustoQuery(
        id="acme-safety-pass-rate",
        cluster="https://cluster",
        database="db",
        kql="SafetyPassRate | take 1",
        section="A",
        render_as="table",
        confidence="high",
        validated=True,
        metric_id="Safety pass rate",
        result_column="PassRate",
        slo_target=95.0,
        comparison=">=",
    )
    provider = KustoHydrationProvider(
        executor=lambda rendered_query: [{"SomeOtherColumn": 1}],
        query_loader=lambda program_id, programs_root: (query,),
    )
    registration = ChannelRegistration(
        channel="kusto",
        program_id="demo",
        provider_instance_id="default",
        ref_id="acme-safety-pass-rate",
        ref_kind="kusto_query",
        status=RegistrationStatus.ACTIVE,
        first_discovered_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
        last_seen_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
    )

    result = provider.hydrate(
        (registration,),
        datetime(2026, 5, 24, tzinfo=timezone.utc),
        "demo",
        KustoHydrationConfig(programs_root=tmp_path),
    )

    assert result.resources.result_sets == ()
    assert result.hydrated_ref_ids == ()
    assert result.failed_ref_ids == ((query.id, "kusto_query"),)
    assert len(result.errors) == 1
    assert result.errors[0].retryable is False
    assert "finite numeric" in result.errors[0].message


def test_kusto_hydration_unconfigured_query_leaves_semantic_fields_none(tmp_path: Path) -> None:
    query = KustoQuery(
        id="legacy-query",
        cluster="https://cluster",
        database="db",
        kql="StormEvents | take 1",
        section="A",
        render_as="table",
        confidence="high",
        validated=True,
    )
    provider = KustoHydrationProvider(
        executor=lambda rendered_query: [{"Value": 1}],
        query_loader=lambda program_id, programs_root: (query,),
    )
    registration = ChannelRegistration(
        channel="kusto",
        program_id="demo",
        provider_instance_id="default",
        ref_id="legacy-query",
        ref_kind="kusto_query",
        status=RegistrationStatus.ACTIVE,
        first_discovered_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
        last_seen_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
    )

    result = provider.hydrate(
        (registration,),
        datetime(2026, 5, 24, tzinfo=timezone.utc),
        "demo",
        KustoHydrationConfig(programs_root=tmp_path),
    )

    result_set = result.resources.result_sets[0]
    assert result_set.metric_id is None
    assert result_set.observed_value is None
    assert result_set.is_breach is None
    assert result_set.row_count == 1


@pytest.mark.parametrize(
    ("error", "expected_category", "retryable"),
    [
        (AuthError("401 unauthorized"), FailureCategory.TRANSIENT_AUTH, True),
        (QueryError("HTTP 429 too many requests"), FailureCategory.RATE_LIMIT, True),
        (QueryError("Kusto query timeout after 60s"), FailureCategory.QUERY_TIMEOUT, True),
        (QueryError("Kusto result schema is invalid"), FailureCategory.SCHEMA_DRIFT, False),
        (QueryError("403 forbidden: insufficient privileges"), FailureCategory.PERMISSION, False),
        (
            QueryError("Kusto result exceeds declared projected row admission contract"),
            FailureCategory.CONTRACT_REFUSAL,
            False,
        ),
        (
            QueryError("Kusto query completion contains errors; partial results refused"),
            FailureCategory.COMPLETION,
            False,
        ),
        (
            QueryError("Kusto result exceeds the declared row budget."),
            FailureCategory.CONTRACT_REFUSAL,
            False,
        ),
        (
            QueryError("Kusto result exceeds the declared decoded-byte budget."),
            FailureCategory.CONTRACT_REFUSAL,
            False,
        ),
        (
            QueryError("Kusto result cannot be measured against the declared decoded-byte budget."),
            FailureCategory.CONTRACT_REFUSAL,
            False,
        ),
        (QueryError("Kusto typed result is partial and cannot be admitted."), FailureCategory.COMPLETION, False),
        (
            QueryError("Kusto typed result row count does not match its admitted rows."),
            FailureCategory.CARDINALITY,
            False,
        ),
        (QueryError("Kusto query identity does not match."), FailureCategory.CONTRACT_REFUSAL, False),
        (TimeoutError("Request timed out"), FailureCategory.QUERY_TIMEOUT, True),
        (OSError("provider socket failed"), FailureCategory.NETWORK, True),
        (ConnectionError("connection reset by peer"), FailureCategory.NETWORK, True),
        (TypeError("malformed Kusto result"), FailureCategory.SCHEMA_DRIFT, False),
    ],
)
@pytest.mark.parametrize("max_concurrency", [1, 2])
def test_kusto_hydration_retains_typed_failure_category(
    tmp_path: Path,
    error: BaseException,
    expected_category: FailureCategory,
    retryable: bool,
    max_concurrency: int,
) -> None:
    query = KustoQuery(
        id="typed-failure",
        cluster="https://cluster",
        database="db",
        kql="StormEvents | take 1",
        section="A",
        render_as="table",
        confidence="high",
        workstream_ids=("ws-a",),
        validated=True,
    )

    def fail(_rendered_query):
        raise error

    provider = KustoHydrationProvider(
        executor=fail,
        query_loader=lambda _program_id, **_kwargs: (query,),
    )
    registration = ChannelRegistration(
        channel="kusto",
        program_id="demo",
        provider_instance_id="default",
        ref_id=query.id,
        ref_kind="kusto_query",
        status=RegistrationStatus.ACTIVE,
        first_discovered_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
        last_seen_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
    )

    result = provider.hydrate(
        (registration,),
        datetime(2026, 5, 24, tzinfo=timezone.utc),
        "demo",
        KustoHydrationConfig(programs_root=tmp_path, max_concurrency=max_concurrency),
    )

    assert len(result.errors) == 1
    assert result.errors[0].failure_category is expected_category
    assert result.errors[0].retryable is retryable
    assert result.resources.result_sets == ()


@pytest.mark.parametrize("error", [ValueError("invalid query render"), ConfigError("invalid query config")])
@pytest.mark.parametrize("max_concurrency", [1, 2])
def test_kusto_hydration_types_render_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error: BaseException,
    max_concurrency: int,
) -> None:
    query = KustoQuery(
        id="render-failure",
        cluster="https://cluster",
        database="db",
        kql="StormEvents | take 1",
        section="A",
        render_as="table",
        confidence="high",
        validated=True,
    )
    registration = ChannelRegistration(
        channel="kusto",
        program_id="demo",
        provider_instance_id="default",
        ref_id=query.id,
        ref_kind="kusto_query",
        status=RegistrationStatus.ACTIVE,
        first_discovered_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
        last_seen_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
    )

    def fail(_query, **_kwargs):
        raise error

    monkeypatch.setattr("src.core.kusto_hydration.render_kusto_query", fail)
    provider = KustoHydrationProvider(
        executor=lambda _rendered: pytest.fail("executor must not run after render failure"),
        query_loader=lambda *_args, **_kwargs: (query,),
    )

    result = provider.hydrate(
        (registration,),
        datetime(2026, 5, 24, tzinfo=timezone.utc),
        "demo",
        KustoHydrationConfig(programs_root=tmp_path, max_concurrency=max_concurrency),
    )

    assert result.resources.result_sets == ()
    assert result.hydrated_ref_ids == ()
    assert result.failed_ref_ids == ((query.id, "kusto_query"),)
    assert result.errors[0].failure_category is FailureCategory.CONFIG
    assert result.errors[0].retryable is False


@pytest.mark.parametrize("max_concurrency", [1, 2])
def test_kusto_hydration_types_result_processing_failures_at_hydrate_boundary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    max_concurrency: int,
) -> None:
    query = KustoQuery(
        id="result-processing-failure",
        cluster="https://cluster",
        database="db",
        kql="StormEvents | take 1",
        section="A",
        render_as="table",
        confidence="high",
        validated=True,
    )
    registration = ChannelRegistration(
        channel="kusto",
        program_id="demo",
        provider_instance_id="default",
        ref_id=query.id,
        ref_kind="kusto_query",
        status=RegistrationStatus.ACTIVE,
        first_discovered_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
        last_seen_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
    )

    def fail(*_args, **_kwargs):
        raise TypeError("malformed executor result")

    monkeypatch.setattr("src.core.kusto_hydration.kusto_metric_result_error", fail)
    provider = KustoHydrationProvider(
        executor=lambda _rendered: [{"Value": 1}],
        query_loader=lambda *_args, **_kwargs: (query,),
    )

    result = provider.hydrate(
        (registration,),
        datetime(2026, 5, 24, tzinfo=timezone.utc),
        "demo",
        KustoHydrationConfig(programs_root=tmp_path, max_concurrency=max_concurrency),
    )

    assert result.resources.result_sets == ()
    assert result.hydrated_ref_ids == ()
    assert result.failed_ref_ids == ((query.id, "kusto_query"),)
    assert result.errors[0].failure_category is FailureCategory.SCHEMA_DRIFT
    assert result.errors[0].retryable is False


@pytest.mark.parametrize("boundary", ["metric", "normalization"])
@pytest.mark.parametrize("error", [asyncio.CancelledError(), TypeError("malformed result")])
def test_kusto_hydration_types_cancelled_and_malformed_hydrate_boundaries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    boundary: str,
    error: BaseException,
) -> None:
    query = KustoQuery(
        id=f"{boundary}-failure",
        cluster="https://cluster",
        database="db",
        kql="StormEvents | take 1",
        section="A",
        render_as="table",
        confidence="high",
        validated=True,
    )
    registration = ChannelRegistration(
        channel="kusto",
        program_id="demo",
        provider_instance_id="default",
        ref_id=query.id,
        ref_kind="kusto_query",
        status=RegistrationStatus.ACTIVE,
        first_discovered_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
        last_seen_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
    )

    def fail(*_args, **_kwargs):
        raise error

    target = (
        "src.core.kusto_hydration.kusto_metric_result_error"
        if boundary == "metric"
        else "src.core.kusto_hydration._normalize_kusto_row"
    )
    monkeypatch.setattr(target, fail)
    provider = KustoHydrationProvider(
        executor=lambda _rendered: [{"Value": 1}],
        query_loader=lambda *_args, **_kwargs: (query,),
    )

    result = provider.hydrate(
        (registration,),
        datetime(2026, 5, 24, tzinfo=timezone.utc),
        "demo",
        KustoHydrationConfig(programs_root=tmp_path),
    )

    expected = (
        FailureCategory.QUERY_TIMEOUT
        if isinstance(error, asyncio.CancelledError)
        else FailureCategory.SCHEMA_DRIFT
    )
    assert result.errors[0].failure_category is expected
    assert result.errors[0].retryable is isinstance(error, asyncio.CancelledError)


@pytest.mark.parametrize("stage", ["executor", "admission"])
def test_kusto_hydration_types_async_cancellation_at_run_one_boundaries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stage: str,
) -> None:
    query = KustoQuery(
        id=f"{stage}-cancelled",
        cluster="https://cluster",
        database="db",
        kql="StormEvents | take 1",
        section="A",
        render_as="table",
        confidence="high",
        validated=True,
    )

    def cancel(*_args, **_kwargs):
        raise asyncio.CancelledError()

    provider = KustoHydrationProvider(
        executor=cancel if stage == "executor" else lambda _rendered: [{"Value": 1}],
        query_loader=lambda *_args, **_kwargs: (query,),
    )
    if stage == "admission":
        monkeypatch.setattr("src.core.kusto_hydration.admit_kusto_execution", cancel)
    registration = ChannelRegistration(
        channel="kusto",
        program_id="demo",
        provider_instance_id="default",
        ref_id=query.id,
        ref_kind="kusto_query",
        status=RegistrationStatus.ACTIVE,
        first_discovered_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
        last_seen_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
    )

    execution = provider._run_one(
        registration,
        query,
        "demo",
        KustoHydrationConfig(programs_root=tmp_path),
    )

    assert execution.failure_category is FailureCategory.QUERY_TIMEOUT
    assert execution.cancelled is True
    assert execution.retryable is True


@pytest.mark.parametrize("max_concurrency", [1, 2])
def test_kusto_hydration_types_cancelled_futures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    max_concurrency: int,
) -> None:
    query = KustoQuery(
        id="future-cancelled",
        cluster="https://cluster",
        database="db",
        kql="StormEvents | take 1",
        section="A",
        render_as="table",
        confidence="high",
        validated=True,
    )
    registration = ChannelRegistration(
        channel="kusto",
        program_id="demo",
        provider_instance_id="default",
        ref_id=query.id,
        ref_kind="kusto_query",
        status=RegistrationStatus.ACTIVE,
        first_discovered_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
        last_seen_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
    )

    class CancelledPool:
        def __init__(self, **_kwargs):
            pass

        def submit(self, *_args, **_kwargs):
            future = concurrent.futures.Future()
            future.cancel()
            return future

        def shutdown(self, **_kwargs):
            return None

    monkeypatch.setattr(concurrent.futures, "ThreadPoolExecutor", CancelledPool)
    provider = KustoHydrationProvider(
        executor=lambda _rendered: [],
        query_loader=lambda *_args, **_kwargs: (query,),
    )

    result = provider.hydrate(
        (registration,),
        datetime(2026, 5, 24, tzinfo=timezone.utc),
        "demo",
        KustoHydrationConfig(programs_root=tmp_path, max_concurrency=max_concurrency),
    )

    assert result.errors[0].failure_category is FailureCategory.QUERY_TIMEOUT
    assert result.errors[0].retryable is True


@pytest.mark.parametrize("max_concurrency", [1, 2])
def test_kusto_hydration_isolates_unexpected_query_errors_and_keeps_siblings(
    tmp_path: Path,
    max_concurrency: int,
) -> None:
    query = KustoQuery(
        id="programming-failure",
        cluster="https://cluster",
        database="db",
        kql="StormEvents | take 1",
        section="A",
        render_as="table",
        confidence="high",
        validated=True,
    )
    registration = ChannelRegistration(
        channel="kusto",
        program_id="demo",
        provider_instance_id="default",
        ref_id=query.id,
        ref_kind="kusto_query",
        status=RegistrationStatus.ACTIVE,
        first_discovered_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
        last_seen_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
    )
    good = replace(query, id="good")
    good_registration = replace(registration, ref_id=good.id)

    def execute(rendered):
        if rendered.id == query.id:
            raise KeyError("unexpected implementation defect 403 forbidden private")
        return [{"Value": 7}]

    provider = KustoHydrationProvider(
        executor=execute,
        query_loader=lambda *_args, **_kwargs: (query, good),
    )

    result = provider.hydrate(
        (registration, good_registration),
        datetime(2026, 5, 24, tzinfo=timezone.utc),
        "demo",
        KustoHydrationConfig(programs_root=tmp_path, max_concurrency=max_concurrency),
    )
    assert [item.query_id for item in result.resources.result_sets] == [good.id]
    assert result.hydrated_ref_ids == ((good.id, "kusto_query"),)
    assert result.failed_ref_ids == ((query.id, "kusto_query"),)
    assert len(result.errors) == 1
    assert result.errors[0].message == "Kusto query failed."
    assert "unexpected" not in repr(result.errors)


def test_kusto_hydration_marks_cardinality_failure(tmp_path: Path) -> None:
    query = KustoQuery(
        id="scalar-cardinality",
        cluster="https://cluster",
        database="db",
        kql="Metric | project Value",
        section="A",
        render_as="table",
        confidence="high",
        validated=True,
        expected_cardinality="scalar_required",
        result_column="Value",
    )
    provider = KustoHydrationProvider(
        executor=lambda _rendered_query: [{"Value": 1}, {"Value": 2}],
        query_loader=lambda _program_id, **_kwargs: (query,),
    )
    registration = ChannelRegistration(
        channel="kusto",
        program_id="demo",
        provider_instance_id="default",
        ref_id=query.id,
        ref_kind="kusto_query",
        status=RegistrationStatus.ACTIVE,
        first_discovered_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
        last_seen_at=datetime(2026, 5, 24, tzinfo=timezone.utc),
    )

    result = provider.hydrate(
        (registration,),
        datetime(2026, 5, 24, tzinfo=timezone.utc),
        "demo",
        KustoHydrationConfig(programs_root=tmp_path),
    )

    assert result.errors[0].failure_category is FailureCategory.CARDINALITY
    assert result.errors[0].retryable is False