"""ADF-W1.6 (Section 8.5.3): bounded Kusto query concurrency.

``max_concurrency`` defaults to 1 (sequential, unchanged pre-ADF-W1.6
behavior) and is only raised once ADF-W0.6 ratifies parallelism from the
benchmark artifact. This file proves the parallel path's contract:
deterministic result ordering by registration/query_id regardless of
completion order, per-query timeout, and no cross-cancellation (one query's
failure or timeout never affects another's independent result).
"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.core.integration_types import ChannelRegistration, RegistrationStatus
from src.core.kusto_hydration import (
    KustoCancellationToken,
    KustoHydrationConfig,
    KustoHydrationProvider,
)
from src.core.models_v2 import KustoQuery

_NOW = datetime(2026, 7, 12, tzinfo=UTC)


def _query(query_id: str) -> KustoQuery:
    return KustoQuery(
        id=query_id,
        cluster="https://cluster",
        database="db",
        kql=f"{query_id} | take 1",
        section=query_id,
        render_as="table",
        confidence="high",
        validated=True,
    )


def _registration(ref_id: str) -> ChannelRegistration:
    return ChannelRegistration(
        channel="kusto",
        program_id="demo",
        provider_instance_id="default",
        ref_id=ref_id,
        ref_kind="kusto_query",
        status=RegistrationStatus.ACTIVE,
        first_discovered_at=_NOW,
        last_seen_at=_NOW,
    )


def test_default_max_concurrency_is_sequential(tmp_path: Path) -> None:
    assert KustoHydrationConfig(programs_root=tmp_path).max_concurrency == 1


def test_parallel_execution_preserves_deterministic_result_order(tmp_path: Path) -> None:
    """Queries finish out of order (fast ones first); output must still be
    ordered by the registration/query_id sequence, not completion order."""
    query_ids = ["query-a", "query-b", "query-c", "query-d"]
    queries = tuple(_query(q) for q in query_ids)
    registrations = tuple(_registration(q) for q in query_ids)

    # Deliberately inverted completion order: "query-d" finishes fastest,
    # "query-a" finishes slowest.
    delay_by_id = {"query-a": 0.3, "query-b": 0.2, "query-c": 0.1, "query-d": 0.0}

    def _executor(rendered_query: str) -> list[dict[str, object]]:
        for query_id, delay in delay_by_id.items():
            if rendered_query.id == query_id:
                time.sleep(delay)
                return [{"id": query_id}]
        return []

    provider = KustoHydrationProvider(executor=_executor, query_loader=lambda program_id, programs_root: queries)
    config = KustoHydrationConfig(programs_root=tmp_path, max_concurrency=4, per_query_timeout_seconds=5)

    result = provider.hydrate(registrations, _NOW, "demo", config)

    assert [rs.query_id for rs in result.resources.result_sets] == query_ids
    assert result.hydrated_ref_ids == tuple((q, "kusto_query") for q in query_ids)
    assert result.api_call_count == 4


def test_parallel_execution_isolates_a_failing_query_from_the_others(tmp_path: Path) -> None:
    query_ids = ["query-a", "query-b", "query-c"]
    queries = tuple(_query(q) for q in query_ids)
    registrations = tuple(_registration(q) for q in query_ids)

    def _executor(rendered_query: str) -> list[dict[str, object]]:
        if rendered_query.id == "query-b":
            raise RuntimeError("simulated Kusto query failure")
        return [{"ok": True}]

    provider = KustoHydrationProvider(executor=_executor, query_loader=lambda program_id, programs_root: queries)
    config = KustoHydrationConfig(programs_root=tmp_path, max_concurrency=3, per_query_timeout_seconds=5)

    result = provider.hydrate(registrations, _NOW, "demo", config)

    assert [rs.query_id for rs in result.resources.result_sets] == ["query-a", "query-c"]
    assert result.failed_ref_ids == (("query-b", "kusto_query"),)
    assert result.errors[0].ref_id == "query-b"
    assert result.errors[0].message == "Kusto query failed."


def test_parallel_execution_isolates_a_timed_out_query_from_the_others(tmp_path: Path) -> None:
    """The defining ADF-W1.6 safety property: one hung query degrades on its
    own budget without blocking or failing the others."""
    query_ids = ["query-fast-1", "query-hangs", "query-fast-2"]
    queries = tuple(_query(q) for q in query_ids)
    registrations = tuple(_registration(q) for q in query_ids)
    release = threading.Event()
    finished = threading.Event()

    def _executor(rendered_query: str) -> list[dict[str, object]]:
        if rendered_query.id == "query-hangs":
            try:
                release.wait(timeout=30)
                return [{"should": "never get here"}]
            finally:
                finished.set()
        return [{"ok": True}]

    provider = KustoHydrationProvider(executor=_executor, query_loader=lambda program_id, programs_root: queries)
    config = KustoHydrationConfig(programs_root=tmp_path, max_concurrency=3, per_query_timeout_seconds=1)

    try:
        started = time.monotonic()
        result = provider.hydrate(registrations, _NOW, "demo", config)
        elapsed = time.monotonic() - started

        assert elapsed < 10.0  # bounded by the 1s per-query budget, not the synthetic hang
        assert [rs.query_id for rs in result.resources.result_sets] == ["query-fast-1", "query-fast-2"]
        assert result.failed_ref_ids == (("query-hangs", "kusto_query"),)
        assert "budget" in result.errors[0].message.lower()
    finally:
        release.set()
    assert finished.wait(timeout=5)


def test_parallel_timeout_cancels_cooperative_query(tmp_path: Path) -> None:
    queries = tuple(_query(query_id) for query_id in ("query-a", "query-hangs"))
    registrations = tuple(_registration(query_id) for query_id in ("query-a", "query-hangs"))
    started = threading.Event()
    cancelled = threading.Event()

    def execute(query: KustoQuery, token: KustoCancellationToken) -> list[dict[str, object]]:
        if query.id == "query-hangs":
            started.set()
            token.wait(timeout=5)
            if token.cancelled:
                cancelled.set()
                raise TimeoutError("cooperative cancellation")
            return [{"unexpected": True}]
        return [{"ok": True}]

    provider = KustoHydrationProvider(
        executor=lambda query: [],
        cancellable_executor=execute,
        query_loader=lambda *_, **__: queries,
    )
    config = KustoHydrationConfig(
        programs_root=tmp_path,
        max_concurrency=2,
        per_query_timeout_seconds=1,
    )

    result = provider.hydrate(registrations, _NOW, "demo", config)

    assert started.is_set()
    assert cancelled.wait(timeout=5)
    assert [row.query_id for row in result.resources.result_sets] == ["query-a"]
    assert result.errors[0].ref_id == "query-hangs"
    assert "local cancellation" in result.errors[0].message.lower()


def test_sequential_timeout_isolated_and_transport_cancellation_not_claimed(
    tmp_path: Path,
) -> None:
    queries = tuple(_query(query_id) for query_id in ("query-hangs", "query-fast"))
    registrations = tuple(_registration(query_id) for query_id in ("query-hangs", "query-fast"))
    release = threading.Event()

    def execute(query: KustoQuery, token: KustoCancellationToken) -> list[dict[str, object]]:
        if query.id == "query-hangs":
            token.wait(timeout=5)
            return [{"late": True}]
        return [{"ok": True}]

    provider = KustoHydrationProvider(
        executor=lambda _: [],
        cancellable_executor=execute,
        query_loader=lambda *_, **__: queries,
    )

    started = time.monotonic()
    try:
        result = provider.hydrate(
            registrations,
            _NOW,
            "demo",
            KustoHydrationConfig(
                programs_root=tmp_path,
                max_concurrency=1,
                per_query_timeout_seconds=1,
            ),
        )
    finally:
        release.set()

    assert time.monotonic() - started < 4
    assert result.resources.result_sets == ()
    assert result.hydrated_ref_ids == ()
    assert result.failed_ref_ids == (
        ("query-hangs", "kusto_query"),
        ("query-fast", "kusto_query"),
    )
    assert "local cancellation was requested" in result.errors[0].message
    assert "provider/server transport cancellation is unclaimed" in result.errors[0].message
    assert "cancellation incomplete" in result.errors[0].message
    assert "not started after an incomplete cancellation" in result.errors[1].message


def test_uncooperative_sequential_timeout_never_starts_next_query(
    tmp_path: Path,
) -> None:
    queries = tuple(_query(query_id) for query_id in ("query-hangs", "query-must-not-run"))
    registrations = tuple(
        _registration(query_id) for query_id in ("query-hangs", "query-must-not-run")
    )
    release = threading.Event()
    second_started = threading.Event()

    def execute(query: KustoQuery) -> list[dict[str, object]]:
        if query.id == "query-hangs":
            release.wait(timeout=5)
        else:
            second_started.set()
        return [{"id": query.id}]

    provider = KustoHydrationProvider(
        executor=execute,
        query_loader=lambda *_, **__: queries,
    )

    started = time.monotonic()
    try:
        result = provider.hydrate(
            registrations,
            _NOW,
            "demo",
            KustoHydrationConfig(
                programs_root=tmp_path,
                max_concurrency=1,
                per_query_timeout_seconds=1,
            ),
        )
        assert not second_started.is_set()
        assert result.resources.result_sets == ()
        assert len(result.errors) == 2
        assert "cancellation incomplete" in result.errors[0].message
        assert "not started" in result.errors[1].message
        assert time.monotonic() - started < 4
    finally:
        release.set()


def test_pre_cancelled_token_withholds_execution(tmp_path: Path) -> None:
    query = _query("query-a")
    provider = KustoHydrationProvider(
        executor=lambda _: pytest.fail("pre-cancelled query executed"),
        query_loader=lambda *_, **__: (query,),
    )
    token = KustoCancellationToken()
    token.cancel()

    execution = provider._run_one(
        _registration("query-a"),
        query,
        "demo",
        KustoHydrationConfig(programs_root=tmp_path),
        token,
    )

    assert execution.rows is None
    assert execution.cancelled is True
    assert "locally cancelled" in execution.error
    assert execution.failure_category.value == "query_timeout"
    assert execution.retryable is True


def test_max_concurrency_bounds_simultaneous_executor_threads(tmp_path: Path) -> None:
    """max_concurrency=2 must never let more than 2 queries run at once,
    even with 5 queries submitted."""
    query_ids = [f"query-{i}" for i in range(5)]
    queries = tuple(_query(q) for q in query_ids)
    registrations = tuple(_registration(q) for q in query_ids)

    in_flight = 0
    max_observed_in_flight = 0
    lock = threading.Lock()

    def _executor(rendered_query: str) -> list[dict[str, object]]:
        nonlocal in_flight, max_observed_in_flight
        with lock:
            in_flight += 1
            max_observed_in_flight = max(max_observed_in_flight, in_flight)
        time.sleep(0.15)
        with lock:
            in_flight -= 1
        return [{"ok": True}]

    provider = KustoHydrationProvider(executor=_executor, query_loader=lambda program_id, programs_root: queries)
    config = KustoHydrationConfig(programs_root=tmp_path, max_concurrency=2, per_query_timeout_seconds=5)

    result = provider.hydrate(registrations, _NOW, "demo", config)

    assert max_observed_in_flight <= 2
    assert result.api_call_count == 5


def test_sequential_mode_never_runs_more_than_one_query_at_once(tmp_path: Path) -> None:
    query_ids = ["query-a", "query-b", "query-c"]
    queries = tuple(_query(q) for q in query_ids)
    registrations = tuple(_registration(q) for q in query_ids)

    in_flight = 0
    max_observed_in_flight = 0
    lock = threading.Lock()

    def _executor(rendered_query: str) -> list[dict[str, object]]:
        nonlocal in_flight, max_observed_in_flight
        with lock:
            in_flight += 1
            max_observed_in_flight = max(max_observed_in_flight, in_flight)
        time.sleep(0.02)
        with lock:
            in_flight -= 1
        return [{"ok": True}]

    provider = KustoHydrationProvider(executor=_executor, query_loader=lambda program_id, programs_root: queries)
    config = KustoHydrationConfig(programs_root=tmp_path)  # max_concurrency=1 default

    result = provider.hydrate(registrations, _NOW, "demo", config)

    assert max_observed_in_flight == 1
    assert [rs.query_id for rs in result.resources.result_sets] == query_ids
