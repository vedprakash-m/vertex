from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path

import yaml

from src.commands.published_baseline import run_published_baseline_import
from src.commands.report import generate_report_draft
from src.core.edition_resolver import resolve_edition
from src.core.html_renderer import RenderContext, build_render_payload
from src.core.models import EditionType
from src.core.models import ReviewState
from src.core.models import RiskLevel
from src.core.overrides_store import (
    DecisionRecord, DimensionOverride, GovernanceState, OverridesDocument, RemovedDimension,
    ScorecardOverrides, load_overrides, save_overrides, seed_overrides_from_prior,
)
from src.core.trusted_baseline_store import advance_trusted_baseline
from src.core.view_models import WorkstreamData
from tests.support.report_test_setup import disable_kusto_in_report_copy, stage_v2_report_workspace
from tests.support.synthetic_report_source import synthetic_report_root as repo_root
from tests.unit.test_commands_report import _sample_items


def _opt_in(root: Path) -> None:
    path = root / "programs" / "acme" / "editions" / "acme_weekly.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["carry_forward_prose"] = True
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")


def _prior(root: Path) -> OverridesDocument:
    return OverridesDocument(
        issue_number=1, top_3_now=(), scorecards=(ScorecardOverrides("Acme Readiness", (
            DimensionOverride("Deployment Velocity", None, label="ID-label", note="prior-note",
                              summary="prior-summary", eta=date(2026, 8, 1), owner="owner_one"),
        ), footnote="prior-footnote"),),
        edition_intro="prior-intro", forwarding_context="prior-forward", chapter_subtitles={"deployment": "prior-subtitle"},
        chapter_owner_overrides={"deployment": "owner_one"}, focused_include=("delivery",),
        removed_dimensions=(RemovedDimension("Acme Readiness", "old"),), removed_sections=("old",),
        governance=GovernanceState(dfd_date=date(2026, 8, 2), lt_commitment="prior-commitment",
                                   lt_commitment_date=date(2026, 8, 3)),
        decisions=(DecisionRecord("decision-id", "delivery", "gate", "prior-decision", "manual",
                                  "source", "owner_one", "active", date(2026, 8, 4)),),
    )


def test_default_clears_prose_but_preserves_structured_fields_and_operator_list(tmp_path) -> None:
    from tests.unit.test_narrative_store import _selected_artifact_root
    root = _selected_artifact_root(tmp_path)
    reports = tmp_path / "reports"
    prior = _prior(tmp_path)
    save_overrides("fixture_weekly", prior, reports, programs_root=root)
    state = seed_overrides_from_prior("fixture_weekly", target_issue_number=2, source_issue_number=1,
                                      reports_root=reports, archive_root=tmp_path / "archive", programs_root=root)
    assert state.seeded and state.document is not None
    doc = state.document
    assert not doc.edition_intro and not doc.forwarding_context and not doc.chapter_subtitles
    assert not doc.decisions and not doc.governance.lt_commitment and not doc.governance.lt_commitment_date
    assert doc.governance.dfd_date == prior.governance.dfd_date
    assert doc.focused_include == prior.focused_include and doc.removed_sections == prior.removed_sections
    assert doc.removed_dimensions == prior.removed_dimensions and doc.chapter_owner_overrides == prior.chapter_owner_overrides
    dim = doc.scorecards[0].dimensions[0]
    assert (dim.label, dim.owner) == ("ID-label", "owner_one")
    assert not dim.note and not dim.summary and not dim.eta and not doc.scorecards[0].footnote
    assert "decision-id" in "\n".join(state.operator_checks) and "prior-commitment" in "\n".join(state.operator_checks)
    assert "Deployment Velocity" in "\n".join(state.operator_checks)


def test_reseed_preview_never_writes_or_becomes_confirm_version(repo_root, tmp_path) -> None:
    reports = stage_v2_report_workspace(repo_root, tmp_path)
    disable_kusto_in_report_copy(reports)
    programs = tmp_path / "programs"
    issue1 = programs / "acme" / "narratives" / "issue_001"
    issue1.mkdir(parents=True)
    (issue1 / "exec_summary.md").write_text("prior-exec-marker", encoding="utf-8")
    save_overrides("acme_weekly", _prior(tmp_path), reports, programs_root=programs)
    advance_trusted_baseline("acme_weekly", 1, established_at=datetime(2026, 5, 13, tzinfo=timezone.utc),
                             established_by="operator", editions_root=tmp_path / "editions", programs_root=programs)
    issue2 = programs / "acme" / "narratives" / "issue_002"
    issue2.mkdir(parents=True)
    (issue2 / "ws_current.md").write_text("current-authored-marker", encoding="utf-8")
    override = programs / "acme" / "overrides" / "issue_002.yaml"
    override.parent.mkdir(parents=True, exist_ok=True)
    override.write_text("issue_number: 2\nedition_intro: current-override-marker\n", encoding="utf-8")
    before = {p: p.read_bytes() for p in (override, issue2 / "ws_current.md")}
    ordinary_before = generate_report_draft(edition_name="acme_weekly", issue_number=2, dry_run=True,
        reports_root=reports, archive_root=tmp_path / "archive", programs_root=programs,
        as_of=datetime(2026, 5, 13, 18, tzinfo=timezone.utc),
        work_item_loader=lambda bundle, timestamp: (_sample_items(timestamp), 0), open_browser=False)
    output = programs / "acme" / "publications" / "acme_weekly" / "issue_002"
    normal = {p.name: p.read_bytes() for p in output.iterdir() if p.is_file() and p.name != "check_before_publishing.txt"}
    artifacts = generate_report_draft(edition_name="acme_weekly", issue_number=2, dry_run=True, reseed=True,
        reports_root=reports, archive_root=tmp_path / "archive", programs_root=programs,
        as_of=datetime(2026, 5, 13, 18, tzinfo=timezone.utc),
        work_item_loader=lambda bundle, timestamp: (_sample_items(timestamp), 0), open_browser=False)
    assert "prior-exec-marker" not in artifacts.report.exec_summary_text
    preview = programs / "acme" / "publications" / "acme_weekly" / "issue_002" / "reseed_preview.html"
    assert "prior-exec-marker" in preview.read_text(encoding="utf-8")
    assert "RESEED PREVIEW" in preview.read_text(encoding="utf-8")
    assert "prior-exec-marker" not in artifacts.html_body
    assert "prior-exec-marker" not in artifacts.markdown_body
    assert "current-override-marker" in artifacts.html_body
    assert {p: p.read_bytes() for p in before} == before
    assert "current-authored-marker" in (issue2 / "ws_current.md").read_text(encoding="utf-8")
    assert {name: (output / name).read_bytes() for name in normal} == normal
    ordinary = generate_report_draft(edition_name="acme_weekly", issue_number=2, dry_run=True,
        reports_root=reports, archive_root=tmp_path / "archive", programs_root=programs,
        as_of=datetime(2026, 5, 13, 18, tzinfo=timezone.utc),
        work_item_loader=lambda bundle, timestamp: (_sample_items(timestamp), 0), open_browser=False)
    assert "prior-exec-marker" not in ordinary.html_body and not preview.exists()


def test_opt_in_resolves_and_preserves_old_prose(repo_root, tmp_path) -> None:
    reports = stage_v2_report_workspace(repo_root, tmp_path)
    _opt_in(tmp_path)
    resolved = resolve_edition("acme_weekly", programs_root=tmp_path / "programs")
    assert resolved is not None and resolved.edition.carry_forward_prose
    save_overrides("acme_weekly", _prior(tmp_path), reports, programs_root=tmp_path / "programs")
    state = seed_overrides_from_prior("acme_weekly", target_issue_number=2, source_issue_number=1,
        reports_root=reports, archive_root=tmp_path / "archive", programs_root=tmp_path / "programs",
        carry_forward_prose=True)
    assert state.document is not None and state.document.edition_intro.startswith("prior-intro")
    assert state.document.decisions and state.document.scorecards[0].dimensions[0].eta == date(2026, 8, 1)


def test_empty_section_is_visible_and_gap_is_explicit() -> None:
    from tests.unit.test_renderers import _render_context
    from src.core.html_renderer import HTMLRenderer
    context = _render_context()
    empty = WorkstreamData(section_id="empty", title="Empty", blurb="", items=(), narrative_empty=True,
                           dependency_cascades=(), citations=(), review_state=ReviewState.PENDING)
    context = replace(context, workstreams=(empty,))
    payload = build_render_payload(context)
    assert payload["workstreams"][0].section_id == "empty"
    assert payload["workstreams"][0].blurb == "Narrative gap: no current text."
    assert "Narrative gap: no current text." in HTMLRenderer("fixture_weekly").render(context)


def test_ordinary_draft_never_copies_prior_markers_and_shows_eta_source(repo_root, tmp_path) -> None:
    from src.commands.report_scorecards import _build_scorecard_data
    reports = stage_v2_report_workspace(repo_root, tmp_path)
    disable_kusto_in_report_copy(reports)
    programs = tmp_path / "programs"
    prior = programs / "acme" / "narratives" / "issue_001"
    prior.mkdir(parents=True)
    (prior / "exec_summary.md").write_text("prior-exec-marker", encoding="utf-8")
    save_overrides("acme_weekly", _prior(tmp_path), reports, programs_root=programs)
    advance_trusted_baseline("acme_weekly", 1, established_at=datetime(2026, 5, 13, tzinfo=timezone.utc),
                             established_by="operator", editions_root=tmp_path / "editions", programs_root=programs)
    for dry_run in (True, False):
        artifacts = generate_report_draft(edition_name="acme_weekly", issue_number=2, dry_run=dry_run,
            reports_root=reports, archive_root=tmp_path / "archive", programs_root=programs,
            as_of=datetime(2026, 5, 13, 18, tzinfo=timezone.utc),
            work_item_loader=lambda bundle, timestamp: (_sample_items(timestamp), 0), open_browser=False)
        for marker in ("prior-exec-marker", "prior-intro", "prior-forward", "prior-note", "prior-summary",
                       "prior-footnote", "prior-subtitle", "prior-commitment", "prior-decision", "08/01", "2026-08-01"):
            assert marker not in artifacts.html_body
            assert marker not in artifacts.markdown_body
    path = programs / "acme" / "publications" / "acme_weekly" / "issue_002" / "check_before_publishing.txt"
    checks = path.read_text(encoding="utf-8")
    assert "decision-id" in checks and "prior-commitment" in checks and "2026-08-01" in checks
    assert "decision-id" not in artifacts.html_body


def test_confirm_templates_do_not_prefill_current_prose() -> None:
    from types import SimpleNamespace
    from src.commands.confirm_stages.post_confirm_support import next_issue_narrative_templates
    report = SimpleNamespace(exec_summary_text="current-summary", workstream_blurbs={"delivery": "current-section"})
    assert next_issue_narrative_templates(report, SimpleNamespace(), is_continuity_layout_fn=lambda _: False) == {
        "exec_summary.md": "", "ws_delivery.md": "",
    }


def test_published_baseline_default_does_not_sync(tmp_path, monkeypatch) -> None:
    from types import SimpleNamespace
    from src.commands import published_baseline
    monkeypatch.setattr(published_baseline, "resolve_edition",
                        lambda *args, **kwargs: SimpleNamespace(edition=SimpleNamespace(carry_forward_prose=False)))
    monkeypatch.setattr(published_baseline, "prepare_published_narratives",
                        lambda *args, **kwargs: SimpleNamespace(files=()))
    called = []
    monkeypatch.setattr(published_baseline, "sync_published_baseline_to_target", lambda *args, **kwargs: called.append(True))
    result = run_published_baseline_import(edition_name="acme_weekly", issue_number=1, published_eml_path=None,
        target_issue_number=2, write=False, reports_root=tmp_path / "reports", archive_root=tmp_path / "archive")
    assert result.apply_result is None and not called


def test_current_footnote_is_not_replaced(tmp_path) -> None:
    from tests.unit.test_narrative_store import _selected_artifact_root
    root = _selected_artifact_root(tmp_path)
    reports = tmp_path / "reports"
    save_overrides("fixture_weekly", _prior(tmp_path), reports, programs_root=root)
    current = OverridesDocument(issue_number=2, top_3_now=(), scorecards=(ScorecardOverrides("Acme Readiness", (), "current-footnote"),))
    save_overrides("fixture_weekly", current, reports, programs_root=root)
    state = seed_overrides_from_prior("fixture_weekly", target_issue_number=2, source_issue_number=1,
        reports_root=reports, archive_root=tmp_path / "archive", programs_root=root)
    assert not state.seeded
    assert load_overrides("fixture_weekly", reports, issue_number=2, programs_root=root).scorecards[0].footnote == "current-footnote"


def test_preview_helpers_handle_legacy_empty_and_escaped(tmp_path) -> None:
    import json
    from src.core.stages.narrative_stage import prose_preview_path, render_prose_preview
    reports = tmp_path / "reports"
    path = prose_preview_path("fixture_weekly", 1, reports)
    assert path == reports / "fixture_weekly" / "issue_001" / "reseed_preview.json"
    assert render_prose_preview("fixture_weekly", 1, reports) == ""
    path.parent.mkdir(parents=True)
    path.write_text("{}", encoding="utf-8")
    assert render_prose_preview("fixture_weekly", 1, reports) == ""
    path.write_text(json.dumps({"key<": "value&"}), encoding="utf-8")
    assert "key&lt;" in render_prose_preview("fixture_weekly", 1, reports)
    assert "value&amp;" in render_prose_preview("fixture_weekly", 1, reports)


def test_published_baseline_command_explains_disabled_sync(monkeypatch, capsys) -> None:
    import pytest
    import typer
    from types import SimpleNamespace
    from src.commands import published_baseline
    monkeypatch.setattr(published_baseline, "run_published_baseline_import", lambda **kwargs: SimpleNamespace(
        prepared=SimpleNamespace(published_eml_path="eml", generated_html_path="html", files=(), warnings=()),
        bundle_dir=None, manifest_path=None, apply_result=None))
    with pytest.raises(typer.Exit):
        published_baseline.published_baseline_command(edition="fixture", issue=1, eml=None, target_issue=2, write=False)
    assert "must opt in" in capsys.readouterr().out


def test_eta_uses_current_source_or_is_absent() -> None:
    from types import SimpleNamespace
    from src.commands.report_continuity import _continuity_packet_eta_label
    packet = SimpleNamespace(author_target_date=None, next_target_date=None, latest_target_date=None)
    assert _continuity_packet_eta_label(packet) is None
    packet.next_target_date = date(2026, 5, 27)
    assert _continuity_packet_eta_label(packet) == "May 27"


def test_current_reason_is_protected_and_prior_reason_is_cleared(tmp_path) -> None:
    from tests.unit.test_narrative_store import _selected_artifact_root
    root = _selected_artifact_root(tmp_path)
    reports = tmp_path / "reports"
    prior = _prior(tmp_path)
    dim = replace(prior.scorecards[0].dimensions[0], reason="prior-reason")
    prior = replace(prior, scorecards=(replace(prior.scorecards[0], dimensions=(dim,)),))
    save_overrides("fixture_weekly", prior, reports, programs_root=root)
    current = OverridesDocument(issue_number=2, top_3_now=(), scorecards=(ScorecardOverrides("Acme Readiness", (DimensionOverride("Deployment Velocity", None, reason="current-reason"),)),))
    save_overrides("fixture_weekly", current, reports, programs_root=root)
    state = seed_overrides_from_prior("fixture_weekly", target_issue_number=2, source_issue_number=1,
        reports_root=reports, archive_root=tmp_path / "archive", programs_root=root)
    assert not state.seeded
    from src.core.overrides_store import get_overrides_path
    get_overrides_path("fixture_weekly", reports, issue_number=2, programs_root=root).unlink()
    state = seed_overrides_from_prior("fixture_weekly", target_issue_number=2, source_issue_number=1,
        reports_root=reports, archive_root=tmp_path / "archive", programs_root=root)
    assert state.document is not None and state.document.scorecards[0].dimensions[0].reason is None


def test_confirm_reset_prefills_only_missing_narrative_files(tmp_path) -> None:
    from src.core.narrative_store import reset_narratives_for_next_issue, write_narrative_section, load_narratives
    from tests.unit.test_narrative_store import _selected_artifact_root
    root = _selected_artifact_root(tmp_path)
    reports = tmp_path / "reports"
    write_narrative_section("fixture_weekly", 2, "next_only", "current-next", reports, programs_root=root)
    write_narrative_section("fixture_weekly", 2, "delivery", "current-delivery", reports, programs_root=root)
    reset_narratives_for_next_issue("fixture_weekly", 2, {"ws_delivery.md": "", "ws_missing.md": ""}, reports, programs_root=root)
    narratives = load_narratives("fixture_weekly", 2, reports, programs_root=root)
    assert narratives["ws_next_only.md"].strip() == "current-next"
    assert narratives["ws_delivery.md"].strip() == "current-delivery"
    assert narratives["ws_missing.md"] == "\n"


def test_same_current_text_is_listed_without_hiding_it(tmp_path) -> None:
    from src.core.overrides_store import same_prose_checks, emit_prose_checks
    from src.core.narrative_store import write_narrative_section
    from tests.unit.test_narrative_store import _selected_artifact_root
    root = _selected_artifact_root(tmp_path)
    reports = tmp_path / "reports"
    for issue in (1, 2):
        write_narrative_section("fixture_weekly", issue, "delivery", "same narrative", reports, programs_root=root)
        doc = replace(_prior(tmp_path), issue_number=issue)
        save_overrides("fixture_weekly", doc, reports, programs_root=root)
    checks = same_prose_checks("fixture_weekly", 2, 1, reports, tmp_path / "archive", programs_root=root)
    assert "ws_delivery.md: same text as issue 1" in checks
    assert "edition_intro: same text as issue 1" in checks
    assert "Acme Readiness/Deployment Velocity/note: same text as issue 1" in checks
    emit_prose_checks("fixture_weekly", 2, 1, reports, tmp_path / "archive", programs_root=root)
    emit_prose_checks("fixture_weekly", 2, 1, reports, tmp_path / "archive", programs_root=root, carry_forward_prose=True)
    extra = replace(doc, scorecards=(ScorecardOverrides("Other", ()), replace(doc.scorecards[0], dimensions=(DimensionOverride("Other", None),))))
    save_overrides("fixture_weekly", extra, reports, programs_root=root)
    assert not any("Other" in check for check in same_prose_checks("fixture_weekly", 2, 1, reports, tmp_path / "archive", programs_root=root))


def test_same_prose_handles_missing_prior_and_archived_narratives(tmp_path) -> None:
    from src.core.overrides_store import same_prose_checks, emit_prose_checks
    from src.core.narrative_store import archive_narratives, write_narrative_section
    from tests.unit.test_narrative_store import _selected_artifact_root
    root = _selected_artifact_root(tmp_path)
    reports, archive = tmp_path / "reports", tmp_path / "archive"
    write_narrative_section("fixture_weekly", 1, "delivery", "same", reports, programs_root=root)
    archive_narratives("fixture_weekly", 1, archive, reports, programs_root=root)
    write_narrative_section("fixture_weekly", 2, "delivery", "same", reports, programs_root=root)
    assert same_prose_checks("fixture_weekly", 2, 1, reports, archive, programs_root=root) == ("ws_delivery.md: same text as issue 1",)
    emit_prose_checks("fixture_weekly", 2, 1, reports, archive, programs_root=root)


def test_confirm_preview_emits_same_text_checks(tmp_path, monkeypatch) -> None:
    import pytest
    from types import SimpleNamespace
    from src.commands import confirm
    from src.core import overrides_store
    called = []
    monkeypatch.setattr(confirm, "load_trusted_baseline_issue", lambda *args, **kwargs: 1)
    monkeypatch.setattr(overrides_store, "emit_prose_checks", lambda *args, **kwargs: called.append((args, kwargs)))
    monkeypatch.setattr(confirm, "_build_confirm_artifacts", lambda **kwargs: (_ for _ in ()).throw(RuntimeError("stop")))
    bundle = SimpleNamespace(program_id="fixture", config=SimpleNamespace(edition=SimpleNamespace(carry_forward_prose=False)))
    preflight = (tmp_path, tmp_path, tmp_path, bundle, {}, None, None)
    with pytest.raises(RuntimeError, match="stop"):
        confirm._confirm_issue_impl("fixture_weekly", 2, dry_run=True, _preflight=preflight)
    assert called[0][0][:3] == ("fixture_weekly", 2, 1)


def test_empty_gaps_are_filled_without_replacing_existing() -> None:
    from src.core.continuation_contract import fill_empty_workstream_gaps
    blurbs = {"current": "authored"}
    fill_empty_workstream_gaps(blurbs, {"current", "empty"}, carry_forward_prose=False)
    assert blurbs == {"current": "authored", "empty": ""}
    fill_empty_workstream_gaps(blurbs, {"opted"}, carry_forward_prose=True)
    assert "opted" not in blurbs


def test_lookback_refuses_reseed_before_writes(repo_root, tmp_path) -> None:
    import pytest
    from src.core.exceptions import ConfigError
    reports = stage_v2_report_workspace(repo_root, tmp_path)
    with pytest.raises(ConfigError, match="--reseed is not supported for Lookback"):
        generate_report_draft("acme_weekly", issue_number=2, edition_type_override="lookback",
            dry_run=True, reseed=True, reports_root=reports, archive_root=tmp_path / "archive",
            programs_root=tmp_path / "programs", open_browser=False)


def test_inactive_authored_body_is_preserved_but_scaffold_header_is_not_authoring(tmp_path) -> None:
    from src.core.narrative_store import _directory_is_seedable, merge_narratives, write_narrative_section, get_narratives_dir
    from tests.unit.test_narrative_store import _selected_artifact_root
    root = _selected_artifact_root(tmp_path)
    reports = tmp_path / "reports"
    path = write_narrative_section("fixture_weekly", 2, "inactive", "<!-- SCAFFOLD -->\n\nAuthored body", reports, programs_root=root)
    before = path.read_bytes()
    merge_narratives("fixture_weekly", 2, {}, reports, programs_root=root, preserve_authored=True)
    assert path.read_bytes() == before
    assert not _directory_is_seedable(get_narratives_dir("fixture_weekly", 2, reports, programs_root=root), carry_forward_prose=False)
    path.write_text("<!-- SCAFFOLD -->\n\n[Your narrative here]\n", encoding="utf-8")
    assert _directory_is_seedable(get_narratives_dir("fixture_weekly", 2, reports, programs_root=root), carry_forward_prose=False)


def test_next_issue_creation_is_exclusive(tmp_path, monkeypatch) -> None:
    from src.core import narrative_store
    from tests.unit.test_narrative_store import _selected_artifact_root
    root = _selected_artifact_root(tmp_path)
    reports = tmp_path / "reports"
    original = Path.exists
    monkeypatch.setattr(narrative_store.Path, "exists", lambda self: False if self.name == "ws_delivery.md" else original(self))
    narrative_store.reset_narratives_for_next_issue("fixture_weekly", 2, {"ws_delivery.md": "first"}, reports, programs_root=root)
    path = narrative_store.get_narratives_dir("fixture_weekly", 2, reports, programs_root=root) / "ws_delivery.md"
    narrative_store.reset_narratives_for_next_issue("fixture_weekly", 2, {"ws_delivery.md": "second"}, reports, programs_root=root)
    monkeypatch.undo()
    assert path.read_text(encoding="utf-8") == "first\n"


def test_same_text_uses_published_prior_copy(tmp_path) -> None:
    from src.core.overrides_store import same_prose_checks
    from src.core.narrative_store import write_narrative_section
    from src.core.published_narrative_store import load_published_narratives
    from tests.unit.test_narrative_store import _selected_artifact_root
    root = _selected_artifact_root(tmp_path)
    reports, archive = tmp_path / "reports", tmp_path / "archive"
    write_narrative_section("fixture_weekly", 1, "delivery", "local prior", reports, programs_root=root)
    write_narrative_section("fixture_weekly", 2, "delivery", "published prior", reports, programs_root=root)
    published = root / "fixture" / "archive" / "fixture_weekly" / "published_narratives" / "issue_001"
    published.mkdir(parents=True)
    (published / "ws_delivery.md").write_text("published prior\n", encoding="utf-8")
    assert "ws_delivery.md: same text as issue 1" in same_prose_checks("fixture_weekly", 2, 1, reports, archive, programs_root=root)


def test_opted_in_bridge_keeps_original_roster_calculation(tmp_path, monkeypatch) -> None:
    from src.core import continuation_contract
    monkeypatch.setattr(continuation_contract, "load_inherited_section_ids", lambda *args, **kwargs: ("old", "shared"))
    visible, diagnostic = continuation_contract.build_bridge_section_roster_ids(
        edition_name="fixture", edition_type=EditionType.DETAILED, trusted_issue=1,
        reports_root=tmp_path, archive_root=tmp_path, current_section_ids={"shared", "new"}, loaded_narratives={},
        removed_section_ids=set(), carry_forward_prose=True)
    assert visible == {"shared"} and diagnostic == {"shared", "new"}


def test_real_confirm_refuses_empty_high_normal_inherited_and_chapter(repo_root, tmp_path) -> None:
    from src.commands.confirm import confirm_issue
    from src.core.narrative_store import get_narratives_dir
    from tests.unit.test_commands_report_extended import _set_v2_edition_layout_mode
    for mode in ("normal", "inherited", "chapter"):
        workspace = tmp_path / mode
        workspace.mkdir()
        reports = stage_v2_report_workspace(repo_root, workspace)
        disable_kusto_in_report_copy(reports)
        programs = workspace / "programs"
        if mode == "chapter":
            _set_v2_edition_layout_mode(programs / "acme" / "editions", edition_id="acme_weekly", layout_mode="continuity")
        else:
            _set_v2_edition_layout_mode(programs / "acme" / "editions", edition_id="acme_weekly", layout_mode="dashboard")
        if mode == "inherited":
            prior = programs / "acme" / "archive" / "acme_weekly" / "narratives" / "issue_001"
            prior.mkdir(parents=True)
            (prior / "ws_example-release-readiness-deployment-velocity.md").write_text("prior", encoding="utf-8")
            advance_trusted_baseline("acme_weekly", 1, established_at=datetime(2026, 5, 13, tzinfo=timezone.utc),
                established_by="operator", editions_root=programs / "acme" / "editions", programs_root=programs)
        issue = 2 if mode == "inherited" else 1
        artifacts = generate_report_draft("acme_weekly", issue_number=issue, reports_root=reports,
            archive_root=workspace / "archive", programs_root=programs, as_of=datetime(2026, 5, 13, 18, tzinfo=timezone.utc),
            work_item_loader=lambda bundle, timestamp: (_sample_items(timestamp), 0), open_browser=False)
        key = next(key for key in artifacts.report.workstream_blurbs if "deployment" in key)
        if mode != "chapter":
            key = "example-release-readiness-deployment-velocity"
        override = programs / "acme" / "overrides" / f"issue_{issue:03d}.yaml"
        raw = yaml.safe_load(override.read_text(encoding="utf-8"))
        for scorecard in raw["scorecards"].values():
            for name, dimension in scorecard.items():
                if name == "Deployment Velocity":
                    dimension["risk"] = "high"
        override.write_text(yaml.safe_dump(raw), encoding="utf-8")
        narratives = get_narratives_dir("acme_weekly", issue, reports, programs_root=programs)
        narratives.mkdir(parents=True, exist_ok=True)
        filename = f"chapter_{key}.md" if mode == "chapter" else f"ws_{key}.md"
        (narratives / filename).write_text("", encoding="utf-8")
        result = confirm_issue("acme_weekly", issue, dry_run=True, reports_root=reports,
            archive_root=workspace / "archive", programs_root=programs)
        assert any("Narrative empty for High-risk section" in failure and key in failure for failure in result.failures), (mode, key, artifacts.report.workstream_blurbs, [f for f in result.failures if "Narrative empty" in f])


def test_quoted_false_is_config_error(repo_root, tmp_path) -> None:
    import pytest
    from src.core.exceptions import ConfigError
    reports = stage_v2_report_workspace(repo_root, tmp_path)
    path = tmp_path / "programs" / "acme" / "editions" / "acme_weekly.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["carry_forward_prose"] = "false"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ConfigError, match="carry_forward_prose must be a boolean"):
        resolve_edition("acme_weekly", programs_root=tmp_path / "programs")
    from src.core.config_loader import _parse_carry_forward_prose
    with pytest.raises(ConfigError, match="carry_forward_prose must be a boolean"):
        _parse_carry_forward_prose("false")


def test_inherited_empty_section_remains_in_roster(tmp_path, monkeypatch) -> None:
    from src.core import continuation_contract
    monkeypatch.setattr(continuation_contract, "load_inherited_section_ids", lambda *args, **kwargs: ("empty",))
    visible, diagnostic = continuation_contract.build_bridge_section_roster_ids(
        edition_name="fixture", edition_type=EditionType.DETAILED, trusted_issue=1,
        reports_root=tmp_path, archive_root=tmp_path, current_section_ids=set(), loaded_narratives={},
        removed_section_ids=set())
    assert visible == {"empty"} and diagnostic == {"empty"}
    visible, diagnostic = continuation_contract.build_bridge_section_roster_ids(
        edition_name="fixture", edition_type=EditionType.DETAILED, trusted_issue=1,
        reports_root=tmp_path, archive_root=tmp_path, current_section_ids=set(), loaded_narratives={},
        removed_section_ids={"empty"})
    assert not visible and not diagnostic


def test_dashboard_gap_is_opt_out_only() -> None:
    from tests.unit.test_renderers import _render_context
    context = _render_context()
    empty = WorkstreamData(section_id="empty", title="Empty", blurb="", items=(), narrative_empty=True,
                           dependency_cascades=(), citations=(), review_state=ReviewState.PENDING)
    context = replace(context, workstreams=(empty,))
    assert not build_render_payload(replace(context, carry_forward_prose=True))["workstreams"]
    assert build_render_payload(replace(context, carry_forward_prose=False))["workstreams"][0].blurb


def test_continuity_gap_is_renderer_only() -> None:
    from tests.unit.test_renderers import _render_context
    from src.core.view_models import ContinuityChapterData, ContinuityRenderData
    chapter = ContinuityChapterData("empty", "chapter-empty", "Empty", "", None, (), ReviewState.PENDING)
    continuity = ContinuityRenderData(None, None, None, "", (), (), (chapter,))
    context = replace(_render_context(), continuity=continuity)
    assert build_render_payload(context)["continuity"].chapters[0].note == "Narrative gap: no current text."
    assert build_render_payload(replace(context, carry_forward_prose=True))["continuity"].chapters[0].note == ""
