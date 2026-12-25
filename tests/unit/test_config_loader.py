from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import dedent, indent
import unittest
from unittest.mock import patch

import pytest
import yaml

from src.core.config_loader import ReportBundle, discover_report_editions, load_bundle_with_mode, load_editorial_rules, load_program_context, load_report_bundle, load_report_config
from src.core.config_loader import load_review_config
from src.core.edition_resolver import resolve_edition
from src.core.exceptions import ConfigError


def _stage_tracked_example_template(root: Path) -> Path:
    source = Path(__file__).absolute().parents[2] / "programs" / "_templates" / "example_tpm"
    programs_root = root / "programs"
    destination = programs_root / "_templates" / "example_tpm"
    for relative in (
        Path("program.yaml"),
        Path("workstreams.yaml"),
        Path("scorecards.yaml"),
        Path("editorial_rules.yaml"),
        Path("review.yaml"),
        Path("editions") / "example_tpm_weekly.yaml",
        Path("knowledge") / "golden_queries.yaml",
        Path("knowledge") / "people_directory.yaml",
        Path("knowledge") / "products.yaml",
        Path("knowledge") / "teams.yaml",
    ):
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((source / relative).read_bytes())
    return programs_root


def _write_demo_v2_layout(
    root: Path,
    *,
    edition_extra: str = "",
    m365_yaml: str = "  enabled: false\n  prefer_agency: true",
) -> tuple[Path, Path]:
    editions_root = root / "editions"
    programs_root = root / "programs"
    program_dir = programs_root / "demo"
    knowledge_dir = program_dir / "knowledge"
    editions_root.mkdir(parents=True)
    knowledge_dir.mkdir(parents=True)

    edition_extra_block = f"\n{edition_extra.strip()}" if edition_extra.strip() else ""
    m365_block = indent(dedent(m365_yaml).strip(), "  ")
    (editions_root / "demo_weekly.yaml").write_text(
        f"""
schema_version: "2.0"
id: demo_weekly
program_id: demo
name: "Demo Issue {{issue_number}}"
type: detailed
altitude: helicopter
cadence: weekly
layout_mode: dashboard
scorecard_sort: risk_desc
scorecard_plain_text_only: true
author:
  display_name: "Demo Author"
  email: "demo@example.com"
distribution:
  to: ["demo@example.com"]
  cc: []
  channels: ["email"]{edition_extra_block}
""".strip(),
        encoding="utf-8",
    )
    (program_dir / "program.yaml").write_text(
        f"""
schema_version: "2.0"
id: demo
name: "Demo Program"
objective: "Ship safely"
mission: "Keep the program predictable."
current_phase: "validation"
pillars: ["Reliability"]
ado:
  organization: your-org
  project: One
  area_paths: []
  work_item_types: ["Feature"]
  excluded_states: ["Removed"]
  date_window_days: 14
  api_timeout_seconds: 30
ai:
  enabled: false
  budget_usd_per_run: 0.5
kusto:
  enabled: true
m365:
{m365_block}
""".strip(),
        encoding="utf-8",
    )
    (program_dir / "workstreams.yaml").write_text(
        """
schema_version: "2.0"
workstreams:
  - id: ws_demo
    name: Demo WS
    area_paths: ['One\\Demo']
    dri_email: demo@example.com
    alternate_owner: backup@example.com
""".strip(),
        encoding="utf-8",
    )
    (program_dir / "scorecards.yaml").write_text(
        """
schema_version: "2.0"
scorecards:
  - name: Demo Scorecard
    dimensions:
      - name: Demo Dimension
        workstream_id: ws_demo
        ado_filter: "area_path contains 'Demo'"
""".strip(),
        encoding="utf-8",
    )
    (program_dir / "editorial_rules.yaml").write_text(
        """
schema_version: "1.0"
stale_warn_days: 14
stale_block_days: 30
banned_phrases: []
banned_openings: []
verbosity: {}
""".strip(),
        encoding="utf-8",
    )
    (program_dir / "review.yaml").write_text(
        """
required: false
reviewers:
  - name: Reviewer
    sections: [exec_summary]
""".strip(),
        encoding="utf-8",
    )
    (knowledge_dir / "people_directory.yaml").write_text(
        """
schema_version: "1.0"
people:
  - alias: demo
    email: demo@example.com
    display_name: Demo Author
""".strip(),
        encoding="utf-8",
    )
    (knowledge_dir / "teams.yaml").write_text(
        'schema_version: "1.0"\nteams: []\n',
        encoding="utf-8",
    )
    (knowledge_dir / "products.yaml").write_text(
        'schema_version: "1.0"\nproducts: []\n',
        encoding="utf-8",
    )
    (knowledge_dir / "golden_queries.yaml").write_text(
        """
schema_version: "1.0"
queries:
  - id: velocity-p50
    cluster: https://kusto.example.invalid
    database: ExampleDb4
    kql: Demo | take 1
    section: Demo Telemetry
    render_as: table
    confidence: high
    reference_url: https://kusto.example.invalid
    program_ids: [demo]
    validated: true
""".strip(),
        encoding="utf-8",
    )
    return editions_root, programs_root


def _write_report_bundle_contracts(programs_root: Path) -> Path:
    program_dir = programs_root / "demo"
    (program_dir / "scorecards.yaml").write_text("""
schema_version: "2.0"
scorecards:
  - name: Adventure Readiness
    dimensions:
      - name: Deployment Velocity
        workstream_id: ws_demo
        ado_filter: "tag contains 'Deployment'"
      - name: Repairs & Safety
        workstream_id: ws_demo
  - name: Contoso Pilot Readiness
    dimensions:
      - name: Example Ops
        workstream_id: ws_demo
        linked_scorecard: Adventure Readiness
        linked_dimension: Deployment Velocity
""".strip(), encoding="utf-8")
    slices = [{
        "id": key, "scorecard_name": scorecard, "title": title, "section": "health",
        "workstream": "Demo WS", "slice_kind": "workstream", "owners": {"primary": "demo"},
        "source_contract": {}, "freshness": {"warn_days": 14, "block_days": 30},
        "degradation": {"blank_filter_is_error": False},
    } for key, scorecard, title in (
        ("velocity", "Adventure Readiness", "Deployment Velocity"),
        ("repairs", "Adventure Readiness", "Repairs & Safety"),
        ("ops", "Contoso Pilot Readiness", "Example Ops"),
    )]
    slices[0]["source_of_truth"] = "hybrid"
    slices[0]["source_contract"] = {"telemetry": {
        "query_id": "velocity-p50", "expected_grain": "daily", "freshness_sla_hours": 24,
        "confidence_threshold": "high", "fallback_behavior": "warn",
    }}
    (program_dir / "slice_contracts.yaml").write_text(
        yaml.safe_dump({"schema_version": "1.0", "slices": slices}), encoding="utf-8",
    )
    families = ("focused", "condensed", "deck", "lookback", "nudge")
    (program_dir / "template_contract.yaml").write_text(yaml.safe_dump({
        "schema_version": "1.0",
        "edition_family": {"default": "focused", "allowed": list(families)},
        "families": {
            family: {"order": ["health", "selected_changes"], "mandatory": ["health"],
                     "optional": ["selected_changes"],
                     "rules": {"selected_changes": {"render_only_if": "baseline_available"}}}
            for family in families
        },
    }), encoding="utf-8")
    (program_dir / "chapter_contract.yaml").write_text(yaml.safe_dump({
        "schema_version": "1.0",
        "chapters": [
            {"id": "example_map_day_gaps", "title": "Example gaps", "priority": 1,
             "include_in": ["focused", "deck"], "dimensions": ["adventure_readiness.deployment_velocity"]},
            {"id": "example_data_control_plane", "title": "Example control plane", "priority": 2,
             "include_in": ["focused"], "dimensions": []},
        ],
    }), encoding="utf-8")
    return program_dir


def _assert_report_bundle_contracts(bundle: ReportBundle) -> None:
    assert bundle.template_contract is not None, "template contract"
    assert bundle.chapter_contract is not None, "chapter contract"
    for family in ("focused", "condensed", "deck", "lookback", "nudge"):
        assert bundle.template_contract.family_for(family) is not None, f"template family {family}"
    focused = bundle.template_contract.family_for("focused")
    assert focused is not None
    assert focused.order[0] == "health", "template order"
    assert "selected_changes" in focused.rules, "template rule"
    assert focused.rules["selected_changes"].render_only_if == "baseline_available", "template rule"
    chapters = bundle.chapter_contract.chapters_for("focused")
    assert len(chapters) > 0, "first chapter"
    assert chapters[0].id == "example_map_day_gaps", "first chapter"
    assert len(chapters) > 1, "second chapter"
    assert chapters[1].id == "example_data_control_plane", "second chapter"
    deck = bundle.chapter_contract.chapters_for("deck")
    assert len(deck) > 0, "deck chapter"
    assert deck[0].id == "example_map_day_gaps", "deck chapter"
    assert bundle.chapter_contract.resolve_dimension("adventure_readiness.deployment_velocity") == (
        "Adventure Readiness", "Deployment Velocity",
    ), "chapter dimension mapping"
    assert "adventure_readiness.repairs_safety" in bundle.chapter_contract.unmapped_dimensions, "unmapped repairs"
    assert "contoso_pilot_readiness.example_ops" in bundle.chapter_contract.unmapped_dimensions, "unmapped ops"
    assert bundle.slice_contracts is not None
    contracts = {(contract.scorecard_name, contract.title): contract for contract in bundle.slice_contracts}
    velocity = contracts[("Adventure Readiness", "Deployment Velocity")]
    assert velocity.source_of_truth == "hybrid", "hybrid source"
    telemetry = velocity.source_contract.telemetry
    assert telemetry is not None, "telemetry metadata"
    assert telemetry.query_id == "velocity-p50", "telemetry query"
    assert telemetry.expected_grain == "daily", "telemetry grain"


@pytest.mark.parametrize(("removed", "message"), [
    ("template", "template contract"), ("chapter", "chapter contract"),
    ("focused", "template family focused"), ("condensed", "template family condensed"),
    ("deck", "template family deck"), ("lookback", "template family lookback"),
    ("nudge", "template family nudge"), ("order", "template order"), ("rule", "template rule"),
    ("first", "first chapter"), ("second", "second chapter"), ("deck chapter", "deck chapter"),
    ("mapping", "chapter dimension mapping"), ("repairs", "unmapped repairs"), ("ops", "unmapped ops"),
    ("hybrid", "hybrid source"), ("telemetry", "telemetry metadata"),
    ("query", "telemetry.query_id"), ("grain", "telemetry.expected_grain"),
])
def test_report_bundle_contract_assertions_detect_removed_inputs(tmp_path: Path, removed: str, message: str) -> None:
    editions_root, programs_root = _write_demo_v2_layout(tmp_path)
    program_dir = _write_report_bundle_contracts(programs_root)

    def edit(filename: str, change) -> None:
        path = program_dir / filename
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        change(document)
        path.write_text(yaml.safe_dump(document), encoding="utf-8")

    if removed == "template":
        (program_dir / "template_contract.yaml").unlink()
    elif removed == "chapter":
        (program_dir / "chapter_contract.yaml").unlink()
    elif removed in {"focused", "condensed", "deck", "lookback", "nudge"}:
        def remove_family(document) -> None:
            if removed == "focused":
                document["edition_family"]["default"] = "condensed"
            document["edition_family"]["allowed"].remove(removed)
            del document["families"][removed]
        edit("template_contract.yaml", remove_family)
    elif removed == "order":
        def remove_order(document) -> None:
            document["families"]["focused"]["order"] = ["selected_changes", "health"]
        edit("template_contract.yaml", remove_order)
    elif removed == "rule":
        edit("template_contract.yaml", lambda document: document["families"]["focused"]["rules"].clear())
    elif removed == "first":
        edit("chapter_contract.yaml", lambda document: document["chapters"].pop(0))
    elif removed == "second":
        edit("chapter_contract.yaml", lambda document: document["chapters"].pop())
    elif removed == "deck chapter":
        edit("chapter_contract.yaml", lambda document: document["chapters"][0].update(include_in=["focused"]))
    elif removed == "mapping":
        def remove_mapping(document) -> None:
            document["scorecards"][0]["dimensions"][0]["name"] = "Example Velocity"
            document["scorecards"][1]["dimensions"][0]["linked_dimension"] = "Example Velocity"
        edit("scorecards.yaml", remove_mapping)
        edit("slice_contracts.yaml", lambda document: document["slices"][0].update(title="Example Velocity"))
        edit("chapter_contract.yaml", lambda document: document["chapters"][0].update(
            dimensions=["adventure_readiness.example_velocity"],
        ))
    elif removed in {"repairs", "ops"}:
        def remove_dimension(document) -> None:
            if removed == "repairs":
                document["scorecards"][0]["dimensions"].pop(1)
            else:
                document["scorecards"].pop(1)
        edit("scorecards.yaml", remove_dimension)
        edit("slice_contracts.yaml", lambda document: document["slices"].pop(1 if removed == "repairs" else 2))
    elif removed == "hybrid":
        edit("slice_contracts.yaml", lambda document: document["slices"][0].pop("source_of_truth"))
    elif removed == "telemetry":
        edit("slice_contracts.yaml", lambda document: document["slices"][0]["source_contract"].clear())
    else:
        field = "query_id" if removed == "query" else "expected_grain"
        edit("slice_contracts.yaml", lambda document: document["slices"][0]["source_contract"]["telemetry"].pop(field))

    if removed in {"query", "grain"}:
        with pytest.raises(ConfigError, match=message):
            load_report_bundle("demo_weekly", editions_root=editions_root, programs_root=programs_root)
    else:
        bundle = load_report_bundle("demo_weekly", editions_root=editions_root, programs_root=programs_root)
        with pytest.raises(AssertionError, match=message):
            _assert_report_bundle_contracts(bundle)


class ConfigLoaderTests(unittest.TestCase):
    def test_required_inline_chart_cannot_be_replaced_by_golden_queries(self) -> None:
        for source in ("program", "edition"):
            for query_id in ("required-inline-chart", "velocity-p50"):
                with self.subTest(source=source, query_id=query_id), TemporaryDirectory() as temp_dir:
                    editions_root, programs_root = _write_demo_v2_layout(Path(temp_dir))
                    path = (
                        programs_root / "demo" / "program.yaml"
                        if source == "program" else editions_root / "demo_weekly.yaml"
                    )
                    document = yaml.safe_load(path.read_text(encoding="utf-8"))
                    document.setdefault("kusto", {})["queries"] = [{
                        "id": query_id, "cluster": "https://example.test", "database": "synthetic",
                        "kql": "print value=1", "section": "Required chart", "render_as": "chart_image",
                        "confidence": "high", "chart_blocks_publish": True,
                    }]
                    path.write_text(yaml.safe_dump(document), encoding="utf-8")

                    with self.assertRaisesRegex(ConfigError, "required inline chart.*golden"):
                        load_report_config(
                            "demo_weekly", editions_root=editions_root, programs_root=programs_root,
                        )

    def test_invalid_edition_chart_policy_is_not_hidden_by_golden_queries(self) -> None:
        for field, value in (
            ("chart_blocks_publish", "true"),
            ("chart_blocks_publish", 1),
            ("chart_cache_ttl_hours", -1),
            ("chart_cache_ttl_hours", True),
        ):
            for mode in ("enabled", "charts_disabled", "kusto_disabled"):
                with self.subTest(field=field, value=value, mode=mode), TemporaryDirectory() as temp_dir:
                    editions_root, programs_root = _write_demo_v2_layout(Path(temp_dir))
                    path = editions_root / "demo_weekly.yaml"
                    document = yaml.safe_load(path.read_text(encoding="utf-8"))
                    document["kusto"] = {"queries": [{
                        "id": "inline-chart", "cluster": "https://example.test", "database": "synthetic",
                        "kql": "print value=1", "section": "Inline chart", "render_as": "chart_image",
                        "confidence": "high", field: value,
                    }]}
                    if mode == "charts_disabled":
                        document["chart"] = {"enabled": False}
                    elif mode == "kusto_disabled":
                        document["kusto"]["enabled"] = False
                    path.write_text(yaml.safe_dump(document), encoding="utf-8")

                    with self.assertRaisesRegex(ConfigError, field):
                        load_report_config(
                            "demo_weekly", editions_root=editions_root, programs_root=programs_root,
                        )

    def test_required_inline_chart_selection_compatibility(self) -> None:
        for case in ("no_golden", "optional", "edition_disabled", "global_disabled", "kusto_disabled"):
            with self.subTest(case=case), TemporaryDirectory() as temp_dir:
                editions_root, programs_root = _write_demo_v2_layout(Path(temp_dir))
                program_path = programs_root / "demo" / "program.yaml"
                document = yaml.safe_load(program_path.read_text(encoding="utf-8"))
                document["kusto"]["enabled"] = case != "kusto_disabled"
                document["kusto"]["queries"] = [{
                    "id": "inline-chart", "cluster": "https://example.test", "database": "synthetic",
                    "kql": "print value=1", "section": "Inline chart", "render_as": "chart_image",
                    "confidence": "high", "chart_blocks_publish": case != "optional",
                }]
                program_path.write_text(yaml.safe_dump(document), encoding="utf-8")
                if case == "no_golden":
                    query_path = programs_root / "demo" / "knowledge" / "golden_queries.yaml"
                    query_path.write_text("schema_version: '1.0'\nqueries: []\n", encoding="utf-8")
                elif case == "edition_disabled":
                    edition_path = editions_root / "demo_weekly.yaml"
                    edition = yaml.safe_load(edition_path.read_text(encoding="utf-8"))
                    edition["chart"] = {"enabled": False}
                    edition_path.write_text(yaml.safe_dump(edition), encoding="utf-8")

                with patch("src.core.kusto_rendering._VERTEX_CHARTS_ENABLED", case != "global_disabled"):
                    config = load_report_config(
                        "demo_weekly", editions_root=editions_root, programs_root=programs_root,
                    )

                expected_query = "inline-chart" if case == "no_golden" else "velocity-p50"
                self.assertEqual(config.kusto.queries[0].id, expected_query)
                if case == "no_golden":
                    self.assertTrue(config.kusto.queries[0].chart_blocks_publish)

    def test_chart_publish_policy_reaches_report_config(self) -> None:
        with TemporaryDirectory() as temp_dir:
            editions_root, programs_root = _write_demo_v2_layout(Path(temp_dir))
            query_path = programs_root / "demo" / "knowledge" / "golden_queries.yaml"
            document = yaml.safe_load(query_path.read_text(encoding="utf-8"))
            document["queries"][0].update(
                render_as="chart_image", chart_blocks_publish=True, chart_cache_ttl_hours=7,
            )
            query_path.write_text(yaml.safe_dump(document), encoding="utf-8")

            config = load_report_config("demo_weekly", editions_root=editions_root, programs_root=programs_root)

            self.assertTrue(config.kusto.queries[0].chart_blocks_publish)
            self.assertEqual(config.kusto.queries[0].chart_cache_ttl_hours, 7)

    def test_invalid_chart_publish_policy_is_rejected(self) -> None:
        for field, value in (
            ("chart_blocks_publish", "invalid"),
            ("chart_cache_ttl_hours", -1),
            ("chart_cache_ttl_hours", True),
        ):
            with self.subTest(field=field, value=value), TemporaryDirectory() as temp_dir:
                editions_root, programs_root = _write_demo_v2_layout(Path(temp_dir))
                query_path = programs_root / "demo" / "knowledge" / "golden_queries.yaml"
                document = yaml.safe_load(query_path.read_text(encoding="utf-8"))
                document["queries"][0][field] = value
                query_path.write_text(yaml.safe_dump(document), encoding="utf-8")

                with self.assertRaises(ConfigError):
                    load_report_config("demo_weekly", editions_root=editions_root, programs_root=programs_root)

    def test_edition_chart_disable_reaches_report_config(self) -> None:
        with TemporaryDirectory() as temp_dir:
            editions_root, programs_root = _write_demo_v2_layout(
                Path(temp_dir), edition_extra="chart:\n  enabled: false",
            )

            config = load_report_config("demo_weekly", editions_root=editions_root, programs_root=programs_root)

            self.assertIsNotNone(config.charts)
            assert config.charts is not None
            self.assertFalse(config.charts.enabled)

    def test_edition_chart_renderer_modules_are_parsed(self) -> None:
        with TemporaryDirectory() as temp_dir:
            editions_root, programs_root = _write_demo_v2_layout(
                Path(temp_dir), edition_extra="chart:\n  renderer_modules:\n    - programs.synthetic.charts.renderers",
            )

            config = load_report_config("demo_weekly", editions_root=editions_root, programs_root=programs_root)

            self.assertIsNotNone(config.charts)
            assert config.charts is not None
            self.assertTrue(config.charts.enabled)
            self.assertEqual(config.charts.renderer_modules[0].module_name, "programs.synthetic.charts.renderers")

    def test_invalid_edition_chart_switch_is_rejected(self) -> None:
        with TemporaryDirectory() as temp_dir:
            editions_root, programs_root = _write_demo_v2_layout(
                Path(temp_dir), edition_extra="chart:\n  enabled: invalid",
            )
            with self.assertRaises(ConfigError):
                load_report_config("demo_weekly", editions_root=editions_root, programs_root=programs_root)

    def test_invalid_edition_chart_modules_are_rejected(self) -> None:
        for value in ("invalid", "[123]", "['']"):
            with self.subTest(value=value), TemporaryDirectory() as temp_dir:
                editions_root, programs_root = _write_demo_v2_layout(
                    Path(temp_dir), edition_extra=f"chart:\n  renderer_modules: {value}",
                )
                with self.assertRaises(ConfigError):
                    load_report_config("demo_weekly", editions_root=editions_root, programs_root=programs_root)

    def test_declared_kusto_limits_reach_resolved_and_report_config(self) -> None:
        from src.core.kusto_result_limits import KustoResultLimits

        with TemporaryDirectory() as temp_dir:
            editions_root, programs_root = _write_demo_v2_layout(Path(temp_dir))
            query_path = programs_root / "demo" / "knowledge" / "golden_queries.yaml"
            document = yaml.safe_load(query_path.read_text(encoding="utf-8"))
            document["queries"][0]["result_limits"] = {
                "projected_columns": ["Value"], "max_rows": 2, "max_bytes": 100,
            }
            document["queries"][0]["expected_cardinality"] = "scalar_required"
            query_path.write_text(yaml.safe_dump(document), encoding="utf-8")
            config = load_report_config("demo_weekly", editions_root=editions_root, programs_root=programs_root)
            self.assertEqual(config.kusto.queries[0].result_limits, KustoResultLimits(("Value",), 2, 100))
            self.assertEqual(config.kusto.queries[0].expected_cardinality, "scalar_required")
            document["queries"][0]["result_limits"]["max_rows"] = True
            query_path.write_text(yaml.safe_dump(document), encoding="utf-8")
            with self.assertRaisesRegex(ConfigError, "result_limits"):
                load_report_config("demo_weekly", editions_root=editions_root, programs_root=programs_root)

    def test_program_editorial_rules_use_defaults_when_optional_file_is_missing(self) -> None:
        from src.core.config_loader import load_program_editorial_rules

        with TemporaryDirectory() as temp_dir:
            rules = load_program_editorial_rules("demo", programs_root=Path(temp_dir) / "programs")

        self.assertEqual(rules.schema_version, "1.0")
        self.assertEqual(rules.stale_warn_days, 14)
        self.assertEqual(rules.stale_block_days, 30)
        self.assertEqual(rules.banned_phrases, ())
        self.assertEqual(rules.banned_openings, ())

    def test_program_editorial_rules_load_selected_program_rules(self) -> None:
        from src.core.config_loader import load_program_editorial_rules

        with TemporaryDirectory() as temp_dir:
            programs_root = Path(temp_dir) / "selected"
            program_dir = programs_root / "demo"
            program_dir.mkdir(parents=True)
            (program_dir / "editorial_rules.yaml").write_text(
                "schema_version: '1.0'\nstale_warn_days: 14\nstale_block_days: 30\n"
                "banned_phrases: [selectedsyntheticphrase]\nbanned_openings: []\nverbosity: {}\n",
                encoding="utf-8",
            )
            (programs_root / "other").mkdir()
            (programs_root / "other" / "editorial_rules.yaml").write_text(
                "schema_version: '1.0'\nstale_warn_days: 14\nstale_block_days: 30\n"
                "banned_phrases: [otherphrase]\nbanned_openings: []\nverbosity: {}\n",
                encoding="utf-8",
            )

            rules = load_program_editorial_rules("demo", programs_root=programs_root)

        self.assertEqual(rules.banned_phrases, ("selectedsyntheticphrase",))

    def test_program_editorial_rules_fail_safely_for_invalid_present_file(self) -> None:
        from src.core.config_loader import load_program_editorial_rules

        with TemporaryDirectory() as temp_dir:
            programs_root = Path(temp_dir) / "programs"
            program_dir = programs_root / "demo"
            program_dir.mkdir(parents=True)
            rules_path = program_dir / "editorial_rules.yaml"
            rules_path.write_text(
                "schema_version: invalid\nprivate: SECRET-SYNTHETIC-CONTENT\n",
                encoding="utf-8",
            )

            with self.assertRaises(ConfigError) as failure:
                load_program_editorial_rules("demo", programs_root=programs_root)

        self.assertNotIn("SECRET-SYNTHETIC-CONTENT", str(failure.exception))
        self.assertNotIn(str(rules_path), str(failure.exception))

    def test_program_editorial_rules_fail_safely_when_presence_check_is_unreadable(self) -> None:
        from src.core.config_loader import load_program_editorial_rules

        with TemporaryDirectory() as temp_dir:
            programs_root = Path(temp_dir) / "programs"
            program_dir = programs_root / "demo"
            program_dir.mkdir(parents=True)

            with patch.object(Path, "lstat", side_effect=PermissionError("SECRET-SYNTHETIC-CONTENT")):
                with self.assertRaises(ConfigError) as failure:
                    load_program_editorial_rules("demo", programs_root=programs_root)

        self.assertNotIn("SECRET-SYNTHETIC-CONTENT", str(failure.exception))

    def test_load_editorial_rules_parses_edition_specific_verbosity_limits(self) -> None:
        with TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "editorial_rules.yaml"
            path.write_text(
                dedent(
                    """
                    schema_version: "1.0"
                    stale_warn_days: 14
                    stale_block_days: 30
                    banned_phrases: []
                    banned_openings: []
                    voice_contract:
                      applies_to_editions: [acme_weekly]
                      program_tokens: [acme, northwind]
                      abstract_phrases: [materially narrower]
                      synthetic_delta_prefixes: [NEW, ETA]
                      decision_lead_terms: [blocking, checkpoint]
                      static_concrete_terms: [exampleteam, azure core]
                      exec_summary_bucket_prefixes: ['acme:']
                      objective_preamble_prefixes: [the objective of the acme program is]
                    verbosity:
                      workstream_blurb_max_sentences: 4
                      workstream_blurb_max_words:
                        default: 90
                        narrative: 150
                      exec_summary_max_words:
                        default: 150
                        condensed: 75
                        deck: 100
                      exec_bullet_max_words: 25
                      exec_max_bullets: 3
                      scorecard_summary_max_sentences: 3
                    """
                ).strip(),
                encoding="utf-8",
            )

            rules = load_editorial_rules(path)

            self.assertEqual(rules.verbosity.workstream_blurb_max_words, 90)
            self.assertEqual(rules.verbosity.workstream_blurb_max_words_by_edition.narrative, 150)
            self.assertEqual(rules.verbosity.exec_summary_max_words, 150)
            self.assertEqual(rules.verbosity.exec_summary_max_words_by_edition.condensed, 75)
            self.assertEqual(rules.verbosity.exec_summary_max_words_by_edition.deck, 100)
            self.assertEqual(rules.voice_contract.applies_to_editions, ("acme_weekly",))
            self.assertEqual(rules.voice_contract.program_tokens, ("acme", "northwind"))
            self.assertEqual(rules.voice_contract.synthetic_delta_prefixes, ("NEW", "ETA"))

    def test_resolve_edition_parses_dependency_ado_queries(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            editions_root, programs_root = _write_demo_v2_layout(root)
            (programs_root / "demo" / "workstreams.yaml").write_text(
                """
schema_version: "2.0"
workstreams:
  - id: ws_demo
    name: Demo WS
    area_paths: ['One\\Demo']
    dri_email: demo@example.com
    signal_sources:
      dependency_ado_queries:
        - label: AcmeStage stager
          area_path: Acme\\Fleet Compute\\AcmeStage\\Stager
          resolution_path: cross_org_onedeploy
        - label: EXAMPLETEAM gap owners
          work_item_ids: [1001, 1002]
          resolution_path: cross_org_compute_exn
""".strip(),
                encoding="utf-8",
            )

            resolved = resolve_edition(
                "demo_weekly",
                editions_root=editions_root,
                programs_root=programs_root,
            )

            self.assertIsNotNone(resolved)
            assert resolved is not None
            signal_sources = resolved.workstreams[0].signal_sources
            self.assertIsNotNone(signal_sources)
            assert signal_sources is not None
            self.assertEqual(len(signal_sources.dependency_ado_queries), 2)
            self.assertEqual(signal_sources.dependency_ado_queries[0].label, "AcmeStage stager")
            self.assertEqual(
                signal_sources.dependency_ado_queries[0].area_path,
                "Acme\\Fleet Compute\\AcmeStage\\Stager",
            )
            self.assertEqual(
                signal_sources.dependency_ado_queries[1].work_item_ids,
                (1001, 1002),
            )

    def test_resolve_edition_parses_m365_signal_source_work_item_ids(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            editions_root, programs_root = _write_demo_v2_layout(root)
            (programs_root / "demo" / "workstreams.yaml").write_text(
                """
schema_version: "2.0"
workstreams:
  - id: ws_demo
    name: Demo WS
    area_paths: ['One\\Demo']
    dri_email: demo@example.com
    signal_sources:
      teams_meeting_series:
        - display_name: Weekly sync
          series_id: series-1
          work_item_ids: [1001, 1002]
      teams_chats:
        - display_name: Chat
          thread_id: thread-1
          work_item_ids: [2001]
      email_threads:
        - display_name: Thread
          thread_id: email-1
          work_item_ids: [3001, 3002]
""".strip(),
                encoding="utf-8",
            )

            resolved = resolve_edition(
                "demo_weekly",
                editions_root=editions_root,
                programs_root=programs_root,
            )

            assert resolved is not None
            signal_sources = resolved.workstreams[0].signal_sources
            assert signal_sources is not None
            self.assertEqual(signal_sources.teams_meeting_series[0].work_item_ids, (1001, 1002))
            self.assertEqual(signal_sources.teams_chats[0].work_item_ids, (2001,))
            self.assertEqual(signal_sources.email_threads[0].work_item_ids, (3001, 3002))

    def test_resolve_edition_parses_workstream_ado_repository_ids(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            editions_root, programs_root = _write_demo_v2_layout(root)
            (programs_root / "demo" / "workstreams.yaml").write_text(
                """
schema_version: "2.0"
workstreams:
  - id: ws_demo
    name: Demo WS
    area_paths: ['One\\Demo']
    ado_repository_ids: [repo-alpha, repo-beta]
    dri_email: demo@example.com
""".strip(),
                encoding="utf-8",
            )

            resolved = resolve_edition(
                "demo_weekly",
                editions_root=editions_root,
                programs_root=programs_root,
            )

            self.assertIsNotNone(resolved)
            assert resolved is not None
            self.assertEqual(resolved.workstreams[0].ado_repository_ids, ("repo-alpha", "repo-beta"))

    def test_resolve_edition_reads_workstreams_via_fact_store_and_preserves_yaml_order(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            editions_root, programs_root = _write_demo_v2_layout(root)
            (programs_root / "demo" / "workstreams.yaml").write_text(
                """
schema_version: "2.0"
workstreams:
  - id: ws_beta
    name: Beta WS
    area_paths: ['One\\Beta']
    dri_email: beta@example.com
  - id: ws_alpha
    name: Alpha WS
    area_paths: ['One\\Alpha']
    dri_email: alpha@example.com
""".strip(),
                encoding="utf-8",
            )

            baseline = resolve_edition(
                "demo_weekly",
                editions_root=editions_root,
                programs_root=programs_root,
            )

            self.assertIsNotNone(baseline)
            assert baseline is not None
            reversed_workstreams = tuple(reversed(baseline.workstreams))

            with patch(
                "src.core.program_fact_store.load_current_workstreams",
                return_value=reversed_workstreams,
            ) as load_current_workstreams_mock:
                resolved = resolve_edition(
                    "demo_weekly",
                    editions_root=editions_root,
                    programs_root=programs_root,
                )

            self.assertIsNotNone(resolved)
            assert resolved is not None
            load_current_workstreams_mock.assert_called_once_with("demo", programs_root=programs_root)
            self.assertEqual(tuple(workstream.id for workstream in resolved.workstreams), ("ws_beta", "ws_alpha"))
            self.assertEqual(
                tuple(entry["id"] for entry in resolved.raw_workstreams["workstreams"]),
                ("ws_beta", "ws_alpha"),
            )

    def test_resolve_edition_parses_program_golden_query_activation_ids(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            editions_root, programs_root = _write_demo_v2_layout(root)
            program_path = programs_root / "demo" / "program.yaml"
            program_doc = yaml.safe_load(program_path.read_text(encoding="utf-8"))
            program_doc["golden_queries"] = ["fabrikam-examplehealth-m0"]
            program_path.write_text(
                yaml.safe_dump(program_doc, sort_keys=False, allow_unicode=False),
                encoding="utf-8",
            )

            resolved = resolve_edition(
                "demo_weekly",
                editions_root=editions_root,
                programs_root=programs_root,
            )

            self.assertIsNotNone(resolved)
            assert resolved is not None
            self.assertEqual(resolved.program.golden_queries, ("fabrikam-examplehealth-m0",))

    def test_load_report_config_resolves_linked_scorecard_dimension_filters(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            editions_root, programs_root = _write_demo_v2_layout(root)
            (programs_root / "demo" / "scorecards.yaml").write_text(
                """
schema_version: "2.0"
scorecards:
  - name: Adventure Readiness
    dimensions:
      - name: Deployment Velocity
        workstream_id: ws_demo
        description: Shared deployment evidence
        ado_filter: "tag contains 'Deployment'"
  - name: Contoso Pilot Readiness
    dimensions:
      - name: Deployment
        workstream_id: ws_demo
        linked_scorecard: Adventure Readiness
        linked_dimension: Deployment Velocity
""".strip(),
                encoding="utf-8",
            )

            resolved = resolve_edition(
                "demo_weekly",
                editions_root=editions_root,
                programs_root=programs_root,
            )

            self.assertIsNotNone(resolved)
            assert resolved is not None
            linked_dimension = resolved.scorecards[1].dimensions[0]
            self.assertEqual(linked_dimension.linked_scorecard_name, "Adventure Readiness")
            self.assertEqual(linked_dimension.linked_dimension_name, "Deployment Velocity")

            config = load_report_config(
              "demo_weekly",
              editions_root=editions_root,
              programs_root=programs_root,
            )

            linked_settings = config.scorecards[1].dimensions[0]
            self.assertEqual(linked_settings.linked_scorecard_name, "Adventure Readiness")
            self.assertEqual(linked_settings.linked_dimension_name, "Deployment Velocity")
            self.assertEqual(linked_settings.description, "Shared deployment evidence")
            self.assertEqual(linked_settings.ado_filter, "tag contains 'Deployment'")

    @pytest.mark.operator
    def test_load_bundle_with_mode_includes_canonical_contoso_diag_dimension_in_live_nova_config(self) -> None:
      from src.core.edition_resolver import EDITIONS_ROOT
      if not (EDITIONS_ROOT / "acme_weekly.yaml").exists():
          self.skipTest("Requires local edition data")
      bundle = load_report_bundle("acme_weekly")

      contoso_scorecard = next(
        scorecard for scorecard in bundle.config.scorecards if scorecard.name == "Contoso Pilot Readiness"
      )
      dimension_names = tuple(dimension.name for dimension in contoso_scorecard.dimensions)

      self.assertIn("Deploy. Velocity", dimension_names)
      self.assertIn("Repairs & Safety", dimension_names)
      self.assertEqual(len(dimension_names), 9)

    @pytest.mark.operator
    def test_discover_report_editions_returns_nova(self) -> None:
        from src.core.edition_resolver import EDITIONS_ROOT
        if not (EDITIONS_ROOT / "acme_weekly.yaml").exists():
            self.skipTest("Requires local edition data")
        self.assertEqual(
            discover_report_editions(),
            ("samplefleet_nudge", "fabrikam_weekly", "nova_daily", "nova_lt_deck", "nova_nudge", "nova_quarterly", "acme_weekly"),
        )

    @pytest.mark.operator
    def test_load_bundle_with_mode_reads_new_v2_nova_editions(self) -> None:
        from src.core.edition_resolver import EDITIONS_ROOT
        if not (EDITIONS_ROOT / "nova_daily.yaml").exists():
            self.skipTest("Requires local edition data")
        daily = load_bundle_with_mode("nova_daily")
        deck = load_bundle_with_mode("nova_lt_deck")
        quarterly = load_bundle_with_mode("nova_quarterly")
        fabrikam = load_bundle_with_mode("fabrikam_weekly")

        self.assertEqual(daily.mode, "v2")
        self.assertEqual(daily.bundle.config.edition.type, "condensed")
        self.assertEqual(deck.mode, "v2")
        self.assertEqual(deck.bundle.config.edition.type, "deck")
        self.assertEqual(quarterly.mode, "v2")
        self.assertEqual(quarterly.bundle.config.edition.type, "lookback")
        self.assertEqual(quarterly.bundle.config.edition.cadence, "quarterly")
        self.assertEqual(quarterly.bundle.config.ado.date_window_days, 91)
        self.assertEqual(fabrikam.mode, "v2")
        self.assertEqual(fabrikam.bundle.config.edition.type, "narrative")
        self.assertEqual(fabrikam.bundle.config.layout_mode, "dashboard")
        self.assertEqual(fabrikam.bundle.program_context.program_name, "Fabrikam")
        self.assertEqual(fabrikam.bundle.config.scorecards[0].name, "Fabrikam Weekly Update")

    @pytest.mark.operator
    def test_load_report_config_returns_expected_shape(self) -> None:
        from src.core.edition_resolver import EDITIONS_ROOT
        if not (EDITIONS_ROOT / "acme_weekly.yaml").exists():
            self.skipTest("Requires local edition data")
        config = load_report_config("acme_weekly")
        self.assertEqual(config.edition.name, "acme_weekly")
        self.assertEqual(config.edition.type, "detailed")
        self.assertEqual(config.layout_mode, "dashboard")
        self.assertEqual(config.ado.organization, "contoso")
        self.assertEqual(config.ado.api_timeout_seconds, 60)
        self.assertEqual(config.ado_fetch_timeout_seconds, 60)
        self.assertTrue(config.forecast_enabled)
        self.assertIsNone(config.mobile_safe_scorecards)
        self.assertEqual(config.scorecard_sort, "risk_desc")
        self.assertTrue(config.scorecard_plain_text_only)
        self.assertEqual(config.brand_name, "Program Hygiene")
        self.assertIsNone(config.brand_header_url)
        self.assertIsNone(config.cadence_note)
        self.assertEqual(len(config.scorecards), 2)
        self.assertIn(
          "Deployment Velocity",
          [dimension.name for dimension in config.scorecards[0].dimensions],
        )
        self.assertTrue(config.kusto.enabled)
        self.assertEqual(len(config.kusto.queries), 8)
        self.assertEqual(config.kusto.queries[0].id, "fleet-health")
        self.assertEqual(config.kusto.queries[0].render_as, "table")
        self.assertFalse(config.kusto.queries[0].kusto_section_validates_slice)
        self.assertTrue(config.m365.enabled)
        self.assertTrue(config.m365.prefer_agency)
        self.assertIn("newsletter_search", dir(config.m365.workiq))
        self.assertTrue(config.m365.workiq.newsletter_search)
        self.assertEqual(len(config.m365.bluebird.teams_channels), 1)
        self.assertTrue(config.m365.bluebird.teams_channels[0].strip())
        self.assertEqual(config.m365.bluebird.lookback_days, 7)
        self.assertEqual(config.m365.offline.transcript_dir, "backfill/transcripts/")

    def test_load_report_config_reads_m365_settings(self) -> None:
        with TemporaryDirectory() as temp_dir:
            editions_root, programs_root = _write_demo_v2_layout(
                Path(temp_dir),
                m365_yaml="""
  enabled: true
  prefer_agency: false
  workiq:
    newsletter_search: "demo newsletters"
    feedback_search: "demo feedback"
    teams_search: "demo teams"
  bluebird:
    teams_channels:
      - "demo: channel"
      - "demo: leadership"
    lookback_days: 21
  offline:
    newsletter_dir: "offline/emails"
    transcript_dir: "offline/transcripts"
""",
            )
            config = load_report_config(
                "demo_weekly",
                editions_root=editions_root,
                programs_root=programs_root,
            )

        self.assertTrue(config.m365.enabled)
        self.assertFalse(config.m365.prefer_agency)
        self.assertEqual(config.m365.workiq.newsletter_search, "demo newsletters")
        self.assertEqual(config.m365.workiq.feedback_search, "demo feedback")
        self.assertEqual(config.m365.workiq.teams_search, "demo teams")
        self.assertEqual(config.m365.bluebird.teams_channels, ("demo: channel", "demo: leadership"))
        self.assertEqual(config.m365.bluebird.lookback_days, 21)
        self.assertEqual(config.m365.offline.newsletter_dir, "offline/emails")
        self.assertEqual(config.m365.offline.transcript_dir, "offline/transcripts")

    @pytest.mark.operator
    def test_resolve_edition_includes_live_contoso_saved_query_ids(self) -> None:
      from src.core.edition_resolver import EDITIONS_ROOT
      if not (EDITIONS_ROOT / "acme_weekly.yaml").exists():
          self.skipTest("Requires local edition data")
      resolved = resolve_edition("acme_weekly")

      assert resolved is not None
      contoso_workstream = next(
        workstream for workstream in resolved.workstreams if workstream.id == "exd_on_exn"
        )

      self.assertGreaterEqual(len(contoso_workstream.ado_saved_query_ids), 4)
      self.assertIn("00000000-0000-4000-8000-000000000001", contoso_workstream.ado_saved_query_ids)
      self.assertIn("00000000-0000-4000-8000-000000000003", contoso_workstream.ado_saved_query_ids)

    def test_load_report_config_reads_timeout_alias_and_ux_flags(self) -> None:
        with TemporaryDirectory() as temp_dir:
            editions_root, programs_root = _write_demo_v2_layout(
                Path(temp_dir),
                edition_extra="""
ado_fetch_timeout_seconds: 45
forecast_enabled: true
mobile_safe_scorecards: row
""",
            )
            config = load_report_config(
                "demo_weekly",
                editions_root=editions_root,
                programs_root=programs_root,
            )

        self.assertEqual(config.ado_fetch_timeout_seconds, 45)
        self.assertEqual(config.ado.api_timeout_seconds, 45)
        self.assertTrue(config.forecast_enabled)
        self.assertEqual(config.mobile_safe_scorecards, "row")

    def test_resolve_edition_applies_ado_fetch_timeout_override_to_program_ado_config(self) -> None:
        with TemporaryDirectory() as temp_dir:
            editions_root, programs_root = _write_demo_v2_layout(
                Path(temp_dir),
                edition_extra="""
ado_fetch_timeout_seconds: 45
""",
            )
            resolved = resolve_edition(
                "demo_weekly",
                editions_root=editions_root,
                programs_root=programs_root,
            )

        self.assertIsNotNone(resolved)
        assert resolved is not None
        self.assertIsNotNone(resolved.program.ado)
        assert resolved.program.ado is not None
        self.assertEqual(resolved.edition.ado_fetch_timeout_seconds, 45)
        self.assertEqual(resolved.program.ado.api_timeout_seconds, 45)

    def test_load_report_config_reads_ado_proposal_ttl_hours(self) -> None:
        with TemporaryDirectory() as temp_dir:
            editions_root, programs_root = _write_demo_v2_layout(Path(temp_dir))
            program_path = programs_root / "demo" / "program.yaml"
            program_doc = yaml.safe_load(program_path.read_text(encoding="utf-8"))
            assert isinstance(program_doc, dict)
            ado_block = program_doc.setdefault("ado", {})
            assert isinstance(ado_block, dict)
            ado_block["proposal_ttl_hours"] = 96
            program_path.write_text(yaml.safe_dump(program_doc, sort_keys=False), encoding="utf-8")

            config = load_report_config(
                "demo_weekly",
                editions_root=editions_root,
                programs_root=programs_root,
            )

        self.assertEqual(config.ado.proposal_ttl_hours, 96)

    @pytest.mark.operator
    def test_load_report_config_substitutes_present_env_values(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "VERTEX_AI_DEPLOYMENT": "blurb-model",
                "VERTEX_EXEC_DEPLOYMENT": "summary-model",
            },
            clear=False,
        ):
            from src.core.edition_resolver import EDITIONS_ROOT
            if not (EDITIONS_ROOT / "acme_weekly.yaml").exists():
                self.skipTest("Requires local edition data")
            config = load_report_config("acme_weekly")
        self.assertEqual(config.ai.blurb_deployment, "blurb-model")
        self.assertEqual(config.ai.exec_summary_deployment, "summary-model")

    def test_load_report_config_reads_backup_deployments(self) -> None:
        with TemporaryDirectory() as temp_dir:
            editions_root, programs_root = _write_demo_v2_layout(Path(temp_dir))
            program_path = programs_root / "demo" / "program.yaml"
            program_doc = yaml.safe_load(program_path.read_text(encoding="utf-8"))
            assert isinstance(program_doc, dict)
            ai_block = program_doc.setdefault("ai", {})
            assert isinstance(ai_block, dict)
            ai_block["enabled"] = True
            ai_block["blurb_deployment"] = "primary-blurb"
            ai_block["blurb_backup_deployment"] = "backup-blurb"
            ai_block["exec_summary_deployment"] = "primary-exec"
            ai_block["exec_summary_backup_deployment"] = "backup-exec"
            program_path.write_text(yaml.safe_dump(program_doc, sort_keys=False), encoding="utf-8")

            config = load_report_config(
                "demo_weekly",
                editions_root=editions_root,
                programs_root=programs_root,
            )

        self.assertEqual(config.ai.blurb_deployment, "primary-blurb")
        self.assertEqual(config.ai.blurb_backup_deployment, "backup-blurb")
        self.assertEqual(config.ai.exec_summary_deployment, "primary-exec")
        self.assertEqual(config.ai.exec_summary_backup_deployment, "backup-exec")

    def test_load_report_bundle_includes_program_context_and_rules(self) -> None:
        with TemporaryDirectory() as temp_dir:
            editions_root, programs_root = _write_demo_v2_layout(Path(temp_dir))
            _write_report_bundle_contracts(programs_root)
            bundle = load_report_bundle("demo_weekly", editions_root=editions_root, programs_root=programs_root)
        self.assertIsNotNone(bundle.program_context)
        self.assertIsNotNone(bundle.slice_contracts)
        assert bundle.program_context is not None
        assert bundle.slice_contracts is not None
        self.assertEqual(bundle.program_context.program_name, "Demo Program")
        self.assertEqual(bundle.editorial_rules.stale_warn_days, 14)
        self.assertEqual(bundle.editorial_rules.stale_block_days, 30)
        self.assertEqual(
            len(bundle.slice_contracts),
            sum(len(scorecard.dimensions) for scorecard in bundle.config.scorecards),
        )
        contracts = {(contract.scorecard_name, contract.title): contract for contract in bundle.slice_contracts}
        self.assertIn(("Contoso Pilot Readiness", "Example Ops"), contracts)
        # Example Ops is a linked dimension (inherits filter from Acme); blank filter is not an error
        self.assertFalse(contracts[("Contoso Pilot Readiness", "Example Ops")].degradation.blank_filter_is_error)
        linked = bundle.config.scorecards[1].dimensions[0]
        self.assertEqual(linked.linked_scorecard_name, "Adventure Readiness")
        self.assertEqual(linked.linked_dimension_name, "Deployment Velocity")
        _assert_report_bundle_contracts(bundle)

    def test_load_bundle_with_mode_rejects_missing_edition(self) -> None:
      self.assertRaises(FileNotFoundError, load_bundle_with_mode, "removed_edition")

    def test_load_bundle_with_mode_synthesizes_v2_layout(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            reports_root = root / "reports"
            editions_root, programs_root = _write_demo_v2_layout(root)
            result = load_bundle_with_mode(
                "demo_weekly",
                reports_root=reports_root,
                editions_root=editions_root,
                programs_root=programs_root,
            )

        self.assertEqual(result.mode, "v2")
        self.assertEqual(result.bundle.config.edition.name, "demo_weekly")
        self.assertEqual(result.bundle.config.ado.area_paths, ("One\\Demo",))
        self.assertEqual(len(result.bundle.config.kusto.queries), 1)
        self.assertEqual(result.bundle.config.kusto.queries[0].id, "velocity-p50")
        self.assertIsNotNone(result.bundle.program_context)
        assert result.bundle.program_context is not None
        self.assertEqual(result.bundle.program_context.program_name, "Demo Program")
        self.assertEqual(result.bundle.program_context.workstreams[0].alternate_owner, "backup@example.com")

    def test_load_program_context_reads_alternate_owner(self) -> None:
        with TemporaryDirectory() as temp_dir:
            program_context_path = Path(temp_dir) / "program_context.yaml"
            program_context_path.write_text(
                """
schema_version: "1.0"
program_name: "Example Program"
objective: "Keep routing metadata together."
workstreams:
  - name: "Acme"
    area_paths:
      - Example\\Contoso\\Acme
    dri_email: "primary@example.com"
    alternate_owner: "backup@example.com"
people: []
""".strip(),
                encoding="utf-8",
            )

            program_context = load_program_context(program_context_path)

        self.assertEqual(program_context.workstreams[0].alternate_owner, "backup@example.com")

    def test_load_program_context_reads_leadership_and_style_fields(self) -> None:
        with TemporaryDirectory() as temp_dir:
            program_context_path = Path(temp_dir) / "program_context.yaml"
            program_context_path.write_text(
                """
schema_version: "1.0"
program_name: "Example Program"
objective: "Keep leadership context together."
workstreams: []
people: []
leadership_readers:
  - name: "Executive Reader"
    role: "PM Lead"
    cares_about:
      - "accuracy"
      - "exec summary quality"
    prefers: "Lead with wins + deltas."
    pet_peeves:
      - "verbosity"
recurring_themes:
  - "EXAMPLETEAM Gaps"
  - "Deployment Velocity"
writing_style:
  voice: "Confident but honest."
  structure: "Wins first, then risks."
tone_calibration:
  overall: "concern"
  per_theme_override:
    Deployment Velocity: "strong"
""".strip(),
                encoding="utf-8",
            )

            program_context = load_program_context(program_context_path)

        self.assertEqual(program_context.leadership_readers[0].name, "Executive Reader")
        self.assertEqual(program_context.leadership_readers[0].cares_about, ("accuracy", "exec summary quality"))
        self.assertIsNotNone(program_context.writing_style)
        assert program_context.writing_style is not None
        self.assertEqual(program_context.writing_style.voice, "Confident but honest.")
        self.assertEqual(program_context.recurring_themes, ("EXAMPLETEAM Gaps", "Deployment Velocity"))
        self.assertIsNotNone(program_context.tone_calibration)
        assert program_context.tone_calibration is not None
        self.assertEqual(program_context.tone_calibration.overall, "concern")
        self.assertEqual(program_context.tone_calibration.per_theme_override["Deployment Velocity"], "strong")

    def test_load_program_context_reads_deeper_program_knowledge_fields(self) -> None:
        with TemporaryDirectory() as temp_dir:
            program_context_path = Path(temp_dir) / "program_context.yaml"
            program_context_path.write_text(
                """
schema_version: "1.0"
program:
  name: "Acme"
  objective: "Track ramp readiness."
  why_it_matters: "The ramp depends on clean dependency closure."
  current_phase: "100% Ramp readiness gating"
  key_dependency_chain:
    - from: "EXAMPLETEAM commitments"
      to: "Acme Ramp"
      impact: "Ramp cannot proceed until EXAMPLETEAM gaps are resolved"
workstreams:
  - name: "EXAMPLETEAM Gaps"
    aliases: ["exampleteam"]
    area_paths: ['Example\\Contoso\\EXAMPLETEAM']
    dri_email: "owner@example.com"
    why_it_matters: "Blocks the ramp decision."
    history_summary: "High risk for 3 consecutive issues."
    leadership_sensitivity: "critical"
    current_blocker: "Awaiting LT sign-off"
people:
  people: []
  leadership_readers:
    - name: "Jordan Lee"
      role: "Director"
      cares_about: ["ramp timeline"]
  workstream_owners:
    - name: "Jordan Rivera"
      areas: ["Deployment", "OS"]
      style_note: "Needs editing for exec audience"
      timezone: "America/Los_Angeles"
      alternate: "Sebastian Rios"
writing_style:
  voice: "Confident but honest."
  structure: "Wins first, then risks."
  risk_framing:
    stuck: "Acknowledge directly. State blocker. Name next action + ETA."
    escalation: "Clear ask + deadline + who decides."
  preferred_patterns:
    - "Blocked on {team}; mitigation: {action} by {date}"
""".strip(),
                encoding="utf-8",
            )

            program_context = load_program_context(program_context_path)

        self.assertEqual(program_context.program_name, "Acme")
        self.assertEqual(program_context.current_phase, "100% Ramp readiness gating")
        self.assertEqual(program_context.key_dependency_chain[0].source, "EXAMPLETEAM commitments")
        self.assertEqual(program_context.key_dependency_chain[0].target, "Acme Ramp")
        self.assertEqual(program_context.workstreams[0].why_it_matters, "Blocks the ramp decision.")
        self.assertEqual(program_context.workstreams[0].history_summary, "High risk for 3 consecutive issues.")
        self.assertEqual(program_context.workstreams[0].leadership_sensitivity, "critical")
        self.assertEqual(program_context.workstreams[0].current_blocker, "Awaiting LT sign-off")
        self.assertEqual(program_context.workstream_owners[0].name, "Jordan Rivera")
        self.assertEqual(program_context.workstream_owners[0].areas, ("Deployment", "OS"))
        self.assertIsNotNone(program_context.writing_style)
        assert program_context.writing_style is not None
        self.assertEqual(
            program_context.writing_style.risk_framing["stuck"],
            "Acknowledge directly. State blocker. Name next action + ETA.",
        )
        self.assertEqual(
            program_context.writing_style.preferred_patterns,
            ("Blocked on {team}; mitigation: {action} by {date}",),
        )

    def test_load_review_config_reads_reviewer_assignments(self) -> None:
        with TemporaryDirectory() as temp_dir:
            review_path = Path(temp_dir) / "review.yaml"
            review_path.write_text(
                """
reviewers:
  - name: "Lead PM"
    sections:
      - exec_summary
      - ws:deployment
required: true
""".strip(),
                encoding="utf-8",
            )

            review = load_review_config(review_path)

        self.assertTrue(review.required)
        self.assertEqual(review.reviewers[0].sections, ("exec_summary", "ws:deployment"))
        self.assertEqual(review.reply_origin_verifier_principals, ())

    def test_review_config_has_explicit_reply_verifiers_not_reviewer_names(self) -> None:
        with TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "review.yaml"
            path.write_text(
                "reviewers: [{name: Display Name}]\n"
                "reply_origin_verifier_principals: [' synthetic-reviewer ', synthetic-other]\n",
                encoding="utf-8",
            )
            review = load_review_config(path)
        self.assertEqual(review.reply_origin_verifier_principals, ("synthetic-reviewer", "synthetic-other"))

    def test_review_config_rejects_malformed_reply_verifiers(self) -> None:
        for value in ("true", "synthetic-reviewer", "[true]", "[{}]"):
            with self.subTest(value=value), TemporaryDirectory() as temp_dir:
                path = Path(temp_dir) / "review.yaml"
                path.write_text(f"reply_origin_verifier_principals: {value}\n", encoding="utf-8")
                with self.assertRaises(ConfigError):
                    load_review_config(path)

    def test_discover_report_editions_excludes_tracked_example_templates(self) -> None:
        with TemporaryDirectory() as temp_dir:
            programs_root = _stage_tracked_example_template(Path(temp_dir))
            normal_edition = programs_root / "demo" / "editions" / "demo_weekly.yaml"
            normal_edition.parent.mkdir(parents=True)
            normal_edition.write_text("", encoding="utf-8")
            discovered = discover_report_editions(programs_root=programs_root)

            self.assertIn("demo_weekly", discovered)
            self.assertNotIn("example_tpm_weekly", discovered)

    def test_load_bundle_with_mode_loads_tracked_example_template_bundle(self) -> None:
        with TemporaryDirectory() as temp_dir:
            programs_root = _stage_tracked_example_template(Path(temp_dir))
            result = load_bundle_with_mode(
                "example_tpm_weekly",
                programs_root=programs_root,
            )

            self.assertEqual(result.mode, "v2")
            self.assertEqual(result.bundle.program_id, "example_tpm")
            self.assertEqual(result.bundle.config.edition.name, "example_tpm_weekly")
            self.assertEqual(result.bundle.config.ado.organization, "your-org")
            self.assertEqual(result.bundle.config.ado.area_paths, ("One\\Example\\Delivery",))
            self.assertFalse(result.bundle.config.kusto.enabled)
            self.assertIsNotNone(result.bundle.program_context)
            assert result.bundle.program_context is not None
            self.assertEqual(result.bundle.program_context.program_name, "Example TPM Program")
            self.assertEqual(result.bundle.program_context.workstreams[0].name, "Delivery Readiness")


if __name__ == "__main__":
    unittest.main()
