from __future__ import annotations

from datetime import datetime, timezone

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
from src.m365.workiq_retriever import WorkIQRunBudget, retrieve_workiq_threads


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
    program = _program_with_budget(max_calls_per_cycle=1, max_wall_clock_seconds=600)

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
    assert any(getattr(err, "source", None) == "workiq" and getattr(err, "stage", None) == "budget" for err in errors)


def test_legacy_gather_enforces_program_retrieval_wall_clock_without_explicit_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bridge = _RecordingWorkIQBridge()
    errors: list[object] = []
    program = _program_with_budget(max_calls_per_cycle=10, max_wall_clock_seconds=5)

    clock = iter((0.0, 0.0, 6.0, 6.0, 6.0))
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
