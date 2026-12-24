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
    rows = [{"Value": "8ms", "PreviousValue": "10ms", "Impact": "contact test@example.com"}]
    signal = gather._build_kusto_kpi_signal(query=selected, rows=rows, program_id="synthetic", as_of=NOW)
    assert "Delta = -2" in signal.text and "test@example.com" not in signal.text
    for current, previous in (("8%", "10ms"), ("8ms", "10%"), ("8ms", "10s"), ("8%", "10%")):
        signal = gather._build_kusto_kpi_signal(query=selected, rows=[{"Value": current, "PreviousValue": previous}],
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
    rows = [{"Value": "8ms", "PreviousValue": "10ms", "Impact": "contact test@example.com"}]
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
        rows = [{"Value": current, "PreviousValue": previous}]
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
    assert "Delta = -2" in semantic_text([{"Value": 8, "PreviousValue": 10}], delta,
                                         metric_id="metric", unit="ms", result_column="Value")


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
