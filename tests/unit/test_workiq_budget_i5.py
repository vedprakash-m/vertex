from __future__ import annotations

import operator
import subprocess
import threading
from datetime import UTC, date, datetime, timezone
from queue import Empty

import pytest

from src.commands import gather
from src.core.models_v2 import (
    ADOConfig,
    M365Config,
    Program,
    WorkIQRetrievalConfig,
    Workstream,
    WorkstreamSignalSources,
)
from src.core.rev.entity_types import EntityType
from src.core.rev.query_planner import RetrievalIntent
from src.core.rev.result import Incomplete
from src.m365.agency_bridge import AgencyCapabilities
from src.m365.rev.workiq_enumerator import WorkIQContext, WorkIQEnumerator, WorkIQPage
from src.m365.workiq_ask_support import DiscoveryRequest
from src.m365.workiq_retriever import (
    DeadlineBoundWorkIQBridge,
    WorkIQRunBudget,
    retrieve_workiq_threads,
)


def test_overlapping_threads_and_unstarted_fallback_do_not_spend_calls() -> None:
    now = [0.0]
    budget = WorkIQRunBudget(2, 20, clock=lambda: now[0], minimum_query_seconds=5)
    budget.register_queries(("first", "second"))
    entered = threading.Event()
    released = threading.Event()

    def first() -> None:
        with budget.query_scope("first"):
            entered.set()
            assert released.wait(2)
            assert budget.reserve_call() == 15
            now[0] = 15
            assert budget.reserve_call() is None
            assert budget.calls_made == 2

    thread = threading.Thread(target=first)
    thread.start()
    assert entered.wait(2)
    with budget.query_scope("second"):
        assert budget.reserve_call() == 15
    released.set()
    thread.join(2)
    assert not thread.is_alive()
    assert budget.incomplete_queries == {"first": "cut_off"}


def test_rev_graph_fallback_attempts_share_the_remaining_query_deadline(monkeypatch, tmp_path) -> None:
    from types import SimpleNamespace

    from typer.testing import CliRunner

    from src.commands import rev

    now = [0.0]
    budget = WorkIQRunBudget(3, 20, clock=lambda: now[0], minimum_query_seconds=5)
    budget.register_queries(("later",))
    seen = []

    class Bridge:
        WORKIQ_TIMEOUT = 120
        def probe(self):
            return SimpleNamespace(available=True, has_workiq=True)
        def ask_workiq(self, question, *, timeout_seconds, **kwargs):
            seen.append(timeout_seconds)
            now[0] += 4
        def invoke_mcp_tool(self, *args, timeout_seconds):
            seen.append(timeout_seconds)
            return {"emails": []}

    monkeypatch.setattr("src.m365.agency_bridge.AgencyBridge", Bridge)
    monkeypatch.setattr(rev, "load_program", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(rev.WorkIQRunBudget, "from_retrieval_config", lambda *_: budget)
    result = CliRunner().invoke(rev.app, ["run", "--program", "demo", "--mailbox", "tpm@example.com",
        "--workiq-query", "status", "--from-date", "2026-11-05", "--to-date", "2026-11-11",
        "--programs-root", str(tmp_path)])
    assert result.exit_code == 1, result.output
    assert seen == [15, 11]
    assert budget.calls_made == 2


def test_rev_retains_timed_out_names_across_later_success() -> None:
    now = [0.0]
    budget = WorkIQRunBudget(8, 40, clock=lambda: now[0], minimum_query_seconds=5)
    calls = []

    def query(intent, *, timeout_seconds):
        calls.append(intent.to_date)
        if len(calls) == 1:
            now[0] += timeout_seconds
            return WorkIQPage((), None, response_usable=False)
        return [{"id": "native-1", "receivedDateTime": "2026-10-24T12:00:00Z"}]

    enumerator = WorkIQEnumerator(query, WorkIQContext("tenant", "mailbox"), window_days=7,
                                  max_windows=2, run_budget=budget)
    result = enumerator.enumerate(RetrievalIntent(entity_type=EntityType.MESSAGE,
        from_date=date(2026, 10, 18), to_date=date(2026, 10, 31), limit=25), correlation_id="c")
    assert isinstance(result, Incomplete)
    assert "window:2026-10-25:2026-10-31" in result.query_names


@pytest.mark.parametrize(("wall", "count", "anchor"), [(1200, 22, 69.8), (600, 10, 82.1), (600, 5, 86.5)])
def test_rehearsal_anchor_queries_fit_reserve_but_not_equal_shares(wall, count, anchor) -> None:
    now = [0.0]
    budget = WorkIQRunBudget(100, wall, clock=lambda: now[0])
    names = tuple(f"plan:{i}" for i in range(count)) + ("discovery:calendar", "discovery:email", "discovery:teams")
    budget.register_queries(names)
    with budget.query_scope(names[0]):
        available = budget.reserve_call()
        assert available is not None
        assert wall / (count + 3) < anchor < available
        now[0] += anchor
    with budget.query_scope("discovery:email"):
        pass
    assert not budget.incomplete_queries


@pytest.mark.parametrize(("wall", "durations", "old_finished", "new_finished"), [
    (1200, (69.7836959, 46.4240704, 47.843123, 96.0177549, 65.699188, 47.7185715,
            48.4914687, 54.7163437, 72.6831361, 59.1910871, 73.0228769, 51.9122223,
            88.5335256, 57.0982096, 35.7304097, 66.952157, 44.9641563, 56.557431,
            68.8288961, 42.1422057), (2, 3, 6, 15, 17, 20), tuple(range(1, 19))),
    (600, (49.4864656, 82.0670825, 43.0083501, 25.5007152, 31.3851421, 42.8331338,
           48.8311943, 62.2615807, 48.0794224, 26.487194),
     (3, 4, 5, 6, 7, 9, 10), tuple(range(1, 11))),
    (600, (86.4883075, 45.137366, 75.8546828, 63.0994251, 73.185482),
     (2, 3, 4, 5), tuple(range(1, 6))),
])
def test_rehearsal_replay_exact_plan_timings(wall, durations, old_finished, new_finished) -> None:
    names = tuple(f"plan:{i}" for i in range(len(durations))) + (
        "discovery:calendar", "discovery:email", "discovery:teams",
    )
    if wall == 1200:
        names = names[:-3] + ("plan:unobserved-1", "plan:unobserved-2") + names[-3:]
    for policy, expected in (("equal", old_finished), ("reserve", new_finished)):
        now = [0.0]
        budget = WorkIQRunBudget(100, wall, clock=lambda now=now: now[0])
        budget.register_queries(names)
        finished = []
        for index, duration in enumerate(durations, 1):
            with budget.query_scope(names[index - 1]):
                available = budget.reserve_call()
                assert available is not None
                if policy == "equal":
                    available = min(120, (wall - now[0]) / (len(names) - index + 1))
                if duration <= available:
                    finished.append(index)
                now[0] += min(duration, available)
        assert tuple(finished) == expected


def test_gather_calendar_and_nested_transcript_timeouts_are_incomplete(monkeypatch) -> None:
    from src.commands.gather_workiq_helpers import WorkIQQueryPlan

    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: (
        WorkIQQueryPlan(query_name="meeting_series:acme", question="calendar", mcp_tool="calendar_gather",
                        include_transcripts=True),
    ))

    class Bridge:
        def __init__(self, calendar):
            self.calendar = calendar
            self.error = None
        def probe(self):
            return AgencyCapabilities(available=True, has_workiq=True)
        def ask_workiq(self, question, **kwargs):
            if "calendar and meetings" in question and self.calendar:
                return {"events": [{"meetingId": "meeting-1", "subject": "Acme",
                                    "startDateTime": "2026-05-10T09:00:00Z"}]}
            self.error = "provider timed out"
            return None
        def invoke_mcp_tool(self, *args, **kwargs):
            return None
        def last_mcp_error(self):
            return self.error

    for calendar in (False, True):
        receipts = []
        budgets = []
        gather._build_workiq_signals(
            program=_program_with_budget(max_calls_per_cycle=10, max_wall_clock_seconds=100),
            program_id="acme", as_of=datetime(2026, 5, 10, tzinfo=UTC), items=(),
            workstreams=_workstreams(), bridge=lambda calendar=calendar: Bridge(calendar), plan_receipt_sink=receipts,
            deadline_bridge_sink=budgets,
        )
        assert receipts[-1].status == "incomplete"
        if calendar:
            assert "transcript:meeting-1" in budgets[0].budget.incomplete_queries


def test_enrich_incomplete_discovery_does_not_count_as_zero_yield(tmp_path) -> None:
    from src.commands import enrich

    class Bridge:
        def ask_workiq(self, *args, **kwargs):
            return None
        def last_mcp_error(self):
            return "provider timed out"

    now = datetime(2026, 5, 10, tzinfo=UTC)
    evidence, incomplete = enrich._extract_per_thread_evidence(
        bridge=Bridge(), entry={"id": "acme", "name": "Acme"}, since_dt=now, as_of=now,
        retrieval_config=WorkIQRetrievalConfig(per_thread_top_k=1),
        edition="acme_weekly", programs_root=tmp_path, dry_run=True,
    )
    assert not evidence
    assert incomplete


def test_autonomous_discovery_preserves_named_query_errors(tmp_path, monkeypatch) -> None:
    from src.m365 import autonomous_registry_discovery as discovery

    monkeypatch.setattr(discovery, "build_m365_discovery_queries", lambda **_: ("synthetic",))
    monkeypatch.setattr(discovery, "discover_thread_registry_artifacts", lambda **_: ((), "provider command --question synthetic timed out"))
    monkeypatch.setattr(discovery, "discover_calendar_registry_artifacts", lambda **_: ((), "provider command --question synthetic timed out"))
    budget = WorkIQRunBudget(10, 600, clock=lambda: 0)
    bridge = DeadlineBoundWorkIQBridge(object(), budget)
    artifacts, errors = discovery.run_m365_discovery_pass(
        program_id="acme", as_of=datetime(2026, 5, 10, tzinfo=UTC), workstreams=_workstreams(),
        bridge_client=bridge, topic_router=None, programs_root=tmp_path, result_limit=25,
    )
    assert not artifacts
    assert errors == tuple(f"discovery:{source}:b3cc0475bb78: WorkIQ provider timed out." for source in ("calendar", "email", "teams"))
    assert all("synthetic" not in name for name in budget.incomplete_queries)
    assert all(name.startswith(("discovery:calendar:", "discovery:email:", "discovery:teams:")) for name in budget.incomplete_queries)


def test_gather_cutoffs_degrade_outcome_after_later_success(tmp_path, monkeypatch) -> None:
    from src.commands.gather_workiq_helpers import WorkIQQueryPlan
    from tests.support.gather_config_fixture import seed_gather_program

    seed_gather_program(tmp_path)
    monkeypatch.setattr(gather, "WorkIQDirectSession", lambda: None)
    plans = (
        WorkIQQueryPlan("meeting_series:acme", "calendar", mcp_tool="calendar_gather", include_transcripts=True),
        WorkIQQueryPlan("mail:acme", "mail", mcp_tool="search_emails"),
        WorkIQQueryPlan("teams:acme", "teams", mcp_tool="teams_chat"),
        WorkIQQueryPlan("later", "later"),
    )
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: plans)
    monkeypatch.setattr(gather, "_load_program_context", lambda *_: (_program_with_budget(max_calls_per_cycle=30, max_wall_clock_seconds=600), _workstreams()))
    monkeypatch.setattr(gather, "_load_freshness_thresholds", lambda *_: (14, 30))
    monkeypatch.setattr(gather, "_run_m365_discovery_pass", lambda **_: ((), ()))

    class Bridge:
        error = None
        def probe(self):
            return AgencyCapabilities(available=True, has_workiq=True)
        def ask_workiq(self, question, **kwargs):
            self.error = None
            if "calendar and meetings" in question:
                return {"events": [{"meetingId": "meeting-1", "subject": "Acme",
                                    "startDateTime": "2026-05-10T09:00:00Z"}]}
            if "mailbox" in question or "Teams messages" in question or "transcript" in question.lower():
                self.error = "provider timed out"
                return None
            return {"results": []}
        def invoke_mcp_tool(self, *args, **kwargs):
            return None
        def last_mcp_error(self):
            return self.error

    artifacts = gather.gather_program(
        "acme", as_of=datetime(2026, 5, 10, tzinfo=UTC), programs_root=tmp_path,
        loader=lambda *_args, **_kwargs: ((), 0), freshness_loader=lambda *_args, **_kwargs: ((), 0),
        include_workiq=True, bridge_factory=Bridge,
    )
    outcome = next(row for row in artifacts.channel_outcomes if row.channel == "workiq")
    assert outcome.degraded
    assert [row.query_name for row in outcome.plan_receipts if row.status == "incomplete"] == [
        "meeting_series:acme", "mail:acme", "teams:acme",
    ]


def test_bridge_query_cutoff_is_context_local() -> None:
    now = [0.0]
    budget = WorkIQRunBudget(10, 20, clock=lambda: now[0], minimum_query_seconds=5)
    budget.register_queries(("first", "second"))

    class Bridge:
        def ask_workiq(self, question, **kwargs):
            return {"result": question}

    bridge = DeadlineBoundWorkIQBridge(Bridge(), budget)
    with budget.query_scope("first"):
        assert bridge.ask_workiq("first")
        now[0] = 15
        assert bridge.ask_workiq("cutoff") is None
        assert "query deadline" in bridge.last_mcp_error()
    with budget.query_scope("second"):
        assert bridge.ask_workiq("second")
        assert bridge.last_mcp_error() is None
    with budget.query_scope("first"):
        assert "query deadline" in bridge.last_mcp_error()


def test_rev_page_cut_keeps_earlier_timeout_names() -> None:
    budget = WorkIQRunBudget(10, 100, clock=lambda: 0)
    calls = []

    def query(intent, **kwargs):
        calls.append(intent.to_date)
        if len(calls) == 1:
            return WorkIQPage((), None, response_usable=False, provider_error="timed out")
        return [{"id": f"native-{i}", "receivedDateTime": "2026-10-24T12:00:00Z"} for i in range(2)]

    result = WorkIQEnumerator(query, WorkIQContext("tenant", "mailbox"), window_days=7,
                              max_windows=2, run_budget=budget).enumerate(
        RetrievalIntent(entity_type=EntityType.MESSAGE, from_date=date(2026, 10, 18),
                        to_date=date(2026, 10, 31), limit=1), correlation_id="c")
    assert isinstance(result, Incomplete)
    assert result.reason == "page_cut"
    assert result.query_names == ("window:2026-10-25:2026-10-31",)


def test_rev_window_cut_keeps_named_budget_stop() -> None:
    budget = WorkIQRunBudget(10, 100, clock=lambda: 0)
    budget.mark_incomplete("earlier", "cut_off")
    def query(intent, **kwargs):
        return [{"id": "native-1", "receivedDateTime": "2026-10-25T12:00:00Z"}]

    result = WorkIQEnumerator(query, WorkIQContext("tenant", "mailbox"), window_days=7,
                              max_windows=2, run_budget=budget).enumerate(
        RetrievalIntent(entity_type=EntityType.MESSAGE, from_date=date(2026, 10, 25),
                        to_date=date(2026, 10, 31), limit=1), correlation_id="c")
    assert isinstance(result, Incomplete)
    assert result.reason == "page_cut:window"
    assert result.query_names == ("earlier",)


def test_rev_checkpoint_and_history_redact_continuation_tokens(tmp_path) -> None:
    from src.core.rev.pipeline import RevCycleReport, _write_cycle_checkpoint

    def query(intent, *, cursor):
        if cursor is None:
            return WorkIQPage(({"id": "page-1", "receivedDateTime": "2026-10-25T12:00:00Z"},), "private-token")
        return WorkIQPage((), None, response_usable=False, provider_error=f"provider command --cursor {cursor} failed")

    intent = RetrievalIntent(entity_type=EntityType.MESSAGE, from_date=date(2026, 10, 25),
                             to_date=date(2026, 10, 31), limit=1)
    first = WorkIQEnumerator(query, WorkIQContext("tenant", "mailbox"), window_days=7,
                             program_id="acme", programs_root=tmp_path)
    assert isinstance(first.enumerate(intent, correlation_id="c"), Incomplete)
    first.commit_enumeration_checkpoint()
    budget = WorkIQRunBudget(10, 100, clock=lambda: 0)
    second = WorkIQEnumerator(query, WorkIQContext("tenant", "mailbox"), window_days=7,
                              program_id="acme", programs_root=tmp_path, run_budget=budget)
    result = second.enumerate(intent, correlation_id="c")
    assert isinstance(result, Incomplete)
    assert result.query_names == ("window:2026-10-25:2026-10-31:cursor:eacb9ab8f6db",)
    report = RevCycleReport("acme", "c", 0, 0, 0, 0, 0, 0, result.reason, "provider_error", "",
                            False, query_names=(*result.query_names, "discovery:teams:private search text", "private?search"))
    _write_cycle_checkpoint("acme", report, tmp_path)
    assert "private-token" not in str(report.to_dict())
    assert "private search text" not in str(report.to_dict())
    assert "private?search" not in str(report.to_dict())
    assert "private-token" not in (tmp_path / "acme" / "_rev" / "last_cycle.json").read_text()
    assert "private-token" not in (tmp_path / "acme" / "_rev" / "cycle_history.jsonl").read_text()
    assert "private search text" not in (tmp_path / "acme" / "_rev" / "last_cycle.json").read_text()


def test_rev_checkpoint_budget_stop_is_not_provider_error(tmp_path) -> None:
    budget = WorkIQRunBudget(10, 100, clock=lambda: 0)

    def query(intent, **kwargs):
        return WorkIQPage((), None, response_usable=False, provider_error="budget exhausted")

    enumerator = WorkIQEnumerator(query, WorkIQContext("tenant", "mailbox"), window_days=7,
                                  max_windows=2, program_id="acme", programs_root=tmp_path, run_budget=budget)
    result = enumerator.enumerate(RetrievalIntent(entity_type=EntityType.MESSAGE,
        from_date=date(2026, 10, 25), to_date=date(2026, 10, 31), limit=1), correlation_id="c")
    assert isinstance(result, Incomplete)
    assert result.reason == "budget_stop:workiq_wall_clock"
    assert result.query_names == ("window:2026-10-25:2026-10-31",)


def test_rev_checkpoint_persists_named_incomplete_windows(tmp_path) -> None:
    import json

    from src.core.rev.pipeline import RevCycleReport, _write_cycle_checkpoint

    report = RevCycleReport("acme", "correlation", 0, 0, 0, 0, 0, 0, "provider_error", "provider_limited",
                            "", False, query_names=("window:one",))
    _write_cycle_checkpoint("acme", report, tmp_path)
    assert json.loads((tmp_path / "acme" / "_rev" / "last_cycle.json").read_text())["query_names"] == ["window:one"]
    assert json.loads((tmp_path / "acme" / "_rev" / "cycle_history.jsonl").read_text())["query_names"] == ["window:one"]


def test_shared_fair_budget_keeps_results_and_names_cut_off_queries() -> None:
    now = [0.0]
    budget = WorkIQRunBudget(2, 10, clock=lambda: now[0])
    budget.register_queries(("slow", "fast", "last"))
    calls = []

    class _Bridge:
        def ask_workiq(self, question, *, timeout_seconds: float | None = None, **kwargs):
            calls.append((question, timeout_seconds))
            if question == "slow":
                now[0] += timeout_seconds
                return None
            return {"result": question}

    bridge = DeadlineBoundWorkIQBridge(_Bridge(), budget)
    with budget.query_scope("slow"):
        assert bridge.ask_workiq("slow") is None
    with budget.query_scope("fast"):
        assert bridge.ask_workiq("fast") == {"result": "fast"}
    with budget.query_scope("last"):
        assert bridge.ask_workiq("last") is None
    assert [name for name, _ in calls] == ["slow", "fast"]
    assert all(abs(timeout - 10 / 3) < 1e-9 for _, timeout in calls)
    assert budget.incomplete_queries == {"slow": "cut_off", "last": "not_started"}


def test_per_thread_retrieval_keeps_partial_evidence_and_names_unstarted_threads(tmp_path) -> None:
    now = [0.0]
    budget = WorkIQRunBudget(2, 12, clock=lambda: now[0])

    class _Bridge:
        def ask_workiq(self, question, *, timeout_seconds: float | None = None, **kwargs):
            if "enumerate" in question.lower() or "mailbox" in question.lower() and "for mailbox thread" not in question.lower():
                return {"emails": [
                    {"id": f"AAMkAD-{i}", "conversationId": f"AAQkAD-{i}",
                     "subject": f"Thread {i}", "receivedDateTime": "2026-05-10T09:00:00Z"}
                    for i in range(3)
                ]}
            return {"response": "received evidence"}

    result = retrieve_workiq_threads(
        bridge=_Bridge(), request=DiscoveryRequest(lane_name="Acme", terms=("status",),
            window_start=datetime(2026, 5, 1, tzinfo=UTC).date(),
            window_end=datetime(2026, 5, 10, tzinfo=UTC).date(), limit=3),
        top_k=3, max_calls=2, max_wall_clock_seconds=12, budget=budget,
    )
    assert len(result.enrichments) == 1
    assert result.budget_exhausted
    assert result.incomplete_queries == ("thread:AAQkAD-1", "thread:AAQkAD-2")


def test_rev_fair_windows_preserve_results_and_record_unstarted_names() -> None:
    now = [0.0]
    budget = WorkIQRunBudget(2, 12, clock=lambda: now[0])
    calls = []

    def query(intent, *, timeout_seconds):
        calls.append((intent.to_date, timeout_seconds))
        if len(calls) == 1:
            now[0] += timeout_seconds
            return [{"id": "native-1", "receivedDateTime": "2026-10-31T12:00:00Z"}]
        return []

    enumerator = WorkIQEnumerator(query, WorkIQContext("tenant", "mailbox"), window_days=7,
                                  max_windows=4, run_budget=budget)
    result = enumerator.enumerate(RetrievalIntent(entity_type=EntityType.MESSAGE,
        from_date=date(2026, 10, 1), to_date=date(2026, 10, 31), limit=25), correlation_id="c")
    assert isinstance(result, Incomplete)
    assert len(result.value) == 1
    assert [item[0] for item in calls] == [date(2026, 10, 31), date(2026, 10, 24)]
    assert calls[0][1] == 3
    assert calls[1][1] == 3
    assert result.query_names == ("window:2026-10-11:2026-10-17", "window:2026-10-04:2026-10-10")


def test_nested_slow_query_does_not_exhaust_later_named_query() -> None:
    now = [0.0]
    budget = WorkIQRunBudget(8, 10, clock=lambda: now[0])
    budget.register_queries(("first", "second"))

    class _Bridge:
        def ask_workiq(self, question, *, timeout_seconds=None, **kwargs):
            if question == "first":
                now[0] += timeout_seconds
            return {"result": question}

    bridge = DeadlineBoundWorkIQBridge(_Bridge(), budget)
    with budget.query_scope("first"):
        assert bridge.ask_workiq("first") == {"result": "first"}
        assert bridge.ask_workiq("nested") is None
        assert not bridge.exhausted
    with budget.query_scope("second"):
        assert bridge.ask_workiq("second") == {"result": "second"}
    assert budget.incomplete_queries == {"first": "cut_off"}


def test_budget_nested_scope_and_no_transport_paths_are_bounded() -> None:
    from src.m365.workiq_retriever import workiq_query_scope

    now = [0.0]
    budget = WorkIQRunBudget(2, 10, clock=lambda: now[0])
    assert not budget.query_deadline_reached()
    with workiq_query_scope(object(), "raw"):
        pass
    budget.register_queries(("first", "later"))
    with budget.query_scope("first"):
        nested = budget.query_scope("nested")
        with nested:
            budget.start_query("nested")
            assert budget.reserve_call() == 5
            now[0] = 5
            assert budget.reserve_call() is None
            assert budget.incomplete_queries == {"first": "cut_off"}
    budget.mark_pending_incomplete()
    assert budget.incomplete_queries["later"] == "not_started"

    class _Bridge:
        calls = 0

        def ask_workiq(self, question, *, timeout_seconds=None):
            self.calls += 1
            if self.calls == 1:
                raise TypeError("legacy")

    bridge = DeadlineBoundWorkIQBridge(_Bridge(), WorkIQRunBudget(1, 10, clock=lambda: 0))
    assert bridge.ask_workiq("legacy") is None


def test_per_thread_discovery_not_started_and_cut_off_evidence_are_named() -> None:
    from datetime import date

    request = DiscoveryRequest(lane_name="Acme", terms=("status",),
        window_start=date(2026, 5, 1), window_end=date(2026, 5, 10), limit=3)
    now = [0.0]
    budget = WorkIQRunBudget(1, 10, calls_made=1, clock=lambda: now[0])

    class _Bridge:
        def ask_workiq(self, question, *, timeout_seconds=None, **kwargs):
            if "enumerate" in question.lower() or "mailbox" in question.lower() and "for mailbox thread" not in question.lower():
                return {"emails": [{"id": "AAMkAD-1", "conversationId": "AAQkAD-1",
                    "subject": "Thread", "receivedDateTime": "2026-05-10T09:00:00Z"}]}
            now[0] += timeout_seconds
            return None

    result = retrieve_workiq_threads(bridge=_Bridge(), request=request, top_k=1,
        max_calls=1, max_wall_clock_seconds=10, budget=budget)
    assert result.incomplete_queries == ("discovery:Acme",)
    assert result.budget_exhausted

    now[0] = 0
    budget = WorkIQRunBudget(2, 10, clock=lambda: now[0])
    result = retrieve_workiq_threads(bridge=_Bridge(), request=request, top_k=1,
        max_calls=2, max_wall_clock_seconds=10, budget=budget)
    assert result.incomplete_queries == ("thread:AAQkAD-1",)


def test_rev_command_reports_named_budget_incomplete(tmp_path, monkeypatch) -> None:
    from types import SimpleNamespace

    from typer.testing import CliRunner

    from src.commands import rev

    class _Bridge:
        WORKIQ_TIMEOUT = 120

        def probe(self):
            return SimpleNamespace(available=True, has_workiq=True, has_workiq_cli=False)

    budget = WorkIQRunBudget(1, 10, calls_made=1, clock=lambda: 0)
    monkeypatch.setattr(rev, "AgencyBridge", _Bridge)
    monkeypatch.setattr(rev.WorkIQRunBudget, "from_retrieval_config", lambda *_: budget)
    result = CliRunner().invoke(rev.app, ["run", "--program", "demo", "--mailbox", "tpm@example.com",
        "--workiq", "--subject", "status", "--from-date", "2026-11-05", "--to-date", "2026-11-11",
        "--programs-root", str(tmp_path)])
    assert result.exit_code == 1, result.output
    assert "WorkIQ incomplete: window:2026-11-05:2026-11-11" in result.output


class _RecordingWorkIQBridge:
    def __init__(self) -> None:
        self.questions: list[str] = []
        self.timeouts: list[int | None] = []

    def probe(self) -> AgencyCapabilities:
        return AgencyCapabilities(available=True, has_workiq=True, tier="msft")

    def ask_workiq(
        self,
        question: str,
        *,
        timeout_seconds: int | None = None,
        use_cache: bool = True,
    ) -> dict[str, object]:
        self.questions.append(question)
        self.timeouts.append(timeout_seconds)
        return {
            "emails": [
                {
                    "id": f"AAMkAD-msg-{len(self.questions)}",
                    "conversationId": f"AAQkAD-thread-{len(self.questions)}",
                    "subject": "Status update",
                    "from": "owner@example.com",
                    "receivedDateTime": "2026-05-10T09:00:00Z",
                    "webUrl": f"https://outlook.office.com/mail/{len(self.questions)}",
                    "bodyPreview": "Shared status update.",
                }
            ]
        }


def _program_with_budget(*, max_calls_per_cycle: int, max_wall_clock_seconds: int) -> Program:
    return Program(
        schema_version="2.0",
        id="acme",
        name="Acme Program",
        ado=ADOConfig(
            organization="your-org",
            project="One",
            area_paths=("One\\Acme",),
            work_item_types=("Feature",),
            excluded_states=("Removed",),
            date_window_days=14,
            api_timeout_seconds=30,
        ),
        m365=M365Config(
            enabled=True,
            prefer_agency=True,
            workiq_queries={
                "search_1": "Find alpha status",
                "search_2": "Find beta status",
                "search_3": "Find gamma status",
            },
            retrieval=WorkIQRetrievalConfig(
                max_calls_per_cycle=max_calls_per_cycle,
                max_wall_clock_seconds=max_wall_clock_seconds,
            ),
        ),
    )


def _workstreams() -> tuple[Workstream, ...]:
    return (
        Workstream(
            id="acme",
            name="Acme Core",
            signal_sources=WorkstreamSignalSources(workiq_keywords=("status",)),
        ),
    )


def test_legacy_gather_enforces_max_calls_per_cycle_budget() -> None:
    bridge = _RecordingWorkIQBridge()
    errors: list[object] = []
    receipts: list[object] = []
    callback_receipts: list[object] = []
    program = _program_with_budget(max_calls_per_cycle=1, max_wall_clock_seconds=600)

    signals = gather._build_workiq_signals(
        program=program,
        program_id="acme",
        as_of=datetime(2026, 5, 10, 8, 0, tzinfo=timezone.utc),
        items=(),
        workstreams=_workstreams(),
        bridge=lambda: bridge,
        integration_error_sink=errors,
        plan_receipt_sink=receipts,
        plan_receipt_callback=callback_receipts.append,
    )

    assert len(bridge.questions) == 1
    assert any((signal.metadata or {}).get("workiq_plan_budget_exhausted") is True for signal in signals)
    assert any(getattr(err, "source", None) == "workiq" and getattr(err, "stage", None) == "budget" for err in errors)
    assert any(getattr(receipt, "status", None) == "started" for receipt in receipts)
    assert any(getattr(receipt, "status", None) == "finished" for receipt in receipts)
    assert any(getattr(receipt, "status", None) == "error" for receipt in receipts)
    assert callback_receipts == receipts


def test_workiq_plan_exception_records_error_receipt_and_surfaces() -> None:
    bridge = _RecordingWorkIQBridge()
    bridge.ask_workiq = lambda *_args, **_kwargs: (_ for _ in ()).throw(  # type: ignore[method-assign]
        RuntimeError("provider exploded")
    )
    receipts: list[object] = []

    with pytest.raises(RuntimeError, match="provider exploded"):
        gather._build_workiq_signals(
            program=_program_with_budget(
                max_calls_per_cycle=1,
                max_wall_clock_seconds=600,
            ),
            program_id="acme",
            as_of=datetime(2026, 5, 10, 8, 0, tzinfo=timezone.utc),
            items=(),
            workstreams=_workstreams(),
            bridge=lambda: bridge,
            plan_receipt_sink=receipts,
        )

    assert [receipt.status for receipt in receipts] == ["started", "error"]
    assert receipts[-1].error == "provider exploded"


def test_deadline_bound_bridge_rejects_subsecond_and_exhausted_calls() -> None:
    class _Bridge:
        def ask_workiq(self, question: str, *, timeout_seconds: int | None = None):
            return question, timeout_seconds

    short = DeadlineBoundWorkIQBridge(
        _Bridge(),
        WorkIQRunBudget(
            max_calls=1,
            max_wall_clock_seconds=1,
            started_at=0.0,
            clock=lambda: 0.5,
        ),
    )
    assert short.ask_workiq("subsecond") == ("subsecond", 1)
    assert short.last_mcp_error() is None

    exhausted = DeadlineBoundWorkIQBridge(
        _Bridge(),
        WorkIQRunBudget(
            max_calls=1,
            max_wall_clock_seconds=5,
            started_at=0.0,
            clock=lambda: 0.0,
        ),
    )
    assert exhausted.ask_workiq("first") == ("first", 5)
    assert exhausted.ask_workiq("second") is None
    assert exhausted.last_mcp_error() == (
        "WorkIQ phase deadline or call budget exhausted before transport."
    )


def test_deadline_bound_bridge_preserves_float_subsecond_budget() -> None:
    class _Bridge:
        def ask_workiq(
            self,
            question: str,
            *,
            timeout_seconds: float | None = None,
        ):
            return question, timeout_seconds

    bounded = DeadlineBoundWorkIQBridge(
        _Bridge(),
        WorkIQRunBudget(
            max_calls=1,
            max_wall_clock_seconds=1,
            started_at=0.0,
            clock=lambda: 0.5,
        ),
    )

    assert bounded.ask_workiq("subsecond") == ("subsecond", 0.5)


def test_deadline_bound_bridge_inspects_timeout_annotations() -> None:
    def _no_timeout(question):
        del question

    def _float_timeout(question, *, timeout_seconds: "float | None" = None):
        del question, timeout_seconds

    assert DeadlineBoundWorkIQBridge._accepts_float_timeout(
        _no_timeout
    ) is False
    assert DeadlineBoundWorkIQBridge._accepts_float_timeout(
        _float_timeout
    ) is True
    assert DeadlineBoundWorkIQBridge._accepts_float_timeout(
        operator.itemgetter(0)
    ) is False


def test_deadline_bound_probe_reports_exhausted_budget() -> None:
    bounded = DeadlineBoundWorkIQBridge(
        _RecordingWorkIQBridge(),
        WorkIQRunBudget(
            max_calls=1,
            max_wall_clock_seconds=1,
            started_at=0.0,
            clock=lambda: 2.0,
        ),
    )

    assert bounded.probe() == AgencyCapabilities()
    assert bounded.last_mcp_error() == (
        "WorkIQ phase deadline or call budget exhausted before transport."
    )


def test_deadline_bound_probe_tolerates_uninspectable_transport(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Bridge:
        def probe(self):
            return AgencyCapabilities(available=True)

    def _uninspectable(_transport):
        raise ValueError("signature unavailable")

    monkeypatch.setattr(
        "src.m365.workiq_retriever.inspect.signature",
        _uninspectable,
    )
    bounded = DeadlineBoundWorkIQBridge(
        _Bridge(),
        WorkIQRunBudget(
            max_calls=1,
            max_wall_clock_seconds=5,
            started_at=0.0,
            clock=lambda: 0.0,
        ),
    )

    assert bounded.probe().available is True


def test_deadline_bound_probe_ceils_subsecond_budget() -> None:
    observed_timeouts: list[int] = []

    class _ProbeBridge:
        def probe(
            self,
            *,
            timeout_seconds: int,
        ) -> AgencyCapabilities:
            observed_timeouts.append(timeout_seconds)
            return AgencyCapabilities(available=True, has_workiq=True)

    bounded = DeadlineBoundWorkIQBridge(
        _ProbeBridge(),
        WorkIQRunBudget(
            max_calls=1,
            max_wall_clock_seconds=1,
            started_at=0.0,
            clock=lambda: 0.5,
        ),
    )

    assert bounded.probe().has_workiq is True
    assert observed_timeouts == [1]


def test_deadline_bound_bridge_does_not_reserve_for_open_mcp_circuit() -> None:
    class _Bridge:
        def workiq_mcp_circuit_open(self) -> bool:
            return True

        def invoke_mcp_tool(self, *args: object, **kwargs: object) -> None:
            del args, kwargs
            raise AssertionError("open circuit must not invoke MCP transport")

    budget = WorkIQRunBudget(
        max_calls=1,
        max_wall_clock_seconds=30,
        started_at=0.0,
        clock=lambda: 0.0,
    )
    bounded = DeadlineBoundWorkIQBridge(_Bridge(), budget)

    assert bounded.invoke_mcp_tool(
        "workiq",
        "search_emails",
        {"query": "status"},
        timeout_seconds=5,
    ) is None
    assert budget.calls_made == 0


def test_deadline_bound_probe_bounds_legacy_delegate() -> None:
    class _LegacyProbeBridge:
        def __init__(self) -> None:
            self.probes = 0

        def probe(self) -> AgencyCapabilities:
            self.probes += 1
            return AgencyCapabilities(available=True, has_workiq=True)

    delegate = _LegacyProbeBridge()
    bounded = DeadlineBoundWorkIQBridge(
        delegate,
        WorkIQRunBudget(
            max_calls=1,
            max_wall_clock_seconds=30,
            started_at=0.0,
            clock=lambda: 0.0,
        ),
    )

    assert bounded.probe() == AgencyCapabilities(
        available=True,
        has_workiq=True,
    )
    assert delegate.probes == 1
    assert bounded.last_mcp_error() is None


def test_deadline_bound_probe_records_keyword_transport_failure() -> None:
    class _ProbeBridge:
        def probe(
            self,
            *,
            timeout_seconds: int | None = None,
        ) -> AgencyCapabilities:
            assert timeout_seconds == 5
            raise TypeError("transport rejected bounded call")

    bounded = DeadlineBoundWorkIQBridge(
        _ProbeBridge(),
        WorkIQRunBudget(
            max_calls=1,
            max_wall_clock_seconds=5,
            started_at=0.0,
            clock=lambda: 0.0,
        ),
    )

    assert bounded.probe() == AgencyCapabilities()
    assert bounded.last_mcp_error() == (
        "WorkIQ capability probe failed while enforcing its deadline."
    )


def test_deadline_bound_probe_propagates_legacy_failure() -> None:
    class _ProbeBridge:
        def probe(self) -> AgencyCapabilities:
            raise RuntimeError("legacy probe failed")

    bounded = DeadlineBoundWorkIQBridge(
        _ProbeBridge(),
        WorkIQRunBudget(
            max_calls=1,
            max_wall_clock_seconds=5,
            started_at=0.0,
            clock=lambda: 0.0,
        ),
    )

    with pytest.raises(RuntimeError, match="legacy probe failed"):
        bounded.probe()


def test_deadline_bound_probe_fails_closed_when_legacy_call_times_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _TimedOutQueue:
        def put(self, value: object) -> None:
            del value

        def get(self, *, timeout: float) -> object:
            del timeout
            raise Empty

    class _ProbeBridge:
        def probe(self) -> AgencyCapabilities:
            return AgencyCapabilities(available=True, has_workiq=True)

    monkeypatch.setattr(
        "src.m365.workiq_retriever.Queue",
        _TimedOutQueue,
    )
    bounded = DeadlineBoundWorkIQBridge(
        _ProbeBridge(),
        WorkIQRunBudget(
            max_calls=1,
            max_wall_clock_seconds=5,
            started_at=0.0,
            clock=lambda: 0.0,
        ),
    )

    assert bounded.probe() == AgencyCapabilities()
    assert bounded.last_mcp_error() == (
        "WorkIQ capability probe exceeded the phase deadline."
    )


def test_zero_budget_builds_skipped_receipts_without_probing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.commands.gather_workiq_helpers import WorkIQQueryPlan

    monkeypatch.setattr(
        gather,
        "_build_workiq_query_plans",
        lambda **_: (WorkIQQueryPlan(
            query_name="feedback_search",
            question="Synthetic query",
        ),),
    )

    class _Bridge:
        def probe(self) -> AgencyCapabilities:
            raise AssertionError("zero budget must not probe transport")

    receipts: list[object] = []
    signals = gather._build_workiq_signals(
        program=_program_with_budget(
            max_calls_per_cycle=1,
            max_wall_clock_seconds=30,
        ),
        program_id="acme",
        as_of=datetime(2026, 5, 10, 8, 0, tzinfo=timezone.utc),
        items=(),
        workstreams=_workstreams(),
        bridge=lambda: _Bridge(),
        total_budget_seconds=0,
        plan_receipt_sink=receipts,
    )

    assert [receipt.status for receipt in receipts] == ["not_started"]
    assert receipts[-1].error == (
        None
    )
    assert any(
        (signal.metadata or {}).get("workiq_plan_budget_exhausted") is True
        for signal in signals
    )
    assert any(
        (signal.metadata or {}).get("workiq_incomplete_query_count") == 1
        for signal in signals
    )
    assert all(receipt.query_name == "feedback_search" for receipt in receipts)


def test_generic_workiq_mcp_plan_uses_deadline_bound_transport(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.commands.gather_workiq_helpers import WorkIQQueryPlan

    plan = WorkIQQueryPlan(
        query_name="feedback_search:generic",
        question="Synthetic query",
        mcp_tool="get_workiq_records",
        tool_args={"query": "synthetic"},
    )
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: (plan,))
    timeouts: list[int | None] = []
    bridge = _RecordingWorkIQBridge()
    bridge.invoke_mcp_tool = (  # type: ignore[method-assign]
        lambda _server, _tool, _args, *, timeout_seconds=None: (
            timeouts.append(timeout_seconds) or {"results": []}
        )
    )

    gather._build_workiq_signals(
        program=_program_with_budget(
            max_calls_per_cycle=1,
            max_wall_clock_seconds=60,
        ),
        program_id="acme",
        as_of=datetime(2026, 5, 10, 8, 0, tzinfo=timezone.utc),
        items=(),
        workstreams=_workstreams(),
        bridge=lambda: bridge,
        workiq_clock=lambda: 100.0,
    )

    assert timeouts == [30]


def test_gather_receipts_record_phase_mcp_circuit_trip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.commands.gather_workiq_helpers import WorkIQQueryPlan
    from src.m365.agency_bridge import AgencyBridge, WorkIQCommandResult

    monkeypatch.setattr(
        gather,
        "_build_workiq_query_plans",
        lambda **_: (
            WorkIQQueryPlan(
                query_name="feedback_search:first",
                question="first",
                mcp_tool="search_emails",
                tool_args={"query": "first"},
            ),
            WorkIQQueryPlan(
                query_name="feedback_search:second",
                question="second",
            ),
        ),
    )
    bridge = AgencyBridge(clock=lambda: 100.0)
    bridge._capabilities_cache = AgencyCapabilities(
        available=True,
        has_workiq=True,
        has_workiq_cli=True,
    )
    bridge.probe = lambda *, timeout_seconds=None: bridge._capabilities_cache  # type: ignore[method-assign, return-value]
    mcp_calls: list[str] = []
    cli_calls: list[str] = []

    def _mcp(
        *,
        server: str,
        tool: str,
        args: dict[str, object],
        timeout: float,
        deadline: float | None = None,
    ) -> None:
        del server, tool, timeout, deadline
        mcp_calls.append(str(args.get("query") or args.get("question")))
        bridge._last_mcp_error = "MCP channel closed"
        return None

    def _run(
        command: list[str],
        *,
        timeout: float,
        deadline: float | None = None,
    ) -> subprocess.CompletedProcess[str]:
        del timeout, deadline
        cli_calls.append(command[3])
        return subprocess.CompletedProcess(
            command,
            0,
            stdout='{"isError":false,"response":"{\\"emails\\":[]}"}',
            stderr="",
        )

    bridge._invoke_stdio_mcp_tool = _mcp  # type: ignore[method-assign]
    bridge._resolve_workiq_executable = lambda: "workiq"  # type: ignore[method-assign]
    bridge._run = _run  # type: ignore[method-assign]
    receipts: list[object] = []

    gather._build_workiq_signals(
        program=_program_with_budget(
            max_calls_per_cycle=2,
            max_wall_clock_seconds=60,
        ),
        program_id="acme",
        as_of=datetime(2026, 5, 10, 8, 0, tzinfo=timezone.utc),
        items=(),
        workstreams=_workstreams(),
        bridge=lambda: bridge,
        plan_receipt_sink=receipts,
        workiq_clock=lambda: 100.0,
    )

    assert len(mcp_calls) == 1
    assert len(cli_calls) == 2
    assert cli_calls[-1] == "second"
    assert [
        receipt.transport
        for receipt in receipts
        if receipt.status in {"finished", "error"}
    ] == [
        "ask_workiq:mcp_circuit_open_cli_fallback",
        "ask_workiq:cli_only_mcp_circuit_open",
    ]


def test_legacy_gather_enforces_program_retrieval_wall_clock_without_explicit_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bridge = _RecordingWorkIQBridge()
    errors: list[object] = []
    program = _program_with_budget(max_calls_per_cycle=10, max_wall_clock_seconds=60)

    clock = iter((0.0, 0.0, 0.0, 0.0, 31.0, 31.0, 31.0))
    tick = lambda: next(clock, 31.0)
    monkeypatch.setattr(gather, "monotonic", tick)
    monkeypatch.setattr("src.m365.workiq_retriever.monotonic", tick)

    signals = gather._build_workiq_signals(
        program=program,
        program_id="acme",
        as_of=datetime(2026, 5, 10, 8, 0, tzinfo=timezone.utc),
        items=(),
        workstreams=_workstreams(),
        bridge=lambda: bridge,
        integration_error_sink=errors,
    )

    assert len(bridge.questions) == 0
    assert any((signal.metadata or {}).get("workiq_plan_budget_exhausted") is True for signal in signals)


def test_workiq_run_budget_contract_bounds_rev_and_per_thread_paths(tmp_path) -> None:
    with pytest.raises(ValueError, match="budget"):
        WorkIQRunBudget(max_calls=0, max_wall_clock_seconds=30)
    with pytest.raises(ValueError, match="budget"):
        WorkIQRunBudget(max_calls=1, max_wall_clock_seconds=0)

    budget = WorkIQRunBudget(
        max_calls=1,
        max_wall_clock_seconds=5,
        started_at=0.0,
        clock=lambda: 0.0,
    )
    calls: list[int | None] = []

    class _McpBridge:
        def invoke_mcp_tool(
            self,
            server: str,
            tool: str,
            args: dict[str, object],
            *,
            timeout_seconds: int | None = None,
        ) -> dict[str, object]:
            calls.append(timeout_seconds)
            return {"items": []}

    bounded = DeadlineBoundWorkIQBridge(_McpBridge(), budget)

    assert bounded.invoke_mcp_tool(
        "workiq",
        "search_emails",
        {},
        timeout_seconds=30,
    ) == {"items": []}
    assert calls == [5]
    assert bounded.invoke_mcp_tool(
        "workiq",
        "search_emails",
        {},
        timeout_seconds=30,
    ) is None
    assert bounded.last_mcp_error() == (
        "WorkIQ phase deadline or call budget exhausted before transport."
    )

    legacy = DeadlineBoundWorkIQBridge(
        type(
            "LegacyBridge",
            (),
            {
                "ask_workiq": lambda self, question, timeout_seconds=None: (
                    question,
                    timeout_seconds,
                )
            },
        )(),
        WorkIQRunBudget(
            max_calls=1,
            max_wall_clock_seconds=5,
            started_at=0.0,
            clock=lambda: 0.0,
        ),
    )
    assert legacy.ask_workiq("legacy", timeout_seconds=3) == ("legacy", 3)

    budget = WorkIQRunBudget(max_calls=1, max_wall_clock_seconds=30)
    calls: list[str | None] = []

    def _query_fn(_intent: RetrievalIntent, *, cursor: str | None, timeout_seconds: int) -> WorkIQPage:
        calls.append(cursor)
        return WorkIQPage(
            records=(
                {
                    "id": f"AAMkAD-{len(calls)}",
                    "conversationId": f"AAQkAD-{len(calls)}",
                    "subject": "Update",
                    "receivedDateTime": "2026-05-10T09:00:00Z",
                    "bodyPreview": "Summary",
                },
            ),
            next_cursor="page-2",
        )

    enumerator = WorkIQEnumerator(
        _query_fn,
        WorkIQContext(tenant_id="t1", principal_mailbox="tpm@example.com"),
        program_id="acme",
        programs_root=tmp_path / "programs",
        checkpoint_namespace="oc4-check",
        run_budget=budget,
    )
    intent = RetrievalIntent(entity_type=EntityType.MESSAGE, keyword_boosts=("status",), limit=5)

    first = enumerator.enumerate(intent, correlation_id="c1")
    second = enumerator.enumerate(intent, correlation_id="c2")
    assert len(calls) == 1
    assert isinstance(second, Incomplete)
    assert second.reason.startswith("budget_stop")

    bridge = _RecordingWorkIQBridge()
    retrieval = retrieve_workiq_threads(
        bridge=bridge,
        request=DiscoveryRequest(
            lane_name="Acme",
            terms=("status",),
            window_start=datetime(2026, 5, 1, tzinfo=timezone.utc).date(),
            window_end=datetime(2026, 5, 10, tzinfo=timezone.utc).date(),
            limit=5,
        ),
        top_k=3,
        max_calls=5,
        max_wall_clock_seconds=30,
        budget=budget,
    )
    assert retrieval.budget_exhausted is True
    assert retrieval.calls_made == 0
    assert bridge.questions == []
