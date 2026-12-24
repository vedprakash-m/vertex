from datetime import datetime, timezone
from types import SimpleNamespace

from src.m365.workiq_retriever import WorkIQRunBudget


def test_seeded_call_share_leaves_broad_calls_after_22_plans() -> None:
    now = [0.0]
    budget = WorkIQRunBudget(40, 2400, clock=lambda: now[0], retrieval_reserve_seconds=30)
    budget.calls_made = 22
    with budget.step_scope("seeded_resolution:1", half=True):
        for _ in range(9):
            assert budget.reserve_call() is not None
        assert budget.reserve_call() is None
        assert budget.stop_reason() == "call_limit"
    assert budget.calls_made == 31
    assert budget.reserve_call() is not None


def test_discovery_needs_90_seconds_not_equal_shares() -> None:
    now = [0.0]
    budget = WorkIQRunBudget(40, 2400, clock=lambda: now[0])
    budget.register_queries(tuple(f"discovery:{i}" for i in range(41)))
    now[0] = 2000
    with budget.query_scope("discovery:0"):
        assert budget.discovery_admitted(90) is True
    now[0] = 2320
    with budget.query_scope("discovery:1"):
        assert budget.discovery_admitted(90) is False
        assert budget.stop_reason() == "time_limit"


def test_fair_discovery_prioritizes_prior_unreached_searches(monkeypatch, tmp_path) -> None:
    from src.m365 import autonomous_registry_discovery as discovery
    from src.core.gather_run_manifest import WorkIQPlanReceipt
    from src.m365.workiq_retriever import DeadlineBoundWorkIQBridge
    now = [0.0]
    receipts = []
    seen = []
    monkeypatch.setattr(discovery, "build_m365_discovery_queries", lambda **_: ("one", "two"))
    def loader(**kwargs):
        seen.append((kwargs.get("source_hint", "calendar"), kwargs["query"]))
        budget.reserve_call()
        return (), None
    monkeypatch.setattr(discovery, "discover_calendar_registry_artifacts", loader)
    monkeypatch.setattr(discovery, "discover_thread_registry_artifacts", loader)
    budget = WorkIQRunBudget(3, 2400, clock=lambda: now[0])
    bridge = DeadlineBoundWorkIQBridge(object(), budget)
    previous = (
        WorkIQPlanReceipt(0, "discovery:calendar", "workiq", "failed", 0),
        WorkIQPlanReceipt(1, "discovery:email", "workiq", "not_started", 0),
        WorkIQPlanReceipt(2, "discovery:teams", "workiq", "not_started", 0),
    )
    discovery.run_m365_discovery_pass(program_id="demo", as_of=datetime(2026, 10, 24, tzinfo=timezone.utc),
        workstreams=(), bridge_client=bridge, topic_router=None, programs_root=tmp_path,
        result_limit=25, plan_receipt_sink=receipts, previous_receipts=previous)
    assert [source for source, _ in seen] == ["email", "teams", "calendar"]


def test_calendar_no_transcript_is_separate_from_discard(monkeypatch) -> None:
    from src.commands import gather
    from src.commands.gather_workiq_helpers import WorkIQQueryPlan
    from src.core.models_v2 import ADOConfig, M365Config, Program
    from src.m365.agency_bridge import AgencyCapabilities
    from src.m365.graph_calendar_client import CalendarEventPage, CalendarEventRecord
    receipts = []
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: (
        WorkIQQueryPlan("meeting_series:fixture", "fixture", mcp_tool="calendar_gather", include_transcripts=True),))
    record = CalendarEventRecord(source_id="event-one", subject="fixture", organizer=None,
        start_at="2026-10-24T09:00:00Z", end_at=None, location=None, web_url=None, meeting_id="meeting-one")
    monkeypatch.setattr(gather, "create_graph_calendar_client", lambda _: SimpleNamespace(
        search_events=lambda **_: CalendarEventPage(records=(record,), next_cursor=None, source="workiq")))
    monkeypatch.setattr(gather, "TranscriptReader", lambda _: SimpleNamespace(get_transcript=lambda **_: None))
    class Bridge:
        def probe(self): return AgencyCapabilities(available=True, has_workiq=True)
    program = Program(schema_version="2.0", id="demo", name="Demo",
        ado=ADOConfig(organization="org", project="One", area_paths=(), work_item_types=(),
                      excluded_states=(), date_window_days=14), m365=M365Config(enabled=True))
    gather._build_workiq_signals(program=program, program_id="demo",
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), items=(), workstreams=(),
        bridge=Bridge(), plan_receipt_sink=receipts)
    receipt = next(row for row in receipts if row.status == "finished")
    assert receipt.no_transcript == 1
    assert receipt.discarded == 0
    assert receipt.reason_category == "no_transcript"


def test_exact_22_plan_run_shares_calls_with_broad_discovery(monkeypatch, tmp_path) -> None:
    from src.commands import gather
    from src.commands.gather_workiq_helpers import WorkIQQueryPlan
    from src.core.models_v2 import ADOConfig, M365Config, Program, WorkIQRetrievalConfig
    from src.m365.agency_bridge import AgencyCapabilities
    now = [0.0]
    receipts = []
    calls = {"seeded": 0, "broad": 0}
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: tuple(
        WorkIQQueryPlan(f"feedback_search:{i}", str(i)) for i in range(22)))
    class Bridge:
        def probe(self): return AgencyCapabilities(available=True, has_workiq=True)
        def ask_workiq(self, question, **kwargs): return {"emails": []}
    def seeded(**kwargs):
        budget = kwargs["bridge_client"].budget
        while budget.reserve_call() is not None:
            calls["seeded"] += 1
        now[0] = 599
        return ()
    def broad(**kwargs):
        budget = kwargs["bridge_client"].budget
        while budget.reserve_call() is not None:
            calls["broad"] += 1
        return (), ()
    monkeypatch.setattr(gather, "_run_seeded_source_resolution_pass", seeded)
    monkeypatch.setattr(gather, "_reroute_low_confidence_registry_artifacts", lambda **kwargs: kwargs["observed_signals"])
    monkeypatch.setattr(gather, "_run_m365_discovery_pass", broad)
    program = Program(schema_version="2.0", id="demo", name="Demo",
        ado=ADOConfig(organization="org", project="One", area_paths=(), work_item_types=(),
                      excluded_states=(), date_window_days=14),
        m365=M365Config(enabled=True, retrieval=WorkIQRetrievalConfig(max_wall_clock_seconds=2400, max_calls_per_cycle=40)))
    gather._build_workiq_signals(program=program, program_id="demo",
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), items=(), workstreams=(),
        bridge=Bridge(), programs_root=tmp_path, plan_receipt_sink=receipts, workiq_clock=lambda: now[0])
    assert len([row for row in receipts if row.query_name.startswith("feedback_search") and row.status == "finished"]) == 22
    assert calls == {"seeded": 9, "broad": 9}
    assert next(row for row in receipts if row.query_name == "seeded_resolution:1").reason_category == "call_limit"


def test_one_slot_rotates_every_source_and_workstream_over_six_runs(monkeypatch, tmp_path) -> None:
    from src.m365 import autonomous_registry_discovery as discovery
    from src.m365.workiq_retriever import DeadlineBoundWorkIQBridge
    from src.core.gather_run_manifest import WorkIQPlanReceipt
    monkeypatch.setattr(discovery, "build_m365_discovery_queries", lambda **_: ("one", "two"))
    previous = []
    seen = []
    for run in range(6):
        receipts = []
        budget = WorkIQRunBudget(1, 2400, clock=lambda: 0)
        def loader(**kwargs):
            seen.append((kwargs.get("source_hint", "calendar"), kwargs["query"]))
            budget.reserve_call()
            return (), None
        monkeypatch.setattr(discovery, "discover_calendar_registry_artifacts", loader)
        monkeypatch.setattr(discovery, "discover_thread_registry_artifacts", loader)
        discovery.run_m365_discovery_pass(program_id="demo", as_of=datetime(2026, 10, 24, tzinfo=timezone.utc),
            workstreams=(), bridge_client=DeadlineBoundWorkIQBridge(object(), budget), topic_router=None,
            programs_root=tmp_path, result_limit=50, plan_receipt_sink=receipts, previous_receipts=tuple(previous))
        previous.extend(receipts)
    assert seen == [("calendar", "one"), ("email", "one"), ("teams", "one"),
                    ("calendar", "two"), ("email", "two"), ("teams", "two")]


def test_discovery_splits_fifty_as_16_17_17(monkeypatch, tmp_path) -> None:
    from src.m365 import autonomous_registry_discovery as discovery
    from src.m365.workiq_retriever import DeadlineBoundWorkIQBridge
    seen = {}
    monkeypatch.setattr(discovery, "build_m365_discovery_queries", lambda **_: ("one",))
    def loader(**kwargs):
        seen[kwargs.get("source_hint", "calendar")] = kwargs["limit"]
        return (), None
    monkeypatch.setattr(discovery, "discover_calendar_registry_artifacts", loader)
    monkeypatch.setattr(discovery, "discover_thread_registry_artifacts", loader)
    discovery.run_m365_discovery_pass(program_id="demo", as_of=datetime(2026, 10, 24, tzinfo=timezone.utc),
        workstreams=(), bridge_client=DeadlineBoundWorkIQBridge(object(), WorkIQRunBudget(30, 2400, clock=lambda: 0)),
        topic_router=None, programs_root=tmp_path, result_limit=50)
    assert seen == {"calendar": 16, "email": 17, "teams": 17}


def test_damaged_receipt_count_does_not_destroy_manifest_history(tmp_path) -> None:
    import json
    from src.core.gather_run_manifest import GatherRunManifest, GatherRunStatus, RequiredScopeStatus, ChannelOutcomeEntry, WorkIQPlanReceipt, write_manifest, read_manifest
    now = datetime(2026, 10, 24, tzinfo=timezone.utc)
    good = WorkIQPlanReceipt(0, "good", "ask", "finished", 0, received=1)
    bad = WorkIQPlanReceipt(1, "bad", "ask", "finished", 0, received=1)
    manifest = GatherRunManifest("demo", GatherRunStatus.RUNNING, "demo", "interactive", "host", 1, now, now,
        RequiredScopeStatus.FULL, channel_outcomes=(ChannelOutcomeEntry("workiq", False, None, 0, plan_receipts=(good, bad)),))
    path = write_manifest(tmp_path, manifest)
    data = json.loads(path.read_text())
    data["channel_outcomes"][0]["plan_receipts"][1]["received"] = float("inf")
    path.write_text(json.dumps(data).replace("Infinity", "1e309"))
    assert read_manifest(tmp_path).channel_outcomes[0].plan_receipts == (good,)


def test_receipt_buckets_and_unknown_remainder_are_exact() -> None:
    from src.commands.gather_workiq_steps import finalize_workiq_receipt
    from src.core.gather_run_manifest import WorkIQPlanReceipt
    receipt = WorkIQPlanReceipt(0, "fixture", "ask", "finished", 0)
    assert finalize_workiq_receipt(receipt, received=3, kept=1, discarded=1,
        reasons={"no_time": 1}, no_transcript=1).discard_reasons == (("no_time", 1), ("unknown", 1))
    result = finalize_workiq_receipt(receipt, received=3, kept=1, discarded=0,
        reasons={}, no_transcript=1)
    assert (result.kept, result.discarded, result.no_transcript) == (1, 2, 1)
    assert result.discard_reasons == (("unknown", 2),)


def test_filtered_counts_do_not_overlap_or_drop_valid_signals() -> None:
    from src.commands import gather
    from src.commands.gather_workiq_steps import finalize_workiq_receipt
    from src.core.gather_run_manifest import WorkIQPlanReceipt
    counts = {"kept": 0, "discarded": 0}
    reasons = {}
    signals = gather._signals_from_workiq_payload(payload={"emails": [
        {"id": "valid", "receivedDateTime": "2026-10-24T09:00:00Z", "subject": "keep"},
        {"id": "invalid", "receivedDateTime": "invalid", "subject": "drop"},
        {"id": "excluded", "receivedDateTime": "2026-10-24T09:00:00Z", "subject": "skip"},
    ]}, query_name="feedback_search:fixture", question="fixture", program_id="demo",
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), items_by_id={}, workstreams=(),
        exclude_keywords=("skip",), record_counts=counts, discard_reasons=reasons)
    receipt = finalize_workiq_receipt(WorkIQPlanReceipt(0, "fixture", "ask", "finished", 0),
        received=3, kept=counts["kept"], discarded=counts["discarded"], reasons=reasons)
    assert (receipt.kept, receipt.discarded) == (1, 2)
    assert sum(count for _, count in receipt.discard_reasons) == 2
    assert len([signal for signal in signals if signal.source != "system"]) == 1


def test_real_gather_reads_twenty_manifests_and_skips_damage(monkeypatch, tmp_path) -> None:
    from dataclasses import replace
    from datetime import timedelta
    from src.commands import gather
    from src.commands.gather_workiq_helpers import WorkIQQueryPlan
    from src.core.gather_run_manifest import (GatherRunManifest, GatherRunStatus, RequiredScopeStatus,
        ChannelOutcomeEntry, compute_manifest_hash, get_committed_run_dir, write_manifest)
    from src.core.models_v2 import ADOConfig, M365Config, Program, WorkIQRetrievalConfig
    from src.m365 import autonomous_registry_discovery as discovery
    from src.m365.agency_bridge import AgencyCapabilities
    programs = tmp_path / "programs"
    queries = ["one"]
    seen = []
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: (WorkIQQueryPlan("planned", "planned"),))
    monkeypatch.setattr(discovery, "build_m365_discovery_queries", lambda **_: tuple(queries))
    monkeypatch.setattr(gather, "_run_seeded_source_resolution_pass", lambda **_: ())
    monkeypatch.setattr(gather, "_reroute_low_confidence_registry_artifacts", lambda **kwargs: kwargs["observed_signals"])
    class Bridge:
        def probe(self): return AgencyCapabilities(available=True, has_workiq=True)
        def ask_workiq(self, question, **kwargs): return {"emails": []}
    def loader(**kwargs):
        source = kwargs.get("source_hint", "calendar")
        seen.append((source, kwargs["query"]))
        kwargs["bridge_client"].budget.reserve_call()
        return (), "provider timeout" if source == "calendar" else None
    monkeypatch.setattr(discovery, "discover_calendar_registry_artifacts", loader)
    monkeypatch.setattr(discovery, "discover_thread_registry_artifacts", loader)
    program = Program(schema_version="2.0", id="demo", name="Demo",
        ado=ADOConfig(organization="org", project="One", area_paths=(), work_item_types=(),
                      excluded_states=(), date_window_days=14),
        m365=M365Config(enabled=True, retrieval=WorkIQRetrievalConfig(max_wall_clock_seconds=2400, max_calls_per_cycle=2)))
    for run in range(6):
        if run == 2:
            queries.insert(0, "new")
        now = datetime(2026, 10, 24, tzinfo=timezone.utc) + timedelta(minutes=run)
        receipts = []
        gather._build_workiq_signals(program=program, program_id="demo", as_of=now, items=(), workstreams=(),
            bridge=Bridge(), programs_root=programs, plan_receipt_sink=receipts, workiq_clock=lambda: 0)
        manifest = GatherRunManifest(f"gather-{run}", GatherRunStatus.COMMITTED, "demo", "interactive", "host", 1,
            now, now, RequiredScopeStatus.FULL, finished_at=now,
            channel_outcomes=(ChannelOutcomeEntry("workiq", False, None, 0, plan_receipts=tuple(receipts)),))
        manifest = replace(manifest, manifest_hash=compute_manifest_hash(manifest))
        path = write_manifest(get_committed_run_dir("demo", manifest.run_id, programs_root=programs), manifest)
        if run == 3:
            path.write_text("{damaged")
    assert seen[:3] == [("calendar", "one"), ("email", "one"), ("teams", "one")], seen
    assert ("calendar", "new") in seen
    assert seen[4:] != [("calendar", "one"), ("calendar", "one")]

def test_discovery_repeats_the_longest_waiting_search_first(monkeypatch, tmp_path) -> None:
    from src.core.gather_run_manifest import WorkIQPlanReceipt
    from src.m365 import autonomous_registry_discovery as discovery
    from src.m365.workiq_retriever import DeadlineBoundWorkIQBridge

    seen = []
    monkeypatch.setattr(discovery, "build_m365_discovery_queries", lambda **_: ("one",))

    def loader(**kwargs):
        seen.append(kwargs.get("source_hint", "calendar"))
        budget.reserve_call()
        return (), None

    monkeypatch.setattr(discovery, "discover_calendar_registry_artifacts", loader)
    monkeypatch.setattr(discovery, "discover_thread_registry_artifacts", loader)
    budget = WorkIQRunBudget(3, 2400, clock=lambda: 0.0)
    previous = tuple(
        WorkIQPlanReceipt(0, discovery.workiq_query_id(source, "one"), "workiq", "finished", 0,
                          finished_at=datetime(2026, 10, day, tzinfo=timezone.utc))
        for source, day in (("calendar", 23), ("email", 22), ("teams", 21))
    )
    discovery.run_m365_discovery_pass(
        program_id="demo", as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), workstreams=(),
        bridge_client=DeadlineBoundWorkIQBridge(object(), budget), topic_router=None, programs_root=tmp_path,
        result_limit=25, plan_receipt_sink=[], previous_receipts=previous,
    )
    assert seen == ["teams", "email", "calendar"]
