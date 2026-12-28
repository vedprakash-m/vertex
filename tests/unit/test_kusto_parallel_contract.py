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
import concurrent.futures
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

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


def test_overlapping_deadlines_and_queued_query(tmp_path: Path) -> None:
    queries = tuple(_query(q) for q in ("first", "second", "queued"))
    registrations = tuple(_registration(q.id) for q in queries)
    release = threading.Event()
    started = set()
    lock = threading.Lock()

    def execute(query: KustoQuery) -> list[dict[str, object]]:
        with lock:
            started.add(query.id)
        if query.id != "queued":
            release.wait(5)
        return [{"id": query.id}]

    provider = KustoHydrationProvider(executor=execute, query_loader=lambda *_, **__: queries)
    try:
        start = time.monotonic()
        result = provider.hydrate(registrations, _NOW, "demo", KustoHydrationConfig(
            programs_root=tmp_path, max_concurrency=2, per_query_timeout_seconds=1))
        elapsed = time.monotonic() - start
    finally:
        release.set()
    assert elapsed < 1.8
    assert started == {"first", "second"}
    assert result.failed_ref_ids == tuple((q, "kusto_query") for q in ("first", "second", "queued"))
    assert "not started" in result.errors[2].message
    assert result.errors[2].failure_category.value == "query_timeout"
    assert result.errors[2].retryable is False
    assert result.errors[2].outcome == "not_started"


def test_completed_late_result_is_rejected(tmp_path: Path, monkeypatch) -> None:
    import src.core.kusto_hydration as module
    queries = tuple(_query(q) for q in ("first", "second", "fast"))
    registrations = tuple(_registration(q.id) for q in queries)
    release = threading.Event()
    started = {query.id: threading.Event() for query in queries}
    fast_finished = threading.Event()
    clock = [0.0]
    monkeypatch.setattr(module, "monotonic_time", SimpleNamespace(monotonic=lambda: clock[0]))

    class Pool(concurrent.futures.ThreadPoolExecutor):
        def submit(self, fn, registration, query, *args):
            future = super().submit(fn, registration, query, *args)
            if query.id == "fast":
                future.add_done_callback(lambda _: fast_finished.set())
            return future

    monkeypatch.setattr(module.concurrent.futures, "ThreadPoolExecutor", Pool)

    def execute(query: KustoQuery) -> list[dict[str, object]]:
        started[query.id].set()
        if query.id != "fast":
            assert release.wait(5)
        return [{"id": query.id}]

    provider = KustoHydrationProvider(executor=execute, query_loader=lambda *_, **__: queries)
    outcome = []
    thread = threading.Thread(target=lambda: outcome.append(provider.hydrate(
        registrations, _NOW, "demo", KustoHydrationConfig(
            programs_root=tmp_path, max_concurrency=3, per_query_timeout_seconds=1))))
    thread.start()
    assert all(event.wait(5) for event in started.values())
    assert fast_finished.wait(5)
    clock[0] = 1.1
    release.set()
    thread.join(5)
    result = outcome[0]
    assert result.hydrated_ref_ids == (("fast", "kusto_query"),)
    assert result.failed_ref_ids == (("first", "kusto_query"), ("second", "kusto_query"))


def test_queued_query_that_starts_after_its_deadline_is_not_executed(tmp_path: Path, monkeypatch) -> None:
    import src.core.kusto_hydration as module
    queries = tuple(_query(q) for q in ("first", "second", "queued"))
    registrations = tuple(_registration(q.id) for q in queries)
    started = {query.id: threading.Event() for query in queries}
    release = threading.Event()
    queued_submitted = threading.Event()
    cancelled = {query.id: threading.Event() for query in queries}
    clock = [0.0]
    monkeypatch.setattr(module, "monotonic_time", SimpleNamespace(monotonic=lambda: clock[0]))

    class Pool(concurrent.futures.ThreadPoolExecutor):
        def submit(self, fn, registration, query, *args):
            future = super().submit(fn, registration, query, *args)
            if query.id == "queued":
                queued_submitted.set()
            return future

    monkeypatch.setattr(module.concurrent.futures, "ThreadPoolExecutor", Pool)

    def execute(query: KustoQuery, token: KustoCancellationToken) -> list[dict[str, object]]:
        started[query.id].set()
        if query.id != "queued":
            token.wait(5)
            cancelled[query.id].set()
            assert release.wait(5)
        return [{"id": query.id}]

    provider = KustoHydrationProvider(executor=lambda _: [], cancellable_executor=execute,
                                      query_loader=lambda *_, **__: queries)
    outcome = []
    thread = threading.Thread(target=lambda: outcome.append(provider.hydrate(
        registrations, _NOW, "demo", KustoHydrationConfig(
            programs_root=tmp_path, max_concurrency=2, per_query_timeout_seconds=1))))
    thread.start()
    assert started["first"].wait(5) and started["second"].wait(5)
    assert queued_submitted.wait(5)
    clock[0] = 1.1
    assert cancelled["first"].wait(5) and cancelled["second"].wait(5)
    release.set()
    thread.join(5)
    result = outcome[0]
    assert not started["queued"].is_set()
    assert result.failed_ref_ids[-1] == ("queued", "kusto_query")
    assert result.errors[-1].outcome == "not_started"


def test_in_time_result_survives_blocked_worker_notification(tmp_path: Path, monkeypatch) -> None:
    import src.core.kusto_hydration as module
    query = _query("race")
    notifying = threading.Event()
    allow_notification = threading.Event()
    notified = threading.Event()
    main_thread = threading.current_thread()
    real_condition = threading.Condition

    def now() -> float:
        if threading.current_thread() is main_thread:
            return 1.3 if notifying.is_set() else 0.0
        return 0.2

    class Condition(real_condition):
        worker_entries = 0

        def __enter__(self):
            if threading.current_thread() is main_thread:
                assert notifying.wait(5)
            else:
                self.worker_entries += 1
                if self.worker_entries == 2:
                    notifying.set()
                    assert allow_notification.wait(5)
            return super().__enter__()

        def notify_all(self):
            super().notify_all()
            if self.worker_entries == 2:
                notified.set()

    monkeypatch.setattr(module, "monotonic_time", SimpleNamespace(monotonic=now))
    monkeypatch.setattr(module, "threading", SimpleNamespace(Condition=Condition, Event=threading.Event))
    provider = KustoHydrationProvider(executor=lambda _: [{"id": query.id}],
                                      query_loader=lambda *_, **__: (query,))
    try:
        result = provider.hydrate((_registration(query.id),), _NOW, "demo", KustoHydrationConfig(
            programs_root=tmp_path, max_concurrency=2, per_query_timeout_seconds=1))
    finally:
        allow_notification.set()
        assert notified.wait(5)
    assert result.hydrated_ref_ids == (("race", "kusto_query"),)


@pytest.mark.parametrize("late", [False, True])
def test_completed_unexpected_exception_obeys_deadline(tmp_path: Path, monkeypatch, late: bool) -> None:
    import src.core.kusto_hydration as module
    query = _query("race")
    clock = [0.0]
    real_pool = concurrent.futures.ThreadPoolExecutor
    finished = threading.Event()

    class Pool(real_pool):
        def submit(self, *args, **kwargs):
            future = super().submit(*args, **kwargs)
            future.add_done_callback(lambda _: finished.set())
            assert finished.wait(5)
            return future

    def execute(_: KustoQuery) -> list[dict[str, object]]:
        clock[0] = 1.1 if late else 0.9
        raise AssertionError("unexpected worker error")

    monkeypatch.setattr(module.concurrent.futures, "ThreadPoolExecutor", Pool)
    monkeypatch.setattr(module, "monotonic_time", SimpleNamespace(monotonic=lambda: clock[0]))
    provider = KustoHydrationProvider(executor=execute, query_loader=lambda *_, **__: (query,))
    config = KustoHydrationConfig(
        programs_root=tmp_path, max_concurrency=2, per_query_timeout_seconds=1,
    )
    if late:
        result = provider.hydrate((_registration(query.id),), _NOW, "demo", config)
        assert result.failed_ref_ids == (("race", "kusto_query"),)
        assert "worker finished after its deadline" in result.errors[0].message
    else:
        result = provider.hydrate((_registration(query.id),), _NOW, "demo", config)
        assert result.failed_ref_ids == (("race", "kusto_query"),)
        assert result.errors[0].message == "Kusto query failed."
        assert "unexpected worker error" not in repr(result.errors)


def test_deadlines_watched_independently_of_registration_order(tmp_path: Path, monkeypatch) -> None:
    import src.core.kusto_hydration as module
    queries = tuple(_query(q) for q in ("first", "second"))
    registrations = tuple(_registration(q.id) for q in queries)
    first_start = threading.Event()
    first_started = threading.Event()
    second_started = threading.Event()
    second_cancelled = threading.Event()
    release_first = threading.Event()
    clock = [0.0]
    monkeypatch.setattr(module, "monotonic_time", SimpleNamespace(monotonic=lambda: clock[0]))
    real_pool = concurrent.futures.ThreadPoolExecutor

    class Pool(real_pool):
        def submit(self, fn, registration, query, *args, **kwargs):
            if query.id == "first":
                def delayed():
                    assert first_start.wait(5)
                    return fn(registration, query, *args, **kwargs)
                return super().submit(delayed)
            return super().submit(fn, registration, query, *args, **kwargs)

    monkeypatch.setattr(module.concurrent.futures, "ThreadPoolExecutor", Pool)
    def execute(query: KustoQuery, token: KustoCancellationToken) -> list[dict[str, object]]:
        if query.id == "second":
            second_started.set()
            token.wait(5)
            second_cancelled.set()
        else:
            first_started.set()
            assert release_first.wait(5)
        return [{"id": query.id}]
    provider = KustoHydrationProvider(executor=lambda _: [], cancellable_executor=execute,
                                      query_loader=lambda *_, **__: queries)
    outcome = []
    thread = threading.Thread(target=lambda: outcome.append(provider.hydrate(
        registrations, _NOW, "demo", KustoHydrationConfig(
            programs_root=tmp_path, max_concurrency=2, per_query_timeout_seconds=1))))
    thread.start()
    assert second_started.wait(5)
    clock[0] = .5
    first_start.set()
    assert first_started.wait(5)
    clock[0] = 1.1
    assert second_cancelled.wait(5)
    release_first.set()
    thread.join(5)
    assert not thread.is_alive()
    assert outcome[0].failed_ref_ids == (("second", "kusto_query"),)
    assert outcome[0].hydrated_ref_ids == (("first", "kusto_query"),)
