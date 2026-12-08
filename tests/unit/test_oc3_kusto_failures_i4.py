from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import time

import pytest

from src.core.exceptions import AuthError, QueryError
from src.core.failure_taxonomy import FailureCategory
from src.core.integration_types import ChannelRegistration, HydrationMode, RegistrationStatus
from src.core.kusto_hydration import KustoHydrationConfig, KustoHydrationProvider
from src.core.models_v2 import KustoQuery


def _query(query_id: str, *, expected_cardinality: str | None = None) -> KustoQuery:
    return KustoQuery(
        id=query_id,
        cluster="https://cluster.example.test",
        database="synthetic",
        kql="Synthetic | take 1",
        section="A",
        render_as="table",
        confidence="high",
        workstream_ids=("ws-a",),
        validated=True,
        expected_cardinality=expected_cardinality,
        metric_id="metric-a" if expected_cardinality else None,
        result_column="Value" if expected_cardinality else None,
    )


def _reg(ref_id: str) -> ChannelRegistration:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    return ChannelRegistration(
        channel="kusto",
        program_id="acme",
        provider_instance_id="default",
        ref_id=ref_id,
        ref_kind="kusto_query",
        status=RegistrationStatus.ACTIVE,
        first_discovered_at=now,
        last_seen_at=now,
        workstream_ids=("ws-a",),
    )


@pytest.mark.parametrize(
    ("error_factory", "expected_category"),
    [
        (lambda: AuthError("401 unauthorized token expired"), FailureCategory.TRANSIENT_AUTH),
        (lambda: QueryError("429 rate limit throttled"), FailureCategory.RATE_LIMIT),
        (lambda: RuntimeError("connection reset by peer"), FailureCategory.NETWORK),
        (lambda: QueryError("query timeout exceeded"), FailureCategory.QUERY_TIMEOUT),
        (lambda: AuthError("403 forbidden insufficient privileges"), FailureCategory.PERMISSION),
        (lambda: QueryError("unknown column MissingCol"), FailureCategory.SCHEMA_DRIFT),
    ],
)
def test_kusto_hydration_classifies_provider_failures_with_typed_failure_category(
    tmp_path: Path,
    error_factory,
    expected_category: FailureCategory,
) -> None:
    failing_query = _query("q-fail")
    healthy_query = _query("q-ok")

    def _exec(rendered_query: KustoQuery):
        if rendered_query.id == "q-fail":
            raise error_factory()
        return [{"Value": 42}]

    provider = KustoHydrationProvider(
        executor=_exec,
        query_loader=lambda _pid, programs_root: (failing_query, healthy_query),
    )
    result = provider.hydrate(
        (_reg("q-fail"), _reg("q-ok")),
        datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc),
        "acme",
        KustoHydrationConfig(programs_root=tmp_path),
        mode=HydrationMode.FULL,
    )

    assert result.failed_ref_ids == (("q-fail", "kusto_query"),)
    assert result.hydrated_ref_ids == (("q-ok", "kusto_query"),)
    assert [rs.query_id for rs in result.resources.result_sets] == ["q-ok"]
    assert len(result.errors) == 1
    assert result.errors[0].failure_category == expected_category


def test_kusto_hydration_classifies_local_timeout_cardinality_and_missing_query_failures(
    tmp_path: Path,
) -> None:
    timeout_query = _query("q-timeout")
    cardinality_query = _query("q-cardinality", expected_cardinality="scalar_required")

    def _exec(rendered_query: KustoQuery):
        if rendered_query.id == "q-timeout":
            time.sleep(0.25)
            return [{"Value": 1}]
        return [{"Value": 1}, {"Value": 2}]

    provider = KustoHydrationProvider(
        executor=_exec,
        query_loader=lambda _pid, programs_root: (timeout_query, cardinality_query),
    )
    result = provider.hydrate(
        (_reg("q-missing"), _reg("q-timeout"), _reg("q-cardinality")),
        datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc),
        "acme",
        KustoHydrationConfig(programs_root=tmp_path, per_query_timeout_seconds=0.05),
    )

    assert result.resources.result_sets == ()
    errors_by_ref = {err.ref_id: err for err in result.errors}
    assert set(errors_by_ref) == {"q-missing", "q-timeout", "q-cardinality"}
    assert isinstance(errors_by_ref["q-missing"].failure_category, FailureCategory)
    assert errors_by_ref["q-timeout"].failure_category == FailureCategory.QUERY_TIMEOUT
    assert isinstance(errors_by_ref["q-cardinality"].failure_category, FailureCategory)
