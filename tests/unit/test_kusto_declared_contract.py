# ruff: noqa: B023
from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.commands import gather
from src.commands.gather_pipeline.kusto_query_helpers import (
    build_kusto_signals,
    record_kusto_query_state,
)
from src.core.config_loader import KustoQuerySettings, KustoSettings
from src.core.kusto_rendering import build_kusto_sections
from src.core.models_v2 import KustoQuery

NOW = datetime(2026, 11, 19, tzinfo=UTC)


def query(**kwargs):
    return KustoQuery(id="q", cluster="synthetic", database="db", kql="Metrics", section="Synthetic",
                      render_as="table", confidence="high", **kwargs)


def test_declared_source_time_and_watermark_through_gather(tmp_path: Path) -> None:
    from src.core.gather_state_store import load_gather_query_states, write_gather_state
    from src.core.kusto_declared import parse_declaration
    selected = query(evidence_contract=parse_declaration({"source_time_column": "SourceTime"}))
    previous = {"watermark_at": "2026-11-18T00:00:00+00:00"}
    state = {}
    for value in (None, "bad", "0001-01-01T00:00:00+01:00", "2026-11-20T00:00:00Z"):
        record_kusto_query_state(state, selected, rows=[{"SourceTime": value}], as_of=NOW, duration_ms=1,
                                 previous_state=previous)
        assert state["q"]["data_freshness_ok"] is None
        assert state["q"]["watermark_at"] == datetime(2026, 11, 18, tzinfo=UTC)
        assert state["q"]["freshness_warning"]
    record_kusto_query_state(state, selected, rows=[{"SourceTime": "2026-11-19T00:00:00Z"}],
                             as_of=NOW, duration_ms=1, previous_state=previous)
    assert state["q"]["watermark_at"] == NOW and state["q"]["data_freshness_ok"] is True
    write_gather_state("synthetic", gathered_at=NOW, scanned_items=0, discovered_signals=0, new_signals=0,
                       pending_review=0, trajectory_updates=0, auto_reviews_written=0, ado_calls=0,
                       archived_journal_files=0, background_proposals=0, query_states=state, programs_root=tmp_path)
    assert load_gather_query_states("synthetic", programs_root=tmp_path)["q"]["watermark_at"]
    for value in ("0001-01-01T00:00:00+01:00", "bad"):
        selected = query(evidence_contract=parse_declaration({"source_time_column": "Timestamp"}))
        state = {}
        assert build_kusto_signals(queries=(selected,), program_id="synthetic", as_of=NOW,
                                   executor=lambda _: [{"Timestamp": value, "Value": 1}], query_state_sink=state)
        assert state["q"]["freshness_warning"]


def test_declared_local_limits_through_real_gather_kpi_and_report() -> None:
    from src.core.kusto_declared import parse_declaration
    for limits in ({"max_local_rows": 1}, {"max_local_bytes": 5}):
        selected = query(evidence_contract=parse_declaration(limits))
        rows = [{"Value": "123456"}, {"Value": "123456"}]
        state = {}
        assert not build_kusto_signals(queries=(selected,), program_id="synthetic", as_of=NOW,
                                       executor=lambda _: rows, query_state_sink=state)
        assert "local" in state["q"]["last_error"]
        settings = KustoQuerySettings(id="q", cluster="synthetic", database="db", kql="Metrics", section="Synthetic",
                                      render_as="table", confidence="high", kusto_section_validates_slice=False,
                                      caveats=(), reference_url="https://example.test", evidence_contract=selected.evidence_contract)
        sections, _, warnings = build_kusto_sections(KustoSettings(enabled=True, queries=(settings,)), lambda _: rows)
        assert sections[0].is_degraded and warnings
        assert gather._build_kusto_kpi_signal(query=selected, rows=rows, program_id="synthetic", as_of=NOW) is None


def test_declared_hydration_source_overflow_before_normalization(tmp_path: Path) -> None:
    from datetime import timedelta, timezone

    from src.core.integration_types import ChannelRegistration, RegistrationStatus
    from src.core.kusto_declared import parse_declaration
    from src.core.kusto_hydration import KustoHydrationConfig, KustoHydrationProvider
    selected = query(validated=True, evidence_contract=parse_declaration({"source_time_column": "Timestamp"}))
    overflow = datetime.min.replace(tzinfo=timezone(timedelta(hours=1)))
    provider = KustoHydrationProvider(executor=lambda _: [{"Timestamp": overflow, "Value": 1}],
                                      query_loader=lambda *args, **kwargs: (selected,))
    registration = ChannelRegistration(channel="kusto", ref_id="q", ref_kind="kusto_query", workstream_ids=(),
        status=RegistrationStatus.ACTIVE, program_id="synthetic", provider_instance_id="default",
        first_discovered_at=NOW, last_seen_at=NOW)
    hydration = provider.hydrate((registration,), NOW, "synthetic", KustoHydrationConfig(programs_root=tmp_path))
    assert not hydration.errors
    assert hydration.resources.result_sets[0].rows[0]["Timestamp"] is None
    state = {}
    record_kusto_query_state(state, selected, rows=[dict(hydration.resources.result_sets[0].rows[0])],
                             as_of=NOW, duration_ms=1)
    assert state["q"]["data_freshness_ok"] is None and state["q"]["freshness_warning"]


def test_declared_report_fallback_local_limits() -> None:
    from dataclasses import replace

    from src.core.kusto_declared import parse_declaration
    for limits in ({"max_local_rows": 1}, {"max_local_bytes": 5}):
        settings = KustoQuerySettings(id="q", cluster="synthetic", database="db", kql="Metrics", section="Synthetic",
            render_as="table", confidence="high", kusto_section_validates_slice=False, caveats=(),
            reference_url="https://example.test", evidence_contract=parse_declaration(limits))
        settings = replace(settings, fallback_kql="Fallback")
        rows = [{"Value": "123456"}, {"Value": "123456"}]
        sections, _, warnings = build_kusto_sections(KustoSettings(enabled=True, queries=(settings,)),
                                                     lambda selected: [] if selected.id == "q" else rows)
        assert sections[0].is_degraded and warnings
        assert "local" in str(warnings)


def test_undeclared_malformed_empty_and_oversized_are_legacy() -> None:
    state = {}
    selected = query()
    record_kusto_query_state(state, selected, rows=[{"Timestamp": "bad"}], as_of=NOW, duration_ms=1)
    assert "warning" not in state["q"] and "freshness_warning" not in state["q"]
    assert "watermark_at" not in state["q"]
    with pytest.raises(ValueError, match="500-character"):
        build_kusto_signals(queries=(selected,), program_id="synthetic", as_of=NOW,
                            executor=lambda _: [{"Value": "x" * 10000}])


def test_declared_entity_and_delta_through_gather_report_and_confirm() -> None:
    from dataclasses import replace

    from src.commands.confirm_stages.deserialization import deserialize_kusto_sections
    from src.core.kusto_declared import parse_declaration
    entity = parse_declaration({"entity_identity_column": "EntityId"})
    selected = query(evidence_contract=entity)
    rows = [{"EntityId": str(index), "Value": index} for index in range(5)]
    signals = build_kusto_signals(queries=(selected,), program_id="synthetic", as_of=NOW, executor=lambda _: rows)
    assert "entities=5" in signals[0].text and "omitted_facts=2" in signals[0].text
    assert "warning" in build_kusto_signals(queries=(selected,), program_id="synthetic", as_of=NOW,
                                           executor=lambda _: [{"Value": 1}])[0].text
    delta = parse_declaration({"delta_metric": "metric", "delta_unit": "ms", "delta_window": "weekly"})
    selected = replace(selected, metric_id="metric", result_column="Value", unit="ms", evidence_contract=delta)
    rows = [{"Value": "8ms", "PreviousValue": "10ms", "CurrentWindow": "weekly",
             "PreviousWindow": "weekly", "Impact": "contact test@example.com"}]
    signal = gather._build_kusto_kpi_signal(query=selected, rows=rows, program_id="synthetic", as_of=NOW)
    assert "Delta = -2" in signal.text and "test@example.com" not in signal.text
    for current, previous in (("8%", "10ms"), ("8ms", "10%"), ("8ms", "10s"), ("8%", "10%")):
        signal = gather._build_kusto_kpi_signal(query=selected, rows=[{"Value": current, "PreviousValue": previous,
                                                                       "CurrentWindow": "weekly", "PreviousWindow": "weekly"}],
                                                program_id="synthetic", as_of=NOW)
        assert "Delta" not in signal.text
    settings = KustoQuerySettings(id="q", cluster="synthetic", database="db", kql="Metrics", section="Synthetic",
                                  render_as="table", confidence="high", kusto_section_validates_slice=False,
                                  caveats=(), reference_url=None, evidence_contract=delta, metric_id="metric",
                                  result_column="Value", unit="ms")
    sections, _, _ = build_kusto_sections(KustoSettings(enabled=True, queries=(settings,)), lambda _: rows)
    assert "Delta = -2" in sections[0].message and "test@example.com" not in sections[0].message
    from dataclasses import asdict
    restored = deserialize_kusto_sections((asdict(sections[0]),))
    assert restored[0].message == sections[0].message


def test_real_config_and_privacy_all_report_modes(tmp_path: Path) -> None:
    from dataclasses import asdict, replace

    from src.core.config_loader_v2 import _queries_from_knowledge
    from src.core.knowledge_store import load_program_knowledge
    from src.core.kusto_query_loader import load_kpi_queries
    program = tmp_path / "synthetic"
    (program / "knowledge").mkdir(parents=True)
    (program / "knowledge" / "golden_queries.yaml").write_text(
        "queries:\n- id: q\n  cluster: synthetic\n  database: db\n  kql: Metrics\n"
        "  evidence_contract:\n    delta_metric: metric\n    delta_unit: ms\n    delta_window: weekly\n",
        encoding="utf-8")
    loaded = load_kpi_queries("synthetic", programs_root=tmp_path)[0]
    assert loaded.evidence_contract.delta_metric == "metric"
    raw = _queries_from_knowledge(load_program_knowledge("synthetic", programs_root=tmp_path), program_id="synthetic")[0]
    assert raw["evidence_contract"]["delta_metric"] == "metric"
    from src.core.kusto_declared import parse_declaration
    settings = KustoQuerySettings(id="q", cluster="synthetic", database="db", kql="Metrics", section="Synthetic",
                                  render_as="table", confidence="high", kusto_section_validates_slice=False,
                                  caveats=(), reference_url=None, evidence_contract=parse_declaration(raw["evidence_contract"]))
    rows = [{"Value": "8ms", "PreviousValue": "10ms", "CurrentWindow": "weekly",
             "PreviousWindow": "weekly", "Impact": "contact test@example.com"}]
    for mode in ("table", "metric_highlight", "chart_image"):
        sections, _, _ = build_kusto_sections(KustoSettings(enabled=True, queries=(replace(settings, render_as=mode),)),
                                             lambda _: rows, charts_enabled=False, chart_rows_scrubber=lambda r: r)
        assert "test@example.com" not in str(asdict(sections[0]))


def test_declared_scrubs_every_value_in_gather_and_report() -> None:
    from dataclasses import asdict

    from src.core.kusto_declared import parse_declaration
    entity = parse_declaration({"entity_identity_column": "EntityId"})
    selected = query(evidence_contract=entity)
    rows = [{"EntityId": "a", "Details": "contact private@example.test", "Nested": {"contact": "second@example.test"}},
            {"EntityId": "b", "Details": "safe", "Nested": None}]
    signal = build_kusto_signals(queries=(selected,), program_id="synthetic", as_of=NOW, executor=lambda _: rows)[0]
    assert "private@example.test" not in signal.text and "second@example.test" not in signal.text
    settings = KustoQuerySettings(id="q", cluster="synthetic", database="db", kql="Metrics", section="Synthetic",
        render_as="table", confidence="high", kusto_section_validates_slice=False, caveats=(), reference_url=None,
        evidence_contract=entity)
    sections, _, _ = build_kusto_sections(KustoSettings(enabled=True, queries=(settings,)), lambda _: rows)
    assert "private@example.test" not in str(asdict(sections[0]))
    assert "second@example.test" not in str(asdict(sections[0]))


def test_declared_nonfinite_and_overflow_delta_refuses() -> None:
    from dataclasses import replace

    from src.core.kusto_declared import parse_declaration
    contract = parse_declaration({"delta_metric": "metric", "delta_unit": "ms", "delta_window": "weekly"})
    selected = replace(query(evidence_contract=contract), metric_id="metric", result_column="Value", unit="ms")
    for current, previous in (("NaNms", "10ms"), ("1e309ms", "10ms"), (float("inf"), 10),
                              ("1e308ms", "-1e308ms"), (10, float("nan"))):
        rows = [{"Value": current, "PreviousValue": previous, "CurrentWindow": "weekly", "PreviousWindow": "weekly"}]
        signal = gather._build_kusto_kpi_signal(query=selected, rows=rows, program_id="synthetic", as_of=NOW)
        assert signal is not None and "Delta" not in signal.text
        assert "raw evidence" in signal.text


def test_declared_entity_budget_counts_omitted_facts_without_raising() -> None:
    from src.core.kusto_declared import parse_declaration
    contract = parse_declaration({"entity_identity_column": "EntityId"})
    selected = query(evidence_contract=contract)
    rows = [{"EntityId": str(index), "Details": "x" * 240} for index in range(3)]
    signals = build_kusto_signals(queries=(selected,), program_id="synthetic", as_of=NOW, executor=lambda _: rows)
    assert len(signals[0].text) <= 500
    assert "omitted_facts=2" in signals[0].text
    rows = [{"EntityId": "a", "Details": "x" * 1000}]
    signals = build_kusto_signals(queries=(selected,), program_id="synthetic", as_of=NOW, executor=lambda _: rows)
    assert len(signals[0].text) <= 500 and "omitted_facts=1" in signals[0].text
    rows.append({"EntityId": "b", "Details": "short"})
    signals = build_kusto_signals(queries=(selected,), program_id="synthetic", as_of=NOW, executor=lambda _: rows)
    assert "short" in signals[0].text and "omitted_facts=1" in signals[0].text


def test_declared_validation_and_freshness_refuse_invalid_local_evidence() -> None:
    from datetime import date

    from src.core.exceptions import ConfigError, QueryError
    from src.core.kusto_declared import (
        apply_freshness,
        check_local_limits,
        parse_declaration,
        raw_metric,
        semantic_text,
        source_timestamp,
    )

    for value, message in (
        ([], "mapping"), ({"unexpected": True}, "unknown fields"),
        ({"source_time_column": " "}, "nonblank"), ({"max_local_rows": 0}, "at least 1"),
        ({"max_local_bytes": True}, "at least 2"),
    ):
        with pytest.raises(ConfigError, match=message):
            parse_declaration(value)
    contract = parse_declaration({"max_local_bytes": 2, "source_time_column": "Timestamp"})
    with pytest.raises(QueryError, match="could not be measured"):
        check_local_limits([{"Timestamp": object()}], contract)
    check_local_limits(iter([]), contract)
    check_local_limits([{"Timestamp": date(2026, 11, 18)}], parse_declaration({"max_local_bytes": 1000}))
    assert source_timestamp([], None, NOW) == NOW
    assert source_timestamp([{"Timestamp": date(2026, 11, 18)}], contract, NOW) == datetime(2026, 11, 18, tzinfo=UTC)
    assert source_timestamp([{"Timestamp": "0001-01-01T00:00:00+01:00"}], contract, NOW) == NOW
    state = {"last_error": "previous failure"}
    apply_freshness(state, [{"Timestamp": NOW}], contract, NOW, {"watermark_at": "invalid"})
    assert state == {"last_error": "previous failure"}
    assert raw_metric(10**400, "ms") is None
    assert raw_metric("8s", "ms") is None
    assert raw_metric(float("inf"), "ms") is None
    assert raw_metric(None, "ms") is None
    assert raw_metric("bad", "ms") is None
    entity = parse_declaration({"entity_identity_column": "EntityId"})
    assert "omitted_facts=0" in semantic_text([], entity)
    assert "omitted_facts=2" in semantic_text([{"EntityId": "same"}, {"EntityId": "same"}], entity)
    assert "private@example.test" not in semantic_text([{"EntityId": "a", "Value": ("private@example.test",)}], entity)
    assert "private@example.test" not in semantic_text([{"EntityId": "a", "Value": ["private@example.test"]}], entity)
    assert semantic_text([{"Value": 1}], parse_declaration({"delta_metric": "metric"})) is None
    delta = parse_declaration({"delta_metric": "metric", "delta_unit": "ms", "delta_window": "weekly"})
    assert "Delta = -2" in semantic_text([{"Value": 8, "PreviousValue": 10,
                                           "CurrentWindow": "weekly", "PreviousWindow": "weekly"}], delta,
                                         metric_id="metric", unit="ms", result_column="Value")


@pytest.mark.parametrize(("window_fields", "expected_delta", "expected_windows"), [
    ({"CurrentWindow": "7d", "PreviousWindow": "7d"}, True, None),
    ({"CURRENT_WINDOW": " 7D ", "pReViOuS_wInDoW": "7d"}, True, None),
    ({"CurrentWindow": "7d", "PreviousWindow": "30d"}, False, {"CurrentWindow": "7d", "PreviousWindow": "30d"}),
    ({"CurrentWindow": "7d"}, False, {"CurrentWindow": "7d", "PreviousWindow": None}),
    ({"PreviousWindow": "7d"}, False, {"CurrentWindow": None, "PreviousWindow": "7d"}),
    ({}, False, {"CurrentWindow": None, "PreviousWindow": None}),
    ({"CurrentWindow": "", "PreviousWindow": "7d"}, False, {"CurrentWindow": "", "PreviousWindow": "7d"}),
    ({"CurrentWindow": "7d", "PreviousWindow": None}, False, {"CurrentWindow": "7d", "PreviousWindow": None}),
    ({"CurrentWindow": "30d", "PreviousWindow": "30d"}, False, {"CurrentWindow": "30d", "PreviousWindow": "30d"}),
    ({"CurrentWindow": "7d", "PreviousWindow": 7}, False, {"CurrentWindow": "7d", "PreviousWindow": 7}),
])
def test_declared_delta_requires_matching_explicit_windows(window_fields, expected_delta, expected_windows) -> None:
    import json

    from src.core.kusto_declared import parse_declaration, semantic_text
    contract = parse_declaration({"delta_metric": "metric", "delta_unit": "ms", "delta_window": " 7D "})
    row = {"Value": 10, "pReViOuS_vAlUe": 8, "Impact": "safe impact", **window_fields}
    result = semantic_text([row], contract, metric_id="metric", unit="ms", result_column="Value")
    assert result is not None and result.endswith("; impact = safe impact")
    assert semantic_text([row], None, metric_id="metric", unit="ms", result_column="Value") is None
    if expected_delta:
        assert result == "Delta = 2; impact = safe impact"
    else:
        assert "Delta" not in result
        raw = json.loads(result.split("raw evidence=", 1)[1].split("; impact", 1)[0])
        assert raw == {"Value": 10, "pReViOuS_vAlUe": 8, **expected_windows}


@pytest.mark.parametrize(("fields", "delta"), [
    ({"Current_Window": "7d", "CurrentWindow": "30d", "PreviousWindow": "7d"}, False),
    ({"CurrentWindow": "7d", "Previous_Window": "7d", "PreviousWindow": "30d"}, False),
    ({"Current_Window": "7D", "CurrentWindow": " 7d ", "PreviousWindow": "7d"}, True),
])
def test_declared_delta_conflicting_window_aliases_keep_all_raw_values(fields, delta: bool) -> None:
    import json

    from src.core.kusto_declared import parse_declaration, semantic_text
    contract = parse_declaration({"delta_metric": "metric", "delta_unit": "ms", "delta_window": "7d"})
    row = {"Value": 10, "PreviousValue": 8, **fields}
    text = semantic_text([row], contract, metric_id="metric", unit="ms", result_column="Value")
    assert text is not None
    if delta:
        assert text == "Delta = 2"
    else:
        assert "Delta" not in text
        assert json.loads(text.removeprefix("raw evidence=")) == row


@pytest.mark.parametrize("order", ["ascending", "descending"])
def test_declared_order_refuses_raw_rows_on_each_admission_path(tmp_path: Path, order: str) -> None:
    from dataclasses import replace
    from datetime import timedelta

    from src.commands.gather_pipeline.icm_signal_stage import build_icm_signals
    from src.core.exceptions import ConfigError, QueryError
    from src.core.failure_taxonomy import FailureCategory, classify_exception
    from src.core.integration_types import ChannelRegistration, RegistrationStatus
    from src.core.kusto_declared import check_local_limits, parse_declaration
    from src.core.kusto_hydration import KustoHydrationConfig, KustoHydrationProvider
    from src.core.models_v2 import KustoConfig, Program
    with pytest.raises(ConfigError, match="source_time_column"):
        parse_declaration({"time_order": order})
    with pytest.raises(ConfigError, match="time_order"):
        parse_declaration({"time_order": "random", "source_time_column": "Timestamp"})
    contract = parse_declaration({"time_order": order, "source_time_column": "Timestamp"})
    earlier, later = NOW - timedelta(hours=1), NOW
    good = [earlier, later] if order == "ascending" else [later, earlier]
    bad = list(reversed(good))
    for rows in ([{"Timestamp": value, "IncidentId": 1234} for value in bad],
                 [{"Timestamp": "2026-11-19T00:00:00", "IncidentId": 1234}],
                 [{"Timestamp": "bad", "IncidentId": 1234}], [{"Other": 1, "IncidentId": 1234}]):
        with pytest.raises(QueryError, match="declared result contract") as exc:
            check_local_limits(rows, contract)
        assert classify_exception(exc.value).category is FailureCategory.CONTRACT_REFUSAL
        state = {}
        selected = query(evidence_contract=contract, validated=True)
        assert not build_kusto_signals(queries=(selected,), program_id="synthetic", as_of=NOW,
                                       executor=lambda _: rows, query_state_sink=state)
        assert "declared result contract" in state["q"]["last_error"]
        assert gather._build_kusto_kpi_signal(query=selected, rows=rows, program_id="synthetic", as_of=NOW) is None
        program = Program(schema_version="2.0", id="synthetic", name="Synthetic", kusto=KustoConfig(enabled=True))
        state = {}
        assert not _production_kpi(tmp_path, selected, rows, program, state)
        assert "declared result contract" in state["q"]["last_error"]
        icm_query = replace(selected, database="icm")
        with pytest.raises(QueryError, match="declared result contract"):
            build_icm_signals(program=program, program_id="synthetic", programs_root=tmp_path, as_of=NOW,
                teams=(), workstreams=(), executor=lambda _: rows, bridge=object(),
                resolve_icm_workstream_id_fn=lambda **_: None, load_kusto_queries_fn=lambda *a, **k: (icm_query,))
        registration = ChannelRegistration(channel="kusto", ref_id="q", ref_kind="kusto_query", workstream_ids=(),
            status=RegistrationStatus.ACTIVE, program_id="synthetic", provider_instance_id="default",
            first_discovered_at=NOW, last_seen_at=NOW)
        provider = KustoHydrationProvider(executor=lambda _: rows, query_loader=lambda *a, **k: (selected,))
        hydration = provider.hydrate((registration,), NOW, "synthetic", KustoHydrationConfig(programs_root=tmp_path))
        assert not hydration.resources.result_sets and hydration.errors[0].failure_category is FailureCategory.CONTRACT_REFUSAL
        settings = KustoQuerySettings(id="q", cluster="synthetic", database="db", kql="Metrics", section="Synthetic",
            render_as="table", confidence="high", kusto_section_validates_slice=False, caveats=(), reference_url=None,
            evidence_contract=contract)
        sections, _, warnings = build_kusto_sections(KustoSettings(enabled=True, queries=(settings,)), lambda _: rows)
        assert not sections and any("declared result contract" in warning for warning in warnings)
    check_local_limits([{"Timestamp": value} for value in good], contract)
    check_local_limits([{"Timestamp": earlier}, {"Timestamp": earlier}], contract)
    check_local_limits([{"Timestamp": "bad"}], None)


def _production_kpi(tmp_path: Path, selected, rows, program, state):
    from src.commands.gather_pipeline.ado_kpi_stage import build_kusto_kpi_signals

    return build_kusto_kpi_signals(queries=(selected,), program=program, program_id="synthetic", as_of=NOW,
        workstreams=(), executor=lambda _: rows, ado_client_factory=lambda *a, **k: None,
        normalize_ado_team_name_fn=lambda *a, **k: None, record_kusto_query_state_fn=record_kusto_query_state,
        build_kusto_kpi_signal_fn=gather._build_kusto_kpi_signal, summarize_pull_requests_fn=lambda *a, **k: None,
        pull_request_provider_ref_fn=lambda *a, **k: None, pull_request_entity_refs_fn=lambda *a, **k: (),
        query_state_sink=state)


@pytest.mark.parametrize(("value", "delta"), [("10ms", True), ("8ms", True), ("10%", False), ("bad", False)])
def test_declared_metric_validation_through_production_kpi_stage(tmp_path: Path, value: str, delta: bool) -> None:
    from dataclasses import replace

    from src.core.kusto_declared import parse_declaration
    from src.core.models_v2 import KustoConfig, Program
    contract = parse_declaration({"delta_metric": "metric", "delta_unit": "ms", "delta_window": "7d"})
    selected = replace(query(validated=True, evidence_contract=contract), metric_id="metric", result_column="Value", unit="ms")
    program = Program(schema_version="2.0", id="synthetic", name="Synthetic", kusto=KustoConfig(enabled=True))
    state = {}
    rows = [{"Value": value, "PreviousValue": "8ms", "CurrentWindow": "7d", "PreviousWindow": "7d"}]
    signals = _production_kpi(tmp_path, selected, rows, program, state)
    assert signals and state["q"]["last_error"] is None
    if delta:
        assert "Delta = " in signals[0].text and state["q"]["last_error"] is None
    else:
        assert "Delta" not in signals[0].text and "raw evidence" in signals[0].text
    undeclared = replace(selected, evidence_contract=None)
    state = {}
    undeclared_signals = _production_kpi(tmp_path, undeclared, rows, program, state)
    if value == "10%":
        assert undeclared_signals and state["q"]["last_error"] is None
    else:
        assert not undeclared_signals and "finite numeric value" in state["q"]["last_error"]


def test_declared_metric_checks_exact_byte_limit_on_original_rows() -> None:
    from dataclasses import replace

    from src.core.kusto_declared import declared_metric_result_error, parse_declaration
    from src.core.kusto_result_limits import KustoResultLimits, decoded_kusto_row_bytes
    contract = parse_declaration({"delta_metric": "metric", "delta_unit": "ms", "delta_window": "7d"})
    rows = [{"Value": 0}]
    limits = KustoResultLimits(("Value",), 1, 2 + decoded_kusto_row_bytes(rows[0]))
    selected = replace(query(evidence_contract=contract, result_limits=limits), metric_id="metric",
                       result_column="Value", unit="ms")
    assert declared_metric_result_error(selected, rows) is None
    assert declared_metric_result_error(selected, [{"Value": "0ms"}]) is not None


def test_declared_native_date_keeps_utc_in_saved_uil_state(tmp_path: Path) -> None:
    from datetime import date

    from src.commands.gather_pipeline.uil_loader_stage import record_uil_kusto_query_states
    from src.core.integration_types import ChannelBinding, ChannelConfig, ChannelRegistration, RegistrationStatus
    from src.core.kusto_declared import parse_declaration
    from src.core.kusto_hydration import KustoHydrationConfig, KustoHydrationProvider
    from src.core.kusto_signal_extractor import KustoSignalExtractor
    selected = query(validated=True, evidence_contract=parse_declaration({"source_time_column": "Timestamp"}))
    registration = ChannelRegistration(channel="kusto", ref_id="q", ref_kind="kusto_query", workstream_ids=(),
        status=RegistrationStatus.ACTIVE, program_id="synthetic", provider_instance_id="default",
        first_discovered_at=NOW, last_seen_at=NOW)
    for value, expected, stale in ((date(2026, 11, 17), "2026-11-17T00:00:00+00:00", True),
                                   ("2026-11-17T00:00:00", None, None)):
        provider = KustoHydrationProvider(executor=lambda _: [{"Timestamp": value, "Value": 1}],
                                          query_loader=lambda *a, **k: (selected,))
        config = KustoHydrationConfig(programs_root=tmp_path)
        hydration = provider.hydrate((registration,), NOW, "synthetic", config)
        assert hydration.resources.result_sets[0].rows[0]["Timestamp"] == expected
        binding = ChannelBinding(config=ChannelConfig(channel="kusto", enabled=True, discovery_threshold_hours=1, ttl_days=None),
            discovery_provider=None, hydration_provider=provider, signal_extractor=KustoSignalExtractor(),
            discovery_config=None, hydration_config=config)
        state = {}
        record_uil_kusto_query_states("synthetic", binding=binding, hydration_result=hydration, as_of=NOW,
            query_state_sink=state, previous_query_states=None, include_unvalidated=False,
            record_kusto_query_state_fn=record_kusto_query_state)
        assert state["q"]["data_freshness_ok"] is (False if stale else None)
        assert ("stale" in state["q"].get("freshness_warning", "")) is bool(stale)
        assert ("unknown" in state["q"].get("freshness_warning", "")) is (stale is None)


def test_declared_stale_native_date_at_exact_byte_limit_keeps_saved_uil_warning(tmp_path: Path) -> None:
    from datetime import date

    from src.commands.gather_pipeline.uil_loader_stage import record_uil_kusto_query_states
    from src.core.integration_types import ChannelBinding, ChannelConfig, ChannelRegistration, RegistrationStatus
    from src.core.kusto_declared import parse_declaration
    from src.core.kusto_hydration import KustoHydrationConfig, KustoHydrationProvider
    from src.core.kusto_result_limits import KustoResultLimits, decoded_kusto_row_bytes
    from src.core.kusto_signal_extractor import KustoSignalExtractor
    rows = [{"Timestamp": date(2026, 11, 17), "Value": 1}]
    limits = KustoResultLimits(("Timestamp", "Value"), 1, 2 + decoded_kusto_row_bytes(rows[0]))
    selected = query(validated=True, result_limits=limits,
                     evidence_contract=parse_declaration({"source_time_column": "Timestamp"}))
    registration = ChannelRegistration(channel="kusto", ref_id="q", ref_kind="kusto_query", workstream_ids=(),
        status=RegistrationStatus.ACTIVE, program_id="synthetic", provider_instance_id="default",
        first_discovered_at=NOW, last_seen_at=NOW)
    provider = KustoHydrationProvider(executor=lambda _: rows, query_loader=lambda *a, **k: (selected,))
    config = KustoHydrationConfig(programs_root=tmp_path)
    hydration = provider.hydrate((registration,), NOW, "synthetic", config)
    assert not hydration.errors
    assert hydration.resources.result_sets[0].rows[0]["Timestamp"] == "2026-11-17T00:00:00+00:00"
    assert "stale" in KustoSignalExtractor().extract(hydration.resources, "synthetic").signals[0].text
    binding = ChannelBinding(config=ChannelConfig(channel="kusto", enabled=True, discovery_threshold_hours=1, ttl_days=None),
        discovery_provider=None, hydration_provider=provider, signal_extractor=KustoSignalExtractor(),
        discovery_config=None, hydration_config=config)
    state = {}
    record_uil_kusto_query_states("synthetic", binding=binding, hydration_result=hydration, as_of=NOW,
        query_state_sink=state, previous_query_states=None, include_unvalidated=False,
        record_kusto_query_state_fn=record_kusto_query_state)
    assert state["q"]["last_error"] is None
    assert state["q"]["data_freshness_ok"] is False and "stale" in state["q"]["freshness_warning"]


def test_declared_stale_fallback_kpi_and_native_hydration_are_labelled(tmp_path: Path) -> None:
    from dataclasses import replace
    from datetime import date, timedelta

    from src.core.integration_types import ChannelRegistration, RegistrationStatus
    from src.core.kusto_declared import parse_declaration
    from src.core.kusto_hydration import KustoHydrationConfig, KustoHydrationProvider
    from src.core.kusto_signal_extractor import KustoSignalExtractor
    contract = parse_declaration({"source_time_column": "Timestamp"})
    selected = query(validated=True, evidence_contract=contract)
    registration = ChannelRegistration(channel="kusto", ref_id="q", ref_kind="kusto_query", workstream_ids=(),
        status=RegistrationStatus.ACTIVE, program_id="synthetic", provider_instance_id="default",
        first_discovered_at=NOW, last_seen_at=NOW)
    settings = KustoQuerySettings(id="q", cluster="synthetic", database="db", kql="Metrics", section="Synthetic",
        render_as="table", confidence="high", kusto_section_validates_slice=False, caveats=(), reference_url=None,
        evidence_contract=contract, fallback_kql="Fallback")
    for timestamp, stale in ((date(2026, 11, 17), True), (NOW - timedelta(hours=23), False),
                             (NOW - timedelta(hours=25), True), ("2026-11-17T00:00:00", None)):
        rows = [{"Timestamp": timestamp, "Summary": "x" * 180}]
        state = {}
        record_kusto_query_state(state, selected, rows=rows, as_of=NOW, duration_ms=1)
        assert state["q"]["data_freshness_ok"] is (False if stale is True else True if stale is False else None)
        provider = KustoHydrationProvider(executor=lambda _: rows, query_loader=lambda *a, **k: (selected,))
        hydration = provider.hydrate((registration,), NOW, "synthetic", KustoHydrationConfig(programs_root=tmp_path))
        assert not hydration.errors
        hydrated = KustoSignalExtractor().extract(hydration.resources, "synthetic").signals[0]
        kpi = gather._build_kusto_kpi_signal(query=selected, rows=rows, program_id="synthetic", as_of=NOW)
        assert kpi is not None
        sections, _, warnings = build_kusto_sections(KustoSettings(enabled=True, queries=(settings,)),
            lambda value: [] if value.id == "q" else rows, observed_at=NOW)
        assert sections and len(warnings) == 1 if stale is not False else sections and not warnings
        if stale is True:
            assert "stale" in str(warnings) and "stale" in hydrated.text and "stale" in kpi.text
            assert len(kpi.text) <= 240 and "unknown" not in str(warnings)
        elif stale is False:
            assert "stale" not in hydrated.text and "stale" not in kpi.text
        else:
            assert "unknown" in str(warnings) and "unknown" in hydrated.text and "unknown" in kpi.text
    selected = replace(selected, evidence_contract=None)
    assert not build_kusto_signals(queries=(selected,), program_id="synthetic", as_of=NOW, executor=lambda _: [])


@pytest.mark.parametrize("concurrency", [1, 2])
def test_declared_cancelled_hydration_withholds_rows_and_keeps_transport_unclaimed(tmp_path: Path, concurrency: int) -> None:
    import threading

    from src.core.integration_types import ChannelRegistration, RegistrationStatus
    from src.core.kusto_declared import parse_declaration
    from src.core.kusto_hydration import KustoHydrationConfig, KustoHydrationProvider
    selected = query(validated=True, evidence_contract=parse_declaration({"source_time_column": "Timestamp"}))
    started, release = threading.Event(), threading.Event()
    def execute(_query):
        started.set()
        release.wait(5)
        return [{"Timestamp": NOW, "Value": 1}]
    registration = ChannelRegistration(channel="kusto", ref_id="q", ref_kind="kusto_query", workstream_ids=(),
        status=RegistrationStatus.ACTIVE, program_id="synthetic", provider_instance_id="default",
        first_discovered_at=NOW, last_seen_at=NOW)
    provider = KustoHydrationProvider(executor=execute, query_loader=lambda *a, **k: (selected,))
    original = provider._timeout_execution
    def timeout(*args, **kwargs):
        assert started.wait(2)
        return original(*args, **kwargs)
    provider._timeout_execution = timeout
    try:
        hydration = provider.hydrate((registration,), NOW, "synthetic",
            KustoHydrationConfig(programs_root=tmp_path, max_concurrency=concurrency, per_query_timeout_seconds=1))
    finally:
        release.set()
    assert not hydration.resources.result_sets and not hydration.hydrated_ref_ids
    assert len(hydration.errors) == 1 and "transport cancellation is unclaimed" in hydration.errors[0].message


def _declared_surfaces(tmp_path: Path, selected, rows):
    from dataclasses import asdict

    from src.commands.confirm_stages.deserialization import deserialize_kusto_sections
    from src.core.integration_types import ChannelRegistration, RegistrationStatus
    from src.core.kusto_hydration import KustoHydrationConfig, KustoHydrationProvider
    from src.core.kusto_signal_extractor import KustoSignalExtractor
    gathered = build_kusto_signals(queries=(selected,), program_id="synthetic", as_of=NOW, executor=lambda _: rows)
    kpi = gather._build_kusto_kpi_signal(query=selected, rows=rows, program_id="synthetic", as_of=NOW)
    registration = ChannelRegistration(channel="kusto", ref_id="q", ref_kind="kusto_query", workstream_ids=(),
        status=RegistrationStatus.ACTIVE, program_id="synthetic", provider_instance_id="default",
        first_discovered_at=NOW, last_seen_at=NOW)
    provider = KustoHydrationProvider(executor=lambda _: rows, query_loader=lambda *a, **k: (selected,))
    hydration = provider.hydrate((registration,), NOW, "synthetic", KustoHydrationConfig(programs_root=tmp_path))
    assert not hydration.errors
    extracted = KustoSignalExtractor().extract(hydration.resources, "synthetic").signals
    settings = KustoQuerySettings(id="q", cluster="synthetic", database="db", kql="Metrics", section="Synthetic",
        render_as="table", confidence="high", kusto_section_validates_slice=False, caveats=(), reference_url=None,
        evidence_contract=selected.evidence_contract, metric_id=selected.metric_id, result_column=selected.result_column,
        unit=selected.unit)
    sections, _, warnings = build_kusto_sections(KustoSettings(enabled=True, queries=(settings,)), lambda _: rows,
                                                observed_at=NOW)
    assert len(gathered) == len(extracted) == len(sections) == 1 and kpi is not None and not warnings
    restored = deserialize_kusto_sections((asdict(sections[0]),))
    assert restored[0].message == sections[0].message
    return gathered[0], kpi, extracted[0], sections[0], restored[0]


def test_declared_cross_surface_undeclared_keeps_values_and_no_qualified_claims(tmp_path: Path) -> None:
    from dataclasses import replace

    from src.commands.gather_pipeline.icm_signal_stage import build_icm_signals
    from src.core.models_v2 import KustoConfig, Program
    rows = [{"Timestamp": "2026-11-17T00:00:00Z", "Value": 10, "EntityId": "e1", "PreviousValue": "8ms", "Impact": "raw"},
            {"Timestamp": "2026-11-18T00:00:00Z", "Value": 11, "EntityId": "e2", "PreviousValue": "9ms", "Impact": "raw2"}]
    selected = query(validated=True)
    gathered, kpi, hydrated, section, restored = _declared_surfaces(tmp_path, selected, rows)
    for output in (gathered.text, kpi.text, hydrated.text, section.message or "", restored.message or ""):
        assert "entities=" not in output and "Delta" not in output and "impact =" not in output
    for output in (gathered.text, kpi.text):
        assert "10" in output and "8ms" in output and "raw" in output
    assert "10" in hydrated.text and "PreviousValue" in hydrated.text and "Impact" in hydrated.text
    assert "trend=" not in gathered.text and "trend=" not in kpi.text
    assert "trend=increasing" in hydrated.text and "interpretation=unqualified" in hydrated.text
    assert section.message is None and restored.message is None
    assert [[cell.text for cell in row] for row in section.rows] == [
        [str(value) for value in row.values()] for row in rows]
    assert restored.rows == section.rows
    incidents = [{"Timestamp": rows[0]["Timestamp"], "IncidentId": 1234, "Title": "First", "Status": "Active",
                  "EntityId": "e1", "PreviousValue": "8ms", "Impact": "raw"},
                 {"Timestamp": rows[1]["Timestamp"], "IncidentId": 5678, "Title": "Second", "Status": "Resolved",
                  "EntityId": "e2", "PreviousValue": "9ms", "Impact": "raw2"}]
    icm_query = replace(selected, database="icm")
    program = Program(schema_version="2.0", id="synthetic", name="Synthetic", kusto=KustoConfig(enabled=True))
    icm = build_icm_signals(program=program, program_id="synthetic", programs_root=tmp_path, as_of=NOW,
        teams=(), workstreams=(), executor=lambda _: incidents, bridge=object(),
        resolve_icm_workstream_id_fn=lambda **_: None, load_kusto_queries_fn=lambda *a, **k: (icm_query,))
    assert [(signal.metadata["incident_id"], signal.text) for signal in icm] == [
        ("1234", "IcM 1234: First; status=Active"), ("5678", "IcM 5678: Second; status=Resolved")]
    assert all("entities=" not in signal.text and "Delta" not in signal.text and "impact =" not in signal.text
               for signal in icm)


def test_undeclared_typed_series_byte_parity_with_origin_main_extra_columns() -> None:
    from src.core.integration_types import KustoResultSet
    from src.core.kusto_result_contract import build_kusto_result_schema
    from src.core.kusto_signal_extractor import format_kusto_result_text
    rows = ({"Timestamp": "2026-11-17T00:00:00Z", "Value": 10, "EntityId": "e1", "PreviousValue": "8ms", "Impact": "raw"},
            {"Timestamp": "2026-11-18T00:00:00Z", "Value": 11, "EntityId": "e2", "PreviousValue": "9ms", "Impact": "raw2"})
    expected = (
        'Kusto query q [kind=timeseries, interpretation=unqualified]: admitted_rows=2; '
        'columns=[Timestamp,Value,EntityId,PreviousValue,Impact]; '
        'points=[{"Timestamp":"2026-11-17T00:00:00Z","Value":10},{"Timestamp":"2026-11-18T00:00:00Z","Value":11}]; '
        'data_as_of=2026-11-18T00:00:00+00:00; trend=increasing; no qualified trend or SLO verdict.'
    )
    text = format_kusto_result_text(KustoResultSet(query_id="q", rows=rows, observed_at=NOW,
                                                   schema=build_kusto_result_schema(rows)))
    assert text.encode("utf-8") == expected.encode("utf-8")


def test_declared_cross_surface_positive_entity_impact_and_delta(tmp_path: Path) -> None:
    from dataclasses import replace

    from src.core.kusto_declared import parse_declaration
    entity = parse_declaration({"entity_identity_column": "EntityId"})
    selected = query(validated=True, evidence_contract=entity)
    rows = [{"EntityId": "same", "Value": 10}, {"EntityId": "same", "Value": 11}]
    gathered, kpi, hydrated, section, restored = _declared_surfaces(tmp_path, selected, rows)
    expected = "Kusto entity set warning: duplicate identity in EntityId; omitted_facts=2."
    assert all(output == expected for output in (gathered.text, kpi.text, hydrated.text, section.message, restored.message))
    assert all(signal.metadata["result_kind"] == "entity_set" for signal in (gathered, kpi, hydrated))
    delta = parse_declaration({"delta_metric": "metric", "delta_unit": "ms", "delta_window": "7d",
                               "impact_column": "Impact"})
    selected = replace(query(validated=True, evidence_contract=delta), metric_id="metric", result_column="Value", unit="ms")
    rows = [{"Value": "10ms", "PreviousValue": "8ms", "CurrentWindow": "7d", "PreviousWindow": "7d", "Impact": "safe impact"}]
    gathered, kpi, hydrated, section, restored = _declared_surfaces(tmp_path, selected, rows)
    for output in (gathered.text, kpi.text, hydrated.text, section.message, restored.message):
        assert "Delta = 2" in output and "impact = safe impact" in output
    assert restored.message == section.message == "Delta = 2; impact = safe impact"


def _parity_run() -> None:
    import base64
    import hashlib
    import json
    import sys
    from dataclasses import asdict
    from datetime import UTC as PARITY_UTC
    from datetime import datetime
    from pathlib import Path

    from src.commands import gather
    from src.commands.gather_pipeline.icm_signal_stage import build_icm_signals
    from src.commands.gather_pipeline.uil_loader_stage import (
        record_uil_kusto_query_states,
    )
    from src.core.config_loader import KustoQuerySettings, KustoSettings
    from src.core.exceptions import QueryError as SyntheticQueryError
    from src.core.integration_types import ChannelRegistration, RegistrationStatus
    from src.core.kusto_hydration import KustoHydrationConfig, KustoHydrationProvider
    from src.core.kusto_rendering import build_kusto_sections
    from src.core.kusto_signal_extractor import KustoSignalExtractor
    from src.core.models_v2 import KustoConfig, KustoQuery, Program
    now = datetime(2026, 11, 19, 12, tzinfo=PARITY_UTC)
    root = Path(sys.argv[1])
    cases = {
        "incident": [{"Timestamp": "2026-11-18T00:00:00Z", "IncidentId": 123, "Title": "Synthetic"},
                     {"Timestamp": "2026-11-18T00:00:00Z", "IncidentId": 124, "Title": "Synthetic"}],
        "trend": [{"Timestamp": "2026-11-17T00:00:00Z", "WorkItemId": 100, "Value": 2},
                  {"Timestamp": "2026-11-18T00:00:00Z", "WorkItemId": 101, "Value": 4}],
        "table": [{"Name": "East", "Count": 4}], "series": [{"Timestamp": "2026-11-17T00:00:00Z", "Value": 2},
                  {"Timestamp": "2026-11-18T00:00:00Z", "Value": 4}],
        "scalar": [{"Value": 8}], "malformed": [{"Timestamp": "bad", "Value": 1}],
        "empty": [], "oversized": [{"Value": "x" * 10000}], "provider": None,
    }
    def outcome(callback):
        try:
            return callback()
        except Exception as error:  # noqa: BLE001
            return {"exception": type(error).__name__, "message": str(error)}
    def signals(values):
        return [{"text": value.text, "metadata": value.metadata} for value in values]
    def saved(value):
        return {key: {k: v for k, v in val.items() if k not in
                      ("duration_ms", "last_attempted_at", "last_succeeded_at", "max_data_timestamp")}
                for key, val in value.items()}
    def freeze(value):
        if isinstance(value, str) and len(value) > 200:
            return "sha256:" + hashlib.sha256(value.encode()).hexdigest()
        if isinstance(value, dict):
            return {key: freeze(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [freeze(item) for item in value]
        return value
    output = {}
    for name, rows in cases.items():
        selected = KustoQuery(id=name, cluster="synthetic", database="db", kql="Metrics", section=name,
                              render_as="table", confidence="high", validated=True, refresh_on_gather=True,
                              expected_cardinality="scalar_required" if name == "scalar" else "zero_ok")
        def executor(_):
            if rows is None:
                raise SyntheticQueryError("synthetic provider failure")
            return rows
        program = Program(schema_version="2.0", id="synthetic", name="Synthetic", kusto=KustoConfig(enabled=True))
        gather._load_kusto_queries = lambda *a, **k: (selected,)
        gather._load_refresh_kpi_queries = lambda *a, **k: (selected,)
        state = {}
        gathered = outcome(lambda: signals(gather._build_kusto_signals(program=program, program_id="synthetic",
            programs_root=root, as_of=now, workstreams=(), executor=executor, query_state_sink=state)))
        kpi_state = {}
        kpi = outcome(lambda: signals(gather._build_kusto_kpi_signals(program=program, program_id="synthetic",
            programs_root=root, as_of=now, workstreams=(), executor=executor, query_state_sink=kpi_state)))
        provider = KustoHydrationProvider(executor=executor, query_loader=lambda *a, **k: (selected,))
        reg = ChannelRegistration(channel="kusto", ref_id=name, ref_kind="kusto_query", workstream_ids=(),
            status=RegistrationStatus.ACTIVE, program_id="synthetic", provider_instance_id="default",
            first_discovered_at=now, last_seen_at=now)
        hydration = provider.hydrate((reg,), now, "synthetic", KustoHydrationConfig(programs_root=root))
        uil = outcome(lambda: signals(KustoSignalExtractor().extract(hydration.resources, "synthetic").signals))
        uil_state = {}
        from src.core.integration_types import ChannelBinding, ChannelConfig
        binding = ChannelBinding(config=ChannelConfig(channel="kusto", enabled=True, discovery_threshold_hours=1, ttl_days=None),
                                 discovery_provider=None, hydration_provider=provider, signal_extractor=KustoSignalExtractor(),
                                 discovery_config=None, hydration_config=KustoHydrationConfig(programs_root=root))
        record_uil_kusto_query_states("synthetic", binding=binding, hydration_result=hydration, as_of=now,
            query_state_sink=uil_state, previous_query_states=None, include_unvalidated=False,
            record_kusto_query_state_fn=gather._record_kusto_query_state)
        from dataclasses import replace
        icm = outcome(lambda: signals(build_icm_signals(program=program, program_id="synthetic", programs_root=root,
            as_of=now, teams=(), workstreams=(), executor=executor, bridge=object(),
            resolve_icm_workstream_id_fn=lambda **_: None,
            load_kusto_queries_fn=lambda *a, **k: (replace(selected, database="icm"),))))
        settings = KustoQuerySettings(id=name, cluster="synthetic", database="db", kql="Metrics", section=name,
            render_as="table", confidence="high", kusto_section_validates_slice=False, caveats=(), reference_url=None,
            expected_cardinality=selected.expected_cardinality)
        def report():
            sections, _, warnings = build_kusto_sections(KustoSettings(enabled=True, queries=(settings,)), executor)
            rows = [{k: v for k, v in asdict(section).items() if k != "captured_at"} for section in sections]
            for row in rows:
                for field in ("chart_png_base64", "image_data_url"):
                    if row.get(field):
                        png = base64.b64decode(row[field].rpartition(",")[2])
                        assert png.startswith(b"\x89PNG")
                        row[field] = "png"
                if row.get("chart_png_size_bytes"):
                    row["chart_png_size_bytes"] = "nonzero"
            return rows, list(warnings)
        output[name] = {"gather": gathered, "kpi": kpi, "uil": uil, "icm": icm, "report": outcome(report),
                        "saved": saved(state), "kpi_saved": saved(kpi_state), "uil_saved": saved(uil_state)}
    print(json.dumps(freeze(output), sort_keys=True, default=str))


def test_undeclared_parity_against_frozen_baseline(tmp_path: Path) -> None:
    import inspect
    import json
    import os
    import subprocess
    import sys
    root = Path(__file__).resolve().parents[2]
    expected = Path(__file__).resolve().parents[1] / "golden" / "kusto_undeclared_parity.json"
    script = inspect.getsource(_parity_run) + "\n_parity_run()\n"
    environment = dict(os.environ, PYTHONPATH=str(root))
    output = subprocess.check_output(
        [sys.executable, "-c", script, str(tmp_path)], cwd=root, env=environment, text=True,
    )
    assert json.loads(output) == json.loads(expected.read_text(encoding="utf-8"))
