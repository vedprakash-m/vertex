from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
import time

from src.commands import gather
from src.commands.gather_workiq_helpers import WorkIQQueryPlan, workiq_timestamp, workiq_reason_category, workiq_mcp_failure_category
from src.core.gather_run_manifest import WorkIQPlanReceipt, ChannelOutcomeEntry, compute_manifest_hash, write_manifest, read_manifest
from src.core.models_v2 import ADOConfig, M365Config, Program, WorkIQRetrievalConfig, Workstream, WorkstreamSignalSources
from src.core.models_v2 import ADOConfig, M365Config, Program, WorkIQRetrievalConfig, Workstream, WorkstreamSignalSources
from src.m365.agency_bridge import AgencyCapabilities
from src.m365.workiq_retriever import DeadlineBoundWorkIQBridge, WorkIQRunBudget


def _program() -> Program:
    return Program(schema_version="2.0", id="demo", name="Demo",
                   ado=ADOConfig(organization="org", project="One", area_paths=(), work_item_types=(),
                                 excluded_states=(), date_window_days=14),
                   m365=M365Config(enabled=True, retrieval=WorkIQRetrievalConfig(
                       max_wall_clock_seconds=100, max_calls_per_cycle=30)))


def test_deadline_leaves_half_and_drops_late_payload() -> None:
    now = [0.0]
    budget = WorkIQRunBudget(10, 100, clock=lambda: now[0], retrieval_reserve_seconds=30)

    class Bridge:
        def ask_workiq(self, question, *, timeout_seconds):
            now[0] += 36
            return {"emails": [{"id": "late"}]}

    bridge = DeadlineBoundWorkIQBridge(Bridge(), budget)
    with budget.step_scope("seeded", half=True):
        assert bridge.ask_workiq("seeded", timeout_seconds=70) is None
    assert budget.remaining_seconds() == 64
    assert budget.step_deadline("seeded") is None
    with budget.step_scope("other", half=True):
        assert budget.remaining_seconds() == 64
        assert budget.reserve_call() == 17
    now[0] = 69
    assert bridge.ask_workiq("later", timeout_seconds=20) is None


def test_one_second_left_and_late_output_dropped_before_writes() -> None:
    now = [0.0]
    budget = WorkIQRunBudget(10, 100, clock=lambda: now[0], retrieval_reserve_seconds=30)
    calls = []

    class Bridge:
        def ask_workiq(self, question, *, timeout_seconds):
            calls.append(timeout_seconds)
            now[0] += timeout_seconds + 1
            return {"emails": []}

    bridge = DeadlineBoundWorkIQBridge(Bridge(), budget)
    now[0] = 69
    assert bridge.ask_workiq("first", timeout_seconds=20) is None
    assert calls == [1]
    assert bridge.ask_workiq("second", timeout_seconds=20) is None
    assert calls == [1]


def test_receipt_counts_unknown_and_legacy_prose(monkeypatch) -> None:
    receipts = []
    plans = (WorkIQQueryPlan("feedback_search:first", "first"), WorkIQQueryPlan("feedback_search:second", "second"))
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: plans)

    class Bridge:
        def probe(self):
            return AgencyCapabilities(available=True, has_workiq=True)

        def ask_workiq(self, question, **kwargs):
            if question == "first":
                return {"response": "prose only", "conversationId": "envelope"}
            return {"emails": [{"id": "native-1", "receivedDateTime": "2026-10-24T09:00:00Z"},
                               {"id": "native-2", "receivedDateTime": "2026-10-24T09:00:00"}]}

    signals = gather._build_workiq_signals(program=_program(), program_id="demo",
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), items=(), workstreams=(),
        bridge=Bridge(), plan_receipt_sink=receipts)
    finished = {row.query_name: row for row in receipts if row.status == "finished"}
    assert (finished["feedback_search:first"].received, finished["feedback_search:first"].kept,
            finished["feedback_search:first"].discarded) == (1, 0, 1)
    assert (finished["feedback_search:second"].received, finished["feedback_search:second"].kept,
            finished["feedback_search:second"].discarded) == (2, 1, 1)
    assert finished["feedback_search:first"].reason_category == "no_usable_record"
    assert len([signal for signal in signals if signal.source != "system"]) == 1
    assert WorkIQPlanReceipt(0, "old", "ask", "finished", 0).received is None


def test_calendar_time_requires_provider_zone_and_event_identity() -> None:
    assert workiq_timestamp({"start": {"dateTime": "2026-10-24T09:00:00", "timeZone": "Pacific Standard Time"}}) == datetime(2026, 10, 24, 16, tzinfo=timezone.utc)
    assert workiq_timestamp({"start": {"dateTime": "2026-10-24T09:00:00"}}) is None
    assert workiq_timestamp({"start": {"dateTime": "2026-10-24T09:00:00", "timeZone": "invented"}}) is None


def test_seeded_half_share_and_unreached_receipts(monkeypatch, tmp_path) -> None:
    now = [0.0]
    receipts = []
    plans = (WorkIQQueryPlan("feedback_search:first", "first"),)
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: plans)

    class Bridge:
        def probe(self):
            return AgencyCapabilities(available=True, has_workiq=True)

        def ask_workiq(self, question, **kwargs):
            return {"emails": []}

    def seeded(**kwargs):
        budget = kwargs["bridge_client"].budget
        now[0] += min(70, budget.step_remaining())
        return ()

    monkeypatch.setattr(gather, "_run_seeded_source_resolution_pass", seeded)
    monkeypatch.setattr(gather, "_reroute_low_confidence_registry_artifacts", lambda **kwargs: kwargs["observed_signals"])
    monkeypatch.setattr(gather, "_run_m365_discovery_pass", lambda **_: ((), ()))
    gather._build_workiq_signals(program=_program(), program_id="demo",
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), items=(), workstreams=(),
        bridge=Bridge(), programs_root=tmp_path, plan_receipt_sink=receipts, workiq_clock=lambda: now[0])
    assert {row.query_name: row.status for row in receipts if row.query_name.startswith(("seeded", "registry", "discovery"))} == {
        "seeded_resolution:1": "finished", "registry_reroute": "finished",
        "discovery:calendar": "finished", "discovery:email": "finished",
        "discovery:teams": "finished", "seeded_resolution:2": "not_started",
        "registry_metric_refresh": "finished",
    }


def test_json_response_counts_decoded_records_before_dedupe(monkeypatch) -> None:
    import json
    receipts = []
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: (WorkIQQueryPlan("feedback_search:first", "first"),))
    class Bridge:
        def probe(self):
            return AgencyCapabilities(available=True, has_workiq=True)
        def ask_workiq(self, question, **kwargs):
            return {"response": json.dumps({"emails": [
                {"id": "native-1", "receivedDateTime": "2026-10-24T09:00:00Z"},
                {"id": "native-2", "receivedDateTime": "2026-10-24T09:00:00Z"}]})}
    signals = gather._build_workiq_signals(program=_program(), program_id="demo",
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), items=(), workstreams=(),
        bridge=Bridge(), plan_receipt_sink=receipts)
    assert len([signal for signal in signals if signal.source != "system"]) == 2
    assert (receipts[-1].received, receipts[-1].kept, receipts[-1].discarded) == (2, 2, 0)


def test_mail_and_teams_counts_include_raw_invalid_records(monkeypatch) -> None:
    import json
    receipts = []
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: (
        WorkIQQueryPlan("mail", "mail", mcp_tool="search_emails"),
        WorkIQQueryPlan("teams", "teams", mcp_tool="teams_chat"),
    ))
    class Bridge:
        def probe(self): return AgencyCapabilities(available=True, has_workiq=True)
        def ask_workiq(self, question, **kwargs):
            if "mailbox" in question:
                return {"response": json.dumps({"emails": [
                    {"id": "native-1", "receivedDateTime": "2026-10-24T09:00:00Z"},
                    {"id": "native-2", "receivedDateTime": "2026-10-24T09:00:00Z"}, 7]})}
            return {"response": json.dumps({"messages": [
                {"id": "native-3", "createdDateTime": "2026-10-24T09:00:00Z"},
                {"id": "native-4", "createdDateTime": "2026-10-24T09:00:00Z"}, 7]})}
    gather._build_workiq_signals(program=_program(), program_id="demo",
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), items=(), workstreams=(),
        bridge=Bridge(), plan_receipt_sink=receipts)
    assert [(row.received, row.kept, row.discarded) for row in receipts if row.status == "finished"] == [(3, 2, 1), (3, 2, 1)]


def test_probe_receives_step_deadline_and_no_worker(monkeypatch) -> None:
    now = [0.0]
    budget = WorkIQRunBudget(10, 100, clock=lambda: now[0], retrieval_reserve_seconds=30)
    seen = []
    class Bridge:
        def probe(self, *, timeout_seconds=None, deadline=None):
            seen.append((timeout_seconds, deadline))
            return AgencyCapabilities(available=True, has_workiq=True)
    bridge = DeadlineBoundWorkIQBridge(Bridge(), budget)
    with budget.step_scope("seeded", half=True):
        assert bridge.probe().available
    assert seen == [(35, 35)]


def test_inspect_forwards_absolute_deadline() -> None:
    now = [0.0]
    budget = WorkIQRunBudget(10, 100, clock=lambda: now[0], retrieval_reserve_seconds=30)
    seen = []
    class Bridge:
        def inspect_workiq(self, *, timeout_seconds=None, deadline=None):
            seen.append((timeout_seconds, deadline))
            return {"items": []}
    bridge = DeadlineBoundWorkIQBridge(Bridge(), budget)
    with budget.step_scope("seeded", half=True):
        assert bridge.inspect_workiq(timeout_seconds=60) == {"items": []}
    assert seen == [(35, 35)]


def test_inspect_legacy_missing_and_late_paths() -> None:
    now = [0.0]
    budget = WorkIQRunBudget(1, 100, clock=lambda: now[0], retrieval_reserve_seconds=30)
    assert DeadlineBoundWorkIQBridge(object(), budget).inspect_workiq("x") is None
    class Bridge:
        def inspect_workiq(self, question, *, timeout_seconds=None):
            now[0] = 2
            return {}
    bridge = DeadlineBoundWorkIQBridge(Bridge(), budget)
    assert bridge.inspect_workiq("x", timeout_seconds=1) is None
    assert bridge.inspect_workiq("x", timeout_seconds=1) is None


def test_transport_scope_clears_raw_payload() -> None:
    budget = WorkIQRunBudget(10, 100, clock=lambda: 0)
    bridge = DeadlineBoundWorkIQBridge(object(), budget)
    bridge.last_workiq_payload = {"emails": [{"id": "old"}]}
    bridge.begin_workiq_transport_scope()
    assert bridge.last_workiq_payload is None


@pytest.mark.parametrize(("page_reasons", "expected"), [
    ((("no_usable_record", 1), ("no_time", 1)), (("no_usable_record", 1), ("no_time", 1))),
    (None, (("no_time", 2),)),
])
def test_calendar_page_discard_reasons_reach_user_receipt(monkeypatch, page_reasons, expected) -> None:
    receipts = []
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: (
        WorkIQQueryPlan("meeting_series:fixture", "fixture", mcp_tool="calendar_gather"),))
    page = SimpleNamespace(records=(), discarded_count=2)
    if page_reasons is not None:
        page.discard_reasons = page_reasons
    monkeypatch.setattr(gather, "create_graph_calendar_client", lambda _: SimpleNamespace(
        search_events=lambda **_: page))
    class Bridge:
        def probe(self): return AgencyCapabilities(available=True, has_workiq=True)
    gather._build_workiq_signals(program=_program(), program_id="demo",
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), items=(), workstreams=(),
        bridge=Bridge(), plan_receipt_sink=receipts)
    receipt = next(row for row in receipts if row.status == "finished")
    assert (receipt.received, receipt.kept, receipt.discarded) == (2, 0, 2)
    assert receipt.discard_reasons == expected


def test_calendar_discovery_loader_reasons_reach_user_receipt(monkeypatch, tmp_path) -> None:
    from src.m365 import autonomous_registry_discovery as discovery
    from src.m365.graph_calendar_client import CalendarEventPage
    receipts = []
    monkeypatch.setattr(discovery, "build_m365_discovery_queries", lambda **_: ("fixture",))
    page = CalendarEventPage(records=(), next_cursor=None, source="workiq", discarded_count=2,
        discard_reasons=(("no_usable_record", 1), ("no_time", 1)))
    monkeypatch.setattr(discovery, "GraphCalendarClient", lambda _: SimpleNamespace(
        search_events=lambda **_: page))
    monkeypatch.setattr(discovery, "discover_thread_registry_artifacts", lambda **_: ((), None))
    bridge = DeadlineBoundWorkIQBridge(object(), WorkIQRunBudget(10, 2400, clock=lambda: 0))
    discovery.run_m365_discovery_pass(program_id="demo", as_of=datetime(2026, 10, 24, tzinfo=timezone.utc),
        workstreams=(), bridge_client=bridge, topic_router=None, programs_root=tmp_path,
        result_limit=50, plan_receipt_sink=receipts)
    calendar = [row for row in receipts if row.query_name == "discovery:calendar" or
                row.query_name.startswith("discovery:calendar:")]
    assert len(calendar) == 2
    for receipt in calendar:
        assert (receipt.received, receipt.kept, receipt.discarded) == (2, 0, 2)
        assert receipt.discard_reasons == (("no_usable_record", 1), ("no_time", 1))


def test_calendar_transcript_uses_event_id_when_meeting_id_absent(monkeypatch) -> None:
    from src.m365.graph_calendar_client import CalendarEventPage, CalendarEventRecord
    seen = []
    record = CalendarEventRecord(source_id="event-one", subject="fixture", organizer=None,
        start_at=None, end_at=None, location=None, web_url=None)
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: (
        WorkIQQueryPlan("meeting_series:fixture", "fixture", mcp_tool="calendar_gather", include_transcripts=True),))
    monkeypatch.setattr(gather, "create_graph_calendar_client", lambda _: SimpleNamespace(
        search_events=lambda **kwargs: CalendarEventPage(records=(record,), next_cursor=None, source="workiq")))
    monkeypatch.setattr(gather, "TranscriptReader", lambda _: SimpleNamespace(
        get_transcript=lambda **kwargs: seen.append(kwargs["meeting_id"]) or None))
    class Bridge:
        def probe(self): return AgencyCapabilities(available=True, has_workiq=True)
    gather._build_workiq_signals(program=_program(), program_id="demo",
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), items=(), workstreams=(), bridge=Bridge())
    assert seen == ["event-one"]


def test_late_reroute_does_not_upsert(monkeypatch, tmp_path) -> None:
    from src.core.m365_registry_store import M365RegistryArtifact
    from src.core.models import Confidence
    from src.core.models_v2 import Signal
    now = [0.0]
    artifact = M365RegistryArtifact(artifact_id="thread:one", artifact_type="teams_chat",
        inferred_workstream="demo", confidence=0.2, confidence_source="fixture", pm_confirmed=False,
        promoted_to_workstreams_yaml=False, first_seen=datetime(2026, 10, 24).date(),
        last_seen=datetime(2026, 10, 24).date(), thread_id="native-one")
    signal = Signal(id="one", timestamp=datetime(2026, 10, 24, tzinfo=timezone.utc),
        source="workiq/teams", program_id="demo", workstream_id="demo", text="status",
        confidence=Confidence.MEDIUM, metadata={"thread_id": "native-one"}, thread_id="native-one",
        entity_refs=(), raw_ref="fixture")
    monkeypatch.setattr(gather, "load_m365_registry", lambda *_: SimpleNamespace(artifacts=(artifact,)))
    monkeypatch.setattr(gather, "read_m365_routing_feedback_events", lambda *_: ())
    monkeypatch.setattr(gather, "build_m365_corpus_texts_by_workstream", lambda **_: {})
    monkeypatch.setattr(gather, "build_m365_rejected_texts_by_workstream", lambda **_: {})
    monkeypatch.setattr(gather, "build_m365_reassign_corrections_by_workstream", lambda **_: {})
    monkeypatch.setattr(gather, "load_approved_m365_corpus_signals", lambda *_, **__: ())
    monkeypatch.setattr(gather, "describe_current_m365_registry_promotion_blockers", lambda *_, **__: ())
    writes = []
    monkeypatch.setattr(gather, "upsert_m365_registry_artifacts", lambda *args, **kwargs: writes.append(args))
    def route(**kwargs):
        now[0] = 11
        return SimpleNamespace(workstream_id="new", confidence=0.8, confidence_source="fixture",
                               topics=(), reasoning="fixture")
    result = gather._reroute_low_confidence_registry_artifacts(program_id="demo",
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), workstreams=(), topic_router=SimpleNamespace(route_artifact=route),
        observed_signals=(signal,), programs_root=tmp_path, deadline=10, clock=lambda: now[0])
    assert result == (signal,)
    assert writes == []
    assert gather._reroute_low_confidence_registry_artifacts(program_id="demo",
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), workstreams=(), topic_router=SimpleNamespace(route_artifact=route),
        observed_signals=(signal,), programs_root=tmp_path, deadline=0, clock=lambda: now[0]) == (signal,)


def test_receipt_fields_roundtrip_and_old_hash_stays_stable(tmp_path) -> None:
    old = WorkIQPlanReceipt(0, "old", "ask", "finished", 0)
    from src.core.gather_run_manifest import GatherRunManifest, GatherRunStatus, RequiredScopeStatus
    old_manifest = GatherRunManifest(run_id="demo", status=GatherRunStatus.RUNNING, program_id="demo",
        actor_identity_type="interactive", lease_owner="host", lease_fencing_token=1,
        started_at=datetime(2026, 10, 24, tzinfo=timezone.utc), scope_as_of=datetime(2026, 10, 24, tzinfo=timezone.utc),
        required_scope_status=RequiredScopeStatus.FULL,
        channel_outcomes=(ChannelOutcomeEntry("workiq", False, None, 0, plan_receipts=(old,)),))
    before = compute_manifest_hash(old_manifest)
    path = write_manifest(tmp_path, old_manifest)
    import json
    data = json.loads(path.read_text())
    for key in ("reason_category", "received", "kept", "discarded"):
        data["channel_outcomes"][0]["plan_receipts"][0].pop(key)
    path.write_text(json.dumps(data))
    assert compute_manifest_hash(read_manifest(tmp_path)) == before
    new = replace(old, received=2, kept=1, discarded=1, reason_category="no_usable_record")
    new_manifest = replace(old_manifest, channel_outcomes=(ChannelOutcomeEntry("workiq", False, None, 0, plan_receipts=(new,)),))
    write_manifest(tmp_path, new_manifest)
    assert read_manifest(tmp_path).channel_outcomes[0].plan_receipts == (new,)
    assert compute_manifest_hash(new_manifest) != before


def test_hung_later_step_returns_by_cutoff(monkeypatch, tmp_path) -> None:
    now = [0.0]
    receipts = []
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: (WorkIQQueryPlan("first", "first"),))

    class Bridge:
        def probe(self):
            return AgencyCapabilities(available=True, has_workiq=True)
        def ask_workiq(self, question, **kwargs):
            now[0] = 29
            return {"emails": []}

    monkeypatch.setattr(gather, "_run_seeded_source_resolution_pass", lambda **_: ())
    monkeypatch.setattr(gather, "_reroute_low_confidence_registry_artifacts", lambda **kwargs: kwargs["observed_signals"])
    def hung(**kwargs):
        now[0] = 30
        return (), ()
    monkeypatch.setattr(gather, "_run_m365_discovery_pass", hung)
    start = time.monotonic()
    gather._build_workiq_signals(program=_program(), program_id="demo",
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), items=(), workstreams=(),
        bridge=Bridge(), programs_root=tmp_path, plan_receipt_sink=receipts, workiq_clock=lambda: now[0],
        total_budget_seconds=60)
    assert time.monotonic() - start < 1.8
    assert [row.status for row in receipts if row.query_name == "discovery:calendar"] == ["failed"]
    assert [row.status for row in receipts if row.query_name == "discovery:email"] == ["not_started"]


@pytest.mark.parametrize(("error", "expected"), [(None, None), ("no response", "no_response"),
    ("protocol failure", "protocol_error"), ("nonzero exit", "nonzero_exit"), ("other", "exception")])
def test_fixed_reason_categories(error, expected) -> None:
    assert workiq_reason_category(error) == expected
    assert workiq_timestamp({"start": {"dateTime": "2026-10-24T09:00:00Z", "timeZone": "bad"}}) == datetime(2026, 10, 24, 9, tzinfo=timezone.utc)
    assert workiq_timestamp({"start": {"dateTime": "invalid", "timeZone": "UTC"}}) is None


def test_mcp_failure_category_is_bounded() -> None:
    assert workiq_mcp_failure_category(SimpleNamespace(mcp_failure_category="protocol_error")) == "protocol_error"
    assert workiq_mcp_failure_category(SimpleNamespace(mcp_failure_category=42)) is None


def test_autonomous_counts_and_unreached_searches(monkeypatch, tmp_path) -> None:
    from src.m365 import autonomous_registry_discovery as discovery
    from src.core.m365_registry_store import M365RegistryArtifact
    now = [0.0]
    receipts = []
    monkeypatch.setattr(discovery, "build_m365_discovery_queries", lambda **_: ("one", "two"))
    artifact = M365RegistryArtifact(artifact_id="thread:one", artifact_type="teams_chat",
        inferred_workstream="demo", confidence=1, confidence_source="fixture", pm_confirmed=False,
        promoted_to_workstreams_yaml=False, first_seen=datetime(2026, 10, 24).date(),
        last_seen=datetime(2026, 10, 24).date(), thread_id="native-one")
    def calendar(**kwargs):
        kwargs["record_counts"]["received"] = 2
        return (artifact,), None
    monkeypatch.setattr(discovery, "discover_calendar_registry_artifacts", calendar)
    def thread(**kwargs):
        kwargs["record_counts"]["received"] = 1
        if kwargs["query"] == "two":
            now[0] = 70
        return (), "provider timeout"
    monkeypatch.setattr(discovery, "discover_thread_registry_artifacts", thread)
    budget = WorkIQRunBudget(30, 100, clock=lambda: now[0], retrieval_reserve_seconds=30)
    bridge = DeadlineBoundWorkIQBridge(object(), budget, max_call_timeout_seconds=60)
    artifacts, errors = discovery.run_m365_discovery_pass(program_id="demo",
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), workstreams=(), bridge_client=bridge,
        topic_router=None, programs_root=tmp_path, result_limit=25, plan_receipt_sink=receipts)
    assert artifacts == (artifact, artifact)
    assert errors
    assert any(row.query_name == "discovery:calendar" and row.received == 4 and row.kept == 2 and row.discarded == 2 for row in receipts)
    assert any(row.status == "not_started" for row in receipts)


def test_registry_thread_caps_and_drops_after_step(monkeypatch) -> None:
    from src.m365 import registry_id_discovery as discovery
    now = [0.0]
    budget = WorkIQRunBudget(10, 100, clock=lambda: now[0], retrieval_reserve_seconds=30)
    calls = []
    class Reader:
        def __init__(self, bridge): pass
        def search_messages(self, **kwargs):
            calls.append(kwargs["timeout_seconds"])
            return SimpleNamespace(records=())
    monkeypatch.setattr(discovery, "TeamsReader", Reader)
    bridge = DeadlineBoundWorkIQBridge(object(), budget)
    with budget.step_scope("seeded", half=True):
        assert discovery.discover_thread_id_candidates("Demo", limit=5, bridge=bridge) == ()
        assert calls == [35]
        now[0] = 35
        assert discovery.discover_thread_id_candidates("Demo", limit=5, bridge=bridge) == ()
    assert len(calls) == 1


def test_registry_thread_stops_when_subsecond_remains(monkeypatch) -> None:
    from src.m365 import registry_id_discovery as discovery
    now = [69.5]
    budget = WorkIQRunBudget(10, 100, started_at=0.0, clock=lambda: now[0], retrieval_reserve_seconds=30)
    bridge = DeadlineBoundWorkIQBridge(object(), budget)
    assert discovery.discover_thread_id_candidates("Demo", limit=5, bridge=bridge) == ()


def test_invoke_late_and_exceptions_are_bounded() -> None:
    now = [0.0]
    budget = WorkIQRunBudget(10, 100, clock=lambda: now[0], retrieval_reserve_seconds=30)
    class Bridge:
        def invoke_mcp_tool(self, *args, **kwargs):
            if now[0] == 0:
                now[0] = 2
                return {"items": []}
            raise RuntimeError("provider failed")
    bridge = DeadlineBoundWorkIQBridge(Bridge(), budget)
    assert bridge.invoke_mcp_tool("workiq", "tool", {}, timeout_seconds=1) is None
    with pytest.raises(RuntimeError, match="provider failed"):
        bridge.invoke_mcp_tool("workiq", "tool", {}, timeout_seconds=1)


def test_step_failures_and_second_pass_are_receipted(monkeypatch, tmp_path) -> None:
    from src.core.m365_registry_store import M365RegistryArtifact
    receipts = []
    callbacks = []
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: (WorkIQQueryPlan("first", "first"),))
    class Bridge:
        def probe(self):
            return AgencyCapabilities(available=True, has_workiq=True)
        def ask_workiq(self, question, **kwargs):
            return {"emails": []}
    def fail(**kwargs):
        raise RuntimeError("provider failed")
    monkeypatch.setattr(gather, "_run_seeded_source_resolution_pass", fail)
    monkeypatch.setattr(gather, "_reroute_low_confidence_registry_artifacts", fail)
    artifact = M365RegistryArtifact(artifact_id="thread:one", artifact_type="teams_chat",
        inferred_workstream="demo", confidence=1, confidence_source="fixture", pm_confirmed=False,
        promoted_to_workstreams_yaml=False, first_seen=datetime(2026, 10, 24).date(),
        last_seen=datetime(2026, 10, 24).date(), thread_id="native-one")
    monkeypatch.setattr(gather, "_run_m365_discovery_pass", lambda **kwargs:
        (kwargs["plan_receipt_sink"].append(WorkIQPlanReceipt(0, "discovery:calendar", "workiq", "finished", 0))
         or (artifact,), ("discovery:email: provider failed",)))
    gather._build_workiq_signals(program=_program(), program_id="demo",
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), items=(), workstreams=(),
        bridge=Bridge(), programs_root=tmp_path, plan_receipt_sink=receipts, plan_receipt_callback=callbacks.append)
    assert any(row.query_name == "seeded_resolution:1" and row.status == "failed" for row in receipts)
    assert any(row.query_name == "registry_reroute" and row.status == "failed" for row in receipts)
    assert any(row.query_name == "seeded_resolution:2" and row.status == "failed" for row in receipts)
    assert any(row.query_name == "discovery:email" and row.status == "failed" for row in receipts)
    assert callbacks == receipts


def test_transport_hang_and_nested_step_deadlines() -> None:
    now = [0.0]
    budget = WorkIQRunBudget(10, 100, clock=lambda: now[0], retrieval_reserve_seconds=30)
    class Bridge:
        def ask_workiq(self, question, **kwargs):
            time.sleep(2)
            return {}
    with budget.step_scope("outer"):
        with budget.step_scope("inner", half=True):
            assert budget.step_remaining() == 35
            assert budget.step_deadline("outer") == 70
    now[0] = 69
    bridge = DeadlineBoundWorkIQBridge(Bridge(), budget)
    assert bridge.ask_workiq("hung", timeout_seconds=1) is None
    assert bridge.exhausted


def test_autonomous_empty_queries_and_exceptions(monkeypatch, tmp_path) -> None:
    from src.m365 import autonomous_registry_discovery as discovery
    receipts = []
    monkeypatch.setattr(discovery, "build_m365_discovery_queries", lambda **_: ())
    discovery.run_m365_discovery_pass(program_id="demo", as_of=datetime(2026, 10, 24, tzinfo=timezone.utc),
        workstreams=(), bridge_client=object(), topic_router=None, programs_root=tmp_path,
        result_limit=25, plan_receipt_sink=receipts)
    assert len(receipts) == 3
    monkeypatch.setattr(discovery, "build_m365_discovery_queries", lambda **_: ("one",))
    def fail(**kwargs):
        raise RuntimeError("failure")
    monkeypatch.setattr(discovery, "discover_calendar_registry_artifacts", fail)
    discovery.run_m365_discovery_pass(program_id="demo", as_of=datetime(2026, 10, 24, tzinfo=timezone.utc),
            workstreams=(), bridge_client=object(), topic_router=None, programs_root=tmp_path,
            result_limit=25, plan_receipt_sink=receipts)
    assert any(row.status == "failed" for row in receipts)


def test_budget_default_start_and_successful_invoke() -> None:
    now = [0.0]
    budget = WorkIQRunBudget.from_retrieval_config(None, clock=lambda: now[0], retrieval_reserve_seconds=30)
    assert budget.started_at == 0
    class Bridge:
        def invoke_mcp_tool(self, *args, **kwargs):
            return {"items": []}
    bridge = DeadlineBoundWorkIQBridge(Bridge(), budget)
    assert bridge.invoke_mcp_tool("workiq", "tool", {}, timeout_seconds=1) == {"items": []}


def test_invoke_late_at_global_cutoff() -> None:
    now = [69.0]
    budget = WorkIQRunBudget(10, 100, started_at=0.0, clock=lambda: now[0], retrieval_reserve_seconds=30)
    class Bridge:
        def invoke_mcp_tool(self, *args, **kwargs):
            now[0] = 71
            return {}
    bridge = DeadlineBoundWorkIQBridge(Bridge(), budget)
    assert bridge.invoke_mcp_tool("workiq", "tool", {}, timeout_seconds=1) is None
    assert bridge.deadline_error is not None


def test_broad_source_entry_receipts_remain_distinct(monkeypatch, tmp_path) -> None:
    from src.m365 import autonomous_registry_discovery as discovery
    now = [0.0]
    receipts = []
    monkeypatch.setattr(discovery, "build_m365_discovery_queries", lambda **_: ("one",))
    def calendar(**kwargs):
        now[0] = 70
        return (), "provider timeout"
    monkeypatch.setattr(discovery, "discover_calendar_registry_artifacts", calendar)
    monkeypatch.setattr(discovery, "discover_thread_registry_artifacts", lambda **_: pytest.fail("unreached source entered"))
    budget = WorkIQRunBudget(30, 100, clock=lambda: now[0], retrieval_reserve_seconds=30)
    bridge = DeadlineBoundWorkIQBridge(object(), budget, max_call_timeout_seconds=60)
    discovery.run_m365_discovery_pass(program_id="demo", as_of=datetime(2026, 10, 24, tzinfo=timezone.utc),
        workstreams=(), bridge_client=bridge, topic_router=None, programs_root=tmp_path,
        result_limit=25, plan_receipt_sink=receipts)
    by_source = {row.query_name: row for row in receipts if row.query_name in ("discovery:calendar", "discovery:email", "discovery:teams")}
    assert by_source["discovery:calendar"].status == "failed"
    for name in ("discovery:email", "discovery:teams"):
        assert by_source[name].status == "not_started"
        assert by_source[name].received is None and by_source[name].kept is None and by_source[name].discarded is None


def test_seeded_spent_calls_do_not_write_failed_attempts(monkeypatch, tmp_path) -> None:
    from src.core.discovery_intent import SourceIntent, SourceIntentStatus, SourceRefKind
    intent = SourceIntent(intent_id="intent-one", program_id="demo", workstream_id="demo",
        ref_kind=SourceRefKind.TEAMS_CHAT, display_name="Demo", normalized_name="demo",
        status=SourceIntentStatus.CANDIDATE_FOUND, created_at=datetime(2026, 10, 24, tzinfo=timezone.utc),
        updated_at=datetime(2026, 10, 24, tzinfo=timezone.utc))
    class Store:
        def __init__(self, *args): pass
        def bootstrap_intents(self, **kwargs): pass
        def list_intents(self): return (intent,)
    monkeypatch.setattr(gather, "SourceCandidateStore", Store)
    monkeypatch.setattr(gather, "_should_attempt_seeded_source_resolution", lambda **_: True)
    monkeypatch.setattr(gather, "_discover_thread_id_candidates", lambda *args, **kwargs: ())
    writes = []
    monkeypatch.setattr(gather, "_persist_seeded_source_discovery", lambda **kwargs: writes.append(kwargs))
    budget = WorkIQRunBudget(1, 100, clock=lambda: 0, retrieval_reserve_seconds=30)
    budget.calls_made = 1
    class Bridge:
        def probe(self): return AgencyCapabilities(available=True, has_workiq=True)
    bridge = DeadlineBoundWorkIQBridge(Bridge(), budget)
    with budget.step_scope("seeded", half=True):
        gather._run_seeded_source_resolution_pass(program=_program(), program_id="demo",
            as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), workstreams=(Workstream(id="demo", name="Demo",
                signal_sources=WorkstreamSignalSources()),), registry_artifacts=(), bridge_client=bridge, programs_root=tmp_path)
    assert writes == []


def test_seeded_over_half_is_failed_and_drops_result(monkeypatch, tmp_path) -> None:
    now = [0.0]
    receipts = []
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: (WorkIQQueryPlan("first", "first"),))
    class Bridge:
        def probe(self): return AgencyCapabilities(available=True, has_workiq=True)
        def ask_workiq(self, question, **kwargs): return {"emails": []}
    def seeded(**kwargs):
        now[0] = 36
        return ("late",)
    monkeypatch.setattr(gather, "_run_seeded_source_resolution_pass", seeded)
    monkeypatch.setattr(gather, "_reroute_low_confidence_registry_artifacts", lambda **kwargs: kwargs["observed_signals"])
    monkeypatch.setattr(gather, "_run_m365_discovery_pass", lambda **_: ((), ()))
    gather._build_workiq_signals(program=_program(), program_id="demo",
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), items=(), workstreams=(),
        bridge=Bridge(), programs_root=tmp_path, plan_receipt_sink=receipts, workiq_clock=lambda: now[0])
    assert next(row for row in receipts if row.query_name == "seeded_resolution:1").status == "failed"
    assert next(row for row in receipts if row.query_name == "discovery:calendar").status == "finished"


def test_seeded_never_saves_after_stage_deadline(monkeypatch, tmp_path) -> None:
    from src.core.discovery_intent import SourceIntent, SourceIntentStatus, SourceRefKind
    from src.core.m365_discovery_support import RegistryIdCandidate
    now = [0.0]
    intent = SourceIntent(intent_id="intent-one", program_id="demo", workstream_id="demo",
        ref_kind=SourceRefKind.TEAMS_CHAT, display_name="Demo", normalized_name="demo",
        status=SourceIntentStatus.CANDIDATE_FOUND, created_at=datetime(2026, 10, 24, tzinfo=timezone.utc),
        updated_at=datetime(2026, 10, 24, tzinfo=timezone.utc))
    class Store:
        def __init__(self, *args): pass
        def bootstrap_intents(self, **kwargs): pass
        def list_intents(self): return (intent,)
    monkeypatch.setattr(gather, "SourceCandidateStore", Store)
    monkeypatch.setattr(gather, "_should_attempt_seeded_source_resolution", lambda **_: True)
    def discover(*args, **kwargs):
        now[0] = 65
        return (RegistryIdCandidate(discovered_id="native-one", label="Demo", source_url=None,
                                    exact_match=True, match_score=1),)
    monkeypatch.setattr(gather, "_discover_thread_id_candidates", discover)
    writes = []
    monkeypatch.setattr(gather, "_persist_seeded_source_discovery", lambda **kwargs: writes.append(kwargs) or SimpleNamespace(auto_resolve_candidate=None))
    budget = WorkIQRunBudget(10, 100, clock=lambda: now[0], retrieval_reserve_seconds=30)
    class Bridge:
        def probe(self): return AgencyCapabilities(available=True, has_workiq=True)
        def last_mcp_error(self):
            now[0] = 101
            return None
    bridge = DeadlineBoundWorkIQBridge(Bridge(), budget)
    with budget.query_scope("seeded"):
        gather._run_seeded_source_resolution_pass(program=_program(), program_id="demo",
            as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), workstreams=(Workstream(id="demo", name="Demo",
                signal_sources=WorkstreamSignalSources()),), registry_artifacts=(), bridge_client=bridge, programs_root=tmp_path)
    assert writes == []


def test_broad_spent_budget_never_enters_search(monkeypatch, tmp_path) -> None:
    from src.m365 import autonomous_registry_discovery as discovery
    receipts = []
    monkeypatch.setattr(discovery, "build_m365_discovery_queries", lambda **_: ("one",))
    monkeypatch.setattr(discovery, "discover_calendar_registry_artifacts", lambda **_: pytest.fail("unreached calendar"))
    monkeypatch.setattr(discovery, "discover_thread_registry_artifacts", lambda **_: pytest.fail("unreached thread"))
    budget = WorkIQRunBudget(1, 100, clock=lambda: 0, retrieval_reserve_seconds=30)
    budget.calls_made = 1
    bridge = DeadlineBoundWorkIQBridge(object(), budget)
    discovery.run_m365_discovery_pass(program_id="demo", as_of=datetime(2026, 10, 24, tzinfo=timezone.utc),
        workstreams=(), bridge_client=bridge, topic_router=None, programs_root=tmp_path,
        result_limit=25, plan_receipt_sink=receipts)
    assert all(row.status == "not_started" and row.received is None for row in receipts)


def test_broad_mail_counts_raw_rows_before_filtering(monkeypatch, tmp_path) -> None:
    from src.m365 import autonomous_registry_discovery as discovery
    from src.m365.graph_mail_client import MailRecord, MailSearchPage
    record = MailRecord(source_id="native-one", subject="fixture", sender=None, recipients=(),
        received_at="2026-10-24T09:00:00Z", web_url=None, preview=None, thread_id="thread-one")
    bridge = DeadlineBoundWorkIQBridge(object(), WorkIQRunBudget(10, 100, clock=lambda: 0))
    bridge.last_workiq_payload = {"emails": [{"id": "native-one"}, 7]}
    monkeypatch.setattr(discovery, "GraphMailClient", lambda _: SimpleNamespace(
        search_emails=lambda **_: MailSearchPage(records=(record,), next_cursor=None, source="workiq")))
    counts = {}
    router = SimpleNamespace(route_artifact=lambda **_: SimpleNamespace(
        workstream_id="demo", confidence=1, confidence_source="fixture", topics=(), reasoning="fixture"))
    artifacts, _ = discovery.discover_thread_registry_artifacts(source_hint="email", query="fixture", limit=5,
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), tracked_ids=set(),
        workstreams=(Workstream(id="demo", name="Demo"),), topic_router=router, recent_confirmed_signals={},
        recent_rejected_signals={}, recent_reassign_corrections={}, mail_client=None, teams_reader=None,
        bridge_client=bridge, record_counts=counts)
    assert len(artifacts) == 1
    assert counts["received"] == 2


@pytest.mark.parametrize(("now", "saved"), [(95, True), (101, False)])
def test_broad_writes_in_reserve_but_never_after_stage(monkeypatch, tmp_path, now, saved) -> None:
    from src.m365 import autonomous_registry_discovery as discovery
    from src.core.m365_registry_store import M365RegistryArtifact
    clock = [0.0]
    artifact = M365RegistryArtifact(artifact_id="thread:one", artifact_type="teams_chat",
        inferred_workstream="demo", confidence=1, confidence_source="fixture", pm_confirmed=False,
        promoted_to_workstreams_yaml=False, first_seen=datetime(2026, 10, 24).date(),
        last_seen=datetime(2026, 10, 24).date(), thread_id="native-one")
    monkeypatch.setattr(discovery, "build_m365_discovery_queries", lambda **_: ("one",))
    def calendar(**kwargs):
        clock[0] = 65
        return (artifact,), None
    monkeypatch.setattr(discovery, "discover_calendar_registry_artifacts", calendar)
    monkeypatch.setattr(discovery, "discover_thread_registry_artifacts", lambda **_: ((), None))
    writes = []
    monkeypatch.setattr(discovery, "upsert_m365_registry_artifacts", lambda *args, **kwargs: writes.append(args))
    original = discovery._discovery_receipt
    def receipt(*args, **kwargs):
        if args[0] == "discovery:teams":
            clock[0] = now
        return original(*args, **kwargs)
    monkeypatch.setattr(discovery, "_discovery_receipt", receipt)
    budget = WorkIQRunBudget(30, 100, clock=lambda: clock[0], retrieval_reserve_seconds=30)
    bridge = DeadlineBoundWorkIQBridge(object(), budget, max_call_timeout_seconds=60)
    discovery.run_m365_discovery_pass(program_id="demo", as_of=datetime(2026, 10, 24, tzinfo=timezone.utc),
        workstreams=(), bridge_client=bridge, topic_router=None, programs_root=tmp_path,
        result_limit=25, plan_receipt_sink=[])
    assert bool(writes) is saved


def test_broad_late_result_is_dropped_before_reserve_save(monkeypatch, tmp_path) -> None:
    from src.m365 import autonomous_registry_discovery as discovery
    from src.core.m365_registry_store import M365RegistryArtifact
    clock = [0.0]
    artifact = M365RegistryArtifact(artifact_id="thread:one", artifact_type="teams_chat",
        inferred_workstream="demo", confidence=1, confidence_source="fixture", pm_confirmed=False,
        promoted_to_workstreams_yaml=False, first_seen=datetime(2026, 10, 24).date(),
        last_seen=datetime(2026, 10, 24).date(), thread_id="native-one")
    monkeypatch.setattr(discovery, "build_m365_discovery_queries", lambda **_: ("one",))
    def calendar(**kwargs):
        clock[0] = 75
        return (artifact,), None
    monkeypatch.setattr(discovery, "discover_calendar_registry_artifacts", calendar)
    writes = []
    monkeypatch.setattr(discovery, "upsert_m365_registry_artifacts", lambda *args, **kwargs: writes.append(args))
    budget = WorkIQRunBudget(30, 100, clock=lambda: clock[0], retrieval_reserve_seconds=30)
    discovery.run_m365_discovery_pass(program_id="demo", as_of=datetime(2026, 10, 24, tzinfo=timezone.utc),
        workstreams=(), bridge_client=DeadlineBoundWorkIQBridge(object(), budget), topic_router=None,
        programs_root=tmp_path, result_limit=25, plan_receipt_sink=[])
    assert writes == []


def test_raw_count_unknown_and_deadline_fallbacks() -> None:
    from src.m365.autonomous_registry_discovery import _raw_record_count
    assert _raw_record_count({"other": 1}) is None
    assert DeadlineBoundWorkIQBridge._supports_deadline(object()) is False
    budget = WorkIQRunBudget(10, 100, clock=lambda: 0)
    class Bridge:
        def ask_workiq(self, question, *, timeout_seconds=None, deadline=None):
            return question
        def workiq_mcp_circuit_open(self): return True
    bridge = DeadlineBoundWorkIQBridge(Bridge(), budget)
    assert bridge.ask_workiq("fixture", use_cache=True) == "fixture"
    assert bridge.invoke_mcp_tool("workiq", "tool", {}) is None


@pytest.mark.parametrize(("limit", "expected"), [(30, 15), (60, 30), (100, 30)])
def test_gather_stage_reserve_is_explicit_and_capped(monkeypatch, limit, expected) -> None:
    budgets = []
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: (WorkIQQueryPlan("first", "first"),))
    class Bridge:
        def probe(self): return AgencyCapabilities(available=True, has_workiq=True)
        def ask_workiq(self, question, **kwargs): return {"emails": []}
    program = replace(_program(), m365=M365Config(enabled=True, retrieval=WorkIQRetrievalConfig(
        max_wall_clock_seconds=limit, max_calls_per_cycle=10)))
    gather._build_workiq_signals(program=program, program_id="demo",
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), items=(), workstreams=(),
        bridge=Bridge(), deadline_bridge_sink=budgets, workiq_clock=lambda: 0)
    assert budgets[0].budget.retrieval_reserve_seconds == expected
    assert WorkIQRunBudget(10, limit, clock=lambda: 0).retrieval_reserve_seconds == 0


def test_enrich_keeps_standalone_retrieval_timing(monkeypatch, tmp_path) -> None:
    from src.commands import enrich
    from src.m365.workiq_retriever import WorkIQRetrievalResult
    seen = []
    def retrieve(**kwargs):
        budget = kwargs["budget"] or WorkIQRunBudget(kwargs["max_calls"], kwargs["max_wall_clock_seconds"], clock=lambda: 0)
        seen.append((budget.max_wall_clock_seconds, budget.retrieval_reserve_seconds, budget.reserve_call()))
        return WorkIQRetrievalResult((), 0, 0, 0)
    monkeypatch.setattr("src.m365.workiq_retriever.retrieve_workiq_threads", retrieve)
    enrich._extract_per_thread_evidence(bridge=object(), entry={"id": "demo", "name": "Demo"},
        since_dt=datetime(2026, 10, 24, tzinfo=timezone.utc), as_of=datetime(2026, 10, 24, tzinfo=timezone.utc),
        retrieval_config=WorkIQRetrievalConfig(max_wall_clock_seconds=30, max_calls_per_cycle=10),
        edition="demo", programs_root=tmp_path)
    assert seen == [(30, 0, 30)]
