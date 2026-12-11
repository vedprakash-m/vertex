from __future__ import annotations

from datetime import datetime, timezone
import operator
import subprocess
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

    assert [receipt.status for receipt in receipts] == ["started", "error"]
    assert receipts[-1].error == (
        "WorkIQ phase deadline or call budget exhausted before transport."
    )
    assert any(
        (signal.metadata or {}).get("workiq_plan_budget_exhausted") is True
        for signal in signals
    )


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
            max_wall_clock_seconds=5,
        ),
        program_id="acme",
        as_of=datetime(2026, 5, 10, 8, 0, tzinfo=timezone.utc),
        items=(),
        workstreams=_workstreams(),
        bridge=lambda: bridge,
        workiq_clock=lambda: 100.0,
    )

    assert timeouts == [5]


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
    ) -> None:
        del server, tool, timeout
        mcp_calls.append(str(args.get("query") or args.get("question")))
        bridge._last_mcp_error = "MCP channel closed"
        return None

    def _run(
        command: list[str],
        *,
        timeout: float,
    ) -> subprocess.CompletedProcess[str]:
        del timeout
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
            max_wall_clock_seconds=30,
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
    program = _program_with_budget(max_calls_per_cycle=10, max_wall_clock_seconds=5)

    clock = iter((0.0, 0.0, 0.0, 6.0, 6.0, 6.0))
    tick = lambda: next(clock, 6.0)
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

    assert len(bridge.questions) == 1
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
