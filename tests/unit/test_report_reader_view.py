from dataclasses import replace
from datetime import date, datetime, timezone
import inspect
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from bs4 import BeautifulSoup

from src.commands import report_deck, report_detail
from src.commands.report_pipeline import assemble_stage
from src.core.action_tracker import _action_to_record, get_actions_path
from src.core.html_renderer import HTMLRenderer, build_render_payload, render_projector_variant
from src.core.milestone_engine import resolve_milestone_completion_date
from src.core.models import Confidence, RiskLevel
from src.core.models_v2 import ActionItem, ActionSourceType, ActionStatus, Milestone, MilestoneAssessment, MilestoneStatus, TrajectoryPoint
from src.core.overrides_store import DimensionOverride, OverridesDocument, ScorecardOverrides
from src.core.sqlite_stores import SQLiteTrajectoryStore
from src.core.view_models import MilestoneSummaryRow, ScorecardData
from src.core.deck_renderer import DeckRenderContext, DeckRenderer
from tests.unit.test_commands_report import _sample_items
from tests.unit.test_renderers import _render_context
from tests.support.synthetic_report_source import build_synthetic_report_source, synthetic_report_root as repo_root


NOW = datetime(2026, 5, 5, 18, tzinfo=timezone.utc)


def _action(identifier: str, text: str = "Act", owner: str = "owner_one", due: date | None = None,
            linked: tuple[int, ...] = (), status: ActionStatus = ActionStatus.OPEN) -> ActionItem:
    return ActionItem(identifier, "acme", text, owner, due, status, None, ActionSourceType.MANUAL,
                      linked, None, None, "shared", NOW, None, None)


def _dimension(name: str, item_ids: tuple[int, ...] = ()) -> tuple:
    dimension = SimpleNamespace(name=name, risk=RiskLevel.HIGH)
    packet = SimpleNamespace(item_ids=item_ids)
    return ("Readiness", name, dimension, packet, ())


def _build_next(sections: tuple, actions: tuple[ActionItem, ...], note: str | None = None,
                programs_root: Path | None = None) -> tuple:
    overrides = OverridesDocument(1, (), (ScorecardOverrides("Readiness", tuple(
        DimensionOverride(section[2].name, None, note=note) for section in sections
    )),))
    return report_detail._build_detail_workstream_data(
        issue_number=1, detail_sections=sections, workstream_blurbs={}, dependency_cascades=(),
        review_lookup={}, evidence_by_item={}, build_workstream_citations=lambda *_: (),
        workstream_significant_findings=lambda *_: (), cascade_messages_for_section=lambda *_: (),
        continuity_packet_eta_label=lambda *_: None, eta_forecasts={},
        overrides_document=overrides, actions=actions,
        workstream_ids={("Readiness", section[2].name): "shared" for section in sections},
        **({"programs_root": programs_root} if programs_root is not None else {}),
    )


def test_high_dimension_next_actions_are_unique_ordered_and_separate_from_notes() -> None:
    sections = tuple(_dimension(name, (item,)) for name, item in (("Alpha", 1), ("Beta", 2), ("Gamma", 3)))
    actions = (_action("z", "Later", due=date(2026, 5, 8), linked=(1,)),
               _action("b", "Tie B", due=date(2026, 5, 7), linked=(1,)),
               _action("a", "Tie A", due=date(2026, 5, 7), linked=(1,)),
               _action("blank", "  ", due=date(2026, 5, 6), linked=(1,)),
               _action("other", "Other", linked=(2,)),
               _action("ambiguous", "Ambiguous", linked=(1, 2)),
               _action("unmatched", "Unmatched", linked=(99,)),
               _action("closed", "Closed", linked=(3,), status=ActionStatus.DONE))
    rows = _build_next(sections, actions, "Current note")
    assert [row.next_step for row in rows] == [
        "Tie A (owner: owner_one; due: May 07, 2026)", "Other (owner: owner_one; due: Unknown)", "Unknown",
    ]
    assert [row.note for row in rows] == ["Current note"] * 3
    assert all(row.next_step != "Current note" for row in rows)


def test_high_dimension_next_action_unknown_fields_and_note_only() -> None:
    sections = (_dimension("Alpha", (1,)),)
    row = _build_next(sections, (_action("a", owner="", linked=(1,)),), "A note")[0]
    assert row.next_step == "Act (owner: Unknown; due: Unknown)"
    assert row.note == "A note"
    assert _build_next(sections, (), "A note")[0].next_step == "Unknown"
    assert _build_next(sections, ())[0].next_step == "Unknown"
    rendered = HTMLRenderer("acme_weekly").render_fragment(
        "partials/workstream.j2", **{"ws": row, "executive_style": False, "item_urls": {},
                                    "hidden_render_sections": ()},
    )
    assert "Next step: Act" in rendered and "Note: A note" in rendered


def test_single_workstream_matches_by_id_without_linked_items() -> None:
    sections = (_dimension("Alpha", (1,)),)
    assert _build_next(sections, (_action("a"),))[0].next_step.startswith("Act")


def test_next_step_owner_uses_people_directory_display_name(tmp_path: Path) -> None:
    root = tmp_path / "programs"
    knowledge = root / "acme" / "knowledge"
    knowledge.mkdir(parents=True)
    (knowledge / "people_directory.yaml").write_text(
        "people:\n  - alias: owner_one\n    display_name: Example Owner\n", encoding="utf-8")
    sections = (_dimension("Alpha", (1,)),)
    assert _build_next(sections, (_action("a", owner="OWNER_ONE", linked=(1,)),),
                       programs_root=root)[0].next_step == "Act (owner: Example Owner; due: Unknown)"
    assert _build_next(sections, (_action("a", owner="unmatched_alias", linked=(1,)),),
                       programs_root=root)[0].next_step == "Act (owner: unmatched_alias; due: Unknown)"
    assert _build_next(sections, (_action("a", owner="", linked=(1,)),),
                       programs_root=root)[0].next_step == "Act (owner: Unknown; due: Unknown)"


def test_detail_sections_keep_configured_id_and_shared_actions_load_by_program(monkeypatch, tmp_path: Path) -> None:
    root = build_synthetic_report_source(tmp_path / "source") / "programs"
    dimension = SimpleNamespace(name="Deployment Velocity", risk=RiskLevel.HIGH)
    scorecard = SimpleNamespace(name="Example Release Readiness", dimensions=(
        dimension, SimpleNamespace(name="Deployment Safety"),
    ))
    bundle = SimpleNamespace(config=SimpleNamespace(scorecards=(scorecard,), scorecard_sort="fixed",
        edition=SimpleNamespace(name="acme_weekly")), program_id="acme")
    monkeypatch.setattr(report_detail, "load_current_actions", lambda program_id, **_: (
        replace(_action("a", linked=(1,)), workstream_id="deployment_readiness"),) if program_id == "acme" else ())
    sections = report_detail._iter_detail_sections(bundle=bundle, items=(), scorecards=(
        ScorecardData("Example Release Readiness", (dimension,)),), scorecard_packets={
            "Example Release Readiness": {"Deployment Velocity": SimpleNamespace(item_ids=(1,))}},
        overrides_document=OverridesDocument(1, (), ()), assign_dimension_items=lambda *_a, **_k: SimpleNamespace(items=()),
        ado_query_base_url="", slice_contracts={}, dimension_sort_rank=lambda _: 0,
        programs_root=root)
    assert sections[0].workstream_id == "deployment_readiness"
    assert sections[0].ownership[("Example Release Readiness", "Deployment Safety")] == ("deployment_readiness", ())
    row = report_detail._build_detail_workstream_data(
        issue_number=1, detail_sections=tuple(section for section in sections), workstream_blurbs={},
        dependency_cascades=(), review_lookup={}, evidence_by_item={}, build_workstream_citations=lambda *_: (),
        workstream_significant_findings=lambda *_: (), cascade_messages_for_section=lambda *_: (),
        continuity_packet_eta_label=lambda *_: None, eta_forecasts={}, programs_root=root)[0]
    assert row.workstream_id == "deployment_readiness" and row.next_step.startswith("Act")


def test_detail_fallbacks_for_contracts_missing_workstreams_and_non_high(monkeypatch) -> None:
    monkeypatch.setattr(report_detail, "resolve_edition", lambda _, **_kwargs: None)
    bundle = SimpleNamespace(config=SimpleNamespace(edition=SimpleNamespace(name="synthetic")))
    assert report_detail._configured_workstream_ids(bundle, {
        ("Readiness", "Alpha"): SimpleNamespace(workstream_id=None, section="shared", workstream="shared"),
    }) == {("Readiness", "Alpha"): "shared"}
    assert report_detail._next_step_for_dimension(None, SimpleNamespace(), (), (), {}, RiskLevel.HIGH) == "Unknown"
    assert report_detail._next_step_for_dimension("shared", SimpleNamespace(), (), (), {}, RiskLevel.LOW) is None
    assert report_detail._resolve_workstream_blurb(
        section_id="Alpha", workstream_blurbs={"Alpha": ""}, model=SimpleNamespace(risk=RiskLevel.LOW),
        packet=SimpleNamespace(total_items=2),
    ) == "2 items at Low - see ADO for current status."


@pytest.mark.parametrize("hybrid", [False, True])
def test_assemble_forwards_explicit_external_action_root(tmp_path: Path, monkeypatch, hybrid: bool) -> None:
    root = tmp_path / "external" / "programs"
    action_path = get_actions_path("acme", root)
    action_path.parent.mkdir(parents=True)
    action_path.write_text(json.dumps(_action_to_record(_action("a", "External next step"))) + "\n", encoding="utf-8")
    section = report_detail._DetailSection(
        ("Readiness", "Alpha", SimpleNamespace(name="Alpha", risk=RiskLevel.HIGH),
         SimpleNamespace(item_ids=(1,), ado_query_url="", author_target_date=None,
                         next_target_date=None, latest_target_date=None), ()),
        workstream_id="shared", program_id="acme",
    )
    chapter = SimpleNamespace(id="chapter", dimensions=())
    contract = SimpleNamespace(chapters_for=lambda _: (chapter,), resolve_dimension=lambda _: None)
    bundle = SimpleNamespace(
        config=SimpleNamespace(layout_mode="dashboard", edition=SimpleNamespace(type="detailed"),
                               ado=SimpleNamespace(organization="example", project="example")),
        chapter_contract=contract if hybrid else None,
    )
    monkeypatch.setattr(assemble_stage, "_iter_detail_sections", lambda **_: (section,))
    if hybrid:
        monkeypatch.setattr(assemble_stage, "_build_continuity_workstream_data", lambda **_: ())
    rows = assemble_stage._build_workstream_data(
        issue_number=1, bundle=bundle, edition_type=None, items=(), scorecards=(), scorecard_packets={},
        overrides_document=OverridesDocument(1, (), ()), workstream_blurbs={"chapter": "note"} if hybrid else {},
        dependency_cascades=(), review_status=SimpleNamespace(sections=()), evidence_by_item={}, item_urls={},
        programs_root=root,
    )
    assert rows[-1].next_step.startswith("External next step")


def _milestone(owner: str = "owner_one", state: MilestoneStatus = MilestoneStatus.ON_TRACK) -> Milestone:
    return Milestone("release", "acme", "Release", date(2026, 5, 20), owner, state, (), (), (900001,))


def _assessment(state: MilestoneStatus = MilestoneStatus.AT_RISK) -> MilestoneAssessment:
    return MilestoneAssessment("release", state, ("blocked",), .6, False, Confidence.HIGH, "reason")


def test_milestone_rows_share_sentence_owner_year_and_observed_provenance(tmp_path: Path) -> None:
    from src.core.knowledge_store import load_program_knowledge

    root = tmp_path / "programs"
    program = root / "acme"
    (program / "knowledge").mkdir(parents=True)
    (program / "program.yaml").write_text("id: acme\nname: Acme\nschema_version: '2.0'\nstorage_backend: sqlite\n", encoding="utf-8")
    (program / "knowledge" / "people_directory.yaml").write_text(
        "people:\n  - alias: owner_one\n    display_name: Example Owner\n", encoding="utf-8")
    item = replace(_sample_items(NOW)[0], state="Closed")
    store = SQLiteTrajectoryStore(programs_root=root)
    store.append("acme", item.id, TrajectoryPoint(date(2026, 5, 3), "Closed", None, None, RiskLevel.DONE, item.area_path))
    deck = report_deck._build_deck_milestone_rows((_milestone(),),
        (replace(_assessment(), completion_date=date(2026, 5, 3)),), items=(item,),
        program_id="acme", programs_root=root, as_of=NOW)
    report = report_deck._build_report_milestone_rows((_milestone(),), (_assessment(),), items=(item,),
        program_id="acme", programs_root=root, as_of=NOW)
    assert deck[0].owner_alias == "owner_one"
    assert deck[0].owner_name == "Example Owner"
    assert deck[0].target_year == 2026
    assert deck[0].observed_completion_date == date(2026, 5, 3)
    assert (report[0].owner_alias, report[0].owner_name, report[0].target_year, report[0].observed_completion_date) == (
        deck[0].owner_alias, deck[0].owner_name, deck[0].target_year, deck[0].observed_completion_date)
    assert "Release: at risk; target May 20, 2026; owner Example Owner." in deck[0].sentence
    assert "slip probability" in deck[0].detail
    assert "completed 2026-05-03" not in deck[0].detail.lower()
    context = DeckRenderContext(1, "May 5, 2026", (), (), (), (), (), (), milestone_rows=deck)
    deck_text = DeckRenderer("acme_weekly").render(context)
    assert "Observed completion: 2026-05-03" in deck_text
    assert "Release: at risk; target May 20, 2026; owner Example Owner." in deck_text
    assert load_program_knowledge("acme", root).people_directory[0].display_name == "Example Owner"


def test_milestone_snapshot_fallback_and_unknown_are_never_observed(tmp_path: Path) -> None:
    root = tmp_path / "programs"
    item = replace(_sample_items(NOW)[0], state="Closed")
    rows = report_deck._build_deck_milestone_rows(
        (_milestone("missing_alias"),), (_assessment(),),
        items=(item,), program_id="acme", programs_root=root, as_of=NOW)
    assert len(rows) == 1
    assert rows[0].owner_name == "missing_alias"
    assert rows[0].observed_completion_date is None
    assert resolve_milestone_completion_date(_milestone(), (item,), {}, NOW) == NOW.date()
    assert "Complete by" in rows[0].detail
    assert "Observed completion" not in rows[0].sentence
    unknown = report_deck._build_deck_milestone_rows(
        (_milestone(""),), (_assessment(MilestoneStatus.UNKNOWN),), items=(), program_id="acme",
        programs_root=root, as_of=NOW)[0]
    assert unknown.owner_name == "Unknown" and "status not known" in unknown.sentence
    assert unknown.owner_alias == ""
    assert "on track" not in unknown.sentence and "completed" not in unknown.sentence


def _contrast(foreground: str, background: str) -> float:
    def luminance(color: str) -> float:
        rgb = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [part / 12.92 if part <= .04045 else ((part + .055) / 1.055) ** 2.4 for part in rgb]
        return sum(weight * part for weight, part in zip((.2126, .7152, .0722), linear))
    values = sorted((luminance(foreground), luminance(background)))
    return (values[1] + .05) / (values[0] + .05)


def test_scorecard_fourteen_tiles_and_critical_title_contrast_both_views(tmp_path: Path) -> None:
    context = _render_context()
    dimension = context.scorecards[0].dimensions[0]
    names = (
        "Deployment Readiness and Release Validation", "Service Reliability and Operational Readiness",
        "Networking Capacity and Regional Expansion", "Customer Experience and Feedback Closure",
        "Security Compliance and Threat Mitigation", "Telemetry Coverage and Incident Detection",
        "Cross Team Dependency Resolution and Escalation", "Performance Benchmarks and Capacity Planning",
        "Migration Safety and Rollback Readiness", "Documentation and Operator Enablement",
        "Partner Integration and Compatibility Validation", "Accessibility and Inclusive Experience",
        "Release Governance and Approval Tracking", "LongUnbrokenDimension" + "X" * 45,
    )
    ratings = (RiskLevel.HIGH, RiskLevel.MEDIUM, RiskLevel.LOW, RiskLevel.DONE, RiskLevel.HIGH,
               RiskLevel.MEDIUM, RiskLevel.LOW, RiskLevel.DONE, RiskLevel.MEDIUM, RiskLevel.LOW,
               RiskLevel.DONE, RiskLevel.MEDIUM, RiskLevel.LOW, RiskLevel.LOW)
    dimensions = tuple(replace(dimension, name=name, display_name=name, risk=ratings[index])
                       for index, name in enumerate(names))
    context = replace(context, scorecards=(ScorecardData("Readiness", dimensions),),
                      health=replace(context.health, overall_risk=RiskLevel.BLOCKED, high_count=2, total_count=14))
    base = context.workstreams[0]
    context = replace(context, workstreams=tuple(
        replace(base, section_id=f"dimension-{index}", title=names[index], risk=RiskLevel.HIGH,
                next_step=step, items=(), blurb="Current evidence is under review.")
        for index, step in ((0, "Validate release evidence (owner: owner_one; due: May 08, 2026)"),
                            (4, "Resolve security findings (owner: owner_one; due: May 09, 2026)"))
    ))
    renderer = HTMLRenderer("acme_weekly")
    for projector in (False, True):
        html = render_projector_variant(renderer, context) if projector else renderer.render(context)
        soup = BeautifulSoup(html, "html.parser")
        title = soup.find("p", string=lambda value: value and "Program Health: CRITICAL" in value)
        assert title is not None
        assert _contrast(title["style"].split("color:")[1].split(";")[0], title.parent["style"].split("background-color:")[1].split(";")[0]) >= 4.5
        tables = soup.find_all("table", style=lambda value: value and "table-layout:fixed" in value)
        assert len(tables) == 3
        rows = [table.find("tr", recursive=False) for table in tables]
        assert [len(row.find_all("td", recursive=False)) for row in rows] == [5, 5, 5]
        for row in rows:
            cells = row.find_all("td", recursive=False)
            assert len({cell["width"] for cell in cells}) == 1
            assert all(cell["width"] == "20.0%" for cell in cells)
            for cell in cells:
                if cell.find("table"):
                    assert cell.get("bgcolor") and f"background-color:{cell['bgcolor']}" in cell["style"]
                    rating = cell.find("p", string=lambda value: value and value in {"High", "Medium", "Low", "Done"})
                    assert rating is not None and "vertical-align:bottom" in rating.parent["style"]
                else:
                    assert not cell.get("bgcolor") and "background-color" not in cell["style"]
        labels = [cell.find("p").get_text(strip=True) for row in rows for cell in row.find_all("td", recursive=False) if cell.find("p")]
        assert labels == list(names)
        assert all("overflow-wrap:anywhere" in cell.find("p")["style"] for row in rows for cell in row.find_all("td", recursive=False) if cell.find("p"))
        assert "Next step: Validate release evidence" in html and "Next step: Resolve security findings" in html
        assert "due: May 08, 2026" in html and "due: May 09, 2026" in html
        assert 'max-width:1200px' in html if projector else 'width="680"' in html
        assert 'max-width:1120px' in html if projector else 'width="640"' in html
        (tmp_path / ("projector.html" if projector else "default.html")).write_text(html, encoding="utf-8")


def _row(name: str, ids: tuple[int, ...], risk: RiskLevel = RiskLevel.HIGH) -> tuple:
    section = _dimension(name, ids)
    return (section[0], section[1], SimpleNamespace(name=name, risk=risk), section[3], ())


def _build(sections, actions=(), ownership=None):
    return report_detail._build_detail_workstream_data(
        issue_number=1, detail_sections=sections, workstream_blurbs={}, dependency_cascades=(),
        review_lookup={}, evidence_by_item={}, build_workstream_citations=lambda *_: (),
        workstream_significant_findings=lambda *_: (), cascade_messages_for_section=lambda *_: (),
        continuity_packet_eta_label=lambda *_: None, eta_forecasts={}, actions=actions,
        workstream_ids={("Readiness", section[2].name): "shared" for section in sections},
        ownership=ownership,
    )


def test_hidden_dimension_retains_ownership_even_when_not_in_detail_rows() -> None:
    a, b = _row("Alpha", (1,)), _row("Beta", (2,))
    assert _build((a,), (_action("b", "Belongs to Beta", linked=(2,)),),
                  {("Readiness", "Alpha"): ("shared", (1,)), ("Readiness", "Beta"): ("shared", (2,))})[0].next_step == "Unknown"
    assert _build((a,), (_action("b", "Belongs to Beta", linked=(2,)),),
                  {("Readiness", "Alpha"): ("shared", (1,)), ("Readiness", "Beta"): ("shared", (2,))})[0].next_step != "Belongs to Beta"


def test_iterator_retains_hidden_packet_for_action_ownership(monkeypatch) -> None:
    a = SimpleNamespace(name="Alpha", risk=RiskLevel.HIGH)
    b = SimpleNamespace(name="Beta", risk=RiskLevel.HIGH)
    bundle = SimpleNamespace(config=SimpleNamespace(scorecards=(SimpleNamespace(name="Readiness", dimensions=(a, b)),),
        scorecard_sort="fixed", edition=SimpleNamespace(name="synthetic")), program_id="acme")
    monkeypatch.setattr(report_detail, "resolve_edition", lambda *_a, **_k: SimpleNamespace(scorecards=(
        SimpleNamespace(name="Readiness", dimensions=(SimpleNamespace(name="Alpha", workstream_id="shared"),
            SimpleNamespace(name="Beta", workstream_id="shared"))),)))
    sections = report_detail._iter_detail_sections(
        bundle=bundle, items=(), scorecards=(ScorecardData("Readiness", (a, b)),),
        scorecard_packets={"Readiness": {"Alpha": SimpleNamespace(item_ids=(1,)), "Beta": SimpleNamespace(item_ids=(2,))}},
        overrides_document=OverridesDocument(1, (), (ScorecardOverrides("Readiness", (
            DimensionOverride("Beta", None, hide_details=True),)),)),
        assign_dimension_items=lambda *_a, **_k: SimpleNamespace(items=()), ado_query_base_url="", slice_contracts={},
        dimension_sort_rank=lambda _: 0)
    assert len(sections) == 1
    assert sections[0].ownership[("Readiness", "Beta")] == ("shared", (2,))
    assert _build(sections, (_action("b", "Hidden Beta action", linked=(2,)),))[0].next_step == "Unknown"


def test_missing_baseline_packet_uses_configured_assignment_for_ownership(monkeypatch) -> None:
    a = SimpleNamespace(name="Alpha", risk=RiskLevel.HIGH, ado_filter="alpha")
    b = SimpleNamespace(name="Beta", risk=RiskLevel.HIGH, ado_filter="beta")
    bundle = SimpleNamespace(config=SimpleNamespace(scorecards=(SimpleNamespace(name="Readiness", dimensions=(a, b)),),
        scorecard_sort="fixed", edition=SimpleNamespace(name="synthetic")), program_id="acme")
    monkeypatch.setattr(report_detail, "resolve_edition", lambda *_a, **_k: SimpleNamespace(scorecards=(
        SimpleNamespace(name="Readiness", dimensions=(SimpleNamespace(name="Alpha", workstream_id="shared"),
            SimpleNamespace(name="Beta", workstream_id="shared"))),)))
    def assign(items, dimension, **_kwargs):
        return SimpleNamespace(items=(SimpleNamespace(id=2),) if dimension.name == "Beta" else ())
    sections = report_detail._iter_detail_sections(
        bundle=bundle, items=(SimpleNamespace(id=2),), scorecards=(ScorecardData("Readiness", (a,)),),
        scorecard_packets={"Readiness": {"Alpha": SimpleNamespace(item_ids=(1,))}},
        overrides_document=OverridesDocument(1, (), ()), assign_dimension_items=assign, ado_query_base_url="",
        slice_contracts={}, dimension_sort_rank=lambda _: 0)
    assert sections[0].ownership[("Readiness", "Beta")] == ("shared", (2,))
    assert _build(sections, (_action("b", "Shared Beta action", linked=(2,)),))[0].next_step == "Unknown"


def test_continuity_dimension_row_keeps_step_and_note() -> None:
    from src.commands import report_continuity
    from src.core.view_models import WorkstreamData
    context = _render_context()
    dimension = replace(context.scorecards[0].dimensions[0], name="Alpha", risk=RiskLevel.HIGH)
    packet = next(iter(context.scorecard_packets.values()))["Deployment Velocity"]
    chapter = SimpleNamespace(id="chapter", dimensions=("readiness.alpha",), show_in_jump_list=False,
        chapter_exempt=False, chapter_owner=None)
    contract = SimpleNamespace(dimension_lookup={"readiness.alpha": ("Readiness", "Alpha")},
        resolve_dimension=lambda _: ("Readiness", "Alpha"), chapters_for=lambda _: (chapter,))
    bundle = SimpleNamespace(config=SimpleNamespace(layout_mode="continuity", scorecard_sort="fixed",
        brand_name=None, brand_header_url=None, cadence_note=None), chapter_contract=contract, slice_contracts=())
    workstream = replace(context.workstreams[0], section_id="chapter", title="Chapter", blurb="Chapter note",
        dimension_steps={("Readiness", "Alpha"): "Dimension step"}, dimension_notes={("Readiness", "Alpha"): "Dimension note"})
    result = report_continuity._build_continuity_render_data(
        bundle=bundle, issue_number=1, edition_type=context.report.edition, overrides_document=OverridesDocument(1, (), ()),
        scorecards=(ScorecardData("Readiness", (dimension,)),), scorecard_packets={"Readiness": {"Alpha": packet}},
        workstream_data=(workstream,), items=context.report.items, item_urls={}, eta_forecasts={},
        slice_contracts={}, order_dimensions=lambda values, _: values)
    assert result.chapters[0].rows[0].next_step == "Dimension step"
    assert result.chapters[0].rows[0].note == "Dimension note"
    html = HTMLRenderer("acme_weekly").render_fragment("partials/continuity_chapter.j2", chapter=result.chapters[0])
    assert "Next step: Dimension step" in html and "Note: Dimension note" in html


def test_primary_actions_reader_and_real_dated_sort() -> None:
    assert report_detail.load_current_actions
    assert _build((_row("Alpha", (1,)),), (_action("z", "Dated", due=date.max, linked=(1,)),
                   _action("a", "Undated", linked=(1,))))[0].next_step.startswith("Dated")


def test_primary_action_reader_ignores_stale_journal_reassignment(tmp_path: Path, monkeypatch) -> None:
    from src.core.action_tracker import _action_to_record, get_actions_path
    import json
    root = tmp_path / "programs"
    path = get_actions_path("acme", root)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(_action_to_record(_action("a", "Stale journal", linked=(1,)))) + "\n", encoding="utf-8")
    section = report_detail._DetailSection(_row("Alpha", (1,)), workstream_id="shared", program_id="acme")
    monkeypatch.setattr(report_detail, "load_current_actions", lambda *_a, **_k: (
        replace(_action("a", "Closed current", linked=(1,)), status=ActionStatus.DONE),
        replace(_action("b", "Reassigned current", linked=(1,)), workstream_id="other"),
    ))
    row = report_detail._build_detail_workstream_data(
        issue_number=1, detail_sections=(section,), workstream_blurbs={}, dependency_cascades=(), review_lookup={},
        evidence_by_item={}, build_workstream_citations=lambda *_: (), workstream_significant_findings=lambda *_: (),
        cascade_messages_for_section=lambda *_: (), continuity_packet_eta_label=lambda *_: None, eta_forecasts={},
        programs_root=root)[0]
    assert row.next_step == "Unknown"


def test_milestone_templates_escape_dynamic_values() -> None:
    unsafe = "<script>alert(1)</script>"
    row = MilestoneSummaryRow(unsafe, unsafe, unsafe, unsafe, unsafe, unsafe, owner_name=unsafe, sentence=unsafe)
    context = _render_context()
    html = HTMLRenderer("acme_weekly").render_fragment("partials/milestone_rows.j2",
        **{**build_render_payload(context), "milestone_rows": (row,)})
    deck = DeckRenderer("acme_weekly").render(DeckRenderContext(1, "May 5", (), (), (), (), (), (),
        milestone_rows=(row,)))
    assert unsafe not in html and unsafe not in deck
    assert "&lt;script&gt;" in html and "&lt;script&gt;" in deck


def test_reader_milestones_use_colon_and_hide_evidence_detail(tmp_path: Path) -> None:
    root = tmp_path / "programs"
    item = replace(_sample_items(NOW)[0], state="Closed")
    row = report_deck._build_deck_milestone_rows((_milestone(),), (_assessment(),), items=(item,),
        program_id="acme", programs_root=root, as_of=NOW)[0]
    assert row.sentence.startswith("Release: at risk; target May 20, 2026; owner owner_one.")
    reader = HTMLRenderer("acme_weekly").render_fragment("partials/milestone_rows.j2",
        **{**build_render_payload(_render_context()), "milestone_rows": (row,)})
    assert "no blocked signals" not in reader and "slip probability" not in reader
    assert "Complete by" in reader and "Complete by 2026-05-05." in reader
    deck = DeckRenderer("acme_weekly").render(DeckRenderContext(1, "May 5", (), (), (), (), (), (),
        milestone_rows=(row,)))
    assert "1 blocked signal" in deck and "slip probability" in deck
    unknown = report_deck._build_deck_milestone_rows((_milestone(),), (_assessment(MilestoneStatus.UNKNOWN),),
        items=(), program_id="acme", programs_root=root, as_of=NOW)[0]
    assert "status not known" in unknown.sentence and "unknown" not in unknown.sentence


def test_reader_next_steps_strip_tags_link_sources_and_wrap() -> None:
    from src.core.jinja_filters import reader_action_html
    url = "https://example.test/" + "x" * 300
    action = _action("a", "[acme-act-242] Do work", linked=(1,))
    row = _build_next((_dimension("Alpha", (1,)),), (action,))[0]
    assert "[acme-act-242]" not in row.next_step
    text = f"Sources: plans-h1: {url} and {url}?other=1"
    rendered = str(reader_action_html(text))
    assert rendered.count(">source</a>") == 2
    assert "Sources: plans-h1:" not in rendered and url not in BeautifulSoup(rendered, "html.parser").get_text()
    assert url in rendered
    context = _render_context()
    ws = replace(context.workstreams[0], next_step=text, note="Note " + "z" * 300)
    html = HTMLRenderer("acme_weekly").render_fragment("partials/workstream.j2",
        **{**build_render_payload(context), "ws": ws})
    assert "overflow-wrap:anywhere" in html and "word-break:break-word" in html
    assert "max-width:680px" in HTMLRenderer("acme_weekly").render(context)


def test_reader_citations_replace_details_and_keep_missing_first_five_links() -> None:
    context = _render_context()
    items = tuple(replace(context.report.items[0], id=index, title=f"Item {index}") for index in range(1, 7))
    citation = replace(context.workstreams[0].citations[0], work_item_id=1, label="ADO#1")
    ws = replace(context.workstreams[0], items=items, citations=(citation,))
    context = replace(context, workstreams=(ws,), item_urls={i: f"https://example.test/{i}" for i in range(1, 7)})
    html = HTMLRenderer("acme_weekly").render_fragment("partials/workstream.j2",
        **{**build_render_payload(context), "ws": ws})
    soup = BeautifulSoup(html, "html.parser")
    assert "Details:" not in html and "+1 more" in html
    assert len(soup.find_all("a", string="ADO#1")) == 1
    assert all(soup.find("a", string=f"ADO#{i}") for i in range(1, 6))


def test_reader_preserves_cited_item_beyond_first_five_and_counts_only_unshown() -> None:
    context = _render_context()
    items = tuple(replace(context.report.items[0], id=index, title=f"Item {index}") for index in range(1, 7))
    citations = tuple(replace(context.workstreams[0].citations[0], work_item_id=index, label=f"ADO#{index}")
                      for index in (1, 6))
    ws = replace(context.workstreams[0], items=items, citations=citations)
    context = replace(context, workstreams=(ws,), item_urls={i: f"https://example.test/{i}" for i in range(1, 7)})
    html = HTMLRenderer("acme_weekly").render_fragment("partials/workstream.j2",
        **{**build_render_payload(context), "ws": ws})
    soup = BeautifulSoup(html, "html.parser")
    assert "Details:" not in html and "more" not in html
    assert all(len(soup.find_all("a", string=f"ADO#{i}")) == 1 for i in range(1, 7))


def test_narrative_underline_tags_are_removed_but_other_html_stays_escaped() -> None:
    from src.core.jinja_filters import rich_text_html
    html = str(rich_text_html("Before <u>underlined</u> and <script>alert(1)</script>."))
    assert "<u>" not in html and "</u>" not in html and "underlined" in html
    assert "&lt;u&gt;" not in html and "&lt;/u&gt;" not in html
    assert "&lt;script&gt;" in html and "<script>" not in html


def test_narrative_underline_removal_preserves_original_html_classification() -> None:
    from src.core.jinja_filters import rich_text_html
    samples = (
        ("<u><img src=x onerror=1></u>", "img"),
        ("<<u>script>", "script"),
        ("<u><p onclick='bad'>wrapped</p></u>", "p"),
    )
    for text, tag in samples:
        html = str(rich_text_html(text))
        assert f"&lt;{tag}" in html
        soup = BeautifulSoup(html, "html.parser")
        if tag == "p":
            assert soup.find(tag, attrs={"onclick": True}) is None
            assert len(soup.find_all(tag)) == 1
        else:
            assert soup.find(tag) is None
    html = str(rich_text_html("<p><u>safe</u></p>"))
    assert html == "<p>safe</p>"


def test_reader_citation_links_reject_unsafe_schemes_and_escape_attributes() -> None:
    context = _render_context()
    item = replace(context.report.items[0], id=1)
    base = context.workstreams[0].citations[0]
    unsafe = replace(base, work_item_id=1, label="Unsafe", ado_url="javascript:alert(1)")
    safe_url = 'https://example.test/?q="x"&v=1'
    safe = replace(base, work_item_id=None, label="Safe", ado_url=safe_url)
    ws = replace(context.workstreams[0], items=(item,), citations=(unsafe, safe))
    context = replace(context, workstreams=(ws,), item_urls={1: "data:text/html,bad"})
    html = HTMLRenderer("acme_weekly").render_fragment("partials/workstream.j2",
        **{**build_render_payload(context), "ws": ws})
    soup = BeautifulSoup(html, "html.parser")
    assert soup.find("a", string="Unsafe") is None
    assert soup.find("a", string="Safe")["href"] == safe_url
    assert "&quot;" in html and "&amp;" in html
    assert "javascript:" not in html and "data:text/html" not in html


def test_reader_action_urls_keep_balanced_parentheses_and_trim_unmatched_tail() -> None:
    from src.core.jinja_filters import reader_action_html
    urls = ("https://example.test/a_(b)", "https://example.test/a_(b_(c))")
    html = str(reader_action_html(f"See ({urls[0]}). Then {urls[1]})."))
    soup = BeautifulSoup(html, "html.parser")
    assert [link["href"] for link in soup.find_all("a")] == list(urls)
    assert soup.get_text() == f"See (source). Then source)."


def test_continuity_steps_and_notes_share_reader_formatting_without_changing_plain_markup() -> None:
    from src.core.models import ReviewState
    from src.core.view_models import ContinuityChapterData, ContinuityChapterRowData
    row = ContinuityChapterRowData(1, "Alpha", RiskLevel.HIGH, None, None, None, None, "Issue", None,
        next_step="Plain step", note="Plain note")
    chapter = ContinuityChapterData("chapter", "chapter", "Chapter", "", None, (row,), ReviewState.PENDING)
    renderer = HTMLRenderer("acme_weekly")
    plain = renderer.render_fragment("partials/continuity_chapter.j2", chapter=chapter)
    assert '<p style="margin:0 0 6px 0;">Next step: Plain step</p>' in plain
    assert '<p style="margin:0 0 6px 0;">Note: Plain note</p>' in plain
    url = "https://example.test/" + "x" * 300
    chapter = replace(chapter, rows=(replace(row, next_step=f"Sources: plans-h1: {url}",
        note="Note " + "z" * 300),))
    html = renderer.render_fragment("partials/continuity_chapter.j2", chapter=chapter)
    soup = BeautifulSoup(html, "html.parser")
    assert soup.find("a", string="source")["href"] == url
    assert "Sources: plans-h1:" not in html
    assert "overflow-wrap:anywhere" in html and "word-break:break-word" in html


def test_scorecard_uses_one_table_per_row_and_wraps_long_labels() -> None:
    context = _render_context()
    dimension = context.scorecards[0].dimensions[0]
    names = [f"LongUnbrokenDimension{index:02}" + "X" * 45 for index in range(14)]
    dimensions = tuple(replace(dimension, name=name, display_name=name) for name in names)
    context = replace(context, scorecards=(ScorecardData("Readiness", dimensions),))
    for projector in (False, True):
        html = HTMLRenderer("acme_weekly").render(replace(context, projector_profile=projector))
        soup = BeautifulSoup(html, "html.parser")
        tables = soup.find_all("table", style=lambda style: style and "table-layout:fixed" in style)
        assert len(tables) == 3
        assert [len(table.find("tr", recursive=False).find_all("td", recursive=False)) for table in tables] == [5, 5, 5]
        labels = [label.get_text(strip=True) for table in tables for label in table.select("td p:first-child")]
        assert [label for label in labels if label.startswith("LongUnbroken")] == names
        assert all("overflow-wrap:anywhere" in label["style"] for table in tables for label in table.select("td p:first-child"))


def test_single_scorecard_row_keeps_original_widths_and_no_empty_cells() -> None:
    context = _render_context()
    dimension = context.scorecards[0].dimensions[0]
    for count, mobile, expected in ((2, "row", "42%"), (4, None, "25.0%")):
        dimensions = tuple(replace(dimension, name=f"Dimension {index}") for index in range(count))
        context = replace(context, scorecards=(ScorecardData("Readiness", dimensions),), mobile_safe_scorecards=mobile)
        html = HTMLRenderer("acme_weekly").render(context)
        soup = BeautifulSoup(html, "html.parser")
        tables = soup.find_all("table", style=lambda style: style and "table-layout:fixed" in style)
        assert len(tables) == 1
        cells = tables[0].find("tr", recursive=False).find_all("td", recursive=False)
        assert len(cells) == count and {cell["width"] for cell in cells} == {expected}
        assert all(cell.get("bgcolor") is None and "height:82px" not in cell["style"] for cell in cells)
        assert all(cell.find("table")["style"].startswith("width:100%; height:100%; border-collapse:collapse; background-color:")
                   for cell in cells)


def test_continuity_scorecard_band_wraps_at_five_with_empty_padding() -> None:
    from src.core.view_models import ContinuityBandCell, ContinuityBandData
    names = [f"Long Dimension {index}" if index < 13 else "LongUnbroken" + "X" * 45 for index in range(14)]
    band = ContinuityBandData("readiness", "Readiness", "band", tuple(
        ContinuityBandCell(str(index), name, RiskLevel.HIGH) for index, name in enumerate(names)))
    for projector in (False, True):
        html = HTMLRenderer("acme_weekly").render_fragment("partials/continuity_scorecard_band.j2",
            band=band, projector_profile=projector)
        soup = BeautifulSoup(html, "html.parser")
        tables = soup.find_all("table", style=lambda style: style and "table-layout:fixed" in style)
        assert len(tables) == 3
        rows = [table.find("tr", recursive=False) for table in tables]
        assert [len(row.find_all("td", recursive=False)) for row in rows] == [5, 5, 5]
        assert all(cell["width"] == "20.0%" for row in rows for cell in row.find_all("td", recursive=False))
        assert all(cell.get("bgcolor") for row in rows[:2] for cell in row.find_all("td", recursive=False))
        assert rows[2].find_all("td", recursive=False)[-1].get("bgcolor") is None
        assert all("overflow-wrap:anywhere" in label["style"] for table in tables for label in table.select("td p:first-child"))


def test_continuity_high_dimension_receives_same_next_step(monkeypatch, tmp_path: Path) -> None:
    dimension = SimpleNamespace(name="Alpha", risk=RiskLevel.HIGH)
    section = report_detail._DetailSection(
        ("Readiness", "readiness-alpha", dimension, SimpleNamespace(item_ids=(1,), ado_query_url="",
            author_target_date=None, next_target_date=None, latest_target_date=None), ()),
        workstream_id="shared", program_id="acme",
    )
    chapter = SimpleNamespace(id="chapter", dimensions=("readiness.alpha",))
    contract = SimpleNamespace(chapters_for=lambda _: (chapter,), resolve_dimension=lambda _: ("Readiness", "Alpha"))
    bundle = SimpleNamespace(config=SimpleNamespace(layout_mode="continuity", edition=SimpleNamespace(type="detailed"),
        ado=SimpleNamespace(organization="example", project="example")), chapter_contract=contract)
    monkeypatch.setattr(assemble_stage, "_iter_detail_sections", lambda **_: (section,))
    monkeypatch.setattr(assemble_stage, "_build_continuity_workstream_data", lambda **_: (
        replace(_render_context().workstreams[0], section_id="chapter", title="Chapter", risk=RiskLevel.HIGH),))
    monkeypatch.setattr(report_detail, "load_current_actions", lambda *_a, **_k: (_action("a", "Chapter step", linked=(1,)),))
    root = tmp_path / "programs"
    (root / "acme").mkdir(parents=True)
    rows = assemble_stage._build_workstream_data(
        1, bundle, None, (), (), {}, OverridesDocument(1, (), ()), {}, (), SimpleNamespace(sections=()), {}, {},
        programs_root=root,
    )
    assert rows[0].next_step.startswith("Alpha: Chapter step")


def test_fallback_completion_history_is_not_unqualified(monkeypatch, tmp_path: Path) -> None:
    from tests.unit.test_report_reader_view import _assessment, _milestone
    from tests.unit.test_commands_report import _sample_items
    item = replace(_sample_items(NOW)[0], state="Closed")
    milestone = _milestone()
    monkeypatch.setattr(report_deck, "load_milestone_completion_date_history_map",
        lambda *_a, **_k: {milestone.id: ("2026-05-03", NOW.date().isoformat())})
    row = report_deck._build_deck_milestone_rows((milestone,), (_assessment(),), items=(item,),
        program_id="acme", programs_root=tmp_path / "programs", as_of=NOW)[0]
    assert "completion history 2026-05-03 -> 2026-05-05" not in row.detail
    assert "Complete by" in row.detail


def test_command_callers_forward_explicit_program_root() -> None:
    from src.commands import confirm, evidence, propose, triage
    for module in (confirm, evidence, propose, triage):
        source = inspect.getsource(module)
        call = source.index("_build_workstream_data(")
        end = source.index("\n    )", call) if module is not triage else source.index("\n        )", call)
        assert "programs_root=" in source[call:end]


def test_confirm_reconstructs_draft_milestone_rows() -> None:
    from tests.unit.test_report_reader_view import _milestone
    captured = [{"milestone_id": "release", "milestone_name": "Release", "declared_status": "on_track",
        "target_date": "2026-05-20", "linked_work_item_ids": [900001], "computed_health": "at_risk",
        "completion_date": None, "blocked_criteria": [], "slip_probability": .6, "critical_path": False,
        "confidence": "high", "reasoning": "reason"}]
    rows = report_deck._build_confirm_milestone_rows(captured, (_milestone(),), items=(), program_id="acme",
        programs_root=Path("unused"), as_of=NOW)
    assert rows[0].sentence == "Release: at risk; target May 20, 2026; owner owner_one."


def test_confirm_milestone_rows_skip_invalid_and_reconstruct_missing(tmp_path: Path) -> None:
    assert report_deck._build_confirm_milestone_rows(None, (), items=(), program_id="acme",
        programs_root=tmp_path, as_of=NOW) == ()
    rows = report_deck._build_confirm_milestone_rows([None, {}, {"milestone_id": "release",
        "target_date": "2026-05-20"}], (), items=(), program_id="acme", programs_root=tmp_path, as_of=NOW)
    assert rows[0].name == "release" and rows[0].owner_name == "Unknown"


def test_confirm_milestone_rows_preserve_lineage(tmp_path: Path) -> None:
    lineage = {"release": {"source_document_key": "source-key", "approval_event_id": "approval-key",
                           "truth_level": "human_confirmed", "disputed": "true", "stale": "true"}}
    rows = report_deck._build_confirm_milestone_rows([{"milestone_id": "release", "target_date": "2026-05-20"}],
        (_milestone(),), items=(), program_id="acme", programs_root=tmp_path, as_of=NOW, milestone_lineage=lineage)
    assert rows[0].source_document_key == "source-key" and rows[0].approval_event_id == "approval-key"
    assert rows[0].evidence_truth_level == "human_confirmed" and rows[0].evidence_disputed and rows[0].evidence_stale


def test_completion_history_excludes_older_snapshot_only_dates(tmp_path: Path, monkeypatch) -> None:
    from src.core.milestone_engine import detect_recorded_milestone_completion_history
    milestone = _milestone()
    history = ({"milestones": [{"milestone_id": "release", "completion_date": "2026-05-01",
                                "linked_work_item_ids": [900001]}]},)
    assert detect_recorded_milestone_completion_history(milestone, history) == ()
    recorded = ({"milestones": [{"milestone_id": "release", "completion_date": "2026-05-03",
                                 "linked_work_item_ids": [900001]}],
                 "trajectory": {"items": [{"work_item_id": 900001, "points": [
                     {"date": "2026-05-03", "state": "Closed"}]}]}},)
    assert detect_recorded_milestone_completion_history(milestone, recorded) == (date(2026, 5, 3),)


def test_chapter_steps_skip_unbound_or_unmatched_chapters() -> None:
    from src.core.models import EditionType
    chapter = SimpleNamespace(id="chapter", dimensions=("missing",))
    bundle = SimpleNamespace(chapter_contract=SimpleNamespace(chapters_for=lambda _: (chapter,),
        resolve_dimension=lambda _: None))
    row = replace(_render_context().workstreams[0], section_id="chapter")
    other = replace(row, section_id="other")
    assert assemble_stage._attach_chapter_next_steps(bundle, EditionType.DETAILED, (row, other), ()) == (row, other)
    assert assemble_stage._attach_chapter_next_steps(SimpleNamespace(chapter_contract=None),
        EditionType.DETAILED, (row,), ()) == (row,)


def test_confirm_preview_and_confirmed_html_keep_draft_milestone_rows(repo_root: Path, tmp_path: Path) -> None:
    from tests.unit.test_commands_confirm import _prepare_confirmable_weekly_issue, confirm_issue, EDITION_NAME
    reports_root, archive_root, output_root = _prepare_confirmable_weekly_issue(repo_root, tmp_path)
    programs_root = reports_root.parent / "programs"
    draft = (output_root / EDITION_NAME / "issue_001" / "issue_001.html").read_text(encoding="utf-8")
    preview = confirm_issue(EDITION_NAME, 1, reports_root=reports_root, archive_root=archive_root,
        programs_root=programs_root, dry_run=True, candidate=True)
    assert preview.exit_code == 0, preview.failures
    assert preview.candidate is not None
    preview_html = Path(preview.candidate["html_path"]).read_text(encoding="utf-8")
    from src.core.manifest_writer import hash_content
    assert preview.candidate["html_hash"] == hash_content(preview_html.encode("utf-8"))
    version = preview.candidate["version"]
    choice = {"who": "Ved", "when": NOW.isoformat(), "question": "Confirm issue 1?", "option": "Confirm issue",
              "edition": EDITION_NAME, "issue": 1, "version": version}
    result = confirm_issue(EDITION_NAME, 1, reports_root=reports_root, archive_root=archive_root,
        programs_root=programs_root, version=version, choice=choice)
    assert result.exit_code == 0, result.failures
    confirmed = result.archive_paths.html_path.read_text(encoding="utf-8")
    def milestone_rows(html):
        soup = BeautifulSoup(html, "html.parser")
        title = soup.find("p", string="Tracked Milestones")
        return tuple(p.get_text(" ", strip=True) for p in title.parent.find_all("p")[1:])
    marker = "M3 - Code Complete"
    assert marker in draft and marker in preview_html and marker in confirmed
    assert milestone_rows(draft) == milestone_rows(preview_html) == milestone_rows(confirmed)
    assert hash_content(confirmed.encode("utf-8")) == preview.candidate["html_hash"]


def test_confirm_milestone_context_reuses_pinned_facts_after_data_as_of(monkeypatch) -> None:
    from src.core.exceptions import ConfigError
    from src.core.program_fact_store import ProgramFactSnapshot
    snapshot = ProgramFactSnapshot("acme", NOW, (), NOW)
    calls = []
    class Store:
        def __init__(self, *_args, **_kwargs): pass
        def load_pinned_snapshot(self, snapshot_id):
            calls.append(snapshot_id)
            return snapshot
    monkeypatch.setattr(report_deck, "ProgramFactStore", Store)
    monkeypatch.setattr(report_deck, "resolve_family_sor_mode", lambda *_a, **_k: "primary")
    def reality(program_id, **kwargs):
        assert kwargs["fact_snapshot"] is snapshot
        assert kwargs["as_of"] == NOW
        return ((_milestone(),), (), (), {"release": {"source_document_key": "pinned"}}, False)
    monkeypatch.setattr(report_deck, "_load_milestones_via_reality", reality)
    milestones, lineage = report_deck._load_confirm_milestone_context("acme", programs_root=Path("root"),
        as_of=NOW, edition_name="acme_weekly", archive_root=Path("archive"),
        draft_state={"program_fact_snapshot": {"snapshot_id": "pfs_pin", "program_id": "acme"}})
    assert calls == ["pfs_pin"] and milestones[0].id == "release" and lineage["release"]["source_document_key"] == "pinned"


def test_ephemeral_pin_reconstructs_at_pinned_recorded_time(monkeypatch) -> None:
    from src.core.exceptions import ConfigError
    from src.core.program_fact_store import ProgramFactSnapshot
    snapshot = ProgramFactSnapshot("acme", NOW, (), NOW)
    calls = []
    class Store:
        def __init__(self, *_args, **_kwargs): pass
        def load_pinned_snapshot(self, _): raise ConfigError("Unknown fact snapshot pin.")
        def snapshot(self, **kwargs):
            calls.append(kwargs)
            return snapshot
    monkeypatch.setattr(report_deck, "ProgramFactStore", Store)
    monkeypatch.setattr(report_deck, "fact_snapshot_content_sha256", lambda _: "abc")
    monkeypatch.setattr(report_deck, "resolve_family_sor_mode", lambda *_a, **_k: "primary")
    monkeypatch.setattr(report_deck, "_load_milestones_via_reality",
        lambda *_a, **kwargs: ((), (), (), {}, False))
    report_deck._load_confirm_milestone_context("acme", programs_root=Path("root"), as_of=NOW,
        edition_name="acme_weekly", archive_root=Path("archive"), draft_state={"generated_at": NOW.isoformat(),
        "program_fact_snapshot": {"snapshot_id": "pfs_pin", "program_id": "acme", "ephemeral": True,
        "content_sha256": "abc", "pinned_recorded_at": "2026-05-06T18:00:00+00:00"}})
    assert calls[0]["as_of"] > NOW


def test_completion_history_requires_every_linked_item() -> None:
    from src.core.milestone_engine import recorded_milestone_completion_dates, detect_recorded_milestone_completion_history
    milestone = replace(_milestone(), linked_work_item_ids=(900001, 900002))
    point = TrajectoryPoint(date(2026, 5, 3), "Closed", None, None, RiskLevel.DONE, "area")
    assert recorded_milestone_completion_dates(milestone, {900001: (point,)}) == set()
    assert recorded_milestone_completion_dates(milestone, {900001: (point,), 900002: (point,)}) == {"2026-05-03"}
    entry = {"milestones": [{"milestone_id": "release", "completion_date": "2026-05-03",
        "linked_work_item_ids": [900001, 900002]}], "trajectory": {"items": [
        {"work_item_id": 900001, "points": [{"date": "2026-05-03", "state": "Closed"}]}]}}
    assert detect_recorded_milestone_completion_history(milestone, (entry,)) == ()


def test_dashboard_chapter_names_single_high_dimension_and_keeps_note() -> None:
    from src.core.models import EditionType
    chapter = SimpleNamespace(id="chapter", dimensions=("readiness.alpha", "readiness.beta"))
    bundle = SimpleNamespace(chapter_contract=SimpleNamespace(chapters_for=lambda _: (chapter,),
        resolve_dimension=lambda value: ("Readiness", "Alpha") if value.endswith("alpha") else ("Readiness", "Beta")))
    chapter_row = replace(_render_context().workstreams[0], section_id="chapter")
    detail = replace(_render_context().workstreams[0], section_id="readiness-alpha", title="Alpha",
        risk=RiskLevel.HIGH, next_step="Act now", note="Current note")
    result = assemble_stage._attach_chapter_next_steps(bundle, EditionType.DETAILED, (chapter_row,), (detail,))[0]
    assert result.next_step == "Alpha: Act now"
    assert result.note == "Alpha: Current note"


def test_single_dimension_chapter_names_its_next_step() -> None:
    from src.core.models import EditionType
    chapter = SimpleNamespace(id="chapter", dimensions=("readiness.alpha",))
    bundle = SimpleNamespace(chapter_contract=SimpleNamespace(chapters_for=lambda _: (chapter,),
        resolve_dimension=lambda _: ("Readiness", "Alpha")))
    chapter_row = replace(_render_context().workstreams[0], section_id="chapter")
    detail = replace(_render_context().workstreams[0], section_id="readiness-alpha", title="Alpha",
        risk=RiskLevel.HIGH, next_step="Act now", note="Current note")
    result = assemble_stage._attach_chapter_next_steps(bundle, EditionType.DETAILED, (chapter_row,), (detail,))[0]
    assert result.next_step == "Alpha: Act now" and result.note == "Current note"


def test_confirm_merges_pinned_milestone_with_legacy_config(monkeypatch) -> None:
    from src.core.program_fact_store import ProgramFactSnapshot
    snapshot = ProgramFactSnapshot("acme", NOW, (), NOW)
    a = _milestone()
    b = replace(a, id="legacy", name="Legacy", owner_alias="legacy_owner")
    class Store:
        def __init__(self, *_args, **_kwargs): pass
        def load_pinned_snapshot(self, _): return snapshot
    monkeypatch.setattr(report_deck, "ProgramFactStore", Store)
    monkeypatch.setattr(report_deck, "resolve_family_sor_mode", lambda *_a, **_k: "legacy")
    merged = object()
    monkeypatch.setattr(report_deck, "project_milestones", lambda value: (a, b) if value is merged else (a,))
    monkeypatch.setattr(report_deck, "merge_current_state_shim", lambda value, **kwargs: merged)
    milestones, _ = report_deck._load_confirm_milestone_context("acme", programs_root=Path("root"), as_of=NOW,
        edition_name="acme_weekly", archive_root=Path("archive"),
        draft_state={"program_fact_snapshot": {"snapshot_id": "pin", "program_id": "acme"}})
    assert {row.id: row.owner_alias for row in milestones} == {"release": "owner_one", "legacy": "legacy_owner"}


def test_shared_merge_preserves_pinned_fact_and_adds_legacy_fact(monkeypatch) -> None:
    from src.core import program_fact_store
    a = SimpleNamespace(natural_key="a", fact_type="milestone.entry")
    b = SimpleNamespace(natural_key="b", fact_type="milestone.entry")
    snapshot = program_fact_store.ProgramFactSnapshot("acme", NOW, (a,), NOW)
    monkeypatch.setattr(program_fact_store, "_load_current_state_shim_facts", lambda *_a, **_k: (b,))
    merged = program_fact_store.merge_current_state_shim(snapshot, program_id="acme",
        fact_types=("milestone.entry",), programs_root=Path("root"))
    assert {fact.natural_key for fact in merged.facts} == {"a", "b"}


def test_archived_fallback_date_cannot_be_proven_by_current_closure(monkeypatch, tmp_path: Path) -> None:
    from src.core.milestone_engine import load_milestone_completion_date_history_map
    milestone = _milestone()
    item = replace(_sample_items(NOW)[0], state="Closed")
    point = TrajectoryPoint(date(2026, 5, 3), "Closed", None, None, RiskLevel.DONE, item.area_path)
    monkeypatch.setattr(report_deck, "load_milestone_completion_date_history_map",
        lambda *_a, **kwargs: {"release": ("2026-05-01", "2026-05-03")} if not kwargs.get("recorded_only") else {"release": ()})
    monkeypatch.setattr(report_deck, "resolve_milestone_completion_provenance", lambda *_a: (date(2026, 5, 3), False))
    row = report_deck._build_deck_milestone_rows((milestone,), (_assessment(),), items=(item,),
        program_id="acme", programs_root=tmp_path / "programs", as_of=NOW)[0]
    assert "completion history" not in row.detail


def test_action_reader_uses_qg15_authority_state(monkeypatch) -> None:
    from src.core.fact_sor_state import FactSorState
    from src.core.quality_gates import current_state
    state = FactSorState(mode="legacy", family_modes={"workitem.state": "primary"}, recorded_at=NOW)
    calls = []
    monkeypatch.setattr(current_state, "load_fact_sor_state", lambda *_a, **_k: state)
    monkeypatch.setattr(current_state, "load_program_facts", lambda *_a, **kwargs: calls.append(kwargs) or SimpleNamespace())
    monkeypatch.setattr(current_state, "project_action_items", lambda _: ())
    report_detail.load_current_actions("acme", programs_root=Path("root"))
    assert calls[0]["sor_state"] is state
