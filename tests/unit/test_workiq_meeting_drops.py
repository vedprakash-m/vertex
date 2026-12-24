from datetime import datetime, timezone
from types import SimpleNamespace

from src.commands import gather
from src.commands.gather_workiq_helpers import WorkIQQueryPlan
from src.core.models_v2 import ADOConfig, M365Config, Program
from src.m365.agency_bridge import AgencyCapabilities
from src.m365.graph_calendar_client import CalendarEventPage, CalendarEventRecord


def test_calendar_scope_mismatch_is_counted_before_payload(monkeypatch) -> None:
    receipts = []
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: (
        WorkIQQueryPlan("meeting_series:fixture", "fixture", mcp_tool="calendar_gather",
                        allowed_thread_ids=("series-one",)),))
    record = CalendarEventRecord(source_id=None, subject="fixture", organizer=None, start_at=None,
        end_at=None, location=None, web_url="https://teams.microsoft.com/l/meetup-join/19%3ameeting_other/0")
    monkeypatch.setattr(gather, "create_graph_calendar_client", lambda _: SimpleNamespace(
        search_events=lambda **_: CalendarEventPage(records=(record,), next_cursor=None, source="workiq")))
    class Bridge:
        def probe(self): return AgencyCapabilities(available=True, has_workiq=True)
    program = Program(schema_version="2.0", id="demo", name="Demo",
        ado=ADOConfig(organization="org", project="One", area_paths=(), work_item_types=(),
                      excluded_states=(), date_window_days=14), m365=M365Config(enabled=True))
    gather._build_workiq_signals(program=program, program_id="demo",
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), items=(), workstreams=(),
        bridge=Bridge(), plan_receipt_sink=receipts)
    receipt = next(row for row in receipts if row.status == "finished")
    assert (receipt.received, receipt.kept, receipt.discarded) == (1, 0, 1)
    assert receipt.discard_reasons == (("scope_mismatch", 1),)


def test_discovery_thread_reasons_distinguish_missing_and_duplicate(monkeypatch, tmp_path) -> None:
    from src.m365 import autonomous_registry_discovery as discovery
    from src.m365.graph_mail_client import MailRecord, MailSearchPage
    records = (
        MailRecord(source_id=None, subject="missing", sender=None, recipients=(), received_at=None, web_url=None, preview=None),
        MailRecord(source_id="native", subject="known", sender=None, recipients=(), received_at=None, web_url=None,
                   preview=None, thread_id="known"),
    )
    bridge = SimpleNamespace(last_workiq_payload={"emails": [None, {}, {}]}, last_mcp_error=lambda: None)
    client = SimpleNamespace(search_emails=lambda **_: MailSearchPage(records=records, next_cursor=None, source="workiq"))
    counts = {}
    discovery.discover_thread_registry_artifacts(source_hint="email", query="fixture", limit=5,
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), tracked_ids={"known"}, workstreams=(),
        topic_router=None, recent_confirmed_signals={}, recent_rejected_signals={}, recent_reassign_corrections={},
        mail_client=client, teams_reader=None, bridge_client=bridge, record_counts=counts)
    assert counts["received"] == 3
    assert counts["reason:no_identity"] == 1
    assert counts["reason:duplicate"] == 1
    assert counts["reason:no_usable_record"] == 1


def test_matching_calendar_record_still_requires_identity_and_safe_time() -> None:
    reasons = {}
    counts = {"kept": 0, "discarded": 0}
    signals = gather._signals_from_workiq_payload(payload={"meetings": [
        {"meetingId": "series-one", "startDateTime": "2026-10-24T09:00:00"}]},
        query_name="meeting_series:fixture", question="fixture", program_id="demo",
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), items_by_id={}, workstreams=(),
        allowed_thread_ids=("series-one",), record_counts=counts, discard_reasons=reasons)
    assert counts == {"kept": 0, "discarded": 1}
    assert reasons == {"no_identity": 1}
    assert len(signals) == 1 and signals[0].source == "system"


def test_graph_calendar_counts_malformed_rows_and_invalid_time_separately() -> None:
    from src.m365.graph_calendar_client import GraphCalendarClient
    page = GraphCalendarClient(object())._build_page({"events": [
        7, {"subject": "invalid", "start": {"dateTime": "invalid"}},
    ]})
    assert page.discarded_count == 2
    assert page.discard_reasons == (("no_usable_record", 1), ("no_time", 1))


def test_calendar_discovery_classifies_missing_and_duplicate_ids() -> None:
    from src.m365 import autonomous_registry_discovery as discovery
    records = (
        CalendarEventRecord(source_id=None, subject="missing", organizer=None, start_at=None, end_at=None,
                            location=None, web_url=None),
        CalendarEventRecord(source_id="known", subject="known", organizer=None, start_at=None, end_at=None,
                            location=None, web_url=None),
    )
    counts = {}
    discovery.discover_calendar_registry_artifacts(query="fixture", limit=5,
        as_of=datetime(2026, 10, 24, tzinfo=timezone.utc), tracked_ids={"known"}, workstreams=(),
        topic_router=None, recent_confirmed_signals={}, recent_rejected_signals={}, recent_reassign_corrections={},
        calendar_client=SimpleNamespace(search_events=lambda **_: CalendarEventPage(records, None, "workiq")),
        bridge_client=SimpleNamespace(last_mcp_error=lambda: None), record_counts=counts)
    assert counts["reason:no_identity"] == 1
    assert counts["reason:duplicate"] == 1
