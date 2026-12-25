"""Zone-C WorkIQ per-thread retrieval; orchestration and persistence stay outside."""
from __future__ import annotations

import inspect
import json
from contextlib import contextmanager, nullcontext
from contextvars import copy_context
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from math import ceil
from pathlib import Path
from queue import Empty, Queue
import threading
from time import monotonic
from typing import TYPE_CHECKING, Any, Callable, Iterator

from src.core.models import Enrichment
from src.core.workiq_freshness import (
    load_workiq_freshness_cache,
    workiq_thread_freshness_hash,
    write_workiq_freshness_cache,
)
from src.m365.workiq_ask_support import (
    DiscoveryRequest,
    _is_native_workiq_identity,
    _normalize_discovery_identity,
    _parse_iso_datetime,
    build_structured_discovery_question,
    validate_structured_discovery_payload_with_diagnostics,
)

if TYPE_CHECKING:
    from src.core.models_v2 import WorkIQRetrievalConfig

_CALL_NOT_ATTEMPTED = object()
WORKIQ_RETRIEVAL_RESERVE_SECONDS = 30


def workiq_access_available(capabilities: Any, *, allow_cli: bool = False) -> bool:
    if allow_cli:
        return bool(getattr(capabilities, "has_workiq", False) or getattr(capabilities, "has_workiq_cli", False))
    return bool(getattr(capabilities, "available", False) and getattr(capabilities, "has_workiq", False))


@dataclass(slots=True)
class _QueryScope:
    name: str
    deadline: float
    call_limit: int | None = None


@dataclass(frozen=True, slots=True)
class WorkIQRetrievalResult:
    enrichments: tuple[Enrichment, ...]
    enumeration_count: int
    calls_made: int
    skipped_unchanged: int
    rejected_identity_count: int = 0
    rejected_source_time_count: int = 0
    response_usable: bool = True
    rejected_invalid_record_count: int = 0
    budget_exhausted: bool = False
    retained_unknown_source_time_count: int = 0
    incomplete_queries: tuple[str, ...] = ()


@dataclass(slots=True)
class WorkIQRunBudget:
    """One mutable call and wall-clock ceiling shared across WorkIQ threads."""

    max_calls: int
    max_wall_clock_seconds: int
    calls_made: int = 0
    started_at: float | None = None
    clock: Callable[[], float] | None = None
    minimum_query_seconds: float = 15
    retrieval_reserve_seconds: float = 0
    pending_queries: dict[str, None] = field(default_factory=dict, init=False)
    incomplete_queries: dict[str, str] = field(default_factory=dict, init=False)
    _scope: ContextVar[_QueryScope | None] = field(init=False)
    _steps: ContextVar[tuple[_QueryScope, ...]] = field(init=False)
    _lock: Any = field(default_factory=threading.RLock, init=False)
    _last_observed_at: float | None = field(default=None, init=False)
    _discovery_minimum: float | None = field(default=None, init=False)

    @property
    def _active_query(self) -> str | None:
        scope = self._scope.get()
        return scope.name if scope is not None else None

    @property
    def _query_deadline(self) -> float | None:
        scope = self._scope.get()
        return scope.deadline if scope is not None else None

    def __post_init__(self) -> None:
        if (
            not isinstance(self.max_calls, int)
            or isinstance(self.max_calls, bool)
            or self.max_calls < 1
            or not isinstance(self.max_wall_clock_seconds, int)
            or isinstance(self.max_wall_clock_seconds, bool)
            or self.max_wall_clock_seconds < 1
        ):
            raise ValueError("Invalid WorkIQ per-run retrieval budget")
        if self.clock is None:
            self.clock = monotonic
        if self.started_at is None:
            self.started_at = self.clock()
        self._last_observed_at = self.started_at
        self._scope = ContextVar("workiq_query_scope", default=None)
        self._steps = ContextVar("workiq_step_scope", default=())

    @classmethod
    def from_retrieval_config(
        cls,
        config: "WorkIQRetrievalConfig | None",
        *,
        started_at: float | None = None,
        wall_clock_override: int | None = None,
        clock: Callable[[], float] | None = None,
        retrieval_reserve_seconds: float = 0,
    ) -> "WorkIQRunBudget":
        """Build the shared call/wall-clock budget from one program policy."""
        max_calls = getattr(config, "max_calls_per_cycle", 40)
        max_wall_clock_seconds = (
            getattr(config, "max_wall_clock_seconds", 600)
        )
        if wall_clock_override is not None:
            max_wall_clock_seconds = min(
                max_wall_clock_seconds,
                wall_clock_override,
            )
        if started_at is None:
            return cls(max_calls, max_wall_clock_seconds, clock=clock, retrieval_reserve_seconds=retrieval_reserve_seconds)
        return cls(
            max_calls,
            max_wall_clock_seconds,
            started_at=started_at,
            clock=clock,
            retrieval_reserve_seconds=retrieval_reserve_seconds,
        )

    def remaining_seconds(self) -> float:
        assert self.started_at is not None
        assert self.clock is not None
        self._last_observed_at = self.clock()
        return self.max_wall_clock_seconds - (self._last_observed_at - self.started_at)

    def retrieval_remaining(self) -> float:
        return max(0.0, self.remaining_seconds() - self.retrieval_reserve_seconds)

    # Results received before retrieval cutoff may save during the 30s reserve, up to the stage deadline;
    # a result arriving after cutoff is dropped, and nothing is saved after the stage deadline.
    def stage_expired(self) -> bool:
        return self.remaining_seconds() < 0

    def retrieval_cutoff(self) -> float:
        assert self.started_at is not None
        return self.started_at + self.max_wall_clock_seconds - self.retrieval_reserve_seconds

    def step_deadline(self, name: str) -> float | None:
        return next((step.deadline for step in reversed(self._steps.get()) if step.name == name), None)

    def absolute_deadline(self) -> float:
        assert self.started_at is not None
        deadlines = [self.started_at + self.max_wall_clock_seconds - self.retrieval_reserve_seconds]
        if self._steps.get():
            deadlines.append(self._steps.get()[-1].deadline)
        if self._query_deadline is not None:
            deadlines.append(self._query_deadline)
        return min(deadlines)

    def past_deadline(self) -> bool:
        assert self.clock is not None
        self._last_observed_at = self.clock()
        if self._last_observed_at < self.absolute_deadline():
            return False
        if self._active_query is not None:
            self.mark_incomplete(self._active_query, "cut_off")
        return True

    def step_remaining(self) -> float:
        assert self.clock is not None
        remaining = self.retrieval_remaining()
        if self._steps.get():
            remaining = min(remaining, max(0.0, self._steps.get()[-1].deadline - self.clock()))
        return remaining

    @contextmanager
    def step_scope(self, name: str, *, half: bool = False) -> Iterator[None]:
        assert self.clock is not None
        now = self.clock()
        remaining = self.retrieval_remaining()
        parent = self._steps.get()
        if parent:
            remaining = max(0.0, min(remaining, parent[-1].deadline - now))
        deadline = now + (remaining / 2 if half else remaining)
        remaining_calls = max(0, self.max_calls - self.calls_made)
        if parent and parent[-1].call_limit is not None:
            remaining_calls = max(0, min(remaining_calls, parent[-1].call_limit - self.calls_made))
        call_limit = self.calls_made + (remaining_calls // 2 if half else remaining_calls)
        token = self._steps.set((*parent, _QueryScope(name, deadline, call_limit)))
        try:
            yield
        finally:
            self._steps.reset(token)

    def step_exhausted(self) -> bool:
        assert self.clock is not None
        return self.stop_reason() is not None

    def stop_reason(self) -> str | None:
        assert self.clock is not None
        steps = self._steps.get()
        call_limit = steps[-1].call_limit if steps else None
        if self.calls_made >= self.max_calls or (call_limit is not None and self.calls_made >= call_limit):
            return "call_limit"
        if self.retrieval_remaining() <= 0 or bool(
            steps and self.clock() > steps[-1].deadline
        ):
            return "time_limit"
        if self._active_query and self._active_query.startswith("discovery:") and self._discovery_minimum is not None:
            if self.step_remaining() < self._discovery_minimum:
                return "time_limit"
        return None

    def discovery_admitted(self, minimum_seconds: float) -> bool:
        self._discovery_minimum = minimum_seconds
        return self.stop_reason() is None and self.step_remaining() >= minimum_seconds

    def register_queries(self, names: tuple[str, ...]) -> None:
        with self._lock:
            for name in names:
                if name not in self.pending_queries and name not in self.incomplete_queries:
                    self.pending_queries[name] = None

    @contextmanager
    def query_scope(self, name: str) -> Iterator[None]:
        if self._active_query is not None:
            yield
            return
        self.start_query(name)
        try:
            yield
        finally:
            self.finish_query()

    def start_query(self, name: str) -> None:
        if self._active_query is not None:
            return
        with self._lock:
            self.register_queries((name,))
            assert self.started_at is not None
            assert self.clock is not None
            self._last_observed_at = self.clock()
            remaining = max(0.0, self.max_wall_clock_seconds - (self._last_observed_at - self.started_at)
                            - self.retrieval_reserve_seconds)
            pending = len(self.pending_queries) - int(name in self.pending_queries)
            reserve = 0 if name.startswith("discovery:") else min(
                remaining - remaining / (pending + 1),
                self.minimum_query_seconds * max(0, pending),
            )
            self._scope.set(_QueryScope(name, self._last_observed_at + remaining - reserve))

    def finish_query(self) -> None:
        if self._active_query is not None:
            with self._lock:
                self.pending_queries.pop(self._active_query, None)
            self._scope.set(None)

    def mark_incomplete(self, name: str, reason: str) -> None:
        with self._lock:
            self.register_queries((name,))
            self.incomplete_queries[name] = reason
            self.pending_queries.pop(name, None)

    def mark_pending_incomplete(self) -> None:
        for name in tuple(self.pending_queries):
            self.mark_incomplete(name, "not_started")

    def reserve_call(self) -> float | None:
        with self._lock:
            remaining = self.retrieval_remaining()
            steps = self._steps.get()
            call_limit = steps[-1].call_limit if steps else None
            if call_limit is not None:
                if self.calls_made >= call_limit:
                    if self._active_query is not None:
                        self.mark_incomplete(self._active_query, "not_started")
                    return None
            if self._steps.get():
                assert self._last_observed_at is not None
                remaining = min(remaining, max(0.0, self._steps.get()[-1].deadline - self._last_observed_at))
            if self._query_deadline is not None and remaining > 0:
                assert self._last_observed_at is not None
                if self._last_observed_at >= self._query_deadline:
                    if self._active_query is not None:
                        self.mark_incomplete(self._active_query, "cut_off")
                    return None
            if self.calls_made >= self.max_calls:
                if self._active_query is not None:
                    self.mark_incomplete(self._active_query, "not_started")
                return None
            if remaining <= 0:
                if self._active_query is not None:
                    self.mark_incomplete(self._active_query, "not_started")
                return None
            if self._query_deadline is not None:
                assert self._last_observed_at is not None
                remaining = min(remaining, max(0.0, self._query_deadline - self._last_observed_at))
            self.calls_made += 1
            return remaining

    def late(self, deadline: float) -> bool:
        assert self.clock is not None
        return self.clock() > deadline or self.retrieval_remaining() <= 0

    def query_deadline_reached(self) -> bool:
        assert self.clock is not None
        if self._query_deadline is None:
            return False
        self._last_observed_at = self.clock()
        return self._last_observed_at >= self._query_deadline

    def note_result(self, result: Any) -> Any:
        if result is None and self._active_query is not None and self.query_deadline_reached():
            self.mark_incomplete(self._active_query, "cut_off")
        return result

    def note_provider_error(self, error: str | None) -> None:
        if error and self._active_query is not None:
            lowered = error.casefold()
            if any(word in lowered for word in ("timed out", "timeout", "deadline", "budget exhausted")):
                self.mark_incomplete(self._active_query, "cut_off")


@dataclass(slots=True)
class DeadlineBoundWorkIQBridge:
    """Delegate every WorkIQ transport through one run-wide budget."""

    delegate: Any
    budget: WorkIQRunBudget
    max_call_timeout_seconds: int = 120
    deadline_error: str | None = None
    last_workiq_payload: Any = field(default=None, init=False)
    last_workiq_received_at: float | None = field(default=None, init=False)
    last_workiq_late_response_usable: bool | None = field(default=None, init=False)
    direct_session: Any = field(default=None, init=False)
    _query_errors: ContextVar[dict[str | None, str] | None] = field(init=False)

    def __post_init__(self) -> None:
        self._query_errors = ContextVar("workiq_query_errors", default=None)

    def _clear_query_error(self) -> None:
        errors = dict(self._query_errors.get() or {})
        errors.pop(self.budget._active_query, None)
        self._query_errors.set(errors)

    def _set_query_error(self, error: str) -> None:
        errors = dict(self._query_errors.get() or {})
        errors[self.budget._active_query] = error
        self._query_errors.set(errors)

    def begin_workiq_transport_scope(self) -> None:
        self.last_workiq_payload = None
        self.last_workiq_received_at = None
        self.last_workiq_late_response_usable = None
        begin = getattr(self.delegate, "begin_workiq_transport_scope", None)
        if callable(begin):
            begin()

    @property
    def exhausted(self) -> bool:
        return (
            self.deadline_error is not None
            or self.budget.retrieval_remaining() <= 0
        )

    @staticmethod
    def _accepts_float_timeout(transport: Callable[..., Any]) -> bool:
        try:
            parameter = inspect.signature(transport).parameters.get(
                "timeout_seconds"
            )
        except (TypeError, ValueError):
            return False
        if parameter is None:
            return False
        annotation = parameter.annotation
        if annotation is float:
            return True
        if isinstance(annotation, str):
            return "float" in annotation
        return False

    @classmethod
    def _bounded_timeout(
        cls,
        remaining: float,
        cap: float,
        transport: Callable[..., Any],
    ) -> int | float:
        timeout = min(float(cap), remaining)
        if cls._accepts_float_timeout(transport):
            return timeout
        return max(1, int(ceil(timeout)))

    def _reserve_timeout(
        self,
        requested: float | None,
        transport: Callable[..., Any],
    ) -> int | float | None:
        self._clear_query_error()
        remaining = self.budget.reserve_call()
        if remaining is None:
            if self.budget._active_query is None or self.budget.incomplete_queries.get(
                self.budget._active_query
            ) != "cut_off":
                self.deadline_error = (
                    "WorkIQ phase deadline or call budget exhausted before transport."
                )
            else:
                self._set_query_error("WorkIQ query deadline exhausted before transport.")
            return None
        cap = (
            self.max_call_timeout_seconds
            if requested is None or requested <= 0
            else requested
        )
        return self._bounded_timeout(remaining, float(cap), transport)

    def _transport(self, action: Callable[[], Any], timeout: int | float) -> Any:
        if self.budget.retrieval_reserve_seconds <= 0:
            return action()
        outcome: Queue[tuple[bool, Any]] = Queue()

        def run() -> None:
            try:
                outcome.put((True, action()))
            except Exception as error:
                outcome.put((False, error))

        context = copy_context()
        threading.Thread(target=lambda: context.run(run), daemon=True).start()
        try:
            succeeded, value = outcome.get(timeout=max(0.0, timeout))
        except Empty:
            self.deadline_error = "WorkIQ phase deadline or call budget exhausted before transport."
            return None
        if not succeeded:
            raise value
        return value

    @staticmethod
    def _supports_deadline(transport: Callable[..., Any]) -> bool:
        try:
            return "deadline" in inspect.signature(transport).parameters
        except (TypeError, ValueError):
            return False

    @staticmethod
    def _structured_response_usable(payload: Any) -> bool:
        if not isinstance(payload, dict):
            return False
        from src.m365.workiq_ask_support import coerce_workiq_json_payload
        decoded = coerce_workiq_json_payload(payload, root_key="emails")
        return isinstance(decoded, dict) and isinstance(decoded.get("emails"), list)

    def probe(self) -> Any:
        remaining = self.budget.step_remaining()
        assert self.budget.clock is not None
        remaining = min(remaining, max(0.0, self.budget.absolute_deadline() - self.budget.clock()))
        if remaining <= 0:
            self.deadline_error = (
                "WorkIQ phase deadline or call budget exhausted before transport."
            )
            from src.m365.agency_bridge import AgencyCapabilities

            return AgencyCapabilities()
        probe = self.delegate.probe
        timeout = self._bounded_timeout(
            remaining,
            self.max_call_timeout_seconds,
            probe,
        )
        try:
            parameters = tuple(inspect.signature(probe).parameters.values())
        except (TypeError, ValueError):
            parameters = ()
        accepts_timeout = any(
            parameter.name == "timeout_seconds"
            or parameter.kind is inspect.Parameter.VAR_KEYWORD
            for parameter in parameters
        )
        if accepts_timeout:
            try:
                if self._supports_deadline(probe):
                    return probe(timeout_seconds=timeout, deadline=self.budget.absolute_deadline())
                return probe(timeout_seconds=timeout)
            except TypeError:
                self.deadline_error = (
                    "WorkIQ capability probe failed while enforcing its deadline."
                )
                from src.m365.agency_bridge import AgencyCapabilities

                return AgencyCapabilities()

        outcome: Queue[tuple[bool, Any]] = Queue()

        def _run_legacy_probe() -> None:
            try:
                outcome.put((True, probe()))
            except Exception as exc:
                outcome.put((False, exc))

        threading.Thread(target=_run_legacy_probe, daemon=True).start()
        try:
            succeeded, value = outcome.get(timeout=max(0.0, remaining))
        except Empty:
            self.deadline_error = (
                "WorkIQ capability probe exceeded the phase deadline."
            )
            from src.m365.agency_bridge import AgencyCapabilities

            return AgencyCapabilities()
        if not succeeded:
            raise value
        return value

    def ask_workiq(
        self,
        question: str,
        *,
        timeout_seconds: float | None = None,
        **kwargs: Any,
    ) -> Any:
        self.last_workiq_payload = None
        self.last_workiq_received_at = None
        self.last_workiq_late_response_usable = None
        timeout = self._reserve_timeout(
            timeout_seconds,
            self.delegate.ask_workiq,
        )
        if timeout is None:
            return None
        assert self.budget.clock is not None
        deadline = self.budget.clock() + timeout
        try:
            if self._supports_deadline(self.delegate.ask_workiq):
                result = self.delegate.ask_workiq(question, timeout_seconds=timeout,
                    deadline=self.budget.absolute_deadline(), **kwargs)
            else:
                result = self._transport(lambda: self.delegate.ask_workiq(
                    question, timeout_seconds=timeout, **kwargs), timeout)
        except TypeError:
            if self._supports_deadline(self.delegate.ask_workiq):
                result = self.delegate.ask_workiq(question, timeout_seconds=timeout,
                    deadline=self.budget.absolute_deadline())
            else:
                result = self._transport(lambda: self.delegate.ask_workiq(
                    question, timeout_seconds=timeout), timeout)
        if self.budget.late(deadline):
            self.last_workiq_late_response_usable = self._structured_response_usable(result)
            if self.budget.retrieval_remaining() <= 0:
                self.deadline_error = "WorkIQ phase deadline or call budget exhausted before transport."
            else:
                self._set_query_error("WorkIQ query deadline exhausted before transport.")
            return None
        self.last_workiq_payload = result
        if result is not None:
            self.last_workiq_received_at = self.budget.clock()
        return self.budget.note_result(result)

    def invoke_mcp_tool(
        self,
        server: str,
        tool: str,
        args: dict[str, Any],
        *,
        timeout_seconds: float | None = None,
    ) -> Any:
        self.last_workiq_payload = None
        self.last_workiq_received_at = None
        self.last_workiq_late_response_usable = None
        circuit_open = getattr(
            self.delegate,
            "workiq_mcp_circuit_open",
            None,
        )
        if (
            server.strip().lower() in {
                "workiq",
                "msft-workiq",
                "artha-work-msft",
            }
            and callable(circuit_open)
            and circuit_open()
        ):
            return None
        timeout = self._reserve_timeout(
            timeout_seconds,
            self.delegate.invoke_mcp_tool,
        )
        if timeout is None:
            return None
        assert self.budget.clock is not None
        deadline = self.budget.clock() + timeout
        if self._supports_deadline(self.delegate.invoke_mcp_tool):
            result = self.delegate.invoke_mcp_tool(server, tool, args, timeout_seconds=timeout,
                deadline=self.budget.absolute_deadline())
        else:
            result = self._transport(lambda: self.delegate.invoke_mcp_tool(
                server, tool, args, timeout_seconds=timeout), timeout)
        if self.budget.late(deadline):
            self.last_workiq_late_response_usable = self._structured_response_usable(result)
            if self.budget.retrieval_remaining() <= 0:
                self.deadline_error = "WorkIQ phase deadline or call budget exhausted before transport."
            else:
                self._set_query_error("WorkIQ query deadline exhausted before transport.")
            return None
        self.last_workiq_payload = result
        if result is not None:
            self.last_workiq_received_at = self.budget.clock()
        return self.budget.note_result(result)

    def inspect_workiq(self, *args: Any, **kwargs: Any) -> Any:
        transport = getattr(self.delegate, "inspect_workiq", None)
        if not callable(transport):
            return None
        timeout = self._reserve_timeout(kwargs.pop("timeout_seconds", None), transport)
        if timeout is None:
            return None
        assert self.budget.clock is not None
        deadline = self.budget.clock() + timeout
        if self._supports_deadline(transport):
            kwargs["deadline"] = self.budget.absolute_deadline()
        kwargs["timeout_seconds"] = timeout
        result = transport(*args, **kwargs) if self._supports_deadline(transport) else self._transport(
            lambda: transport(*args, **kwargs), timeout)
        if self.budget.late(deadline):
            return None
        return self.budget.note_result(result)

    def last_mcp_error(self) -> str | None:
        if self.deadline_error is not None:
            return self.deadline_error
        error = (self._query_errors.get() or {}).get(self.budget._active_query)
        if error is not None:
            return error
        getter = getattr(self.delegate, "last_mcp_error", None)
        error = getter() if callable(getter) else None
        self.budget.note_provider_error(error)
        return error

    def __getattr__(self, name: str) -> Any:
        return getattr(self.delegate, name)


def workiq_query_scope(bridge: Any, name: str) -> Any:
    budget = getattr(bridge, "budget", None)
    if isinstance(budget, WorkIQRunBudget):
        return budget.query_scope(name)
    return nullcontext()


def retrieve_workiq_threads(
    *,
    bridge: Any,
    request: DiscoveryRequest,
    top_k: int,
    max_calls: int,
    max_wall_clock_seconds: int,
    cache_path: Path | None = None,
    one_hop: bool = False,
    write_cache: bool = True,
    budget: WorkIQRunBudget | None = None,
) -> WorkIQRetrievalResult:
    """Enumerate then extract one bounded, source-keyed record per thread."""

    if not 1 <= top_k <= 10 or max_calls < 1 or max_wall_clock_seconds < 1:
        raise ValueError("Invalid WorkIQ per-thread retrieval budget")
    run_budget = budget or WorkIQRunBudget(max_calls, max_wall_clock_seconds)
    calls = 0
    incomplete: dict[str, str] = {}

    def _record_incomplete(name: str, reason: str) -> None:
        incomplete[name] = reason
        run_budget.mark_incomplete(name, reason)

    def _ask(question: str) -> Any:
        nonlocal calls
        remaining = run_budget.reserve_call()
        if remaining is None:
            return _CALL_NOT_ATTEMPTED
        calls += 1
        timeout_seconds = remaining
        try:
            result = bridge.ask_workiq(
                question, use_cache=False, timeout_seconds=timeout_seconds,
            )
        except TypeError:
            result = bridge.ask_workiq(question, use_cache=False)
        return run_budget.note_result(result)

    discovery_name = f"discovery:{request.lane_name}"
    with run_budget.query_scope(discovery_name):
        payload = _ask(build_structured_discovery_question(request))
        if payload is None:
            getter = getattr(bridge, "last_mcp_error", None)
            if callable(getter):
                run_budget.note_provider_error(getter())
            if discovery_name in run_budget.incomplete_queries:
                incomplete[discovery_name] = run_budget.incomplete_queries[discovery_name]
    if payload is _CALL_NOT_ATTEMPTED:
        _record_incomplete(discovery_name, "not_started")
        return WorkIQRetrievalResult(
            enrichments=(),
            enumeration_count=0,
            calls_made=calls,
            skipped_unchanged=0,
            budget_exhausted=True,
            incomplete_queries=tuple(incomplete),
        )
    validated = validate_structured_discovery_payload_with_diagnostics(
        payload,
        window_start=request.window_start,
        window_end=request.window_end,
        limit=request.limit,
    )
    admitted_records = tuple(validated.payload.get("emails") or [])
    records = admitted_records
    cache = load_workiq_freshness_cache(cache_path) if cache_path is not None else {}
    enrichments: list[Enrichment] = []
    skipped = 0
    rejected = validated.rejected_identity_count
    budget_exhausted = False
    seen_source_ids: set[str] = set()
    selected = records[:top_k]
    run_budget.register_queries(tuple(
        f"thread:{source_id}" for record in selected
        if (source_id := _canonical_source_id(record)) is not None
    ))
    for record in selected:
        source_id = _canonical_source_id(record)
        if source_id is None:
            if not budget_exhausted and run_budget.calls_made < run_budget.max_calls:
                rejected += 1
            continue
        if source_id in seen_source_ids:
            continue
        seen_source_ids.add(source_id)
        name = f"thread:{source_id}"
        if budget_exhausted or run_budget.calls_made >= run_budget.max_calls or run_budget.remaining_seconds() <= 0:
            budget_exhausted = True
            _record_incomplete(name, "not_started")
            continue
        newest_identity = _freshness_identity(record)
        message_count = _bounded_message_count(record.get("messageCount"))
        freshness = workiq_thread_freshness_hash(
            conversation_id=source_id,
            message_count=message_count,
            newest_message_identity=newest_identity,
        )
        cached = cache.get(source_id) or {}
        if cached.get("freshness_hash") == freshness and cached.get("status") == "success":
            skipped += 1
            continue
        timestamp = (
            _parse_iso_datetime(record.get("receivedDateTime"))
            if "receivedDateTime" in record
            else None
        )
        if "receivedDateTime" in record and timestamp is None:
            raise ValueError("Invalid validated WorkIQ source time")
        question = _thread_extraction_question(record, request=request, one_hop=one_hop)
        with run_budget.query_scope(name):
            raw = _ask(question)
            if raw is None:
                getter = getattr(bridge, "last_mcp_error", None)
                if callable(getter):
                    run_budget.note_provider_error(getter())
        if raw is _CALL_NOT_ATTEMPTED:
            budget_exhausted = True
            _record_incomplete(name, "not_started")
            continue
        body = _response_text(raw)
        if not body:
            if name in run_budget.incomplete_queries:
                incomplete[name] = run_budget.incomplete_queries[name]
            continue
        enrichments.append(
            Enrichment(
                source="mail",
                source_id=source_id,
                author=_sender_text(record.get("from")),
                timestamp=timestamp,
                excerpt=str(record.get("subject") or "")[:120],
                permalink=str(record.get("webUrl") or "") or None,
                body_text=body,
            )
        )
        cache[source_id] = {
            "freshness_hash": freshness,
            # Command-stage orchestration promotes this to ``success`` only
            # after parsing, privacy checks, and persistence all succeed.
            "status": "retrieved",
            "extracted_at": datetime.now(timezone.utc).isoformat(),
            "algorithm": "workiq-thread-v1",
        }
    if cache_path is not None and write_cache:
        write_workiq_freshness_cache(cache_path, cache)
    return WorkIQRetrievalResult(
        tuple(enrichments), len(admitted_records), calls, skipped, rejected,
        validated.rejected_source_time_count,
        response_usable=validated.response_usable,
        rejected_invalid_record_count=validated.rejected_invalid_record_count,
        budget_exhausted=budget_exhausted,
        retained_unknown_source_time_count=validated.retained_unknown_source_time_count,
        incomplete_queries=tuple(incomplete),
    )


def _thread_extraction_question(record: dict[str, Any], *, request: DiscoveryRequest, one_hop: bool) -> str:
    identity = json.dumps(_canonical_source_id(record), ensure_ascii=False)
    subject = json.dumps(str(record.get("subject") or "")[:300], ensure_ascii=False)
    method = "single-pass" if one_hop else "source-grounded"
    return (
        f"For mailbox thread {identity} titled {subject}, perform {method} extraction for "
        f"workstream {json.dumps(request.lane_name)}. Return JSON only with keys: "
        '{"risk_level":"blocked|high|medium|low|done|unknown","etas":['
        '{"label":"","eta_date":"YYYY-MM-DD","owner":null,"status":"open|closed|missed","ado_id":null}],'
        '"blocking_items":[],"owners":[],"raw_excerpts":["verbatim source quote"],'
        '"narrative_summary":"","confidence":0.0}. '
        "Use only this thread; quotes must be verbatim. Use empty arrays when unsupported."
    )


def _canonical_source_id(record: dict[str, Any]) -> str | None:
    for key in ("conversationId", "threadId", "id"):
        value = _normalize_discovery_identity(record.get(key))
        if value is not None and _is_native_workiq_identity(value):
            return value
    return None


def _freshness_identity(record: dict[str, Any]) -> str:
    provider_revision = {
        key: record.get(key)
        for key in (
        "changeKey",
        "lastModifiedDateTime",
        "modifiedDateTime",
        "changeType",
        "deleted",
        )
        if record.get(key) is not None
    }
    identity = str(record.get("id") or record.get("receivedDateTime") or "").strip()
    if not provider_revision:
        return identity
    return f"{identity}:{json.dumps(provider_revision, ensure_ascii=False, sort_keys=True)}"


def _response_text(payload: Any) -> str | None:
    if isinstance(payload, str):
        return payload.strip() or None
    if not isinstance(payload, dict):
        return None
    for key in ("response", "answer", "text", "content"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return json.dumps(payload, ensure_ascii=False) if payload else None


def _sender_text(value: Any) -> str:
    if isinstance(value, str):
        return value[:120]
    if isinstance(value, dict):
        return str(value.get("emailAddress", {}).get("address") or value.get("address") or value.get("name") or "workiq")[:120]
    return "workiq"


def _bounded_message_count(value: Any) -> int:
    return value if isinstance(value, int) and 0 <= value <= 1_000_000 else 1
