from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from src.commands import gather
from src.commands.gather_pipeline import persistence_stage
from src.commands.gather_pipeline.models import PersistenceStageInput
from src.commands.gather_workiq_direct import fetch_direct_plan
from src.commands.gather_workiq_helpers import WorkIQQueryPlan
from src.core.file_stores import FileSignalStore
from src.core.keyword_topic_router import KeywordM365TopicRouter, M365RoutingDecision
from src.core.models import Confidence
from src.core.models_v2 import ADOConfig, AIConfig, Program, Signal, SignalReviewDecision, Workstream
from src.m365 import autonomous_registry_discovery as discovery
from src.m365.graph_calendar_client import GraphCalendarClient
from src.m365.workiq_direct import DirectFetchError, FetchPage, WorkIQDirectSession, _options, mail_path, next_path, unwrap_fetch
from src.m365.workiq_retriever import WorkIQRunBudget


NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)


def _workstreams() -> tuple[Workstream, ...]:
    return (Workstream(id="first", name="First", aliases=("f",)), Workstream(id="query", name="Query"))


def _record(identity: str, timestamp: str = "2026-12-24T10:00:00Z") -> dict:
    return {"id": identity, "conversationId": f"thread-{identity}", "subject": "for owner",
            "receivedDateTime": timestamp}


def _signal(identity: str, marked: bool = False) -> Signal:
    return Signal(id=identity, timestamp=NOW, source="workiq/email", program_id="acme",
                  workstream_id="query", entity_refs=(), text="Action: casey will follow up.",
                  raw_ref=f"email:{identity}", confidence=Confidence.MEDIUM,
                  metadata={"message_id": identity, **({"label_unverified": True} if marked else {})})


def test_short_alias_matches_whole_word_only() -> None:
    router = KeywordM365TopicRouter()
    for text in ("for owner", "offer", "after", "f2", "f_name"):
        decision = router.route_artifact(display_name=None, subject_or_title=text, participant_aliases=(),
                                         sample_text=None, workstream_profiles=_workstreams())
        assert decision.confidence == 0, text
    for text in ("f", "F update", "an f: update"):
        decision = router.route_artifact(display_name=None, subject_or_title=text, participant_aliases=(),
                                         sample_text=None, workstream_profiles=_workstreams())
        assert (decision.workstream_id, decision.confidence) == ("first", 0.08), text


def test_zero_score_keeps_queried_workstream() -> None:
    result = gather._signals_from_workiq_payload(payload={"emails": [_record("native")]}, query_name="mail",
        question="", program_id="acme", as_of=NOW, items_by_id={}, workstreams=_workstreams(),
        default_workstream_id="query", topic_router=KeywordM365TopicRouter())
    assert len(result) == 1
    assert (result[0].workstream_id, result[0].metadata["queried_workstream_id"],
            result[0].metadata["routed_workstream_id"]) == ("query", "query", None)


def test_unverified_label_is_not_sent_to_ai_extraction(tmp_path: Path) -> None:
    program = Program(schema_version="2.0", id="acme", name="Acme",
        ado=ADOConfig(organization="example", project="Acme", area_paths=(), work_item_types=(),
                       excluded_states=(), date_window_days=14), ai=AIConfig(enabled=True, budget_usd_per_run=0.25))
    store = FileSignalStore(programs_root=tmp_path)
    calls = []

    def run(signals: tuple[Signal, ...]) -> None:
        persistence_stage.run_persistence_stage(PersistenceStageInput(
            program=program, program_id="acme", workstreams=(), candidate_signals=signals,
            existing_signals=store.read("acme"), signal_store=store, current_time=NOW, programs_root=tmp_path,
            ai_action_extractor=lambda _program, values: (calls.append(values) if values else None) or ()))

    marked, ordinary = _signal("marked", True), _signal("ordinary")
    run((marked, ordinary))
    assert calls == [(ordinary,)]
    assert any(item.id == marked.id and item.metadata["label_unverified"] for item in store.read("acme"))
    store.append_review("acme", SignalReviewDecision(marked.id, "approved", NOW, "system"))
    run((marked,))
    assert calls == [(ordinary,)]
    system_marked = _signal("system-marked", True)
    store.append_review("acme", SignalReviewDecision(system_marked.id, "approved", NOW, "system"))
    run((system_marked,))
    assert calls == [(ordinary,)]
    auto_marked = _signal("auto-marked", True)
    store.append_review("acme", SignalReviewDecision(auto_marked.id, "approved", NOW, "auto_enforcement"))
    run((auto_marked,))
    assert calls == [(ordinary,)]
    store.append_review("acme", SignalReviewDecision(marked.id, "approved", NOW, "casey"))
    run((marked,))
    assert calls == [(ordinary,)]
    approved = _signal("approved", True)
    store.append_review("acme", SignalReviewDecision(approved.id, "approved", NOW, "casey"))
    run((approved,))
    assert calls == [(ordinary,), (approved,)]


def test_unverified_label_reaches_no_extractor_without_ai(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    program = Program(schema_version="2.0", id="acme", name="Acme",
        ado=ADOConfig(organization="example", project="Acme", area_paths=(), work_item_types=(),
                       excluded_states=(), date_window_days=14))
    store = FileSignalStore(programs_root=tmp_path)
    seen = []
    for name in ("extract_actions_from_signals", "extract_decisions_from_signals"):
        monkeypatch.setattr(persistence_stage, name, lambda values, **_: seen.append(tuple(values)) or ())
    ordinary = _signal("ordinary")
    persistence_stage.run_persistence_stage(PersistenceStageInput(
        program=program, program_id="acme", workstreams=(), candidate_signals=(_signal("marked", True), ordinary),
        existing_signals=(), signal_store=store, current_time=NOW, programs_root=tmp_path, ai_action_extractor=None))
    assert seen == [(ordinary,), (ordinary,)]


def test_ai_extraction_warning_names_category(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    program = SimpleNamespace(id="acme", ai=SimpleNamespace(enabled=True))
    signal = _signal("native")
    def fail(*args, **kwargs):
        raise persistence_stage.ActionExtractorError("private provider text")
    monkeypatch.setattr(persistence_stage.ActionExtractor, "from_program", fail)
    assert persistence_stage.extract_actions_with_ai(program, (signal,)) == ()
    assert "AI action extraction skipped: not configured." in caplog.text
    monkeypatch.setattr(persistence_stage.ActionExtractor, "from_program",
                        lambda _: SimpleNamespace(extract_actions=fail))
    assert persistence_stage.extract_actions_with_ai(program, (signal,)) == ()
    assert "AI action extraction skipped: failed." in caplog.text
    assert "private provider text" not in caplog.text


def test_calendar_discovery_drops_zero_score() -> None:
    bridge = SimpleNamespace(direct_session=SimpleNamespace(available=True, fetch=lambda path, **kwargs:
        FetchPage([{"id": "native", "seriesMasterId": "series", "subject": "for owner"}])),
        last_mcp_error=lambda: None)
    counts = {}
    artifacts, error = discovery.discover_calendar_registry_artifacts(query="", limit=10, as_of=NOW,
        tracked_ids=set(), workstreams=_workstreams(), topic_router=KeywordM365TopicRouter(),
        recent_confirmed_signals={}, recent_rejected_signals={}, recent_reassign_corrections={},
        calendar_client=GraphCalendarClient(bridge), bridge_client=bridge, record_counts=counts)
    assert (artifacts, error, counts["reason:zero_score"]) == ((), None, 1)


def test_mail_path_requires_date_bound() -> None:
    path = mail_path("casey / owner", date(2026, 12, 23))
    assert parse_qs(urlsplit(path).query)["$search"] == ['"casey owner AND received>=2026-12-23"']
    assert parse_qs(urlsplit(path).query)["$top"] == ["25"]
    assert next_path(path, path + "&$skip=1")
    assert next_path(path, path.replace("$top=25", "$top=10") + "&$skip=1")
    for invalid in (None, "", "2026-12-3", "2026-12-23T00:00:00Z", "2026-02-30"):
        with pytest.raises(DirectFetchError):
            mail_path("casey", invalid)
    for invalid in (path.replace("received%3E%3D", "received%3E"), path.replace("2026-12-23", "2026-02-30"),
                    path.replace("AND%20received", "OR%20received"), path.replace("%20AND%20received", "%20received"),
                    path.replace("casey%20owner", "casey%20owner%20AND%20received%3E%3D2026-12-23"),
                    path.replace("%22casey", "casey"), path.replace("casey%20owner", "casey%20%2F%20owner"),
                    path.replace("casey%20owner", "%20casey%20owner")):
        with pytest.raises(DirectFetchError):
            next_path(path, invalid + "&$skip=1")


def test_mail_search_plain_term_and_path_rejects_nonplain_terms() -> None:
    path = mail_path("casey: owner OR acme", date(2026, 12, 23))
    assert parse_qs(urlsplit(path).query)["$search"] == ['"casey owner or acme AND received>=2026-12-23"']
    assert parse_qs(urlsplit(mail_path("casey: owner_one acme", date(2026, 12, 23))).query)["$search"] == [
        '"casey owner_one acme AND received>=2026-12-23"']
    assert parse_qs(urlsplit(mail_path("casey AND OR NOT NEAR ONEAR XRANK WORDS owner", date(2026, 12, 23))).query)["$search"] == [
        '"casey and or not near onear xrank words owner AND received>=2026-12-23"']
    assert parse_qs(urlsplit(mail_path("candy ORbit NOTable owner", date(2026, 12, 23))).query)["$search"] == [
        '"candy ORbit NOTable owner AND received>=2026-12-23"']
    for term in ("casey OR owner", "subject:casey", "casey:owner"):
        altered = path.replace("casey%20owner%20or%20acme", term.replace(" ", "%20").replace(":", "%3A"))
        with pytest.raises(DirectFetchError, match="invalid_search"):
            _options(altered)
        with pytest.raises(DirectFetchError, match="invalid_cursor"):
            next_path(path, altered + "&$skip=1")


def test_missing_mail_label_evidence_is_unverified_but_empty_list_is_verified() -> None:
    def result(envelope: dict, record: dict, calendar: bool = False) -> dict:
        return unwrap_fetch({"isError": False, "structuredContent": {"results": [{
            "statusCode": 200, "data": {"value": [record]}, **envelope}]}}, calendar=calendar).records[0]

    assert result({}, {"id": "native"})["labelUnverified"] is True
    assert result({"sensitivityLabels": []}, {"id": "native"}).get("labelUnverified") is None
    assert result({}, {"id": "native", "sensitivityLabels": []}).get("labelUnverified") is None
    assert result({"sensitivityLabels": []}, {"id": "native", "sensitivityLabels": None})["labelUnverified"] is True
    assert result({}, {"id": "native"}, calendar=True).get("labelUnverified") is None
    assert result({}, {"id": "native"}, calendar=True).get("_direct_discard") is None


@pytest.mark.parametrize("key", ["isEncrypted", "encryptionEnabled", "encrypted", "encryption"])
def test_record_encryption_flag_discards_restricted_record(key: str) -> None:
    def result(flag: object, calendar: bool = False) -> dict:
        return unwrap_fetch({"isError": False, "structuredContent": {"results": [{
            "statusCode": 200, "sensitivityLabels": [], "data": {"value": [{
                "id": "native", key: flag}]} }]}}, calendar=calendar).records[0]

    assert result(True)["_direct_discard"] == "restricted_label"
    assert result(True, calendar=True)["_direct_discard"] == "restricted_label"
    assert result(False).get("_direct_discard") is None


def test_bounded_search_reads_past_older_page() -> None:
    calls = []
    class Session:
        available = True
        def fetch(self, path, **kwargs):
            calls.append(path)
            if len(calls) == 1:
                return FetchPage([_record("old", "2026-11-01T10:00:00Z")], path + "&$skip=1")
            return FetchPage([_record("in-window")])
    result = fetch_direct_plan(session=Session(), plan=WorkIQQueryPlan("feedback_search:casey", direct_terms=("casey",)),
        as_of=NOW, workstreams=(), budget=WorkIQRunBudget(1, 600))
    assert (result.pages, result.discarded, result.reason) == (2, {"outside_window": 1}, None)
    assert [item["id"] for item in result.payload["emails"]] == ["in-window"]
    assert len(calls) == 2
    assert all("received%3E%3D2026-12-16" in path for path in calls)


def test_discovery_drops_zero_score_threads() -> None:
    bridge = SimpleNamespace(direct_session=SimpleNamespace(available=True, fetch=lambda path, **kwargs:
        FetchPage([_record("native")])), last_mcp_error=lambda: None)
    counts = {}
    artifacts, error = discovery.discover_thread_registry_artifacts(source_hint="email", query="", limit=10,
        as_of=NOW, tracked_ids=set(), workstreams=_workstreams(), topic_router=KeywordM365TopicRouter(),
        recent_confirmed_signals={}, recent_rejected_signals={}, recent_reassign_corrections={},
        mail_client=None, teams_reader=None, bridge_client=bridge, record_counts=counts, direct_terms=("for",))
    assert (artifacts, error, counts["reason:zero_score"]) == ((), None, 1)


def test_direct_reads_do_not_use_question_call_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    session = WorkIQDirectSession()
    session._start = lambda deadline: None
    session._write = lambda *args: None
    session._read = lambda *args: {"isError": False, "structuredContent": {
        "results": [{"statusCode": 200, "data": {"value": [{"id": "native"}]}}]}}
    budget = WorkIQRunBudget(1, 600)
    assert budget.reserve_call() is not None
    assert session.fetch(mail_path("casey", date(2026, 12, 23)), budget=budget).records == [{"id": "native", "labelUnverified": True}]
    assert budget.calls_made == 1


def test_zero_score_does_not_reroute_registry(tmp_path: Path) -> None:
    from src.core.m365_registry_store import M365RegistryArtifact, load_m365_registry, upsert_m365_registry_artifacts
    artifact = M365RegistryArtifact(artifact_id="thread", artifact_type="email_thread", inferred_workstream="query",
        confidence=0.2, confidence_source="keyword", pm_confirmed=False, promoted_to_workstreams_yaml=False,
        first_seen=NOW.date(), last_seen=NOW.date(), thread_id="thread")
    upsert_m365_registry_artifacts("acme", artifacts=(artifact,), programs_root=tmp_path, as_of=NOW)
    signal = replace(_signal("native"), thread_id="thread")
    result = gather._reroute_low_confidence_registry_artifacts(program_id="acme", as_of=NOW,
        workstreams=_workstreams(), topic_router=KeywordM365TopicRouter(), observed_signals=(signal,),
        programs_root=tmp_path)
    assert result == (signal,)
    assert load_m365_registry("acme", tmp_path).artifacts == (artifact,)
