import json
import subprocess
import sys
from pathlib import Path

import pytest

from src.commands.gather_workiq_direct import fetch_direct_plan
from src.commands.gather_workiq_helpers import WorkIQQueryPlan
from src.m365.workiq_retriever import WorkIQRunBudget
from src.m365.workiq_direct import (
    DirectFetchError, WorkIQDirectSession, calendar_path, instances_path, mail_path,
    next_path, unwrap_fetch,
)


def _session(*, command: list[str], **kwargs) -> WorkIQDirectSession:
    session = WorkIQDirectSession(**kwargs)
    session._launch = lambda **options: subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                         stderr=subprocess.DEVNULL, **options)
    return session


def test_paths_refuse_injection_and_non_read_tools(tmp_path: Path) -> None:
    for value in ("../evil", "x?y", "https://example.com/x", "display name", "x/y", "x#y"):
        with pytest.raises(DirectFetchError):
            instances_path(value, "2026-12-24T00:00:00Z", "2026-12-25T00:00:00Z")
    for value in ("x\nbad", "x\"bad", "x'bad", "x\\bad", "x?bad", "x#bad"):
        with pytest.raises(DirectFetchError):
            mail_path(value, "2026-12-23")
    session = _session(command=[sys.executable, "-c", "raise Exception()"])
    for tool in ("create_entity", "update_entity", "delete_entity", "do_action", "call_function", "ask", "retrieve", "unknown"):
        with pytest.raises(DirectFetchError):
            session.fetch("/me/messages", tool=tool)
    for path in ("/me/messages/../events", "https://example.com/me/messages", "/me/events/x/instances/extra", "/me/chats/x/messages", "/me/messages?x=1"):
        with pytest.raises(DirectFetchError):
            session.fetch(path)
    assert session.process is None


def test_next_link_is_an_exact_bounded_continuation() -> None:
    base = mail_path("casey", "2026-12-23")
    good = base + "&$skiptoken=opaque%2B%3D"
    assert next_path(base, good) == good
    with pytest.raises(DirectFetchError, match="invalid_cursor"):
        next_path(str(base), good)
    for bad in (base, base + "&$skip=1&$skip=2", base + "&$skiptoken=a&$skip=1",
                base + "&other=1", base.replace("$top=25", "$top=26") + "&$skip=1",
                base.replace("casey", "owner") + "&$skip=1",
                "https://example.com" + base + "&$skip=1", base + "#fragment&$skip=1"):
        with pytest.raises(DirectFetchError):
            next_path(base, bad)
    smaller = base.replace("$top=25", "$top=10") + "&$skiptoken=opaque"
    assert next_path(base, smaller) == smaller


def test_adapter_preserves_status_and_rejects_invalid_envelopes() -> None:
    result = unwrap_fetch({"isError": False, "structuredContent": {"results": [{"statusCode": 200, "data": {"value": [
        {"id": "native", "webLink": "https://example.com/x", "organizer": {"emailAddress": {"address": "casey@example.com"}}}
    ], "@odata.nextLink": "cursor"}}]}})
    assert result.records[0]["webUrl"] == "https://example.com/x"
    assert result.records[0]["sender"] == "casey"
    assert result.next_link == "cursor"
    for value in ({"isError": True}, {"results": [{"statusCode": 400}]},
                  {"results": [{"statusCode": 200, "data": {}}]},
                  {"results": [{"statusCode": 200, "data": {"value": {}}}]}):
        with pytest.raises(DirectFetchError):
            unwrap_fetch(value)


def _server(tmp_path: Path, mode: str) -> list[str]:
    script = tmp_path / "server.py"
    script.write_text(
        "import json,sys,time\n"
        "mode=sys.argv[1]\n"
        "def send(value): print(json.dumps(value),flush=True)\n"
        "for line in sys.stdin:\n"
        " msg=json.loads(line); ident=msg.get('id')\n"
        " if msg['method']=='initialize':\n"
        "  if mode=='slow': time.sleep(.12)\n"
        "  if mode=='timeout': time.sleep(8)\n"
        "  if mode=='wrong': send({'jsonrpc':'2.0','id':99,'result':{}})\n"
        "  if mode=='queue':\n"
        "   for i in range(8): send({'jsonrpc':'2.0','id':99,'result':{}})\n"
        "  if mode=='badjson': print('not-json',flush=True)\n"
        "  send({'jsonrpc':'2.0','id':ident,'result':{}})\n"
        " elif msg['method']=='tools/call':\n"
        "  if mode=='late': send({'jsonrpc':'2.0','id':1,'result':{}})\n"
        "  if mode=='death': sys.exit(3)\n"
        "  if mode=='malformed': send({'jsonrpc':'2.0','id':ident,'result':[]}); continue\n"
        "  if mode=='rpcerror': send({'jsonrpc':'2.0','id':ident,'error':{}}); continue\n"
        "  if mode=='error': send({'jsonrpc':'2.0','id':ident,'result':{'isError':True,'structuredContent':{'results':[{'statusCode':400,'error':{'error':{'code':'BadRequest','message':'private'}}}]}}}); continue\n"
        "  data={'value':[{'id':'native'}]}\n"
        "  if mode=='paging' and '$skip' not in msg['params']['arguments']['entityUrls'][0]: data['@odata.nextLink']=msg['params']['arguments']['entityUrls'][0]+'&$skip=1'\n"
        "  if mode=='paging' and '$skip' in msg['params']['arguments']['entityUrls'][0]: send({'jsonrpc':'2.0','id':ident,'result':{'isError':True,'structuredContent':{'results':[{'statusCode':400}]}}}); continue\n"
        "  send({'jsonrpc':'2.0','id':ident,'result':{'isError':False,'structuredContent':{'results':[{'statusCode':200,'data':data}]}}})\n",
        encoding="utf-8",
    )
    return [sys.executable, str(script), mode]


@pytest.mark.parametrize("mode", ["slow", "wrong", "late"])
def test_session_waits_for_matching_ids(tmp_path: Path, mode: str) -> None:
    session = _session(command=_server(tmp_path, mode), start_timeout=10, call_timeout=10)
    try:
        assert session.fetch(mail_path("casey", "2026-12-23")).records == [{"id": "native", "labelUnverified": True}]
        assert session.fetch(mail_path("owner", "2026-12-23")).records == [{"id": "native", "labelUnverified": True}]
    finally:
        session.close()


@pytest.mark.parametrize("mode", ["timeout", "death", "malformed", "error"])
def test_session_discards_failures(tmp_path: Path, mode: str) -> None:
    session = _session(command=_server(tmp_path, mode), start_timeout=4 if mode == "timeout" else 10, call_timeout=10)
    try:
        with pytest.raises(DirectFetchError):
            session.fetch(mail_path("casey", "2026-12-23"))
        assert (session.process is None) if mode != "error" else (session.process is not None)
    finally:
        session.close()


def test_failed_second_page_is_incomplete(tmp_path: Path) -> None:
    session = _session(command=_server(tmp_path, "paging"), start_timeout=10, call_timeout=10)
    try:
        assert session.fetch(mail_path("casey", "2026-12-23")).next_link is not None
        with pytest.raises(DirectFetchError):
            session.fetch(next_path(mail_path("casey", "2026-12-23"), session.fetch(mail_path("casey", "2026-12-23")).next_link))
    finally:
        session.close()


def test_window_paths() -> None:
    assert "startDateTime=2026-12-24T00%3A00%3A00Z" in calendar_path("2026-12-24T00:00:00Z", "2026-12-25T00:00:00Z")


def _label_outcome(record: dict) -> str | None:
    return record.get("_direct_discard") or ("kept_unverified" if record.get("labelUnverified") else None)


@pytest.mark.parametrize(("labels", "reason"), [([{"name": "Highly Confidential"}], "restricted_label"),
    ([{"name": "ordinary", "encryptionEnabled": True}], "restricted_label"), ("bad", "kept_unverified"),
    ([{"name": "ordinary"}], None)])
def test_sensitivity_labels(labels: object, reason: str | None) -> None:
    result = unwrap_fetch({"isError": False, "structuredContent": {"results": [{"statusCode": 200,
        "sensitivityLabels": labels, "data": {"value": [{"id": "native"}]}}]}})
    assert _label_outcome(result.records[0]) == reason


def test_direct_mail_filters_window_edges_and_keeps_failure() -> None:
    from datetime import datetime, timezone
    from src.m365.workiq_direct import FetchPage
    class Fake:
        available = True
        def fetch(self, path: str, **kwargs: object) -> FetchPage:
            return FetchPage([{"id": "a", "receivedDateTime": "2026-12-24T00:00:00Z"},
                {"id": "b", "receivedDateTime": "2026-12-25T00:00:00Z"},
                {"id": "c", "receivedDateTime": "2026-12-23T17:00:00-07:00"}])
    result = fetch_direct_plan(session=Fake(), plan=WorkIQQueryPlan("feedback_search:casey", direct_terms=("casey",)),
        as_of=datetime(2026, 12, 24, tzinfo=timezone.utc), workstreams=(), budget=WorkIQRunBudget(10, 600), lookback=0)
    assert [item["id"] for item in result.payload["emails"]] == ["a", "c"]
    assert result.discarded == {"outside_window": 1}
    Fake.available = False
    assert fetch_direct_plan(session=Fake(), plan=WorkIQQueryPlan("feedback_search:casey"), as_of=datetime.now(timezone.utc),
        workstreams=(), budget=WorkIQRunBudget(10, 600)).reason == "not_read"


def test_gather_moved_lanes_never_ask_when_direct_start_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import datetime, timezone
    from src.commands import gather
    from src.core.models_v2 import ADOConfig, M365Config, Program
    from src.m365.agency_bridge import AgencyCapabilities
    class Bridge:
        def probe(self) -> AgencyCapabilities:
            return AgencyCapabilities(available=True, has_workiq=True)
        def ask_workiq(self, *args: object, **kwargs: object) -> object:
            raise AssertionError("question fallback")
    class Session:
        available = False
        def fetch(self, *args: object, **kwargs: object) -> object:
            raise AssertionError("unavailable session fetched")
    plans = (WorkIQQueryPlan("meeting_series:casey", mcp_tool="calendar_gather", native_id="native"),
             WorkIQQueryPlan("feedback_search:casey", direct_terms=("casey",)))
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: plans)
    program = Program(schema_version="2.0", id="demo", name="Demo",
        ado=ADOConfig(organization="org", project="One", area_paths=(), work_item_types=(), excluded_states=(), date_window_days=14),
        m365=M365Config(enabled=True))
    receipts = []
    gather._build_workiq_signals(program=program, program_id="demo", as_of=datetime.now(timezone.utc),
        items=(), workstreams=(), bridge=Bridge(), direct_session=Session(), plan_receipt_sink=receipts)
    assert [(row.route, row.status) for row in receipts if row.status == "not_read"] == [("direct_fetch", "not_read"), ("direct_fetch", "not_read")]


def test_direct_receipt_does_not_carry_an_earlier_question_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from src.commands import gather
    from src.core.models_v2 import ADOConfig, M365Config, Program
    from src.m365.agency_bridge import AgencyCapabilities
    from src.m365.workiq_direct import FetchPage

    bridge = SimpleNamespace(
        mcp_failure_category="nonzero_exit", deadline_error=None, last_mcp_error=lambda: "earlier question failed",
        probe=lambda: AgencyCapabilities(available=True, has_workiq=True))
    session = SimpleNamespace(available=True, fetch=lambda *a, **k: FetchPage([]))
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: (
        WorkIQQueryPlan("meeting_series:casey", mcp_tool="calendar_gather", native_id="native"),))
    program = Program(schema_version="2.0", id="demo", name="Demo",
        ado=ADOConfig(organization="org", project="One", area_paths=(), work_item_types=(), excluded_states=(), date_window_days=14),
        m365=M365Config(enabled=True))
    receipts = []
    gather._build_workiq_signals(program=program, program_id="demo", as_of=datetime.now(timezone.utc),
        items=(), workstreams=(), bridge=bridge, direct_session=session, plan_receipt_sink=receipts)
    finished = [row for row in receipts if row.query_name == "meeting_series:casey"][-1]
    assert (finished.status, finished.reason_category, finished.mcp_failure_category) == ("finished", None, None)


def test_calendar_discovery_never_promotes_occurrence_to_series() -> None:
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from src.m365 import autonomous_registry_discovery as discovery
    from src.m365.graph_calendar_client import GraphCalendarClient
    from src.m365.workiq_direct import FetchPage
    class Session:
        available = True
        def fetch(self, path: str, **kwargs: object) -> FetchPage:
            return FetchPage([{"id": "occurrence", "start": {"dateTime": "2026-12-24T00:00:00Z"}, "subject": "casey"}])
    class Bridge:
        direct_session = Session()
        def last_mcp_error(self) -> None:
            return None
    bridge = Bridge()
    result, error = discovery.discover_calendar_registry_artifacts(query="casey", limit=10,
        as_of=datetime.now(timezone.utc), tracked_ids=set(), workstreams=(), topic_router=None,
        recent_confirmed_signals={}, recent_rejected_signals={}, recent_reassign_corrections={},
        calendar_client=GraphCalendarClient(bridge), bridge_client=bridge)
    assert result == () and error is None


def test_typed_paths_reject_invalid_windows_limits_and_options() -> None:
    for start, end in (("bad", "bad"), ("2026-12-24", "2026-12-25"), ("2026-12-25T00:00:00Z", "2026-12-24T00:00:00Z")):
        with pytest.raises(DirectFetchError):
            calendar_path(start, end)
    for limit in (0, 26):
        with pytest.raises(DirectFetchError):
            mail_path("casey", "2026-12-23", limit)
    for limit in (0, 51):
        with pytest.raises(DirectFetchError):
            calendar_path("2026-12-24T00:00:00Z", "2026-12-25T00:00:00Z", limit)
        with pytest.raises(DirectFetchError):
            instances_path("native", "2026-12-24T00:00:00Z", "2026-12-25T00:00:00Z", limit)
    assert instances_path("native=", "2026-12-24T00:00:00Z", "2026-12-25T00:00:00Z").startswith("/me/events/native%3D/")


def test_direct_plan_paging_counts_labels_and_duplicate_cursor() -> None:
    from datetime import datetime, timezone
    from src.m365.workiq_direct import FetchPage
    class Session:
        available = True
        def fetch(self, path: str, **kwargs: object) -> FetchPage:
            if "$skip" not in path:
                return FetchPage([{"id": "native", "receivedDateTime": "2026-12-24T00:00:00Z"},
                                  {"id": "label", "_direct_discard": "restricted_label"}], path + "&$skip=1")
            return FetchPage([{"id": "native", "receivedDateTime": "2026-12-24T00:00:00Z"}])
    plan = WorkIQQueryPlan("newsletter_search:casey", direct_terms=("casey",))
    result = fetch_direct_plan(session=Session(), plan=plan, as_of=datetime(2026, 12, 24, tzinfo=timezone.utc),
        workstreams=(), budget=WorkIQRunBudget(10, 600), lookback=0)
    assert (result.received, result.pages, result.discarded) == (3, 2, {"restricted_label": 1, "duplicate": 1})


def test_adapter_refuses_invalid_entry_and_preserves_error_code() -> None:
    for value in ([], {"isError": False, "structuredContent": {"results": []}},
                  {"isError": False, "structuredContent": {"results": [{"statusCode": 200, "data": {"value": [7]}}]}}):
        with pytest.raises(DirectFetchError):
            unwrap_fetch(value)
    with pytest.raises(DirectFetchError) as error:
        unwrap_fetch({"isError": True, "structuredContent": {"results": [{"statusCode": 403, "error": {"error": {"code": "Forbidden"}}}]}})
    assert (error.value.status, error.value.code) == (403, "Forbidden")


def test_output_limits_exact_ids_and_raw_path_safety(tmp_path: Path) -> None:
    session = _session(command=_server(tmp_path, "wrong"), max_line_bytes=8, max_buffer_bytes=16, max_queue=1)
    with pytest.raises(DirectFetchError, match="reply_too_large"):
        session.fetch(mail_path("casey", "2026-12-23"))
    assert session.process is None
    for path in (mail_path("casey", "2026-12-23") + "#", mail_path("casey", "2026-12-23") + "\\", mail_path("casey", "2026-12-23") + "\x01", mail_path("casey", "2026-12-23") + "é"):
        with pytest.raises(DirectFetchError):
            session.fetch(path)
    assert session._valid_id(True) is False and session._valid_id("2") is False and session._valid_id(2) is True


def test_labels_absent_null_unknown_and_envelope_restriction_wins() -> None:
    def result(envelope: dict, record: dict) -> dict:
        return unwrap_fetch({"isError": False, "structuredContent": {"results": [{"statusCode": 200,
            "data": {"value": [record]}, **envelope}]}}).records[0]
    assert result({}, {})["labelUnverified"] is True
    assert result({"sensitivityLabels": None}, {})["labelUnverified"] is True
    assert result({}, {"sensitivityLabels": None})["labelUnverified"] is True
    assert result({"sensitivityLabels": [{"name": "Highly Confidential"}]}, {"sensitivityLabels": "bad"})["_direct_discard"] == "restricted_label"
    assert result({"sensitivityLabels": [{"name": "ordinary", "encrypted": False, "encryptionEnabled": True}]}, {})["_direct_discard"] == "restricted_label"


def test_projection_scrubs_before_routing_and_does_not_keep_extra_fields() -> None:
    record = {"id": "native", "conversationId": "thread", "subject": "casey@example.com", "bodyPreview": "owner_one@example.com",
              "sender": {"emailAddress": {"address": "casey@example.com"}}, "webLink": "https://example.com/x",
              "receivedDateTime": "2026-12-24T00:00:00Z", "body": "private", "other": "private"}
    projected = unwrap_fetch({"isError": False, "structuredContent": {"results": [{"statusCode": 200,
        "data": {"value": [record]}}]}}).records[0]
    assert "casey@example.com" not in projected["subject"] and "owner_one@example.com" not in projected["bodyPreview"]
    assert "body" not in projected and "other" not in projected


def test_present_invalid_cursor_and_noninteger_status_are_typed() -> None:
    for value in (None, "", 42):
        with pytest.raises(DirectFetchError, match="invalid_cursor"):
            unwrap_fetch({"isError": False, "structuredContent": {"results": [{"statusCode": 200,
                "data": {"value": [], "@odata.nextLink": value}}]}})
    for status in ("200", True, None):
        with pytest.raises(DirectFetchError, match="invalid_envelope"):
            unwrap_fetch({"isError": False, "structuredContent": {"results": [{"statusCode": status}]}})
    with pytest.raises(DirectFetchError, match="invalid_envelope"):
        unwrap_fetch({"isError": False})


def test_production_second_page_failure_and_page_limit() -> None:
    from datetime import datetime, timezone
    from src.m365.workiq_direct import FetchPage
    class Session:
        available = True
        def fetch(self, path: str, **kwargs: object) -> FetchPage:
            if "$skip" not in path:
                return FetchPage([{"id": "native", "receivedDateTime": "2026-12-24T00:00:00Z"}], path + "&$skip=1")
            raise DirectFetchError("provider_error", status=400)
    plan = WorkIQQueryPlan("feedback_search:casey", direct_terms=("casey",))
    budget = WorkIQRunBudget(10, 600)
    result = fetch_direct_plan(session=Session(), plan=plan, as_of=datetime(2026, 12, 24, tzinfo=timezone.utc),
        workstreams=(), budget=budget)
    assert (result.pages, result.received, result.reason) == (1, 1, "provider_error")
    assert budget.calls_made == 0
    limited = fetch_direct_plan(session=Session(), plan=plan, as_of=datetime.now(timezone.utc),
        workstreams=(), budget=WorkIQRunBudget(10, 600), page_limit=1)
    assert (limited.pages, limited.reason) == (1, "stopped_by_limit")


def test_native_identity_and_zoned_time_precede_dedupe() -> None:
    from datetime import datetime, timezone
    from src.m365.workiq_direct import FetchPage
    class Session:
        available = True
        def fetch(self, path: str, **kwargs: object) -> FetchPage:
            return FetchPage([{"id": "same", "receivedDateTime": "2026-12-24T00:00:00"},
                {"id": "same", "receivedDateTime": "2026-12-24T00:00:00Z"}, {"conversationId": "thread-only"}])
    result = fetch_direct_plan(session=Session(), plan=WorkIQQueryPlan("feedback_search:casey", direct_terms=("casey",)),
        as_of=datetime(2026, 12, 24, tzinfo=timezone.utc), workstreams=(), budget=WorkIQRunBudget(10, 600), lookback=0)
    assert [r["id"] for r in result.payload["emails"]] == ["same"]
    assert result.discarded == {"no_time": 1, "no_identity": 1}


def test_invalid_configured_terms_are_receipted_not_raised() -> None:
    from datetime import datetime, timezone
    class Session:
        available = True
        def fetch(self, *args: object, **kwargs: object) -> object:
            raise AssertionError("invalid term reached fetch")
    result = fetch_direct_plan(session=Session(), plan=WorkIQQueryPlan("subject_filter:casey", direct_terms=("bad?",)),
        as_of=datetime.now(timezone.utc), workstreams=(), budget=WorkIQRunBudget(10, 600))
    assert result.discarded == {"invalid_term": 1} and result.reason == "invalid_term"


def test_provider_error_in_valid_envelope_is_not_transport_failure(tmp_path: Path) -> None:
    session = _session(command=_server(tmp_path, "error"), start_timeout=10, call_timeout=10)
    try:
        with pytest.raises(DirectFetchError) as exc:
            session.fetch(mail_path("casey", "2026-12-23"))
        assert (exc.value.reason, exc.value.status, exc.value.code) == ("provider_error", 400, "BadRequest")
        assert session.process is not None
    finally:
        session.close()


def test_real_windows_child_process_is_reaped(tmp_path: Path) -> None:
    import os
    from time import monotonic
    from src.m365.workiq_process_tree import WorkIQProcessTree

    if os.name != "nt":
        pytest.skip("Windows process-tree contract")
    child = tmp_path / "child.py"
    child.write_text("import time; time.sleep(30)\n", encoding="utf-8")
    parent = tmp_path / "parent.py"
    parent.write_text("import subprocess,sys\np=subprocess.Popen([sys.executable,sys.argv[1]])\nprint(p.pid,flush=True)\n", encoding="utf-8")
    session = WorkIQDirectSession()
    session._tree = tree = WorkIQProcessTree()
    session.process = process = subprocess.Popen([sys.executable, str(parent), str(child)], stdin=subprocess.PIPE,
                                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **tree.launch_options())
    try:
        tree.attach(process)
        pid = int(process.stdout.readline().decode().strip())
        assert process.wait(timeout=5) == 0
    finally:
        session.close(monotonic() - 1)
    assert process.poll() is not None and session.process is None
    assert subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV"], timeout=5,
                          capture_output=True, text=True).stdout.count(str(pid)) == 0


def test_prefetch_snapshot_requires_direct_route(tmp_path: Path) -> None:
    from src.commands.gather_pipeline.workiq_prefetch_stage import resolve_workiq_signals, workiq_signals_to_payload
    from src.core.prefetch_store import write_prefetch_snapshot
    write_prefetch_snapshot(program_id="acme", channel="workiq", payload=workiq_signals_to_payload(()),
        watermark=None, completeness="complete", latency_ms=0, programs_root=tmp_path, ttl_seconds=3600)
    called = []
    assert resolve_workiq_signals(program_id="acme", programs_root=tmp_path, require_direct_route=True,
        live_fetch_fn=lambda: called.append(True) or ()) == ()
    assert called == [True]
    write_prefetch_snapshot(program_id="acme", channel="workiq", payload=workiq_signals_to_payload((), direct_route=True),
        watermark=None, completeness="complete", latency_ms=0, programs_root=tmp_path, ttl_seconds=3600)
    assert resolve_workiq_signals(program_id="acme", programs_root=tmp_path, require_direct_route=True,
        live_fetch_fn=lambda: called.append(False) or ()) == ()
    assert called == [True]


def test_recurring_series_dst_and_native_ids() -> None:
    from datetime import datetime, timezone
    from src.m365.workiq_direct import FetchPage
    class Session:
        available = True
        def fetch(self, path: str, **kwargs: object) -> FetchPage:
            assert "startDateTime=2026-10-31T00%3A00%3A00Z" in path
            assert "endDateTime=2026-11-03T00%3A00%3A00Z" in path
            return FetchPage([{"id": "occurrence-1", "seriesMasterId": "native", "start": {"dateTime": "2026-10-31T09:00:00", "timeZone": "Pacific Standard Time"}},
                              {"id": "occurrence-2", "seriesMasterId": "native", "start": {"dateTime": "2026-11-02T09:00:00", "timeZone": "Pacific Standard Time"}}])
    result = fetch_direct_plan(session=Session(), plan=WorkIQQueryPlan("meeting_series:casey", native_id="native"),
        as_of=datetime(2026, 11, 2, tzinfo=timezone.utc), workstreams=(), budget=WorkIQRunBudget(10, 600), lookback=2)
    assert len(result.payload["meetings"]) == 2
    assert [r["id"] for r in result.payload["meetings"]] == ["occurrence-1", "occurrence-2"]


def test_cursor_loop_parsed_identity_and_invalid_configured_series() -> None:
    from datetime import datetime, timezone
    from src.m365.workiq_direct import FetchPage
    class Session:
        available = True
        def fetch(self, path: str, **kwargs: object) -> FetchPage:
            return FetchPage([{"id": "native", "receivedDateTime": "2026-12-24T00:00:00Z"}],
                             path + "&$skip=1" if "$skip" not in path else path.replace("$skip=1", "$skip=%31"))
    result = fetch_direct_plan(session=Session(), plan=WorkIQQueryPlan("feedback_search:casey", direct_terms=("casey",)),
        as_of=datetime(2026, 12, 24, tzinfo=timezone.utc), workstreams=(), budget=WorkIQRunBudget(10, 600))
    assert result.reason == "invalid_cursor"
    result = fetch_direct_plan(session=Session(), plan=WorkIQQueryPlan("meeting_series:casey", native_id="https://example.com/x"),
        as_of=datetime.now(timezone.utc), workstreams=(), budget=WorkIQRunBudget(10, 600))
    assert result.reason == "invalid_identity"


def test_startup_is_timed_but_not_metered_as_a_call(tmp_path: Path) -> None:
    budget = WorkIQRunBudget(10, 600)
    session = _session(command=_server(tmp_path, "slow"), start_timeout=10, call_timeout=10)
    try:
        session.fetch(mail_path("casey", "2026-12-23"), budget=budget)
        assert budget.calls_made == 0
    finally:
        session.close()
    failed = _session(command=_server(tmp_path, "timeout"), start_timeout=.1, call_timeout=10)
    failed_budget = WorkIQRunBudget(10, 600)
    with pytest.raises(DirectFetchError):
        failed.fetch(mail_path("casey", "2026-12-23"), budget=failed_budget)
    assert failed_budget.calls_made == 0
    failed.close()


def test_discovery_uses_structured_terms_and_window() -> None:
    from datetime import datetime, timezone
    from src.m365 import autonomous_registry_discovery as discovery
    from src.m365.workiq_direct import FetchPage
    seen = []
    class Session:
        available = True
        def fetch(self, path: str, **kwargs: object) -> FetchPage:
            seen.append(path)
            return FetchPage([{"id": "native", "conversationId": "thread", "receivedDateTime": "2026-12-01T00:00:00Z"}])
    class Bridge:
        direct_session = Session()
        def last_mcp_error(self) -> None:
            return None
    counts = {}
    artifacts, error = discovery.discover_thread_registry_artifacts(source_hint="email", query="not a term",
        limit=5, as_of=datetime(2026, 12, 24, tzinfo=timezone.utc), tracked_ids=set(), workstreams=(),
        topic_router=None, recent_confirmed_signals={}, recent_rejected_signals={}, recent_reassign_corrections={},
        mail_client=None, teams_reader=None, bridge_client=Bridge(), record_counts=counts,
        direct_terms=("casey", "bad?"), lookback_days=2)
    assert len(seen) == 1 and "casey" in seen[0]
    assert artifacts == () and error == "invalid_term"
    assert counts["reason:outside_window"] == 1 and counts["reason:invalid_term"] == 1


def test_path_and_cursor_invalid_shapes_are_refused() -> None:
    from src.m365.workiq_direct import _options
    base = mail_path("casey", "2026-12-23")
    bad = ["/me/messages?bad", "/me/messages?$search=x&$top=2", "/me/messages?$search=%22casey%22&$top=0",
           "/me/messages?$search=%22casey%22&$select=bad&$top=2", base.replace("$top=10", "$top=0"),
           base + "&$filter=x", base + "&$skip=", base + "&$skip=bad",
           calendar_path("2026-12-24T00:00:00Z", "2026-12-25T00:00:00Z") + "&$search=x",
           "/me/calendarView?$select=id%2CseriesMasterId%2Cstart%2Cend%2Csubject%2Corganizer%2CwebLink%2CbodyPreview&$top=2"]
    for path in bad:
        try:
            _options(path)
        except (DirectFetchError, ValueError):
            pass
    for value in (None, "", 4, base + "&$skip=bad", base + "&$skiptoken=", base + "&$skip=1&$skiptoken=x"):
        with pytest.raises(DirectFetchError):
            next_path(base, value)


def test_label_shapes_and_sender_projection() -> None:
    from src.m365.workiq_direct import _label_state, project_record
    for value in ([7], [{"name": 4}], [{"name": "ordinary", "encrypted": "yes"}], {"labels": "bad"}):
        assert _label_state(value) == "unknown_label"
    assert _label_state({"labels": [{"displayName": "ordinary", "encrypted": False}]}) is None
    assert _label_state([{"name": "ordinary", "encrypted": False}, {"name": "Highly Confidential"}]) == "restricted_label"
    assert "casey@example.com" not in project_record({"from": {"address": "casey@example.com"}}, calendar=False)["from"]
    assert project_record({"organizer": {"name": "casey"}}, calendar=True)["sender"] == "casey"
    assert project_record({"sender": {"emailAddress": {"address": "invalid", "name": "Casey"}}},
                          calendar=False)["sender"] == "Casey"


def test_session_reader_rejects_protocol_and_queue_limits() -> None:
    from queue import Queue
    from time import monotonic
    session = WorkIQDirectSession()
    for value, reason in (({"jsonrpc": "2.0", "id": 2, "error": {}}, "protocol_error"),
                          ({"jsonrpc": "2.0", "id": 2, "result": []}, "invalid_response"),
                          (DirectFetchError("reply_too_large"), "reply_too_large")):
        session._queue = Queue()
        session._queue.put(value)
        with pytest.raises(DirectFetchError, match=reason):
            session._read(2, monotonic() + 1)
    session._queue = Queue()
    session._queue.put({"jsonrpc": "2.0", "id": True, "result": {}})
    session._queue.put({"jsonrpc": "2.0", "id": "2", "result": {}})
    session._queue.put({"jsonrpc": "2.0", "id": 2, "result": {}})
    assert session._read(2, monotonic() + 1) == {}


def test_discovery_page_limits_and_rejections() -> None:
    from src.m365.workiq_direct import FetchPage, discovery_fetch
    class Session:
        def fetch(self, path: str, **kwargs: object) -> FetchPage:
            return FetchPage([{"id": "native", "_direct_discard": "unknown_label"}], path + "&$skip=1")
    counts = {}
    records, reason = discovery_fetch(Session(), mail_path("casey", "2026-12-23"), object(), counts, page_limit=1)
    assert records == [] and reason == "stopped_by_limit" and counts["reason:unknown_label"] == 1
    assert discovery_fetch(None, mail_path("casey", "2026-12-23"), object(), {}, page_limit=0) == ([], "stopped_by_limit")
    class Loop(Session):
        def fetch(self, path: str, **kwargs: object) -> FetchPage:
            return FetchPage([], path + "&$skip=1" if "$skip" not in path else path.replace("$skip=1", "$skip=%31"))
    assert discovery_fetch(Loop(), mail_path("casey", "2026-12-23"), object(), {}, page_limit=3)[1] == "invalid_cursor"


def test_adapter_errors_and_discovery_budget_branches() -> None:
    from types import SimpleNamespace
    from src.m365.workiq_direct import FetchPage, discovery_fetch
    for envelope in ({"isError": True, "structuredContent": {}},
                     {"isError": True, "structuredContent": {"results": [{"statusCode": "400"}]}},
                     {"isError": False, "structuredContent": {"results": [{"statusCode": 404, "error": {"code": "NotFound"}}]}},
                     {"isError": False, "structuredContent": {"results": [{"statusCode": 400, "error": {"error": {"code": "BadRequest"}}}]}}):
        with pytest.raises(DirectFetchError):
            unwrap_fetch(envelope)
    class Session:
        def fetch(self, path: str, **kwargs: object) -> FetchPage:
            if "bad" in path:
                raise DirectFetchError("provider_error")
            return FetchPage([{"id": "native"}], "invalid" if "cursor" in path else None)
    assert discovery_fetch(Session(), mail_path("casey", "2026-12-23"), object(), None) == ([{"id": "native"}], None)
    assert discovery_fetch(Session(), mail_path("bad", "2026-12-23"), object(), None) == ([], "provider_error")
    assert discovery_fetch(Session(), mail_path("cursor", "2026-12-23"), object(), None) == ([{"id": "native"}], "invalid_cursor")
    budget = WorkIQRunBudget(1, 600)
    budget.started_at -= 600
    assert discovery_fetch(Session(), mail_path("casey", "2026-12-23"), SimpleNamespace(budget=budget), None)[1] == "stopped_by_limit"


def test_session_cleanup_and_reader_failures_are_bounded(tmp_path: Path) -> None:
    from queue import Queue
    from time import monotonic
    from src.m365 import workiq_direct
    session = WorkIQDirectSession()
    session._queue = Queue()
    session._queue.put({"jsonrpc": "1.0", "id": 2})
    session._queue.put({"jsonrpc": "2.0", "id": 2, "result": {}})
    assert session._read(2, monotonic() + 1) == {}
    session._queue = Queue()
    session._queue.put(None)
    session._started = True
    with pytest.raises(DirectFetchError, match="session_unavailable"):
        session._read(2, monotonic() + 1)
    assert session.death
    class Process:
        stdin = stdout = stderr = None
        def poll(self): return 0
        def wait(self, timeout): return 0
    session.process = Process()
    session.close()
    assert session.process is None
    session = _session(command=[str(tmp_path / "missing")], start_timeout=.1)
    with pytest.raises(DirectFetchError):
        session.fetch(mail_path("casey", "2026-12-23"))
    assert session.start_failure


@pytest.mark.parametrize("mode", ["badjson", "rpcerror", "queue"])
def test_reader_queue_and_invalid_json(tmp_path: Path, mode: str) -> None:
    session = _session(command=_server(tmp_path, mode), start_timeout=10, call_timeout=10,
        max_queue=1 if mode == "queue" else 64)
    if mode == "queue":
        from time import sleep
        write = session._write

        def write_then_let_replies_pile_up(*args):
            write(*args)
            sleep(.5)

        session._write = write_then_let_replies_pile_up
    try:
        if mode == "badjson":
            assert session.fetch(mail_path("casey", "2026-12-23")).records == [{"id": "native", "labelUnverified": True}]
        else:
            with pytest.raises(DirectFetchError):
                session.fetch(mail_path("casey", "2026-12-23"))
    finally:
        session.close()


def test_legacy_teams_error_scrubs_question_and_calendar_transcript() -> None:
    from types import SimpleNamespace
    from src.commands.gather_workiq_direct import legacy_plan_payload
    from src.m365.graph_calendar_client import CalendarEventPage, CalendarEventRecord
    class Bridge:
        def last_mcp_error(self): return "provider --question private timed out"
    budget = WorkIQRunBudget(10, 600)
    plan = WorkIQQueryPlan("teams_chat:casey", "private", mcp_tool="teams_chat")
    from src.m365 import teams_reader
    original = teams_reader.TeamsReader.search_messages
    teams_reader.TeamsReader.search_messages = lambda *a, **k: SimpleNamespace(records=())
    try:
        result = legacy_plan_payload(plan, Bridge(), 10, 10, budget, {})
        assert result[3] == "WorkIQ provider timed out."
    finally:
        teams_reader.TeamsReader.search_messages = original
    record = CalendarEventRecord("native", "casey", None, "2026-12-24T00:00:00Z", None, None, None, meeting_id="meeting")
    plan = WorkIQQueryPlan("meeting_series:casey", "private", mcp_tool="calendar_gather", include_transcripts=True)
    factory = lambda _: SimpleNamespace(search_events=lambda **_: CalendarEventPage((record,), None, "workiq"))
    transcript = lambda _: SimpleNamespace(get_transcript=lambda **_: SimpleNamespace(meeting_id="meeting", transcript_id="transcript",
        title="title", content="content", web_url="https://example.com", captured_at="2026-12-24T00:00:00Z"))
    result = legacy_plan_payload(plan, Bridge(), 10, 10, budget, {}, calendar_factory=factory, transcript_factory=transcript)
    assert result[0]["meetings"][0]["transcriptId"] == "transcript"


def test_legacy_calendar_preserves_scope_and_transcript_failure() -> None:
    from types import SimpleNamespace
    from src.commands.gather_workiq_direct import legacy_plan_payload
    from src.m365.graph_calendar_client import CalendarEventPage, CalendarEventRecord

    start = "2026-12-24T00:00:00Z"
    rows = (
        CalendarEventRecord("first", "casey", None, start, None, None, None, meeting_id="outside"),
        CalendarEventRecord("second", "casey", None, start, None, None, None, meeting_id="inside"),
        CalendarEventRecord(None, "casey", None, start, None, None, None, meeting_id="inside"),
    )
    plan = WorkIQQueryPlan("meeting_series:casey", "casey", mcp_tool="calendar_gather",
                           include_transcripts=True, allowed_thread_ids=("inside",))
    bridge = SimpleNamespace(last_mcp_error=lambda: "timed out", last_workiq_payload={"events": [{}, {}, {}, {}, {}]})
    budget = WorkIQRunBudget(10, 600)
    reasons = {}
    page = CalendarEventPage(rows, None, "workiq", discarded_count=1, discard_reasons=(("no_time", 1),))
    def calendar(_):
        return SimpleNamespace(search_events=lambda **kwargs: page)
    result, received, no_transcript, error = legacy_plan_payload(
        plan, bridge, 10, 10, budget, reasons, calendar_factory=calendar,
        transcript_factory=lambda _: SimpleNamespace(get_transcript=lambda **kwargs: None),
    )
    assert [entry["eventId"] for entry in result["meetings"]] == ["second"]
    assert (received, no_transcript, error) == (5, 1, "timed out")
    assert reasons == {"no_time": 1, "scope_mismatch": 1, "no_identity": 1}
    assert budget.incomplete_queries[plan.query_name] == "cut_off"

    page = CalendarEventPage((), None, "workiq")
    _, received, _, error = legacy_plan_payload(
        plan, bridge, 10, 10, budget, {}, calendar_factory=calendar, transcript_factory=lambda _: None,
    )
    assert received is None and error == "timed out"


def test_legacy_mail_reports_known_empty_result() -> None:
    from types import SimpleNamespace
    from src.commands.gather_workiq_direct import legacy_plan_payload

    plan = WorkIQQueryPlan("email_thread:casey", "casey", mcp_tool="search_emails")
    empty = SimpleNamespace(search_emails=lambda **kwargs: SimpleNamespace(records=()))
    result = legacy_plan_payload(plan, SimpleNamespace(last_mcp_error=lambda: None), 10, 10,
                                 WorkIQRunBudget(10, 600), {}, mail_factory=lambda _: empty)
    assert result == ({"emails": []}, 0, 0, None)


def test_session_defensive_cleanup_and_budget_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    from time import monotonic
    from src.m365 import workiq_direct
    session = WorkIQDirectSession()
    session._started = True
    session._start(monotonic() + 1)
    session._started = False
    session._failed = True
    with pytest.raises(DirectFetchError):
        session._start(monotonic() + 1)
    session._failed = False
    with pytest.raises(DirectFetchError):
        session._write({}, monotonic() + 1)
    class Stream:
        def close(self): raise OSError()
    class Process:
        stdin = stdout = stderr = Stream()
        def poll(self): return None
        def wait(self, timeout): raise subprocess.TimeoutExpired("x", timeout)
    session.process = Process()
    monkeypatch.setattr(workiq_direct.AgencyBridge, "_stop_process_bounded", lambda *a, **k: None)
    session.close(monotonic() + 1)
    assert session.process is None
    session.phase_deadline = monotonic() + 1
    session.close(monotonic() + 2)
    budget = WorkIQRunBudget(1, 600)
    budget.started_at -= 600
    with pytest.raises(DirectFetchError, match="stopped_by_limit"):
        session._fetch(mail_path("casey", "2026-12-23"), monotonic() + 1, budget)
    with pytest.raises(DirectFetchError, match="timeout"):
        session._fetch(mail_path("casey", "2026-12-23"), monotonic() - 1, None)


def test_path_and_cursor_edge_branches() -> None:
    from src.m365.workiq_direct import _options, _time
    base = mail_path("casey", "2026-12-23")
    for path in ("/me/messages?$search=%22casey%22&$select=bad&$top=2",
                 "/me/messages?$search=casey&$top=2",
                 "/me/messages?$search=%22casey%22&$select=id%2CconversationId%2CreceivedDateTime%2Csubject%2Csender%2CwebLink%2CbodyPreview&$top=2&$filter=x",
                 "/me/calendarView?$select=id%2CseriesMasterId%2Cstart%2Cend%2Csubject%2Corganizer%2CwebLink%2CbodyPreview&$top=2&startDateTime=x&endDateTime=y"):
        with pytest.raises(DirectFetchError):
            _options(path)
    with pytest.raises(DirectFetchError):
        _time("2026-12-24T00:00:00+01:00")
    with pytest.raises(DirectFetchError):
        next_path(base, "/me/calendarView?$skip=1")
    with pytest.raises(DirectFetchError):
        next_path(base, base + "&$skip=1&$skiptoken=x")


def test_direct_plan_empty_subject_and_budget_outcomes() -> None:
    from datetime import date, datetime, timezone
    from src.m365.workiq_direct import FetchPage
    class Session:
        available = True
        def fetch(self, path: str, **kwargs: object) -> FetchPage:
            if "badcursor" in path:
                return FetchPage([], "bad")
            return FetchPage([{"id": "native", "receivedDateTime": "2026-12-24T00:00:00Z", "subject": "other"}])
    plan = WorkIQQueryPlan("subject_filter:casey", direct_terms=("casey",), structured_window_start=date(2026, 12, 24),
        structured_window_end=date(2026, 12, 24))
    result = fetch_direct_plan(session=Session(), plan=plan, as_of=datetime(2026, 12, 24, tzinfo=timezone.utc),
        workstreams=(), budget=WorkIQRunBudget(10, 600))
    assert result.discarded == {"subject_mismatch": 1}
    budget = WorkIQRunBudget(1, 600)
    budget.started_at -= 600
    assert fetch_direct_plan(session=Session(), plan=plan, as_of=datetime.now(timezone.utc),
        workstreams=(), budget=budget).reason == "stopped_by_limit"
    class Unavailable:
        available = False
        start_failure = True
    assert fetch_direct_plan(session=Unavailable(), plan=plan, as_of=datetime.now(timezone.utc),
        workstreams=(), budget=WorkIQRunBudget(10, 600)).reason == "never_started"
    assert fetch_direct_plan(session=Session(), plan=WorkIQQueryPlan("feedback_search:casey", direct_terms=("badcursor",)),
        as_of=datetime.now(timezone.utc), workstreams=(), budget=WorkIQRunBudget(10, 600)).reason == "invalid_cursor"


def test_buffer_limit_and_write_timeout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from time import monotonic
    from src.m365 import workiq_direct
    session = _session(command=_server(tmp_path, "slow"), max_buffer_bytes=1, start_timeout=10)
    with pytest.raises(DirectFetchError, match="reply_too_large"):
        session.fetch(mail_path("casey", "2026-12-23"))
    session = WorkIQDirectSession()
    session.process = type("Process", (), {"stdin": object()})()
    monkeypatch.setattr(workiq_direct.AgencyBridge, "_write_stream_bounded", lambda *a, **k: False)
    with pytest.raises(DirectFetchError, match="timeout"):
        session._write({}, monotonic() + 1)
    from src.m365.workiq_direct import _time
    with pytest.raises(DirectFetchError):
        _time(None)


def test_remaining_safety_branches(monkeypatch: pytest.MonkeyPatch) -> None:
    from time import monotonic
    from src.m365 import workiq_direct
    from src.m365.workiq_direct import _options, validate_identity
    assert validate_identity("native") == "native"
    for path in ("/me/messages?$search=bad&$select=bad&$top=2", "/me/events/native/instances?bad",
                 "/me/messages?$search=%22casey%22&$select=id%2CconversationId%2CreceivedDateTime%2Csubject%2Csender%2CwebLink%2CbodyPreview&$top=2&$skip=1&$skip=2"):
        with pytest.raises((DirectFetchError, ValueError)):
            _options(path)
    with pytest.raises(DirectFetchError):
        next_path(mail_path("casey", "2026-12-23"), "/me/messages?bad")
    with pytest.raises(DirectFetchError):
        unwrap_fetch({"isError": True, "structuredContent": {"results": [{"statusCode": 400, "error": {"code": "BadRequest"}}]}})
    with pytest.raises(DirectFetchError):
        unwrap_fetch({"isError": False, "structuredContent": {"results": [{"statusCode": 200, "data": {"value": "bad"}}]}})
    session = WorkIQDirectSession()
    session._failed = True
    with pytest.raises(DirectFetchError):
        session.fetch(mail_path("casey", "2026-12-23"))
    session = WorkIQDirectSession()
    session.phase_deadline = monotonic() - 1
    with pytest.raises(DirectFetchError):
        with monkeypatch.context() as patch:
            patch.setattr(workiq_direct.subprocess, "Popen", lambda *a, **k: pytest.fail("expired launch"))
            session.fetch(mail_path("casey", "2026-12-23"))
    session = WorkIQDirectSession()
    session._lock.acquire()
    with pytest.raises(DirectFetchError):
        session.fetch(mail_path("casey", "2026-12-23"), deadline=monotonic() + .01)
    session._lock.release()
    class Process:
        stdin = stdout = stderr = None
        def poll(self): return 0
        def wait(self, timeout): raise OSError()
    session.process = Process()
    session.close()
    assert session.process is None


def test_default_launch_argv_is_pinned(monkeypatch: pytest.MonkeyPatch) -> None:
    from time import monotonic
    from src.m365 import workiq_direct
    seen = []
    def launch(command, **kwargs):
        seen.append(command)
        raise OSError()
    monkeypatch.setattr(workiq_direct.subprocess, "Popen", launch)
    with pytest.raises(DirectFetchError):
        WorkIQDirectSession()._start(monotonic() + 1)
    assert seen == [["agency", "mcp", "workiq", "--transport", "stdio"]]


def test_real_workiq_process_is_globally_forbidden() -> None:
    for command in (["agency", "mcp", "workiq", "--transport", "stdio"], ["workiq", "ask", "--question", "casey"]):
        with pytest.raises(RuntimeError, match="forbidden in tests"):
            sys.audit("subprocess.Popen", command[0], command, None, None)


def test_guard_refuses_alternate_launch_forms() -> None:
    from conftest import _audit_repo_write_guard

    for args in (("agency.exe", "agency --version"), (b"workiq.cmd", []),
                 ("other.exe", ["other.exe", "agency", "mcp", "workiq"])):
        with pytest.raises(RuntimeError, match="forbidden in tests"):
            _audit_repo_write_guard("subprocess.Popen", args)


def test_label_wrapper_and_conflicting_names_are_not_ignored() -> None:
    from src.m365.workiq_direct import _label_state

    assert _label_state({"labels": [], "encrypted": True}) == "restricted_label"
    assert _label_state({"name": "Public", "displayName": "Highly Confidential"}) == "restricted_label"
    assert _label_state({"labels": [], "name": "Public"}) == "unknown_label"


@pytest.mark.parametrize("labels,flag,expected", [
    ([], {}, None),
    ([{"displayName": "General", "id": "example"}], {}, None),
    ([{"name": "Public", "displayName": "Highly Confidential", "id": "example"}], {}, "restricted_label"),
    ([{"displayName": "General", "isEncrypted": True}], {}, "restricted_label"),
    ([], {"encrypted": True}, "restricted_label"),
    ([{"displayName": 123}], {}, "kept_unverified"),
    ([], {"resolution": None}, "kept_unverified"),
])
def test_provider_envelope_with_list_of_resource_label_wrappers(labels, flag, expected):
    result = unwrap_fetch({"isError": False, "structuredContent": {"results": [{
        "statusCode": 200, "data": {"value": [{"id": "native"}]},
        "sensitivityLabels": [
            {"resourcePath": "/value/0", "resolution": "resolved", "labels": labels, **flag},
            {"resourcePath": "/value/1", "resolution": "resolved", "labels": []},
        ],
    }]}})
    assert _label_outcome(result.records[0]) == expected


def test_resource_label_entries_apply_to_individual_mail_records():
    def wrapper(index, labels, resolution="resolved"):
        return {"resourcePath": f"/value/{index}", "resolution": resolution, "labels": labels}

    rows = [{"id": f"native{index}"} for index in range(25)]
    entries = [wrapper(index, [{"id": "example", "displayName": "General"}]) for index in range(25)]
    entries[0] = wrapper(0, [{"id": "example", "displayName": "Highly Confidential"}])
    entries[1] = wrapper(1, [], "unavailable")
    entries[2] = wrapper(2, [])
    def result():
        page = unwrap_fetch({"isError": False, "structuredContent": {"results": [{
            "statusCode": 200, "data": {"value": rows}, "sensitivityLabels": entries,
        }]}}, calendar=False)
        return [_label_outcome(row) for row in page.records]

    expected = ["restricted_label", "kept_unverified", *[None] * 23]
    assert result() == expected
    entries.pop()
    assert result() == [*expected[:-1], "kept_unverified"]
    entries[1]["resourcePath"] = "/value/25"
    assert result() == ["restricted_label", *["kept_unverified"] * 24]
    entries[0]["resourcePath"] = "/value/00"
    assert result() == ["restricted_label"] * 25


def test_unreadable_label_keeps_mail_marked_but_still_drops_meetings(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from src.commands import gather
    from src.core.models_v2 import ADOConfig, M365Config, Program
    from src.m365.agency_bridge import AgencyCapabilities

    now = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)

    def fetch(path, **_):
        rows = [{"id": name, "receivedDateTime": "2026-12-24T01:00:00Z", "subject": "casey update", "bodyPreview": name,
                 "start": {"dateTime": "2026-12-24T01:00:00", "timeZone": "UTC"}} for name in ("open", "unreadable", "secret")]
        labels = [{"resourcePath": "/value/0", "resolution": "resolved", "labels": [{"displayName": "General"}]},
                  {"resourcePath": "/value/1", "resolution": "unavailable", "labels": []},
                  {"resourcePath": "/value/2", "resolution": "resolved", "labels": [{"displayName": "Highly Confidential"}]}]
        return unwrap_fetch({"isError": False, "structuredContent": {"results": [{
            "statusCode": 200, "data": {"value": rows}, "sensitivityLabels": labels}]}}, calendar="messages" not in path)

    def native_ids(plan):
        monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: (plan,))
        signals = gather._build_workiq_signals(
            program=Program(schema_version="2.0", id="demo", name="Demo",
                ado=ADOConfig(organization="org", project="One", area_paths=(), work_item_types=(), excluded_states=(),
                              date_window_days=14), m365=M365Config(enabled=True)),
            program_id="demo", as_of=now, items=(), workstreams=(),
            bridge=SimpleNamespace(deadline_error=None, last_mcp_error=lambda: None,
                                   probe=lambda: AgencyCapabilities(available=True, has_workiq=True)),
            direct_session=SimpleNamespace(available=True, fetch=fetch), plan_receipt_sink=[])
        return {row.metadata["native_message_id"]: row.metadata.get("label_unverified")
                for row in signals if row.metadata and row.metadata.get("native_message_id")}

    mail = native_ids(WorkIQQueryPlan("feedback_search:casey", direct_terms=("casey",)))
    assert mail == {"open": None, "unreadable": True}
    meetings = native_ids(WorkIQQueryPlan("meeting_series:casey", mcp_tool="calendar_gather", native_id="native"))
    assert set(meetings) == {"open"}


def test_resource_index_is_not_confused_by_duplicate_message_ids():
    page = unwrap_fetch({"isError": False, "structuredContent": {"results": [{
        "statusCode": 200, "data": {"value": [{"id": "native"}, {"id": "native"}, {"id": "other"}]},
        "sensitivityLabels": [
            {"resourcePath": "/value/2", "resolution": "resolved", "labels": []},
            {"resourcePath": "/value/0", "resolution": "resolved", "labels": []},
            {"resourcePath": "/value/1", "resolution": "resolved", "labels": [{"displayName": "General", "encrypted": True}]},
        ],
    }]}}, calendar=False)
    assert [row.get("_direct_discard") for row in page.records] == [None, "restricted_label", None]


def test_projection_rebuilds_nested_fields_and_scrubs_selected_text() -> None:
    from src.m365.workiq_direct import project_record

    row = project_record({
        "subject": {"bad": "nested"}, "id": "native", "seriesMasterId": ["invalid"],
        "start": {"dateTime": "2026-12-24T00:00:00Z", "timeZone": "UTC", "extra": "private"},
        "end": {"dateTime": [], "timeZone": "UTC"},
        "organizer": {"emailAddress": {"name": "casey@example.com", "extra": "private"}},
        "webLink": "https://example.com/x?token=casey%40example.com",
    }, calendar=True)
    assert row["start"] == {"dateTime": "2026-12-24T00:00:00Z", "timeZone": "UTC"}
    assert row["sender"] != "casey@example.com"
    assert "casey" not in row["webUrl"]
    assert not {"subject", "seriesMasterId", "end"} & row.keys()


def test_late_dequeue_and_mixed_rpc_reply_are_refused() -> None:
    from time import monotonic

    reply = {"jsonrpc": "2.0", "id": 2, "result": {}}
    ticks = iter([0.0, 0.0, 2.0])
    session = WorkIQDirectSession(clock=lambda: next(ticks))
    session._queue.put(reply)
    with pytest.raises(DirectFetchError, match="timeout"):
        session._read(2, 1.0)
    session = WorkIQDirectSession()
    session._queue.put({**reply, "error": "invalid error type"})
    with pytest.raises(DirectFetchError, match="protocol_error"):
        session._read(2, monotonic() + 1)


def test_plain_valid_path_cannot_be_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.m365.workiq_direct import FetchRequest

    session = WorkIQDirectSession()
    monkeypatch.setattr(session, "_start", lambda *a: pytest.fail("untyped path reached transport"))
    with pytest.raises(DirectFetchError, match="invalid_path"):
        session.fetch(str(mail_path("casey", "2026-12-23")))
    with pytest.raises(DirectFetchError, match="invalid_path"):
        FetchRequest(str(mail_path("casey", "2026-12-23")), authority=object())


def test_plan_page_cap_before_next_term_and_independent_cursors() -> None:
    from datetime import datetime, timezone
    from src.m365.workiq_direct import FetchPage

    class Session:
        available = True

        def __init__(self):
            self.calls = []

        def fetch(self, path, **kwargs):
            assert "$top=25" in path
            self.calls.append(("casey" if "casey" in path else "owner_one", "$skip" in path))
            return FetchPage([], path + "&$skip=1" if "$skip" not in path else None)

    plan = WorkIQQueryPlan("feedback_search", "casey", discovery_terms=("casey", "owner_one"))
    def run(limit, max_calls=10):
        session = Session()
        result = fetch_direct_plan(session=session, plan=plan, as_of=datetime(2026, 12, 24, tzinfo=timezone.utc),
                                   workstreams=(), budget=WorkIQRunBudget(max_calls, 600), page_limit=limit)
        return session.calls, result.reason

    first = [("casey", False), ("owner_one", False)]
    assert run(2) == (first, "stopped_by_limit")
    every_page = first + [("casey", True), ("owner_one", True)]
    assert run(4, 1) == (every_page, None)
    assert run(4) == (every_page, None)


def test_mail_search_stops_at_the_window_and_at_the_deadline() -> None:
    from datetime import datetime, timezone
    from src.m365.workiq_direct import FetchPage

    def run(dates, seconds_per_page):
        now = [0.0]
        served = []

        class Session:
            available = True

            def fetch(self, path, **kwargs):
                assert kwargs["deadline"] == budget.absolute_deadline()
                served.append(path)
                now[0] += seconds_per_page
                return FetchPage([{"id": f"m{len(served)}", "receivedDateTime": dates[len(served) - 1]}],
                                 path.split("&$skiptoken")[0] + f"&$skiptoken=page{len(served)}" if len(served) < len(dates) else None)

        budget = WorkIQRunBudget(1, 600, clock=lambda: now[0])
        with budget.query_scope("feedback_search:casey"):
            result = fetch_direct_plan(
                session=Session(), plan=WorkIQQueryPlan("feedback_search:casey", direct_terms=("casey",)),
                as_of=datetime(2026, 12, 24, tzinfo=timezone.utc), workstreams=(), budget=budget)
        return len(served), len(result.payload["emails"]), result.reason, budget.incomplete_queries

    dates = ["2026-12-23T00:00:00Z", "2026-12-16T12:00:00Z", "2026-12-20T00:00:00Z",
             "2026-12-01T00:00:00Z", "2026-11-30T00:00:00Z"]
    assert run(dates, 1) == (5, 2, None, {})
    assert run(dates, 400) == (2, 1, "stopped_by_limit", {"feedback_search:casey": "cut_off"})


def test_timeout_during_a_read_is_recorded_as_cut_off() -> None:
    from datetime import datetime, timezone
    now = [0.0]

    class Session:
        available = True

        def fetch(self, path, *, deadline):
            now[0] = deadline
            raise DirectFetchError("timeout")

    budget = WorkIQRunBudget(1, 600, clock=lambda: now[0])
    with budget.query_scope("feedback_search:casey"):
        result = fetch_direct_plan(
            session=Session(), plan=WorkIQQueryPlan("feedback_search:casey", direct_terms=("casey",)),
            as_of=datetime(2026, 12, 24, tzinfo=timezone.utc), workstreams=(), budget=budget)
    assert result.reason == "timeout"
    assert budget.incomplete_queries == {"feedback_search:casey": "cut_off"}


def test_mail_search_keeps_names_with_common_punctuation() -> None:
    assert "%22casey%20owner%20acme%20AND%20received%3E%3D2026-12-23%22" in mail_path("casey / owner acme", "2026-12-23")
    assert "%22acme%20casey%20owner%20AND%20received%3E%3D2026-12-23%22" in mail_path("acme (casey & owner)", "2026-12-23")
    assert "%22acme%20update%20AND%20received%3E%3D2026-12-23%22" in mail_path("[acme] update", "2026-12-23")
    for value in ("()", 'casey" OR "owner', "casey\\"):
        with pytest.raises(DirectFetchError, match="invalid_term"):
            mail_path(value, "2026-12-23")


def test_empty_mail_page_finishes_as_a_candidate_search() -> None:
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from src.m365.workiq_direct import FetchPage

    result = fetch_direct_plan(
        session=SimpleNamespace(available=True, fetch=lambda *a, **k: FetchPage([])),
        plan=WorkIQQueryPlan("feedback_search:casey", direct_terms=("casey",)),
        as_of=datetime(2026, 12, 24, tzinfo=timezone.utc), workstreams=(), budget=WorkIQRunBudget(10, 600),
    )
    assert (result.payload, result.pages, result.reason) == ({"emails": []}, 1, None)


def test_discovery_rotates_mail_terms_before_a_broad_continuation() -> None:
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from src.m365.autonomous_registry_discovery import discover_thread_registry_artifacts
    from src.m365.workiq_direct import FetchPage

    calls = []

    def fetch(path, **kwargs):
        assert "$top=25" in path
        calls.append("casey" if "casey" in path else "owner_one")
        return FetchPage([], path + "&$skip=1" if "$skip" not in path else None)

    counts = {}
    records, reason = discover_thread_registry_artifacts(
        source_hint="email", query="casey", limit=2, as_of=datetime(2026, 12, 24, tzinfo=timezone.utc),
        tracked_ids=set(), workstreams=(), topic_router=None, recent_confirmed_signals={},
        recent_rejected_signals={}, recent_reassign_corrections={}, mail_client=None, teams_reader=None,
        bridge_client=SimpleNamespace(direct_session=SimpleNamespace(available=True, fetch=fetch)),
        record_counts=counts, direct_terms=("casey", "owner_one"),
    )
    assert (records, reason, calls, counts["pages"]) == ((), None, ["casey", "owner_one", "casey", "owner_one"], 4)


@pytest.mark.parametrize("continuation", ["valid", "untrusted"])
def test_calendar_discovery_retains_candidate_when_capped(continuation: str) -> None:
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from src.core.models_v2 import Workstream
    from src.m365.autonomous_registry_discovery import discover_calendar_registry_artifacts
    from src.m365.graph_calendar_client import GraphCalendarClient
    from src.m365.workiq_direct import FetchPage

    def fetch(path, **kwargs):
        assert "$top=50" in path
        return FetchPage([{"id": "occurrence", "seriesMasterId": "native", "subject": "casey",
                           "start": {"dateTime": "2026-12-24T00:00:00Z"}}],
                         path + "&$skip=1" if continuation == "valid" else "untrusted")

    bridge = SimpleNamespace(direct_session=SimpleNamespace(available=True, fetch=fetch))
    decision = SimpleNamespace(workstream_id="acme", confidence=0.7, confidence_source="keyword",
                               topics=(), reasoning="casey")
    counts = {}
    records, reason = discover_calendar_registry_artifacts(
        query="casey", limit=1, as_of=datetime(2026, 12, 24, tzinfo=timezone.utc),
        tracked_ids=set(), workstreams=(Workstream(id="acme", name="acme", area_paths=()),),
        topic_router=SimpleNamespace(route_artifact=lambda **kwargs: decision), recent_confirmed_signals={},
        recent_rejected_signals={}, recent_reassign_corrections={}, calendar_client=GraphCalendarClient(bridge),
        bridge_client=bridge, record_counts=counts,
    )
    assert ([record.series_id for record in records], reason, counts["pages"]) == (["native"], "stopped_by_limit", 1)


def test_duplicate_keys_are_refused_in_nested_reply(tmp_path: Path) -> None:
    script = tmp_path / "duplicate.py"
    script.write_text(
        "import sys\n"
        "sys.stdin.readline()\n"
        "print('{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{}}',flush=True)\n"
        "sys.stdin.readline(); sys.stdin.readline()\n"
        "print('{\"jsonrpc\":\"2.0\",\"id\":2,\"result\":{\"value\":0,\"value\":1}}',flush=True)\n",
        encoding="utf-8",
    )
    session = _session(command=[sys.executable, str(script)])
    with pytest.raises(DirectFetchError, match="protocol_error"):
        session.fetch(mail_path("casey", "2026-12-23"))
    assert session.process is None


def test_delayed_reader_is_bound_to_original_session(monkeypatch: pytest.MonkeyPatch) -> None:
    import io
    from threading import Lock
    from time import monotonic
    from types import SimpleNamespace
    from src.m365 import workiq_direct

    pending = []
    responses = iter([b'{"old":true}\n', b'{"new":true}\n'])
    monkeypatch.setattr(workiq_direct, "threading", SimpleNamespace(
        Lock=Lock, Thread=lambda **kwargs: SimpleNamespace(start=lambda: pending.append(kwargs["target"]))))
    monkeypatch.setattr(workiq_direct, "WorkIQProcessTree", lambda: SimpleNamespace(
        launch_options=dict, attach=lambda process: None))
    session = WorkIQDirectSession()
    monkeypatch.setattr(session, "_launch", lambda **opts: SimpleNamespace(stdout=io.BytesIO(next(responses))))
    monkeypatch.setattr(session, "_write", lambda value, end: None)
    monkeypatch.setattr(session, "_read", lambda identity, end: {})
    session._start(monotonic() + 5)
    old_queue = session._queue
    session._started, session.death, session._id = False, True, 99
    session._start(monotonic() + 5)
    pending[0]()
    assert old_queue.get_nowait()[1] == {"old": True}
    assert session._queue.empty()
    assert session._buffered[0] == 0 and not session.death and session._id == 1
    pending[1]()
    assert session._queue.get_nowait()[1] == {"new": True}


def test_process_group_stop_does_not_depend_on_root_poll(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace
    from src.m365 import workiq_process_tree

    seen = []
    def killpg(pid, sig):
        seen.append((pid, sig))
        raise ProcessLookupError
    monkeypatch.setattr(workiq_process_tree, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(workiq_process_tree, "os", SimpleNamespace(killpg=killpg))
    monkeypatch.setattr(workiq_process_tree, "signal", SimpleNamespace(SIGKILL=9))
    tree = workiq_process_tree.WorkIQProcessTree()
    assert tree.launch_options() == {"start_new_session": True}
    tree.attach(SimpleNamespace(pid=25))
    tree.stop()
    tree.stop()
    assert seen == [(25, workiq_process_tree.signal.SIGKILL)]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows job API")
@pytest.mark.parametrize("failure", ["CreateJobObjectW", "SetInformationJobObject", "AssignProcessToJobObject", "NtResumeProcess"])
def test_windows_job_fails_closed(monkeypatch: pytest.MonkeyPatch, failure: str) -> None:
    from types import SimpleNamespace
    from src.m365 import workiq_process_tree

    seen = []
    def api(_dll, name, *_types):
        def call(*_args):
            seen.append(name)
            if name == "NtResumeProcess":
                return int(name == failure)
            return int(name != failure)
        return call
    monkeypatch.setattr(workiq_process_tree, "_windows_api", api)
    killed = []
    with pytest.raises(OSError):
        tree = workiq_process_tree.WorkIQProcessTree()
        try:
            tree.attach(SimpleNamespace(pid=25, _handle=2, kill=lambda: killed.append(True)))
        finally:
            tree.stop()
    assert ("CloseHandle" in seen) == (failure != "CreateJobObjectW")
    assert bool(killed) == (failure in {"AssignProcessToJobObject", "NtResumeProcess"})


def test_calendar_discovery_validates_raw_series_at_utc_boundary() -> None:
    from datetime import datetime
    from types import SimpleNamespace
    from src.m365 import autonomous_registry_discovery as discovery
    from src.m365.graph_calendar_client import GraphCalendarClient
    from src.m365.workiq_direct import FetchPage

    def fetch(path, **kwargs):
        assert "startDateTime=2026-12-24T00%3A00%3A00Z" in path
        assert "endDateTime=2026-12-25T00%3A00%3A00Z" in path
        return FetchPage([{"id": "occurrence", "seriesMasterId": "https://example.com/native",
                           "start": {"dateTime": "2026-12-24T05:00:00Z"}, "subject": "casey"}])
    bridge = SimpleNamespace(direct_session=SimpleNamespace(available=True, fetch=fetch))
    counts = {}
    result, error = discovery.discover_calendar_registry_artifacts(
        query="casey", limit=10, as_of=datetime.fromisoformat("2026-12-23T22:00:00-08:00"), tracked_ids=set(),
        workstreams=(), topic_router=None, recent_confirmed_signals={}, recent_rejected_signals={},
        recent_reassign_corrections={}, calendar_client=GraphCalendarClient(bridge), bridge_client=bridge,
        record_counts=counts, lookback_days=0,
    )
    assert result == () and error is None and counts["reason:no_identity"] == 1


def test_discovery_keeps_workstream_terms_even_when_rendered_queries_match(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from src.core.models_v2 import Workstream, WorkstreamSignalSources
    from src.m365 import autonomous_registry_discovery as discovery

    keywords = tuple(f"casey{index}" for index in range(8))
    workstreams = tuple(Workstream(
        id=f"acme{days}", name="acme", area_paths=(),
        signal_sources=WorkstreamSignalSources(workiq_keywords=(*keywords, f"owner_{days}"),
                                              workiq_discovery_lookback_days=days),
    ) for days in (2, 3))
    calls = []

    def load_thread(**kwargs):
        if kwargs["source_hint"] == "email":
            calls.append((kwargs["direct_terms"][-1], kwargs["lookback_days"]))
        return (), None

    monkeypatch.setattr(discovery, "discover_thread_registry_artifacts", load_thread)
    monkeypatch.setattr(discovery, "discover_calendar_registry_artifacts", lambda **kwargs: ((), None))
    discovery.run_m365_discovery_pass(
        program_id="acme", as_of=datetime(2026, 12, 24, tzinfo=timezone.utc), workstreams=workstreams,
        bridge_client=SimpleNamespace(direct_session=SimpleNamespace(available=True)),
        topic_router=None, programs_root=tmp_path, result_limit=12,
    )
    assert calls == [("owner_2", 2), ("owner_3", 3)]


@pytest.mark.parametrize("status", ["failed", "stopped_by_limit", "death_mid_run"])
def test_channel_degrades_from_terminal_receipt_without_diagnostic(tmp_path, monkeypatch, status):
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from src.commands import gather
    from src.core.gather_run_manifest import WorkIQPlanReceipt
    from src.core.models_v2 import ADOConfig, M365Config, Program
    from tests.support.gather_config_fixture import seed_gather_program

    seed_gather_program(tmp_path / "programs")
    monkeypatch.setenv("VERTEX_DB_PATH", str(tmp_path / "db"))
    program = Program(schema_version="3.0", id="acme", name="acme",
                      ado=ADOConfig(organization="example", project="example", area_paths=(),
                                    work_item_types=("Feature",), excluded_states=(),
                                    date_window_days=14, api_timeout_seconds=30),
                      m365=M365Config(enabled=True, prefer_agency=True))
    monkeypatch.setattr(gather, "_load_program_context", lambda *a, **k: (program, ()))
    monkeypatch.setattr(gather, "_load_freshness_thresholds", lambda *a, **k: (14, 30))

    def build(**kwargs):
        kwargs["plan_receipt_sink"].append(WorkIQPlanReceipt(0, "subject_filter", "fetch", status, 0))
        return ()

    monkeypatch.setattr(gather, "_build_workiq_signals", build)
    result = gather.gather_program(
        "acme", as_of=datetime(2026, 12, 24, tzinfo=timezone.utc), programs_root=tmp_path / "programs",
        loader=lambda *a, **k: ((), 0), freshness_loader=lambda *a, **k: ((), 0),
        include_workiq=True, bridge_factory=lambda: SimpleNamespace(),
    )
    outcome = next(row for row in result.channel_outcomes if row.channel == "workiq")
    assert outcome.degraded and outcome.degrade_reason == "WorkIQ query incomplete: subject_filter."
