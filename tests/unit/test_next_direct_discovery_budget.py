from datetime import datetime, timezone
from types import SimpleNamespace

from src.core.models_v2 import Workstream, WorkstreamSignalSources
from src.m365 import autonomous_registry_discovery as discovery
from src.m365.workiq_retriever import WorkIQRunBudget


def test_spent_question_limit_stops_teams_but_not_direct_discovery(tmp_path, monkeypatch):
    read = []

    def load_thread(**kwargs):
        read.append(kwargs["source_hint"])
        return (), None

    monkeypatch.setattr(discovery, "discover_thread_registry_artifacts", load_thread)
    monkeypatch.setattr(discovery, "discover_calendar_registry_artifacts",
                        lambda **kwargs: (read.append("calendar"), ((), None))[1])
    budget = WorkIQRunBudget(1, 600)
    budget.calls_made = 1
    receipts = []
    discovery.run_m365_discovery_pass(
        program_id="acme", as_of=datetime(2026, 12, 24, tzinfo=timezone.utc),
        workstreams=(Workstream(id="acme", name="acme", area_paths=(),
                                signal_sources=WorkstreamSignalSources(workiq_keywords=("casey",))),),
        bridge_client=SimpleNamespace(direct_session=SimpleNamespace(available=True), budget=budget),
        topic_router=None, programs_root=tmp_path, result_limit=12, plan_receipt_sink=receipts,
    )
    assert sorted(read) == ["calendar", "email"]
    assert {row.reason_category for row in receipts if "teams" in row.query_name} == {"call_limit"}
