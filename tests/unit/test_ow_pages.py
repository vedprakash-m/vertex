from dataclasses import replace
from datetime import date, datetime, timezone
from email import message_from_bytes
from pathlib import Path
from types import SimpleNamespace

import yaml

import pytest

from src.commands import report as report_module
from src.commands import report_continuity as continuity
from src.commands import report_detail as detail
from src.commands import report_snapshot as snapshot
from src.core.config_loader import load_persona_registry
from src.core.forecast_engine import ETAForecast
from src.core.models import Confidence, RiskLevel
from src.core.persona_models import PersonaCheck
from src.core.view_models import ContinuityChapterRowData
from tests.unit.test_editorial_checks import _Overrides, _Scorecard, _Dimension, _registry, _rules
from src.core.persona_checker import run_persona_checks
from tests.support.synthetic_report_source import synthetic_report_root as repo_root


def test_title_uses_edition_zone_in_draft_and_confirm() -> None:
    bundle = SimpleNamespace(config=SimpleNamespace(edition=SimpleNamespace(
        title="Issue {issue_number} | {date}", timezone="America/Los_Angeles",
    )))
    instant = datetime(2026, 12, 26, 0, 6, tzinfo=timezone.utc)
    assert snapshot._format_edition_title(bundle, 8, instant) == "Issue 8 | 2026-12-25"
    assert snapshot._format_edition_title(bundle, 8, instant, timezone_name="UTC") == "Issue 8 | 2026-12-26"
    assert report_module._format_edition_title(bundle, 8, instant) == "Issue 8 | 2026-12-25"
    assert snapshot._format_edition_title(bundle, 8, datetime(2026, 12, 26, 8, 6, tzinfo=timezone.utc)) == "Issue 8 | 2026-12-26"
    assert snapshot._format_edition_title(bundle, 8, datetime(2026, 12, 26, 0, 6)) == "Issue 8 | 2026-12-25"
    assert snapshot._format_edition_title(bundle, 8, instant.replace(tzinfo=None).date()) == "Issue 8 | 2026-12-26"
    assert snapshot._format_edition_title(SimpleNamespace(config=SimpleNamespace(edition=SimpleNamespace(title="{date}"))), 8, instant) == "2026-12-26"


def test_online_draft_and_confirm_share_local_title(repo_root: Path, tmp_path: Path, monkeypatch) -> None:
    from tests.unit import test_commands_confirm as confirm_tests
    from src.core import yaml_utils

    monkeypatch.setattr(yaml_utils, "_FAST_YAML_LOADER", yaml.SafeLoader)
    original = confirm_tests.generate_report_draft
    def draft(**kwargs):
        path = kwargs["programs_root"] / "acme" / "editions" / "acme_weekly.yaml"
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        raw["name"] = "Acme | Issue {issue_number} | {date}"
        raw["timezone"] = "America/Los_Angeles"
        path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
        kwargs["as_of"] = datetime(2026, 12, 26, 0, 6, tzinfo=timezone.utc)
        return original(**kwargs)

    monkeypatch.setattr(confirm_tests, "generate_report_draft", draft)
    reports_root, archive_root, output_root = confirm_tests._prepare_confirmable_weekly_issue(repo_root, tmp_path)
    confirm_tests._seed_high_risk_signal_coverage(reports_root.parent / "programs", captured_at=datetime(2026, 12, 26, 0, 6, tzinfo=timezone.utc))
    draft_html = (output_root / "acme_weekly" / "issue_001" / "issue_001.html").read_text(encoding="utf-8")
    assert "<title>Acme | Issue 1 | 2026-12-25</title>" in draft_html
    result = confirm_tests.confirm_issue(
        edition_name="acme_weekly", issue_number=1, reports_root=reports_root,
        archive_root=archive_root, programs_root=reports_root.parent / "programs",
    )
    assert result.exit_code == 0, result.failures
    assert result.archive_paths is not None
    assert "<title>Acme | Issue 1 | 2026-12-25</title>" in result.archive_paths.html_path.read_text(encoding="utf-8")
    draft_subject = message_from_bytes((output_root / "acme_weekly" / "issue_001" / "issue_001.eml").read_bytes())["Subject"]
    assert result.archive_paths.eml_path is not None
    confirm_subject = message_from_bytes(result.archive_paths.eml_path.read_bytes())["Subject"]
    assert "2026-12-25" in draft_subject and "2026-12-25" in confirm_subject
    assert draft_subject != confirm_subject


def test_offline_forecast_uses_title_run_day_without_changing_assessment(repo_root: Path, tmp_path: Path, monkeypatch) -> None:
    from tests.unit.test_commands_report import _sample_items, _seed_v2_report_layout
    from src.commands import report

    reports_root, archive_root = _seed_v2_report_layout(repo_root, tmp_path)
    programs_root = reports_root.parent / "programs"
    edition = programs_root / "acme" / "editions" / "acme_weekly.yaml"
    raw = yaml.safe_load(edition.read_text(encoding="utf-8"))
    raw.update(name="Acme | Issue {issue_number} | {date}", timezone="America/Los_Angeles", layout_mode="dashboard")
    edition.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    report.generate_report_draft(
        edition_name="acme_weekly", reports_root=reports_root, archive_root=archive_root, programs_root=programs_root,
        as_of=datetime(2026, 12, 26, 0, 6, tzinfo=timezone.utc),
        work_item_loader=lambda bundle, timestamp: (_sample_items(timestamp), 0), open_browser=False,
    )
    class RunClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 27, 0, 6, tzinfo=timezone.utc)
    monkeypatch.setattr(report, "datetime", RunClock)
    forecast = ETAForecast(900001, date(2026, 12, 24), None, Confidence.HIGH, 0.8, "", 1,
                            date(2026, 12, 24), date(2026, 12, 24), date(2026, 12, 25))
    monkeypatch.setattr(report, "_load_eta_forecasts", lambda **kwargs: {900001: forecast})
    offline = report.generate_report_draft(
        edition_name="acme_weekly", reports_root=reports_root, archive_root=archive_root, programs_root=programs_root,
        offline=True, open_browser=False,
    )
    assert offline.report.ado_data_as_of == datetime(2026, 12, 26, 0, 6, tzinfo=timezone.utc)
    assert "<title>Acme | Issue 1 | 2026-12-26</title>" in offline.html_body
    assert "forecast p50 Dec 24" not in offline.html_body
    assert forecast.display_annotation is not None


def test_past_forecast_is_hidden_and_current_one_shown() -> None:
    forecast = ETAForecast(
        work_item_id=1, ado_target_date=date(2026, 12, 24), predicted_target_date=None,
        confidence=Confidence.HIGH, slip_probability=0.8, reasoning="", prior_slips=1,
        p50_date=date(2026, 12, 24), p80_date=date(2026, 12, 24), p95_date=date(2026, 12, 24),
    )
    for helper in (detail._append_eta_forecast_annotation, continuity._append_eta_forecast_annotation):
        assert helper("12/24", forecast) == f"12/24 ({forecast.display_annotation})"
        assert helper("12/24", forecast, issue_day=date(2026, 12, 25)) == "12/24"
        assert helper(None, forecast, issue_day=date(2026, 12, 25)) is None
        assert helper("12/24", forecast, issue_day=date(2026, 12, 24)) == f"12/24 ({forecast.display_annotation})"
        assert helper(None, replace(forecast, p95_date=None), issue_day=date(2026, 12, 25)) == replace(forecast, p95_date=None).display_annotation
        assert helper(None, replace(forecast, p95_date=date(2026, 12, 26)), issue_day=date(2026, 12, 25)) == replace(forecast, p95_date=date(2026, 12, 26)).display_annotation


def test_detail_and_continuity_rows_receive_issue_day_separately(monkeypatch) -> None:
    from src.commands.report_pipeline import assemble_stage
    from src.core.chapter_contract_loader import ChapterContract, ChapterDefinition
    from src.core.models import ReviewStatus, ReviewState
    from src.core.view_models import ScorecardData, WorkstreamData

    item = SimpleNamespace(id=1, title="Alpha", target_date=date(2026, 12, 24), iteration_path="", state="Active", custom_fields={}, assigned_to=None)
    forecast = ETAForecast(1, date(2026, 12, 24), None, Confidence.HIGH, 0.8, "", 1,
                            date(2026, 12, 24), date(2026, 12, 24), date(2026, 12, 24))
    packet = SimpleNamespace(total_items=1, ado_query_url=None, blocked_count=0, overdue_count=0, unowned_count=0,
                             item_ids=(1,), dimension_description="Alpha", prior_confirmed_risk=None,
                             author_target_date=None, next_target_date=None, latest_target_date=None)
    model = SimpleNamespace(name="Alpha", display_name="Alpha", risk=RiskLevel.HIGH, note=None, summary="")
    chapter = ChapterDefinition("chapter", "Chapter", 1, ("detailed",), True, ("alpha",))
    contract = ChapterContract("1.0", (chapter,), {"alpha": ("Weekly", "Alpha")})
    bundle = SimpleNamespace(config=SimpleNamespace(layout_mode="continuity", scorecard_sort="risk_desc",
                              brand_name="Acme", brand_header_url=None, cadence_note=None,
                              ado=SimpleNamespace(organization="example", project="example"),
                              edition=SimpleNamespace(carry_forward_prose=False)),
                             chapter_contract=contract, slice_contracts=())
    review = ReviewStatus(issue_number=1, sections=())
    chapter_row = WorkstreamData("chapter", "Chapter", "", (), (item,), (), ReviewState.PENDING)
    detail_row = detail._build_detail_workstream_data(
        issue_number=1, detail_sections=(("Weekly", "alpha", model, packet, (item,)),),
        workstream_blurbs={}, dependency_cascades=(), review_lookup={}, evidence_by_item={},
        build_workstream_citations=lambda items, evidence: (), workstream_significant_findings=lambda items: (),
        cascade_messages_for_section=lambda scorecard, dimension, cascades: (),
        continuity_packet_eta_label=lambda packet, fmt: None, eta_forecasts={1: forecast}, actions=(),
        issue_day=date(2026, 12, 25),
    )[0]
    assert detail_row.eta_label is None
    dashboard_bundle = SimpleNamespace(config=SimpleNamespace(layout_mode="dashboard", ado=bundle.config.ado,
                                          edition=SimpleNamespace(type="detailed")), chapter_contract=None, slice_contracts=())
    monkeypatch.setattr(assemble_stage, "_iter_detail_sections", lambda **kwargs: (("Weekly", "alpha", model, packet, (item,)),))
    dashboard_rows = assemble_stage._build_workstream_data(
        1, dashboard_bundle, report_module.EditionType.DETAILED, (item,), (ScorecardData("Weekly", (model,)),),
        {"Weekly": {"Alpha": packet}}, SimpleNamespace(scorecards=(), chapter_subtitles={}), {}, (), review, {}, {},
        eta_forecasts={1: forecast}, issue_day=date(2026, 12, 25),
    )
    assert dashboard_rows[0].eta_label is None
    chapter_rows = assemble_stage._build_workstream_data(
        1, bundle, report_module.EditionType.DETAILED, (item,), (ScorecardData("Weekly", (model,)),),
        {"Weekly": {"Alpha": packet}}, SimpleNamespace(scorecards=(), chapter_subtitles={}), {}, (), review, {}, {},
        eta_forecasts={1: forecast}, issue_day=date(2026, 12, 25),
    )
    assert chapter_rows[0].eta_label == "Dec 24"
    rendered = assemble_stage._build_continuity_render_data(
        bundle=bundle, issue_number=1, edition_type=report_module.EditionType.DETAILED,
        overrides_document=SimpleNamespace(edition_intro=None, chapter_owner_overrides={}),
        scorecards=(ScorecardData("Weekly", (model,)),), scorecard_packets={"Weekly": {"Alpha": packet}},
        workstream_data=(chapter_row,), items=(item,), item_urls={}, eta_forecasts={1: forecast},
        issue_day=date(2026, 12, 25),
    )
    assert rendered is not None
    assert rendered.chapters[0].rows[0].eta_label == "Dec 24"


def test_assembled_chapter_keeps_consumed_note_out_of_model_fallback() -> None:
    from src.commands.report_pipeline import assemble_stage
    from src.core.chapter_contract_loader import ChapterContract, ChapterDefinition
    from src.core.models import ReviewState
    from src.core.view_models import ScorecardData, WorkstreamData

    chapter = ChapterDefinition("chapter", "Chapter", 1, ("detailed",), True, ("alpha", "beta"))
    contract = ChapterContract("1.0", (chapter,), {"alpha": ("Weekly", "Alpha"), "beta": ("Weekly", "Beta")})
    bundle = SimpleNamespace(config=SimpleNamespace(layout_mode="continuity", scorecard_sort="risk_desc",
                              brand_name="Acme", brand_header_url=None, cadence_note=None),
                             chapter_contract=contract, slice_contracts=())
    packet = SimpleNamespace(total_items=1, ado_query_url=None, blocked_count=0, overdue_count=0, unowned_count=0,
                             item_ids=(), dimension_description="Alpha", prior_confirmed_risk=None,
                             author_target_date=None, next_target_date=None, latest_target_date=None)
    step_note = "Next step: Casey will check."
    other_note = "Unrelated note stays."
    models = tuple(SimpleNamespace(name=name, display_name=name, risk=RiskLevel.HIGH, note=note, summary="")
                   for name, note in (("Alpha", step_note), ("Beta", other_note)))
    detail_rows = detail._build_detail_workstream_data(
        issue_number=1, detail_sections=tuple(("Weekly", detail._detail_section_id("Weekly", name), model, packet, ()) for name, model in zip(("Alpha", "Beta"), models)),
        workstream_blurbs={}, dependency_cascades=(), review_lookup={}, evidence_by_item={},
        build_workstream_citations=lambda items, evidence: (), workstream_significant_findings=lambda items: (),
        cascade_messages_for_section=lambda scorecard, dimension, cascades: (),
        continuity_packet_eta_label=lambda packet, fmt: None, eta_forecasts={}, actions=(),
    )
    chapter_row = WorkstreamData("chapter", "Chapter", "", (), (), (), ReviewState.PENDING)
    assembled = assemble_stage._attach_chapter_next_steps(bundle, report_module.EditionType.DETAILED, (chapter_row,), detail_rows)
    rendered = assemble_stage._build_continuity_render_data(
        bundle=bundle, issue_number=1, edition_type=report_module.EditionType.DETAILED,
        overrides_document=SimpleNamespace(edition_intro=None, chapter_owner_overrides={}),
        scorecards=(ScorecardData("Weekly", models),), scorecard_packets={"Weekly": {"Alpha": packet, "Beta": packet}},
        workstream_data=assembled, items=(), item_urls={}, eta_forecasts={},
    )
    assert rendered is not None
    assert [(row.next_step, row.note) for row in rendered.chapters[0].rows] == [
        ("Casey will check.", None), ("Unknown", other_note),
    ]
    assert sum("Casey will check." in (row.next_step or "") for row in rendered.chapters[0].rows) == 1


def test_known_next_step_shown_once() -> None:
    note = "Next step: Casey will check."
    assert detail._next_step_and_note("Unknown", note) == (note.removeprefix("Next step: "), None)
    assert detail._next_step_and_note("Unknown", "  Next step: Casey will check.") == ("Casey will check.", None)
    assert detail._next_step_and_note("Known action", note) == ("Known action", note)
    assert detail._next_step_and_note("Unknown", "A separate note") == ("Unknown", "A separate note")
    assert detail._next_step_and_note(None, note) == (None, note)
    assert continuity._next_step_and_note("Unknown", note) == ("Casey will check.", None)
    model = SimpleNamespace(name="Alpha", display_name="Alpha", risk=RiskLevel.HIGH, note=note)
    packet = SimpleNamespace(total_items=1, ado_query_url=None, blocked_count=0, overdue_count=0, unowned_count=0,
                             item_ids=(), dimension_description="Alpha", prior_confirmed_risk=None,
                             author_target_date=None, next_target_date=None, latest_target_date=None)
    detail_row = detail._build_detail_workstream_data(
        issue_number=1, detail_sections=(("Weekly", "alpha", model, packet, ()),),
        workstream_blurbs={}, dependency_cascades=(), review_lookup={}, evidence_by_item={},
        build_workstream_citations=lambda items, evidence: (), workstream_significant_findings=lambda items: (),
        cascade_messages_for_section=lambda scorecard, dimension, cascades: (),
        continuity_packet_eta_label=lambda packet, fmt: None, eta_forecasts={}, actions=(),
    )[0]
    assert (detail_row.next_step, detail_row.note) == ("Casey will check.", None)
    continuity_row = continuity._build_continuity_chapter_row(
        row_number=1, label="Alpha", risk=RiskLevel.HIGH, packet=packet, item_lookup={}, item_urls={},
        eta_forecasts={}, summary_text=None, slice_contract=None, next_step="Unknown", note=note,
    )
    assert (continuity_row.next_step, continuity_row.note) == ("Casey will check.", None)


def test_done_check_whole_word_and_wins_label(tmp_path: Path) -> None:
    raw = """schema_version: '1.0'
enforcement: {enabled: true, mode: enforce}
personas:
  - id: owner_one
    priority: high
    checks:
      - id: done_not_in_risk_bullets
        type: cross_scope_consistency
        scope: exec_summary_bullets
        source_scope: overrides_scorecard
        source_extract: workstreams_done
        target_scope: exec_summary_bullets
        require_none_in_target: true
        whole_words: true
        skip_bullet_label: Recent Wins
        message: Done in risk
        severity: warn
      - id: unchanged_check
        type: cross_scope_consistency
        scope: exec_summary_bullets
        source_scope: overrides_scorecard
        source_extract: workstreams_done
        target_scope: exec_summary_bullets
        require_none_in_target: true
        message: Done in risk
        severity: warn
"""
    path = tmp_path / "personas.yaml"
    path.write_text(raw, encoding="utf-8")
    registry = load_persona_registry(path)
    assert registry is not None
    assert registry.personas[0].checks[0].whole_words is True
    assert registry.personas[0].checks[0].skip_bullet_label == "Recent Wins"
    assert registry.personas[0].checks[1].whole_words is False
    assert registry.personas[0].checks[1].skip_bullet_label is None
    overrides = _Overrides(scorecards=(_Scorecard(name="Weekly", dimensions=(_Dimension(name="LSO", risk="done"),)),))
    def run(text: str) -> set[str]:
        result = run_persona_checks(
            registry=registry, exec_summary_text=text, workstream_blurbs={}, loaded_narratives={},
            rendered_html="", subject_line="", ban_rule_results=(), structural_rule_results=(),
            editorial_rules=_rules(), overrides=overrides, program_phase=None, evaluation_date=date(2026, 12, 25),
        )
        assert result is not None
        return {entry.check_id for entry in result.failed}
    assert run("- __Recent Wins__ LSO is done.\n- The team is also ready.") == {"unchanged_check"}
    assert run("- __Recent Wins__ LSO is done.\n- The team is also ready.\n- LSO remains a real risk.") == {"done_not_in_risk_bullets", "unchanged_check"}
    assert run("## Recent Wins\n- LSO remains a plain bullet.") == {"done_not_in_risk_bullets", "unchanged_check"}


def test_unknown_edition_timezone_is_a_clear_config_error() -> None:
    from datetime import datetime, timezone
    from src.core.edition_resolver import edition_local_day
    from src.core.exceptions import ConfigError

    for name in ("Acme/Nowhere", "../Acme"):
        with pytest.raises(ConfigError, match="time zone name"):
            edition_local_day(datetime(2026, 12, 26, tzinfo=timezone.utc), name)
