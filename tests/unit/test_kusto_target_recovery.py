from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.commands import gather
from src.core.exceptions import AuthError, CredentialExpired, QueryError
from src.core.failure_taxonomy import FailureCategory, classify_exception, safe_failure_suffix
from src.core.gather_state_store import load_gather_state
from src.core.integration_types import KustoResultSet
from src.core.journal import read_signals
from src.core.metric_models import MetricSourceBinding
from src.core.models_v2 import ADOConfig, KustoConfig, KustoQuery, Program
from src.core.reality_store import RealityStore


NOW = datetime(2026, 5, 10, 8, tzinfo=timezone.utc)
CLUSTER = "https://cluster.test"


def _query(query_id: str, database: str, *, kpi: bool = False) -> KustoQuery:
    return KustoQuery(id=query_id, cluster=CLUSTER, database=database, kql="Metrics", section="Synthetic",
        render_as="table", confidence="high", program_ids=("synthetic",), validated=True,
        refresh_on_gather=kpi, metric_id="synthetic.good" if kpi else None,
        result_column="Value" if kpi else None)


def _run(monkeypatch, tmp_path: Path, signals, kpis, failures, *, charts=(), progress=None, probe_failed=True):
    from tests.support.gather_config_fixture import seed_gather_program

    root = tmp_path / "programs"
    seed_gather_program(root, "synthetic")
    db = tmp_path / "vertex-db"
    monkeypatch.setenv("VERTEX_DB_PATH", str(db))
    program = Program(schema_version="2.0", id="synthetic", name="Synthetic",
        ado=ADOConfig(organization="synthetic", project="synthetic", area_paths=(), work_item_types=("Feature",),
                      excluded_states=("Removed",), date_window_days=14),
        kusto=KustoConfig(enabled=True))
    monkeypatch.setattr(gather, "_load_program_context", lambda *_a, **_k: (program, ()))
    monkeypatch.setattr(gather, "_load_freshness_thresholds", lambda *_a, **_k: (14, 30))
    monkeypatch.setattr(gather, "_resolve_uil_channel_binding_for_gather", lambda *_a, **_k: None)
    monkeypatch.setattr(gather, "_VERTEX_CHARTS_ENABLED", bool(charts))
    if charts:
        import src.commands.chart_gather as chart_gather
        monkeypatch.setattr(chart_gather, "_VERTEX_CHARTS_ENABLED", True)
        monkeypatch.setattr(chart_gather, "_load_chart_queries", lambda *_a, **_k: charts)
        monkeypatch.setattr(chart_gather, "_evict_chart_caches", lambda *_a: 0)
    monkeypatch.setattr(gather, "_load_kusto_queries", lambda *_a, **_k: signals)
    monkeypatch.setattr(gather, "_load_refresh_kpi_queries", lambda *_a, **_k: kpis)
    monkeypatch.setattr(gather, "build_live_kusto_query_probe",
                        lambda: lambda _queries: frozenset({(CLUSTER, "BadDb")} if probe_failed else ()))
    calls = []
    def execute(query):
        calls.append(query.id)
        if query.id in failures:
            value = failures[query.id]
            if isinstance(value, BaseException):
                raise value
            return value
        return [{"Value": 7 if query.id == "good-kpi" else 1}]
    monkeypatch.setattr(gather, "build_live_kusto_query_executor", lambda **_: execute)
    store = RealityStore("synthetic", db_root=db)
    store.initialize()
    store.upsert_metric_source_binding(MetricSourceBinding(
        binding_id="synthetic-good", metric_id="synthetic.good", program_id="synthetic",
        source_kind="kusto", cluster=CLUSTER, database="GoodDb", kql_template="Metrics", result_column="Value"))
    artifacts = gather.gather_program("synthetic", as_of=NOW, programs_root=root,
        loader=lambda *_a, **_k: ((), 0), freshness_loader=lambda *_a, **_k: ((), 0), include_kusto=True,
        progress_callback=progress)
    return artifacts, calls, store, root


def test_probe_failed_target_retries_real_queries_and_sibling_database(monkeypatch, tmp_path: Path) -> None:
    signals = (_query("good-signal", "GoodDb"), _query("bad-first", "BadDb"), _query("bad-second", "BadDb"))
    artifacts, calls, _, root = _run(monkeypatch, tmp_path, signals, (), {})
    assert calls == ["good-signal", "bad-first", "bad-second"]
    assert {signal.metadata["query_id"] for signal in read_signals("synthetic", programs_root=root)} == {
        "good-signal", "bad-first", "bad-second"}
    assert not artifacts.integration_errors


@pytest.mark.parametrize(("error", "category", "exception_name"), [
    (PermissionError("private-provider-detail"), FailureCategory.PERMISSION, "PermissionError"),
    (TimeoutError("private-provider-detail"), FailureCategory.QUERY_TIMEOUT, "TimeoutError"),
    (QueryError("authentication required private-provider-detail"), FailureCategory.TRANSIENT_AUTH, "QueryError"),
    (QueryError("author private-provider-detail"), FailureCategory.UNKNOWN, "QueryError"),
])
def test_failed_probe_target_keeps_independent_signals_and_observations(
    monkeypatch, tmp_path: Path, error: Exception, category: FailureCategory, exception_name: str,
) -> None:
    outer = QueryError("private-wrapper-detail")
    outer.__cause__ = error
    signals = (_query("good-signal", "GoodDb"), _query("bad-first", "BadDb"))
    kpis = (_query("good-kpi", "GoodDb", kpi=True), _query("bad-second", "BadDb", kpi=True))
    artifacts, calls, store, root = _run(monkeypatch, tmp_path, signals, kpis, {"bad-first": outer})
    dead = category in {FailureCategory.TRANSIENT_AUTH, FailureCategory.PERMISSION, FailureCategory.NETWORK}
    assert calls == (["good-signal", "bad-first", "good-kpi"] if dead else
                     ["good-signal", "bad-first", "good-kpi", "bad-second"])
    persisted = read_signals("synthetic", programs_root=root)
    assert {signal.metadata["query_id"] for signal in persisted if signal.metadata and "query_id" in signal.metadata} == {
        "good-signal", "good-kpi", *(() if dead else ("bad-second",))}
    assert [item.value_num for item in store.list_metric_observations("synthetic.good")] == [7]
    state = load_gather_state("synthetic", programs_root=root)
    assert state.query_states["bad-first"]["is_degraded"]
    assert state.query_states["bad-second"]["is_degraded"] is dead
    assert state.query_states["bad-second"]["last_cycle_succeeded"] is not dead
    assert state.query_states["good-signal"]["last_cycle_succeeded"] and state.query_states["good-kpi"]["last_cycle_succeeded"]
    errors = [item for item in artifacts.integration_errors if item.source == "kusto"]
    assert len(errors) == 1 and errors[0].failure_category is category
    assert CLUSTER in errors[0].message and "BadDb" in errors[0].message and exception_name in errors[0].message
    assert "private" not in errors[0].message
    assert bool(errors[0].operator_action and "auth setup" in errors[0].operator_action) is (category is FailureCategory.TRANSIENT_AUTH)


def test_auth_taxonomy_requires_explicit_authentication_wording() -> None:
    for text in ("auth setup", "author", "oauth", "authoritative"):
        assert classify_exception(text).category is FailureCategory.UNKNOWN
    assert classify_exception("authentication required").category is FailureCategory.TRANSIENT_AUTH
    assert classify_exception("auth failed").category is FailureCategory.TRANSIENT_AUTH
    assert classify_exception("auth error").category is FailureCategory.TRANSIENT_AUTH
    assert classify_exception(AuthError("authentication required")).category is FailureCategory.TRANSIENT_AUTH
    assert "authentication" in safe_failure_suffix(AuthError("authentication required"))


def test_real_auth_error_keeps_gather_sign_in_advice(monkeypatch, tmp_path: Path) -> None:
    artifacts, _, _, _ = _run(monkeypatch, tmp_path, (_query("bad-first", "BadDb"),), (),
                              {"bad-first": AuthError("opaque")})
    errors = [item for item in artifacts.integration_errors if item.source == "kusto"]
    assert len(errors) == 1 and errors[0].failure_category is FailureCategory.TRANSIENT_AUTH
    assert errors[0].operator_action and "auth setup" in errors[0].operator_action


def test_failed_probe_target_admission_refusal_keeps_independent_signals(monkeypatch, tmp_path: Path) -> None:
    invalid = KustoResultSet(query_id="wrong", rows=({"Value": 1},), observed_at=NOW)
    signals = (_query("good-signal", "GoodDb"), _query("bad-first", "BadDb"))
    artifacts, _, _, root = _run(monkeypatch, tmp_path, signals, (), {"bad-first": invalid})
    assert {signal.metadata["query_id"] for signal in read_signals("synthetic", programs_root=root)
            if signal.metadata and "query_id" in signal.metadata} == {"good-signal"}
    errors = [item for item in artifacts.integration_errors if item.source == "kusto"]
    assert len(errors) == 1 and errors[0].failure_category is FailureCategory.CONTRACT_REFUSAL


def test_failed_probe_target_declared_time_refusal_keeps_independent_signals(monkeypatch, tmp_path: Path) -> None:
    from src.core.kusto_declared import parse_declaration
    bad = replace(_query("bad-first", "BadDb"), evidence_contract=parse_declaration({"source_time_column": "Timestamp"}))
    bad = replace(bad, evidence_contract=parse_declaration({"source_time_column": "Timestamp", "time_order": "ascending"}))
    artifacts, _, _, root = _run(monkeypatch, tmp_path, (_query("good-signal", "GoodDb"), bad), (),
                                 {"bad-first": [{"Timestamp": "unparseable"}]})
    assert {signal.metadata["query_id"] for signal in read_signals("synthetic", programs_root=root)
            if signal.metadata and "query_id" in signal.metadata} == {"good-signal"}
    errors = [item for item in artifacts.integration_errors if item.source == "kusto"]
    assert len(errors) == 1 and errors[0].failure_category is FailureCategory.CONTRACT_REFUSAL


@pytest.mark.parametrize(("error", "category"), [
    (ConnectionError("private"), FailureCategory.NETWORK),
    (TimeoutError("private"), FailureCategory.QUERY_TIMEOUT),
])
def test_direct_connection_and_timeout_failures_stay_target_local(monkeypatch, tmp_path: Path, error, category) -> None:
    artifacts, _, _, root = _run(monkeypatch, tmp_path,
        (_query("good-signal", "GoodDb"), _query("bad-first", "BadDb")), (), {"bad-first": error})
    assert {signal.metadata["query_id"] for signal in read_signals("synthetic", programs_root=root)
            if signal.metadata and "query_id" in signal.metadata} == {"good-signal"}
    assert [item.failure_category for item in artifacts.integration_errors if item.source == "kusto"] == [category]


def test_probe_passed_dead_target_skips_later_queries() -> None:
    dead = {}
    labels = set()
    skipped = {}
    def execute(query):
        if query.id == "first":
            raise QueryError("403 forbidden")
        return [{"Value": 1}]
    executor = gather._make_cluster_filtered_executor(execute, frozenset(), dead_targets=dead,
                                                       failed_target_labels=labels, skipped_queries=skipped)
    with pytest.raises(QueryError, match="403"):
        executor(_query("first", "BadDb"))
    with pytest.raises(QueryError, match="not run"):
        executor(_query("second", "BadDb"))
    assert dead[(CLUSTER, "baddb")] == "permission" and skipped["second"]
    assert executor(_query("good", "GoodDb")) == [{"Value": 1}]


def test_probe_failed_target_credential_expiry_keeps_renewal(monkeypatch, tmp_path: Path) -> None:
    artifacts, _, _, root = _run(monkeypatch, tmp_path, (_query("bad-first", "BadDb"),), (),
                                 {"bad-first": CredentialExpired("private-provider-detail")})
    state = load_gather_state("synthetic", programs_root=root)
    assert "vertex doctor --adapter-cert" in state.query_states["bad-first"]["last_error"]
    errors = [item for item in artifacts.integration_errors if item.source == "kusto"]
    assert "vertex doctor --adapter-cert" in errors[0].operator_action and "private" not in repr(errors)


@pytest.mark.parametrize("probe_failed", [False, True])
@pytest.mark.parametrize(("kind", "failure", "dead"), [
    ("sign-in", AuthError("private-provider"), True),
    ("access", QueryError("403 Forbidden: credential lacks access private-provider"), True),
    ("connection", ConnectionError("private-provider"), True),
    ("syntax", QueryError("syntax error private-provider"), False),
    ("timeout", TimeoutError("private-provider"), False),
    ("contract", QueryError("declared result contract private-provider"), False),
    ("empty", [], False),
])
def test_target_failure_matrix_keeps_siblings_and_only_dead_targets_skip(
    monkeypatch, tmp_path: Path, probe_failed: bool, kind: str, failure, dead: bool,
) -> None:
    signals = (_query("good-signal", "GoodDb"), _query("bad-first", "BadDb"), _query("bad-second", "BadDb"))
    artifacts, calls, _, root = _run(monkeypatch, tmp_path, signals, (), {"bad-first": failure},
                                     probe_failed=probe_failed)
    assert ("bad-second" in calls) is not dead
    state = load_gather_state("synthetic", programs_root=root)
    assert state.query_states["good-signal"]["last_cycle_succeeded"] is True
    assert any(signal.metadata and signal.metadata.get("query_id") == "good-signal"
               for signal in read_signals("synthetic", programs_root=root))
    if dead:
        assert "not run" in state.query_states["bad-second"]["last_error"]
    elif kind != "empty":
        assert state.query_states["bad-second"]["last_cycle_succeeded"] is True
    assert "private-provider" not in repr(state.query_states) and "private-provider" not in repr(artifacts.integration_errors)


def test_kpi_general_failure_saves_fixed_text_and_typed_cause(monkeypatch, tmp_path: Path) -> None:
    artifacts, _, _, root = _run(monkeypatch, tmp_path, (), (_query("good-kpi", "GoodDb", kpi=True),),
        {"good-kpi": RuntimeError("private-provider")}, probe_failed=False)
    state = load_gather_state("synthetic", programs_root=root)
    saved = state.query_states["good-kpi"]
    assert saved["last_error"] == "KPI query failed."
    assert saved["failure_category"] == "unknown" and saved["failure_exception"] == "RuntimeError"
    assert "private-provider" not in repr(state.query_states) and "private-provider" not in repr(artifacts.integration_errors)


def test_kpi_stage_handles_direct_credential_expiry() -> None:
    from src.commands.gather_pipeline.ado_kpi_stage import build_kusto_kpi_signals
    from src.commands.gather_pipeline.kusto_query_helpers import record_kusto_query_state
    state = {}
    def execute(_query):
        raise CredentialExpired("private-provider")
    program = Program(schema_version="2.0", id="synthetic", name="Synthetic")
    assert not build_kusto_kpi_signals(queries=(_query("kpi", "GoodDb", kpi=True),), program=program,
        program_id="synthetic", as_of=NOW, workstreams=(), executor=execute, ado_client_factory=lambda *a, **k: None,
        normalize_ado_team_name_fn=lambda *a, **k: None, record_kusto_query_state_fn=record_kusto_query_state,
        build_kusto_kpi_signal_fn=lambda **k: None, summarize_pull_requests_fn=lambda *a, **k: None,
        pull_request_provider_ref_fn=lambda *a, **k: None, pull_request_entity_refs_fn=lambda *a, **k: (),
        query_state_sink=state)
    assert state["kpi"]["failure_category"] == "transient_auth"
    assert state["kpi"]["failure_exception"] == "CredentialExpired"
    assert "private-provider" not in state["kpi"]["last_error"]


@pytest.mark.parametrize("probe_failed", [False, True])
def test_invalid_kpi_numeric_value_is_query_local(monkeypatch, tmp_path: Path, probe_failed: bool) -> None:
    artifacts, _, _, root = _run(monkeypatch, tmp_path, (_query("good-signal", "GoodDb"),),
        (_query("bad-kpi", "BadDb", kpi=True),), {"bad-kpi": [{"Value": "bad"}]}, probe_failed=probe_failed)
    state = load_gather_state("synthetic", programs_root=root)
    assert "finite numeric value" in state.query_states["bad-kpi"]["last_error"]
    assert any(signal.metadata and signal.metadata.get("query_id") == "good-signal"
               for signal in read_signals("synthetic", programs_root=root))
    assert any(item.failure_category is not None for item in artifacts.integration_errors if item.source == "kusto")


def test_unbound_kpi_runtime_error_saves_fixed_diagnostic(monkeypatch, tmp_path: Path) -> None:
    artifacts, _, _, root = _run(monkeypatch, tmp_path, (), (_query("bad-kpi", "BadDb"),),
        {"bad-kpi": RuntimeError("private-provider")})
    state = load_gather_state("synthetic", programs_root=root)
    assert state.query_states["bad-kpi"]["last_error"] == "KPI query failed."
    assert state.query_states["bad-kpi"]["failure_exception"] == "RuntimeError"
    assert "private-provider" not in repr(artifacts.integration_errors)


def test_explicit_http_status_wins_over_scope_words() -> None:
    assert classify_exception("401 Unauthorized: token scope private").category is FailureCategory.TRANSIENT_AUTH
    assert classify_exception("403 Forbidden: token scope private").category is FailureCategory.PERMISSION


@pytest.mark.parametrize("probe_failed", [False, True])
def test_distinct_target_failures_report_each_category_and_advice(monkeypatch, tmp_path: Path, probe_failed: bool) -> None:
    signals = (_query("good-signal", "GoodDb"), _query("bad-first", "BadDb"),
               _query("bad-second", "BadDb"), _query("bad-third", "BadDb"))
    artifacts, calls, _, root = _run(monkeypatch, tmp_path, signals, (),
        {"bad-first": QueryError("syntax error private-provider"), "bad-second": QueryError("403 forbidden private-provider")},
        probe_failed=probe_failed)
    assert calls == ["good-signal", "bad-first", "bad-second"]
    errors = [item for item in artifacts.integration_errors if item.source == "kusto"]
    assert [item.failure_category for item in errors] == [FailureCategory.SCHEMA_DRIFT, FailureCategory.PERMISSION]
    assert "channels" in errors[0].operator_action and "scope audit" in errors[1].operator_action
    assert any(signal.metadata and signal.metadata.get("query_id") == "good-signal"
               for signal in read_signals("synthetic", programs_root=root))


def test_cached_dead_chart_records_skip_and_degrades_stage(monkeypatch, tmp_path: Path) -> None:
    from src.core.chart_cache_store import chart_cache_contract_identity, write_chart_cache
    chart = replace(_query("bad-chart", "BadDb"), render_as="chart_image", chart_config={"type": "line"})
    write_chart_cache("synthetic", chart.id, [{"Value": 1}], NOW, "synthetic",
        programs_root=tmp_path / "programs", pii_prescrubbed=True, query_contract_hash=chart_cache_contract_identity(chart))
    artifacts, calls, _, _ = _run(monkeypatch, tmp_path, (_query("bad-first", "BadDb"),), (),
        {"bad-first": QueryError("403 forbidden")}, charts=(chart,))
    assert "bad-chart" not in calls
    assert artifacts.chart_results[0].cache_hit and "not run" in artifacts.chart_results[0].error
    assert any(item.source == "charts" and "not run" in item.message for item in artifacts.integration_errors)
    assert next(item for item in artifacts.channel_outcomes if item.channel == "charts").degraded


def test_explicit_permission_wins_over_general_credential_word() -> None:
    assert classify_exception("403 Forbidden: credential lacks access").category is FailureCategory.PERMISSION


def test_kpi_credential_expiry_saves_fixed_renewal_diagnostic(monkeypatch, tmp_path: Path) -> None:
    artifacts, _, _, root = _run(monkeypatch, tmp_path, (), (_query("good-kpi", "GoodDb", kpi=True),),
        {"good-kpi": CredentialExpired("private-provider-detail", auth_method="private-method", connector="private-connector")})
    state = load_gather_state("synthetic", programs_root=root)
    diagnostic = state.query_states["good-kpi"]["last_error"]
    assert "credential expired" in diagnostic.lower() and "vertex doctor --adapter-cert" in diagnostic
    assert "private" not in diagnostic and "private" not in repr(artifacts.integration_errors)


def test_typed_auth_follows_status_and_phrase_boundaries() -> None:
    for text in ("preauth error", "reauth failed", "authz error"):
        assert classify_exception(text).category is FailureCategory.UNKNOWN
    assert classify_exception(AuthError("opaque")).category is FailureCategory.TRANSIENT_AUTH
    assert classify_exception(CredentialExpired("opaque")).category is FailureCategory.TRANSIENT_AUTH
    error = AuthError("opaque")
    error.status_code = 403
    assert classify_exception(error).category is FailureCategory.PERMISSION
    assert classify_exception(AuthError("403 forbidden")).category is FailureCategory.PERMISSION


def test_confirmed_403_gives_permission_advice(monkeypatch, tmp_path: Path) -> None:
    artifacts, _, _, _ = _run(monkeypatch, tmp_path, (_query("good-signal", "GoodDb"),), (),
                              {"good-signal": QueryError("403 forbidden")})
    errors = [item for item in artifacts.integration_errors if item.source == "kusto"]
    assert errors[0].failure_category is FailureCategory.PERMISSION
    assert "scope audit" in errors[0].operator_action and "auth setup" not in errors[0].operator_action


def test_partly_failed_kusto_progress_names_degraded_target(monkeypatch, tmp_path: Path) -> None:
    events = []
    _run(monkeypatch, tmp_path, (_query("bad-first", "BadDb"),), (),
         {"bad-first": QueryError("403 forbidden")}, progress=events.append)
    event = next(item for item in events if item.step_name == "kusto")
    assert "degraded" in event.detail and "BadDb" in event.detail


def test_dead_target_skips_remaining_queries_and_uncached_charts(monkeypatch, tmp_path: Path) -> None:
    chart = replace(_query("bad-chart", "BadDb"), render_as="chart_image", chart_config={"type": "line"})
    signals = (_query("bad-first", "BadDb"), _query("bad-second", "BadDb"), _query("good-signal", "GoodDb"))
    artifacts, calls, _, root = _run(monkeypatch, tmp_path, signals, (), {"bad-first": QueryError("403 forbidden")},
                                     charts=(chart,))
    assert calls == ["bad-first", "good-signal"]
    assert artifacts.chart_results[0].rows_written is None
    assert "not run" in artifacts.chart_results[0].error and "permission" in artifacts.chart_results[0].error
    state = load_gather_state("synthetic", programs_root=root)
    assert "not run" in state.query_states["bad-second"]["last_error"]
    assert "permission" in state.query_states["bad-second"]["last_error"]
