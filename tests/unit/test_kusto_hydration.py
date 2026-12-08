from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.core.exceptions import AuthError, QueryError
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
    ],
)
def test_kusto_hydration_retains_typed_failure_category(
    tmp_path: Path,
    error: BaseException,
    expected_category: FailureCategory,
    retryable: bool,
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
        KustoHydrationConfig(programs_root=tmp_path),
    )

    assert len(result.errors) == 1
    assert result.errors[0].failure_category is expected_category
    assert result.errors[0].retryable is retryable
    assert result.resources.result_sets == ()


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