from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

from src.commands.report import generate_report_draft
from src.core.models import EditionType, ReviewState, RiskLevel
from src.core.view_models import WorkstreamData
from tests.support.report_test_setup import disable_kusto_in_report_copy, stage_v2_report_workspace
from tests.support.synthetic_report_source import synthetic_report_root as repo_root
from tests.unit.test_commands_report import _sample_items


def test_dashboard_chapter_is_loaded_for_draft_and_confirm_candidate(repo_root, tmp_path) -> None:
    from src.commands.confirm import confirm_issue
    from src.core.narrative_store import get_narratives_dir
    reports = stage_v2_report_workspace(repo_root, tmp_path)
    disable_kusto_in_report_copy(reports)
    programs = tmp_path / "programs"
    edition = programs / "acme" / "editions" / "acme_weekly.yaml"
    raw = yaml.safe_load(edition.read_text(encoding="utf-8"))
    raw["layout_mode"] = "dashboard"
    edition.write_text(yaml.safe_dump(raw), encoding="utf-8")
    args = dict(reports_root=reports, archive_root=tmp_path / "archive", programs_root=programs,
                as_of=datetime(2026, 5, 13, 18, tzinfo=timezone.utc),
                work_item_loader=lambda bundle, timestamp: (_sample_items(timestamp), 0), open_browser=False)
    draft = generate_report_draft("acme_weekly", issue_number=1, **args)
    key = next(key for key in draft.report.workstream_blurbs if "deployment" in key)
    path = get_narratives_dir("acme_weekly", 1, reports, programs_root=programs) / f"chapter_{key}.md"
    path.write_text("Authored dashboard chapter marker.", encoding="utf-8")
    preview = generate_report_draft("acme_weekly", issue_number=1, dry_run=True, **args)
    assert preview.report.workstream_blurbs[key] == "Authored dashboard chapter marker."
    candidate = confirm_issue("acme_weekly", 1, dry_run=True, candidate=True, reports_root=reports,
                              archive_root=tmp_path / "archive", programs_root=programs)
    assert candidate.candidate is not None
    assert "Authored dashboard chapter marker." in Path(candidate.candidate["html_path"]).read_text(encoding="utf-8")
    version = candidate.candidate["version"]
    path.write_text("Changed dashboard chapter marker.", encoding="utf-8")
    changed = confirm_issue("acme_weekly", 1, dry_run=True, candidate=True, reports_root=reports,
                            archive_root=tmp_path / "archive", programs_root=programs)
    assert changed.candidate["version"] != version
    override = programs / "acme" / "overrides" / "issue_001.yaml"
    raw = yaml.safe_load(override.read_text(encoding="utf-8"))
    for scorecard in raw["scorecards"].values():
        for name, dimension in scorecard.items():
            if name == "Deployment Velocity":
                dimension["risk"] = "high"
    override.write_text(yaml.safe_dump(raw), encoding="utf-8")
    path.write_text("", encoding="utf-8")
    empty = confirm_issue("acme_weekly", 1, dry_run=True, reports_root=reports,
                          archive_root=tmp_path / "archive", programs_root=programs)
    assert any("Narrative empty for High-risk section" in failure and key in failure for failure in empty.failures)


def test_scaffold_header_never_authorizes_overwriting_body(tmp_path) -> None:
    from src.core.narrative_store import seed_narratives_from_prior, write_narrative_section, load_narratives
    from tests.unit.test_narrative_store import _selected_artifact_root
    root = _selected_artifact_root(tmp_path)
    reports, archive = tmp_path / "reports", tmp_path / "archive"
    write_narrative_section("fixture_weekly", 1, "delivery", "prior", reports, programs_root=root)
    write_narrative_section("fixture_weekly", 2, "delivery", "<!-- SCAFFOLD -->\n\nAuthored body", reports, programs_root=root)
    seed_narratives_from_prior("fixture_weekly", target_issue_number=2, source_issue_number=1,
        valid_filenames={"ws_delivery.md"}, removed_section_ids=set(), reports_root=reports, archive_root=archive, programs_root=root)
    assert "Authored body" in load_narratives("fixture_weekly", 2, reports, programs_root=root)["ws_delivery.md"]
    from src.core.narrative_store import _published_seed_comment, _target_file_is_safe_to_replace
    target = reports / "target.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(f"{_published_seed_comment(1)}\n\nAuthored body\n", encoding="utf-8")
    assert not _target_file_is_safe_to_replace(target, "prior", 1)


def test_medium_gap_has_one_message() -> None:
    from tests.unit.test_renderers import _render_context
    from src.core.html_renderer import HTMLRenderer
    context = _render_context()
    ws = WorkstreamData("empty", "Empty", "", (), (_sample_items(datetime(2026, 5, 13, tzinfo=timezone.utc))[0],), (), ReviewState.PENDING, risk=RiskLevel.MEDIUM, narrative_empty=True)
    html = HTMLRenderer("fixture_weekly").render(replace(context, workstreams=(ws,)))
    assert html.count("Narrative missing for this Medium-risk section") == 1
    assert "Narrative gap: no current text." not in html


def test_inherited_exec_summary_is_roster_only(tmp_path, monkeypatch) -> None:
    from src.core import continuation_contract
    from tests.unit.test_renderers import _render_context
    from src.core.html_renderer import build_render_payload
    monkeypatch.setattr(continuation_contract, "load_inherited_section_ids", lambda *args, **kwargs: ("exec_summary",))
    visible, diagnostic = continuation_contract.build_bridge_section_roster_ids(
        edition_name="fixture", edition_type=EditionType.DETAILED, trusted_issue=1, reports_root=tmp_path,
        archive_root=tmp_path, current_section_ids=set(), loaded_narratives={}, removed_section_ids=set())
    assert visible == {"exec_summary"} and diagnostic == {"exec_summary"}
    context = _render_context()
    context = replace(context, report=replace(context.report, workstream_blurbs={"exec_summary": ""}))
    assert not any(ws.section_id == "exec_summary" for ws in build_render_payload(context)["workstreams"])


def test_older_seed_manifest_source_and_hashes_are_used(tmp_path) -> None:
    import hashlib, json
    from src.core.narrative_store import get_narratives_dir, write_narrative_section
    from src.core.overrides_store import same_prose_checks
    from tests.unit.test_narrative_store import _selected_artifact_root
    root = _selected_artifact_root(tmp_path)
    reports = tmp_path / "reports"
    write_narrative_section("fixture_weekly", 1, "delivery", "older", reports, programs_root=root)
    write_narrative_section("fixture_weekly", 2, "delivery", "newer", reports, programs_root=root)
    write_narrative_section("fixture_weekly", 3, "delivery", "older", reports, programs_root=root)
    target = get_narratives_dir("fixture_weekly", 3, reports, programs_root=root)
    assert not same_prose_checks("fixture_weekly", 3, 2, reports, tmp_path / "archive", programs_root=root)
    (target / ".seeding_manifest.json").write_text(json.dumps({"source_issue": 1, "files": {
        "ws_delivery.md": {"source_hash": "sha256:" + hashlib.sha256(b"older\n").hexdigest()}
    }}), encoding="utf-8")
    assert "ws_delivery.md: same text as issue 1" in same_prose_checks("fixture_weekly", 3, 2, reports, tmp_path / "archive", programs_root=root)
    (target / ".seeding_manifest.json").write_text(json.dumps({"source_issue": 1, "files": {
        "ws_delivery.md": {"source_hash": "sha256:" + hashlib.sha256(b"different").hexdigest()}
    }}), encoding="utf-8")
    assert not same_prose_checks("fixture_weekly", 3, 2, reports, tmp_path / "archive", programs_root=root)


def test_deck_refuses_reseed_before_render(repo_root, tmp_path) -> None:
    from src.core.exceptions import ConfigError
    reports = stage_v2_report_workspace(repo_root, tmp_path)
    with pytest.raises(ConfigError, match="--reseed is not supported for Deck"):
        generate_report_draft("acme_weekly", issue_number=1, edition_type_override="deck", dry_run=True,
            reseed=True, reports_root=reports, archive_root=tmp_path / "archive",
            programs_root=tmp_path / "programs", open_browser=False)


def test_chapter_loader_skips_removed_and_keeps_empty() -> None:
    from types import SimpleNamespace
    from src.commands.report_continuity import _active_chapter_notes
    from src.core.narrative_store import REMOVED_SECTION_MARKER, load_chapter_notes
    chapters = (SimpleNamespace(id="removed"), SimpleNamespace(id="empty"), SimpleNamespace(id="authored"))
    loaded = {"chapter_removed.md": REMOVED_SECTION_MARKER, "chapter_authored.md": "body"}
    assert _active_chapter_notes(loaded, chapters) == {"authored": "body"}
    assert load_chapter_notes(loaded, chapters, include_empty=True) == {"empty": "", "authored": "body"}


def test_normal_reseed_uses_preview_output_guard(repo_root, tmp_path) -> None:
    reports = stage_v2_report_workspace(repo_root, tmp_path)
    disable_kusto_in_report_copy(reports)
    result = generate_report_draft("acme_weekly", issue_number=1, dry_run=True, reseed=True,
        reports_root=reports, archive_root=tmp_path / "archive", programs_root=tmp_path / "programs",
        work_item_loader=lambda bundle, timestamp: (_sample_items(timestamp), 0), open_browser=False)
    assert result.html_path is None


def test_rendered_section_without_citation_is_not_backfilled() -> None:
    from types import SimpleNamespace
    from src.commands.report_prose_support import confirm_workstream_citations
    rendered = WorkstreamData("score-rendered", "Rendered", "authored", (), (), (), ReviewState.PENDING)
    bundle = SimpleNamespace(config=SimpleNamespace(scorecards=(SimpleNamespace(name="Score", dimensions=(
        SimpleNamespace(name="Rendered"), SimpleNamespace(name="Hidden"),
    )),)))
    packets = {"Score": {
        "Rendered": SimpleNamespace(ado_query_url="https://example.test/rendered"),
        "Hidden": SimpleNamespace(ado_query_url="https://example.test/hidden"),
    }}
    result = confirm_workstream_citations((rendered,), {"score-rendered": "authored", "score-hidden": "authored"}, bundle, packets)
    assert result["score-rendered"] == ()
    assert result["score-hidden"][0].ado_url == "https://example.test/hidden"


@pytest.mark.parametrize("kind", ["dashboard", "continuity", "plain"])
def test_draft_and_confirm_forecasts_match_for_all_layouts(repo_root, tmp_path, kind) -> None:
    from src.commands.confirm import confirm_issue
    from tests.unit.test_commands_confirm import _forecast_items, _manifest, _lookback_snapshot, _snapshot_item_from_work_item, write_confirmed_issue_fixture
    from tests.unit.test_commands_report_extended import _set_v2_edition_layout_mode
    reports = stage_v2_report_workspace(repo_root, tmp_path)
    disable_kusto_in_report_copy(reports)
    programs = tmp_path / "programs"
    edition = programs / "acme" / "editions" / "acme_weekly.yaml"
    raw = yaml.safe_load(edition.read_text(encoding="utf-8"))
    raw["forecast_enabled"] = True
    edition.write_text(yaml.safe_dump(raw), encoding="utf-8")
    if kind == "plain":
        _set_v2_edition_layout_mode(edition.parent, edition_id="acme_weekly", layout_mode="dashboard")
        (programs / "acme" / "chapter_contract.yaml").unlink()
    else:
        _set_v2_edition_layout_mode(edition.parent, edition_id="acme_weekly", layout_mode=kind)
    for issue in range(1, 7):
        as_of = datetime(2026, 4, 1, 18, tzinfo=timezone.utc)
        from datetime import timedelta
        as_of += timedelta(weeks=issue - 1)
        items = tuple(replace(item, state="Active", risk_level=RiskLevel.MEDIUM) if item.state == "Closed" else item
                      for item in _forecast_items(as_of))
        items = (replace(items[0], target_date=datetime(2026, 5, 14).date()), *items[1:])
        write_confirmed_issue_fixture(edition="acme_weekly", issue_number=issue, snapshot=_lookback_snapshot(
            issue_number=issue, as_of=as_of, items=tuple(_snapshot_item_from_work_item(item, risk_level=item.risk_level) for item in items),
            scorecard_risks={"Deployment Velocity": RiskLevel.LOW}), html_body="<html></html>", markdown_body="",
            manifest=_manifest(issue_number=issue, as_of=as_of, edition="acme_weekly"), archive_root=tmp_path / "archive")
    args = dict(reports_root=reports, archive_root=tmp_path / "archive", programs_root=programs,
                as_of=datetime(2026, 5, 10, 18, tzinfo=timezone.utc),
                work_item_loader=lambda bundle, timestamp: (_forecast_items(timestamp), 0), open_browser=False)
    draft = generate_report_draft("acme_weekly", issue_number=7, **args)
    result = confirm_issue("acme_weekly", 7, dry_run=True, reports_root=reports,
                           archive_root=tmp_path / "archive", programs_root=programs)
    assert draft.manifest.metadata["forecast_summary"] == result.manifest.metadata["forecast_summary"]
    assert draft.manifest.metadata["forecast_confidence"] == result.manifest.metadata["forecast_confidence"]
    if kind != "plain":
        assert draft.manifest.metadata["forecast_summary"] is not None
    if draft.manifest.metadata["forecast_summary"]:
        assert any("Forecast present" in failure for failure in result.failures)


def test_high_gap_has_one_message_with_items() -> None:
    from tests.unit.test_renderers import _render_context
    from src.core.html_renderer import HTMLRenderer
    context = _render_context()
    ws = WorkstreamData("empty", "Empty", "", (), (_sample_items(datetime(2026, 5, 13, tzinfo=timezone.utc))[0],), (), ReviewState.PENDING, risk=RiskLevel.HIGH, narrative_empty=True)
    html = HTMLRenderer("fixture_weekly").render(replace(context, workstreams=(ws,)))
    assert html.count("Narrative gap: no current text.") == 1
    assert "Narrative missing for this section" not in html


def test_published_correction_refreshes_recorded_seed_but_not_authored_edit(tmp_path) -> None:
    import hashlib, json
    from src.core.narrative_store import get_narratives_dir, sync_published_baseline_to_target, write_narrative_section
    from tests.unit.test_narrative_store import _selected_artifact_root
    root = _selected_artifact_root(tmp_path)
    reports, archive = tmp_path / "reports", tmp_path / "archive"
    write_narrative_section("fixture_weekly", 1, "delivery", "archived different", reports, programs_root=root)
    write_narrative_section("fixture_weekly", 2, "delivery", "<!-- SEEDED from Issue 001 -->\n\nold baseline", reports, programs_root=root)
    target = get_narratives_dir("fixture_weekly", 2, reports, programs_root=root)
    manifest = target / ".seeding_manifest.json"
    manifest.write_text(json.dumps({"source_issue": 1, "files": {"ws_delivery.md": {
        "source_hash": "sha256:" + hashlib.sha256(b"old baseline\n").hexdigest()}}}), encoding="utf-8")
    result = sync_published_baseline_to_target("fixture_weekly", target_issue_number=2, source_issue_number=1,
        reports_root=reports, archive_root=archive, programs_root=root,
        published_narratives={"ws_delivery.md": "corrected baseline"})
    assert result is not None and "ws_delivery.md" in result.applied_files
    assert "corrected baseline" in (target / "ws_delivery.md").read_text(encoding="utf-8")
    write_narrative_section("fixture_weekly", 2, "delivery", "archived different", reports, programs_root=root)
    result = sync_published_baseline_to_target("fixture_weekly", target_issue_number=2, source_issue_number=1,
        reports_root=reports, archive_root=archive, programs_root=root,
        published_narratives={"ws_delivery.md": "another correction"})
    assert result is not None and "ws_delivery.md" in result.skipped_files


def test_dashboard_chapter_helper_handles_bundle_without_contract() -> None:
    from types import SimpleNamespace
    from src.commands.report_prose_support import dashboard_chapter_notes
    assert dashboard_chapter_notes(SimpleNamespace(), EditionType.DETAILED, {}) == {}
