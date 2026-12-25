from __future__ import annotations

from dataclasses import asdict
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.ai.ai_mode import AIMode
from src.ai.client import AIClientError, AIPreflightError, BudgetConfigurationError, BudgetExceeded, BudgetStateError
from src.commands import report_ai
from src.core.dependency_graph import save_dependencies
from src.core.evidence_models import SourceRef, WorkstreamEvidence
from src.core.exceptions import ConfigError
from src.core.models import Confidence, EditionType, RiskLevel
from src.core.models_v2 import Dependency, DependencyStatus, DependencyType, Signal
from src.core.models_v2 import WorkstreamEvidenceBundle
from src.core.program_reality import FactAssessment, ProgramReality
from src.core.truth_levels import TruthLevel


@pytest.mark.parametrize("carry_forward_prose", [False, True])
@pytest.mark.parametrize("program_reality", [False, True])
def test_prompt_consumers_gate_rolling_summaries_but_keep_live_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, carry_forward_prose: bool, program_reality: bool,
) -> None:
    context = report_ai._DraftAIContext(
        program_id="acme", programs_root=tmp_path, workstreams=(),
        rolling_summaries={"delivery": "Earlier summary text."}, approved_signals=(),
        drift_patterns=(), dependency_cascades=(), carry_forward_prose=carry_forward_prose,
        program_reality=Mock() if program_reality else None,
    )
    monkeypatch.setattr(report_ai, "_matching_program_workstream_ids", lambda *_args: ("delivery",))
    monkeypatch.setattr(report_ai, "_feedback_context_lines", lambda *_args, **_kwargs: ("Live feedback.",))
    monkeypatch.setattr(report_ai, "_signal_context_lines", lambda *_args, **_kwargs: ("Live signal.",))
    monkeypatch.setattr(report_ai, "build_reality_assessment_summary", lambda *_args, **_kwargs: "live reality")
    monkeypatch.setattr(report_ai, "reality_context_lines", lambda *_args, **_kwargs: ("Live reality.",))
    section = report_ai._section_ai_context_lines((), None, context)
    assert ("Earlier summary text." in "\n".join(section)) is carry_forward_prose
    assert "Live feedback." in section and "Live signal." in section
    executive = report_ai._exec_ai_context_lines(None, context)
    if program_reality:
        assert executive == ("Live reality.",)
    else:
        assert ("Earlier summary text." in "\n".join(executive)) is carry_forward_prose
        assert "Live feedback." in executive and "Live signal." in executive


@pytest.mark.parametrize("carry_forward_prose", [False, True])
def test_load_draft_ai_context_keeps_edition_prose_setting(tmp_path: Path, carry_forward_prose: bool) -> None:
    bundle = SimpleNamespace(config=SimpleNamespace(ai=SimpleNamespace(enabled=True), edition=SimpleNamespace(carry_forward_prose=carry_forward_prose)))
    signal_context = SimpleNamespace(
        program_id="acme", workstreams=(), reality_assessments=None, program_reality=None,
        approved_signals=(), drift_patterns=(), dependency_cascades=(), people_directory=(),
        source_confidence_order=(), as_of=None,
    )
    context = report_ai._load_draft_ai_context(
        edition_name="acme_weekly", bundle=bundle, items=(), as_of=datetime(2026, 1, 1, tzinfo=timezone.utc),
        previous_snapshot=None, reports_root=tmp_path, signal_context=signal_context,
    )
    assert context is not None and context.carry_forward_prose is carry_forward_prose


@pytest.mark.parametrize("carry_forward_prose", [False, True])
def test_ai_section_warning_names_only_enabled_sources(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, carry_forward_prose: bool) -> None:
    monkeypatch.setattr(report_ai, "get_ai_mode", lambda: AIMode.ACTIVE)
    monkeypatch.setattr(report_ai, "_report_ai_budget_per_client", lambda _bundle: 1.0)
    monkeypatch.setattr(report_ai, "_resolve_report_ai_deployments", lambda **kwargs: (kwargs["primary"],))
    monkeypatch.setattr(report_ai, "load_approved_evidence_by_lane", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(report_ai, "_build_section_evidence_bundle", lambda **_kwargs: None)
    monkeypatch.setattr(report_ai, "_section_ai_context_lines", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(report_ai, "_program_synthesis_blurb_context_lines", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(report_ai, "_matching_program_workstream_ids", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(report_ai, "_build_workstream_source_footnote", lambda *_args: None)
    bundle = SimpleNamespace(config=SimpleNamespace(
        edition=SimpleNamespace(carry_forward_prose=not carry_forward_prose),
        ai=SimpleNamespace(budget_usd_per_run=1.0, temperature=0.2, exec_summary_deployment="primary",
                           exec_summary_backup_deployment=None, blurb_deployment="primary", blurb_backup_deployment=None),
    ), editorial_rules=None)
    context = SimpleNamespace(program_id="acme", programs_root=tmp_path, approved_signals=(), workstreams=(), carry_forward_prose=carry_forward_prose)
    section = SimpleNamespace(section_id="delivery", title="Delivery", items=())
    result = report_ai._synthesize_v2_ai_content(
        bundle=bundle, edition_name="acme_weekly", issue_number=1, started_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        edition_type=EditionType.DETAILED, items=(), evidence_by_item={}, deltas=None, scorecards=(), scorecard_packets={},
        overrides_document=None, continuity_chapters=(), current_exec_summary_text="", loaded_exec_summary_text="Authored.",
        current_workstream_blurbs={}, visible_section_ids={"delivery"}, ai_program_context=None, ai_context=context,
        create_ai_client=lambda **kwargs: SimpleNamespace(deployment=kwargs["deployment"]),
        draft_exec_summary_runner=Mock(), generate_workstream_blurb_runner=Mock(return_value=SimpleNamespace(
            text="Generated.", cited_source_refs=(), prompt_version="v1", ai_confidence=Confidence.HIGH,
        )), iter_ai_generated_sections=lambda **_kwargs: (section,), relevant_item_deltas=lambda *_args: (),
    )
    assert ("rolling summaries" in " ".join(result.warnings)) is carry_forward_prose
    assert "approved signals" in " ".join(result.warnings)


def test_load_guarded_review_evidence_preserves_custom_altitude_inputs(tmp_path: Path) -> None:
    signal = Signal(
        id="custom-signal",
        timestamp=datetime(2026, 5, 10, 12, 0, tzinfo=timezone.utc),
        source="ado/revision",
        program_id="acme",
        workstream_id="acme",
        entity_refs=("WI:101",),
        text="Custom altitude evidence",
        raw_ref="custom-signal",
        confidence=Confidence.LOW,
    )
    loader = Mock(
        return_value=SimpleNamespace(
            altitude="program-review",
            approved_signals=(signal,),
            drift_patterns=(),
        )
    )

    result = report_ai._load_guarded_review_evidence(
        edition_name="custom_weekly",
        bundle=SimpleNamespace(),
        items=(),
        as_of=datetime(2026, 5, 10, 18, 0, tzinfo=timezone.utc),
        previous_snapshot=None,
        reports_root=tmp_path,
        load_report_signal_context=loader,
    )

    assert result.approved_signals == (signal,)
    assert result.drift_patterns == ()


@pytest.mark.parametrize("error_type", [AIPreflightError, BudgetExceeded, BudgetConfigurationError, BudgetStateError])
@pytest.mark.parametrize("origin", ["factory", "provider"])
@pytest.mark.parametrize("failure_deployment", ["primary", "backup"])
def test_report_ai_stops_deployment_fallback_for_nonretryable_cost_errors(
    error_type, origin, failure_deployment,
) -> None:
    failure = error_type("synthetic cost refusal")
    constructed = []
    invoked = []
    warnings = []

    def factory(*, deployment, **_kwargs):
        constructed.append(deployment)
        if deployment == failure_deployment and origin == "factory":
            raise failure
        return SimpleNamespace(deployment=deployment)

    def run(client):
        invoked.append(client.deployment)
        if client.deployment == failure_deployment and origin == "provider":
            raise failure
        if client.deployment == "primary" and failure_deployment == "backup":
            raise AIClientError("ordinary synthetic provider failure")
        return "unexpected success"

    result = report_ai._run_report_ai_with_fallback(
        deployments=("primary", "backup", "third"),
        temperature=0.2,
        budget_usd=1.0,
        client_cache={},
        trace_context=None,
        warnings=warnings,
        label="exec summary",
        create_ai_client=factory,
        runner=run,
    )

    assert result is None
    assert constructed == (["primary"] if failure_deployment == "primary" else ["primary", "backup"])
    assert invoked == (
        (["primary"] if origin == "provider" else [])
        if failure_deployment == "primary"
        else (["primary", "backup"] if origin == "provider" else ["primary"])
    )
    assert warnings[-1] == f"AI exec summary synthesis skipped: {error_type.__name__}."
    assert "synthetic cost refusal" not in " ".join(warnings)


@pytest.mark.parametrize("error_type", [AIClientError, RuntimeError])
@pytest.mark.parametrize("origin", ["factory", "provider"])
def test_report_ai_keeps_fallback_for_ordinary_failures(error_type, origin) -> None:
    constructed = []
    invoked = []
    warnings = []

    def factory(*, deployment, **_kwargs):
        constructed.append(deployment)
        if deployment == "primary" and origin == "factory":
            raise error_type("synthetic ordinary failure")
        return SimpleNamespace(deployment=deployment)

    def run(client):
        invoked.append(client.deployment)
        if client.deployment == "primary" and origin == "provider":
            raise error_type("synthetic ordinary failure")
        return "backup result"

    result = report_ai._run_report_ai_with_fallback(
        deployments=("primary", "backup"),
        temperature=0.2,
        budget_usd=1.0,
        client_cache={},
        trace_context=None,
        warnings=warnings,
        label="exec summary",
        create_ai_client=factory,
        runner=run,
    )

    assert result == "backup result"
    assert constructed == ["primary", "backup"]
    assert invoked == (["primary", "backup"] if origin == "provider" else ["backup"])
    assert any("trying backup deployment" in warning for warning in warnings)
    assert any("fallback deployment succeeded" in warning for warning in warnings)


@pytest.mark.parametrize("error_type", [AIPreflightError, BudgetExceeded, BudgetConfigurationError, BudgetStateError])
@pytest.mark.parametrize("origin", ["factory", "provider"])
@pytest.mark.parametrize("phase", ["exec", "section"])
def test_report_ai_preserves_existing_independent_synthesis_after_cost_error(
    tmp_path, monkeypatch, error_type, origin, phase,
) -> None:
    failure = error_type("synthetic cost refusal")
    constructed = []

    def factory(*, deployment, **_kwargs):
        constructed.append(deployment)
        if origin == "factory" and len(constructed) == 1:
            raise failure
        return SimpleNamespace(deployment=deployment)

    exec_runner = Mock(return_value=None, side_effect=failure if origin == "provider" and phase == "exec" else None)
    blurb_runner = Mock(return_value=None, side_effect=[failure, None] if origin == "provider" and phase == "section" else None)
    monkeypatch.setattr(report_ai, "get_ai_mode", lambda: AIMode.ACTIVE)
    monkeypatch.setattr(report_ai, "_report_ai_budget_per_client", lambda _bundle: 1.0)
    monkeypatch.setattr(report_ai, "_resolve_report_ai_deployments", lambda **kwargs: (kwargs["primary"], kwargs["backup"]))
    monkeypatch.setattr(report_ai, "_exec_ai_context_lines", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(report_ai, "_program_synthesis_exec_summary_context_lines", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(report_ai, "load_approved_evidence_by_lane", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(report_ai, "_build_section_evidence_bundle", lambda **_kwargs: None)
    monkeypatch.setattr(report_ai, "_section_ai_context_lines", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(report_ai, "_program_synthesis_blurb_context_lines", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(report_ai, "_matching_program_workstream_ids", lambda *_args, **_kwargs: ())
    bundle = SimpleNamespace(
        config=SimpleNamespace(ai=SimpleNamespace(
            budget_usd_per_run=1.0,
            temperature=0.2,
            exec_summary_deployment="primary",
            exec_summary_backup_deployment="backup",
            blurb_deployment="primary",
            blurb_backup_deployment="backup",
        )),
        editorial_rules=None,
    )
    ai_context = SimpleNamespace(program_id="synthetic", programs_root=tmp_path, approved_signals=(), workstreams=(), carry_forward_prose=False)
    sections = (
        SimpleNamespace(section_id="first", title="First", items=()),
        SimpleNamespace(section_id="second", title="Second", items=()),
    )

    from src.core.models import EditionType

    result = report_ai._synthesize_v2_ai_content(
        bundle=bundle,
        edition_name="synthetic_weekly",
        issue_number=1,
        started_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        edition_type=EditionType.DETAILED,
        items=(),
        evidence_by_item={},
        deltas=None,
        scorecards=(),
        scorecard_packets={},
        overrides_document=None,
        continuity_chapters=(),
        current_exec_summary_text="",
        loaded_exec_summary_text="" if phase == "exec" else "Human-authored summary.",
        current_workstream_blurbs={},
        visible_section_ids={"first", "second"},
        ai_program_context=None,
        ai_context=ai_context,
        create_ai_client=factory,
        draft_exec_summary_runner=exec_runner,
        generate_workstream_blurb_runner=blurb_runner,
        iter_ai_generated_sections=lambda **_kwargs: sections,
        relevant_item_deltas=lambda *_args: (),
    )

    assert constructed == ["primary"] * (3 if phase == "exec" else 2)
    assert exec_runner.call_count == (1 if origin == "provider" and phase == "exec" else 0)
    assert blurb_runner.call_count == (2 if phase == "exec" or origin == "provider" else 1)
    assert sum(error_type.__name__ in warning for warning in result.warnings) == 1
    assert "synthetic cost refusal" not in " ".join(result.warnings)


def test_missing_report_ai_deployment_warning_for_exec_summary_is_vertex_first() -> None:
    warning = report_ai._missing_report_ai_deployment_warning("exec summary")

    assert "VERTEX_EXEC_DEPLOYMENT, VERTEX_AI_DEPLOYMENT, or AZURE_OPENAI_DEPLOYMENT" in warning
    assert "configure one of the supported Vertex deployment aliases" in warning


def test_missing_report_ai_deployment_warning_for_section_is_vertex_first() -> None:
    warning = report_ai._missing_report_ai_deployment_warning("section networking")

    assert "VERTEX_AI_DEPLOYMENT or AZURE_OPENAI_DEPLOYMENT" in warning
    assert "configure one of the supported Vertex deployment aliases" in warning


@pytest.mark.parametrize("edition_type", (EditionType.DETAILED, EditionType.FOCUSED, EditionType.NARRATIVE))
def test_report_ai_uses_fallback_without_confirmed_exec_summary_facts(
    tmp_path, monkeypatch, edition_type: EditionType,
) -> None:
    monkeypatch.setattr(report_ai, "get_ai_mode", lambda: AIMode.ACTIVE)
    exec_runner = Mock(side_effect=AssertionError("unconfirmed corpus must not reach AI"))
    reality = SimpleNamespace(
        risks=lambda: (SimpleNamespace(truth_level=TruthLevel.RAW_OBSERVED, record=SimpleNamespace(linked_work_item_ids=(101,))),),
        decisions=lambda: (),
        assumptions=lambda: (),
        milestones=lambda: (),
        dependencies=lambda: (),
    )
    ai_context = SimpleNamespace(
        program_id="synthetic",
        programs_root=tmp_path,
        approved_signals=(),
        workstreams=(),
        rolling_summaries={},
        drift_patterns=(),
        dependency_cascades=(),
        people_directory=(),
        source_confidence_order=(),
        as_of=None,
        reality_assessments=None,
        program_reality=reality,
        carry_forward_prose=False,
    )
    bundle = SimpleNamespace(
        config=SimpleNamespace(ai=SimpleNamespace(
            budget_usd_per_run=1.0,
            temperature=0.2,
            exec_summary_deployment="primary",
            exec_summary_backup_deployment=None,
            blurb_deployment=None,
            blurb_backup_deployment=None,
            effective_budget_usd_per_feature=1.0,
        )),
        editorial_rules=None,
    )

    result = report_ai._synthesize_v2_ai_content(
        bundle=bundle,
        edition_name="synthetic_weekly",
        issue_number=1,
        started_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        edition_type=edition_type,
        items=(),
        evidence_by_item={},
        deltas=None,
        scorecards=(),
        scorecard_packets={},
        overrides_document=None,
        continuity_chapters=(),
        current_exec_summary_text="Unconfirmed narrative.",
        loaded_exec_summary_text="",
        current_workstream_blurbs={},
        visible_section_ids=set(),
        ai_program_context=None,
        ai_context=ai_context,
        create_ai_client=Mock(),
        draft_exec_summary_runner=exec_runner,
        generate_workstream_blurb_runner=Mock(),
        iter_ai_generated_sections=lambda **_kwargs: (),
        relevant_item_deltas=lambda *_args: (),
    )

    assert result.exec_summary_text == "No confirmed facts available for this summary period."
    exec_runner.assert_not_called()


def test_report_ai_passes_only_confirmed_items_to_exec_summary_runner(
    tmp_path, monkeypatch,
) -> None:
    monkeypatch.setattr(report_ai, "get_ai_mode", lambda: AIMode.ACTIVE)
    monkeypatch.setattr(report_ai, "_report_ai_budget_per_client", lambda _bundle: 1.0)
    monkeypatch.setattr(report_ai, "_exec_ai_context_lines", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(report_ai, "load_approved_evidence_by_lane", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(
        report_ai,
        "_run_report_ai_with_fallback",
        lambda **kwargs: kwargs["runner"](object()),
    )
    reality = SimpleNamespace(
        risks=lambda: (
            SimpleNamespace(
                truth_level=TruthLevel.RAW_OBSERVED,
                record=SimpleNamespace(linked_work_item_ids=(101,)),
            ),
            SimpleNamespace(
                truth_level=TruthLevel.HUMAN_CONFIRMED,
                record=SimpleNamespace(linked_work_item_ids=(102,)),
            ),
        ),
        decisions=lambda: (),
        assumptions=lambda: (),
        milestones=lambda: (),
        dependencies=lambda: (),
    )
    ai_context = SimpleNamespace(
        program_id="synthetic",
        programs_root=tmp_path,
        approved_signals=(),
        workstreams=(),
        rolling_summaries={},
        drift_patterns=(),
        dependency_cascades=(),
        people_directory=(),
        source_confidence_order=(),
        as_of=None,
        reality_assessments=None,
        program_reality=reality,
        carry_forward_prose=False,
    )
    bundle = SimpleNamespace(
        config=SimpleNamespace(ai=SimpleNamespace(
            budget_usd_per_run=1.0,
            temperature=0.2,
            exec_summary_deployment="primary",
            exec_summary_backup_deployment=None,
            blurb_deployment=None,
            blurb_backup_deployment=None,
            effective_budget_usd_per_feature=1.0,
        )),
        editorial_rules=None,
    )
    captured_ids: tuple[int, ...] = ()

    def exec_runner(**kwargs):
        nonlocal captured_ids
        captured_ids = tuple(item.id for item in kwargs["items"])
        return SimpleNamespace(
            text="Confirmed summary.",
            prompt_version="exec_summary_drafter.v1",
            cited_work_item_ids=(102,),
            ai_confidence=Confidence.HIGH,
        )

    result = report_ai._synthesize_v2_ai_content(
        bundle=bundle,
        edition_name="synthetic_weekly",
        issue_number=1,
        started_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        edition_type=EditionType.DETAILED,
        items=(SimpleNamespace(id=101), SimpleNamespace(id=102)),
        evidence_by_item={},
        deltas=None,
        scorecards=(),
        scorecard_packets={},
        overrides_document=None,
        continuity_chapters=(),
        current_exec_summary_text="",
        loaded_exec_summary_text="",
        current_workstream_blurbs={},
        visible_section_ids=set(),
        ai_program_context=None,
        ai_context=ai_context,
        create_ai_client=Mock(),
        draft_exec_summary_runner=exec_runner,
        generate_workstream_blurb_runner=Mock(),
        iter_ai_generated_sections=lambda **_kwargs: (),
        relevant_item_deltas=lambda *_args: (),
    )

    assert captured_ids == (102,)
    assert result.exec_summary_text == "Confirmed summary."


def test_load_report_signal_context_ignores_unrelated_action_loader_failures(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("VERTEX_FACT_SOR", raising=False)
    reports_root = tmp_path / "reports"
    reports_root.mkdir(parents=True)
    programs_root = tmp_path / "programs"
    program_root = programs_root / "demo"
    program_root.mkdir(parents=True)
    (program_root / "risk_register.yaml").write_text(
        'schema_version: "1.0"\n'
        'risks:\n'
        '  - id: risk-1\n'
        '    title: Synthetic delivery risk\n'
        '    description: Synthetic risk for this test.\n'
        '    probability: likely\n'
        '    impact: high\n'
        '    category: schedule\n'
        '    owner_alias: maintainer\n'
        '    status: open\n'
        '    identified_date: 2026-05-01\n'
        '    entity_refs: []\n',
        encoding="utf-8",
    )
    save_dependencies(
        "demo",
        (Dependency(
            id="dep-1", from_program_id="demo", from_workstream_id="source",
            from_item_id=None, from_milestone_id=None, to_program_id="other", to_workstream_id="target",
            to_item_id=None, to_milestone_id=None, dependency_type=DependencyType.BLOCKS,
            risk_if_broken="Synthetic dependency", mitigation=None, status=DependencyStatus.ACTIVE,
            owner_alias=None,
        ),),
        programs_root=programs_root,
    )
    baseline = ProgramReality.load(
        "demo", programs_root=programs_root, archive_root=tmp_path / "archive",
    )

    bundle = SimpleNamespace(config=SimpleNamespace(
        ado=SimpleNamespace(date_window_days=7), ai=SimpleNamespace(enabled=True),
        edition=SimpleNamespace(carry_forward_prose=False),
    ))
    resolved = SimpleNamespace(
        program=SimpleNamespace(id="demo"),
        edition=SimpleNamespace(workstream_filter=(), altitude="weekly"),
        workstreams=(),
        scorecards=(),
    )

    class _SignalStore:
        def read(self, *args, **kwargs):
            return ()

        def read_reviews(self, *args, **kwargs):
            return {}

    def _boom(*args, **kwargs):
        raise ConfigError("actions broken")

    monkeypatch.setattr(report_ai, "load_bundle_with_mode", lambda *args, **kwargs: SimpleNamespace(mode="v2"))
    monkeypatch.setattr(report_ai, "resolve_edition", lambda *args, **kwargs: resolved)
    monkeypatch.setattr(report_ai, "filter_workstreams", lambda workstreams, _: workstreams)
    monkeypatch.setattr(report_ai, "build_signal_store_for_program_id", lambda *args, **kwargs: _SignalStore())
    monkeypatch.setattr(report_ai, "load_program_knowledge", lambda *args, **kwargs: SimpleNamespace(people_directory=()))
    detect_cascades = Mock(return_value=())
    monkeypatch.setattr(report_ai, "detect_dependency_cascades", detect_cascades)
    monkeypatch.setattr(report_ai, "get_ai_mode", lambda: AIMode.ACTIVE)
    monkeypatch.setattr("src.commands.reality_context.estimate_tokens", lambda text: max(1, len(text) // 4))
    monkeypatch.setattr("src.core.action_tracker.load_actions", _boom)

    context = report_ai._load_report_signal_context(
        edition_name="demo_weekly",
        bundle=bundle,
        items=(),
        as_of=datetime(2026, 5, 31, tzinfo=timezone.utc),
        previous_snapshot=None,
        reports_root=reports_root,
        archive_root=tmp_path / "archive",
        item_trajectory_points=lambda *args, **kwargs: (),
    )

    assert context is not None
    assert context.program_id == "demo"
    assert context.dependency_cascades == ()
    assert context.program_reality is not None
    for family in ("risks", "decisions", "assumptions", "milestones", "dependencies"):
        current = [asdict(a.record) for a in getattr(context.program_reality, family)()]
        previous = [asdict(a.record) for a in getattr(baseline, family)()]
        for record in current + previous:
            record.pop("last_validated_at", None)
        assert current == previous
    assert [dependency.id for dependency in detect_cascades.call_args.kwargs["dependencies"]] == ["dep-1"]
    draft = report_ai._load_draft_ai_context(
        edition_name="demo_weekly", bundle=bundle, items=(),
        as_of=datetime(2026, 5, 31, tzinfo=timezone.utc), previous_snapshot=None,
        reports_root=reports_root, signal_context=context,
    )
    assert draft is not None
    assert draft.reality_assessments is not None
    assert draft.reality_assessments.family_totals == {"risk": 1, "dependency": 1}


@pytest.mark.parametrize(
    ("ai_enabled", "mode", "expects_summary"),
    [
        (False, AIMode.ACTIVE, False),
        (True, AIMode.DISABLED, False),
        (True, AIMode.ACTIVE, True),
        (True, AIMode.OBSERVE_ONLY, True),
    ],
)
def test_report_defers_ai_reality_summary_until_draft_context(
    monkeypatch, tmp_path: Path, ai_enabled: bool, mode: AIMode, expects_summary: bool,
) -> None:
    reports_root = tmp_path / "reports"
    archive_root = tmp_path / "archive"
    bundle = SimpleNamespace(config=SimpleNamespace(
        ado=SimpleNamespace(date_window_days=7),
        ai=SimpleNamespace(enabled=ai_enabled),
        edition=SimpleNamespace(carry_forward_prose=False),
    ))
    resolved = SimpleNamespace(
        program=SimpleNamespace(id="demo"),
        edition=SimpleNamespace(workstream_filter=(), altitude="weekly"),
        workstreams=(),
        scorecards=(),
    )
    store = Mock()
    store.read.return_value = ()
    store.read_reviews.return_value = {}
    risk = FactAssessment(
        record=SimpleNamespace(title="Synthetic disputed risk", status=None, probability=None, impact=None),
        fact_id="risk:synthetic",
        truth_level=TruthLevel.RAW_OBSERVED,
        disputed=True,
        stale=False,
        provisional_inputs=False,
        evidence=("synthetic-private-evidence",),
    )
    reality = SimpleNamespace(
        risks=lambda: (risk,), decisions=lambda: (), assumptions=lambda: (),
        milestones=lambda: (), dependencies=lambda: (),
    )
    reality_loader = Mock(return_value=reality)
    build_summary = Mock(wraps=report_ai.build_reality_assessment_summary)
    token_estimate = Mock(side_effect=lambda text: max(1, len(text) // 4))
    monkeypatch.setattr(report_ai, "load_bundle_with_mode", lambda *args, **kwargs: SimpleNamespace(mode="v2"))
    monkeypatch.setattr(report_ai, "resolve_edition", lambda *args, **kwargs: resolved)
    monkeypatch.setattr(report_ai, "filter_workstreams", lambda workstreams, _: workstreams)
    monkeypatch.setattr(report_ai, "build_signal_store_for_program_id", lambda *args, **kwargs: store)
    monkeypatch.setattr(report_ai, "load_program_knowledge", lambda *args, **kwargs: SimpleNamespace(people_directory=()))
    monkeypatch.setattr(report_ai.ProgramReality, "load", reality_loader)
    monkeypatch.setattr("src.commands.reality_context.estimate_tokens", token_estimate)
    monkeypatch.setattr(report_ai, "detect_dependency_cascades", lambda **kwargs: ())
    monkeypatch.setattr(report_ai, "build_reality_assessment_summary", build_summary)
    monkeypatch.setattr(report_ai, "_write_top3_candidates", lambda *args, **kwargs: None)
    monkeypatch.setattr(report_ai, "get_ai_mode", lambda: mode)

    as_of = datetime(2026, 5, 31, tzinfo=timezone.utc)
    context = report_ai._load_report_signal_context(
        edition_name="demo_weekly", bundle=bundle, items=(), as_of=as_of,
        previous_snapshot=None, reports_root=reports_root, archive_root=archive_root,
        item_trajectory_points=lambda *args, **kwargs: (),
    )
    assert context is not None
    assert context.approved_signals == ()
    assert context.dependency_cascades == ()
    build_summary.assert_not_called()

    draft_context = report_ai._load_draft_ai_context(
        edition_name="demo_weekly", bundle=bundle, items=(), as_of=as_of,
        previous_snapshot=None, reports_root=reports_root, signal_context=context,
    )
    if ai_enabled:
        assert draft_context is not None
        if expects_summary:
            assert draft_context.reality_assessments is not None
            assert draft_context.reality_assessments.family_totals == {"risk": 1}
            exec_lines = report_ai._exec_ai_context_lines(None, draft_context)
            section_lines = report_ai._section_ai_context_lines((), None, draft_context)
            assert not any(
                "Synthetic disputed risk" in line and "DISPUTED" in line
                for line in exec_lines
            )
            assert any(
                "Synthetic disputed risk" in line and "DISPUTED" in line
                for line in section_lines
            )
            for lines in (exec_lines, section_lines):
                assert not any("synthetic-private-evidence" in line for line in lines)
        else:
            assert draft_context.reality_assessments is None
    else:
        assert draft_context is None
    if expects_summary:
        assert build_summary.call_count == 2
        assert token_estimate.called
    else:
        build_summary.assert_not_called()
        token_estimate.assert_not_called()
    reality_loader.assert_called_once_with(
        "demo", programs_root=tmp_path / "programs", archive_root=archive_root,
        _omit_action_shim=True,
    )


@pytest.mark.parametrize("mode", [AIMode.ACTIVE, AIMode.OBSERVE_ONLY, AIMode.DISABLED])
@pytest.mark.parametrize("has_summary", [False, True])
def test_draft_context_preserves_injected_precomputed_reality_summary(
    monkeypatch, tmp_path: Path, mode: AIMode, has_summary: bool,
) -> None:
    summary = report_ai.RealityAssessmentSummary(empty=True) if has_summary else None
    signal_context = SimpleNamespace(
        program_id="demo", workstreams=(), approved_signals=(), drift_patterns=(),
        dependency_cascades=(), people_directory=(), source_confidence_order=(),
        as_of=None, reality_assessments=summary,
    )
    load_signal_context = Mock(return_value=signal_context)
    build_summary = Mock()
    monkeypatch.setattr(report_ai, "build_reality_assessment_summary", build_summary)
    monkeypatch.setattr(report_ai, "get_ai_mode", lambda: mode)

    draft = report_ai._load_draft_ai_context(
        edition_name="demo_weekly", bundle=SimpleNamespace(config=SimpleNamespace(ai=SimpleNamespace(enabled=True), edition=SimpleNamespace(carry_forward_prose=False))),
        items=(), as_of=datetime(2026, 5, 31, tzinfo=timezone.utc), previous_snapshot=None,
        reports_root=tmp_path / "reports", load_report_signal_context=load_signal_context,
    )

    assert draft is not None and draft.reality_assessments is summary
    load_signal_context.assert_called_once()
    build_summary.assert_not_called()


def test_signal_context_lines_use_signal_class_ranking_when_ai_context_available() -> None:
    now = datetime(2026, 5, 31, 12, 0, tzinfo=timezone.utc)
    recent_status = Signal(
        id="status",
        timestamp=datetime(2026, 5, 31, 11, 59, tzinfo=timezone.utc),
        source="workiq/email",
        program_id="demo",
        workstream_id="ws1",
        entity_refs=("WI:1",),
        text="Status update: rollout remains on track.",
        raw_ref="msg-status",
        confidence=Confidence.MEDIUM,
        metadata={"sender_alias": "owner"},
    )
    older_decision = Signal(
        id="decision",
        timestamp=datetime(2026, 5, 31, 11, 30, tzinfo=timezone.utc),
        source="workiq/email",
        program_id="demo",
        workstream_id="ws1",
        entity_refs=("WI:1",),
        text="Decision: leadership approved the rollout.",
        raw_ref="msg-decision",
        confidence=Confidence.MEDIUM,
        metadata={"sender_alias": "owner"},
    )

    lines = report_ai._signal_context_lines(
        (recent_status, older_decision),
        item_ids=set(),
        workstream_ids=(),
        limit=1,
        as_of=now,
        source_confidence_order=("workiq",),
    )

    assert lines == ("Approved signal 2026-05-31T11:30:00+00:00 [workiq/email]: Decision: leadership approved the rollout.",)


def test_feedback_context_lines_thread_workiq_email_feedback_with_subject_and_sender() -> None:
    lines = report_ai._feedback_context_lines(
        (
            Signal(
                id="feedback-1",
                timestamp=datetime(2026, 5, 31, 11, 59, tzinfo=timezone.utc),
                source="workiq/email",
                program_id="demo",
                workstream_id="ws1",
                entity_refs=("WI:1",),
                text="Please call out the blocker explicitly in next week's summary.",
                raw_ref="msg-feedback-1",
                confidence=Confidence.MEDIUM,
                metadata={"sender_alias": "gm", "subject": "Re: Leadership feedback digest"},
                thread_id="thread-feedback",
            ),
            Signal(
                id="feedback-2",
                timestamp=datetime(2026, 5, 30, 9, 0, tzinfo=timezone.utc),
                source="workiq/email",
                program_id="demo",
                workstream_id="ws1",
                entity_refs=("WI:1",),
                text="Can you confirm whether the fallback date moved?",
                raw_ref="msg-feedback-2",
                confidence=Confidence.MEDIUM,
                metadata={"sender_alias": "alex", "subject": "Re: Leadership feedback digest"},
                thread_id="thread-feedback",
            ),
        ),
        item_ids=set(),
        workstream_ids=(),
        limit=2,
        as_of=datetime(2026, 5, 31, 12, 0, tzinfo=timezone.utc),
        source_confidence_order=("workiq",),
    )

    assert lines == (
        "Approved feedback thread thread-feedback [subject=Re: Leadership feedback digest; latest_sender=gm]: "
        "2026-05-31 gm: Please call out the blocker explicitly in next week's summary. | "
        "2026-05-30 alex: Can you confirm whether the fallback date moved?",
    )


def test_feedback_context_excludes_preview_only_workiq_signals() -> None:
    signal = Signal(
        id="preview-feedback",
        timestamp=datetime(2026, 5, 31, 11, 59, tzinfo=timezone.utc),
        source="workiq/email",
        program_id="demo",
        workstream_id="ws1",
        entity_refs=("WI:1",),
        text="Provisional preview must not enter AI feedback context.",
        raw_ref="workiq:email:semantic:preview",
        confidence=Confidence.MEDIUM,
        metadata={
            "message_id": "semantic:preview",
            "native_message_id": "semantic:preview",
        },
        thread_id="semantic:thread",
    )

    assert report_ai._feedback_context_lines(
        (signal,),
        item_ids=set(),
        workstream_ids=(),
        limit=1,
    ) == ()


def test_exec_ai_context_lines_include_feedback_context_for_next_issue(tmp_path) -> None:
    ai_context = report_ai._DraftAIContext(
        program_id="demo",
        programs_root=tmp_path,
        workstreams=(),
        rolling_summaries={},
        approved_signals=(
            Signal(
                id="feedback-1",
                timestamp=datetime(2026, 5, 31, 11, 59, tzinfo=timezone.utc),
                source="workiq/email",
                program_id="demo",
                workstream_id="ws1",
                entity_refs=("WI:1",),
                text="Please acknowledge the blocker question in the next issue.",
                raw_ref="msg-feedback-1",
                confidence=Confidence.MEDIUM,
                metadata={"sender_alias": "gm", "subject": "Re: Leadership feedback digest"},
                thread_id="thread-feedback",
            ),
        ),
        drift_patterns=(),
        dependency_cascades=(),
        as_of=datetime(2026, 5, 31, 12, 0, tzinfo=timezone.utc),
    )

    lines = report_ai._exec_ai_context_lines(None, ai_context)

    assert any(line.startswith("Approved feedback thread thread-feedback") for line in lines)
    assert any("Please acknowledge the blocker question in the next issue." in line for line in lines)


def test_program_synthesis_exec_summary_context_lines_covers_three_categories(monkeypatch, tmp_path) -> None:
    # ADF-W2.9: supplements the exec summary's narrow WorkItem-delta view
    # with strategic risk / contradiction / critical-path milestone lines
    # already assembled by assemble_program_synthesis_request.
    from src.core.program_synthesis import ProgramSynthesisRequest, SynthesisInputItem

    request = ProgramSynthesisRequest(
        program_id="demo",
        as_of=datetime(2026, 5, 31, 12, 0, tzinfo=timezone.utc),
        items=(
            SynthesisInputItem(category="strategic_risk", item_id="risk-1", summary="Vendor delay risk.", severity="high"),
            SynthesisInputItem(category="contradiction", item_id="conf-1", summary="Milestone date disagreement."),
            SynthesisInputItem(category="critical_path_milestone", item_id="ms-1", summary="M1 code complete | status=at_risk"),
            SynthesisInputItem(category="kusto_slo_breach", item_id="slo-1", summary="Latency SLO breached."),
        ),
    )
    monkeypatch.setattr(
        "src.core.program_synthesis.assemble_program_synthesis_request",
        lambda program_id, **kwargs: request,
    )

    lines = report_ai._program_synthesis_exec_summary_context_lines("demo", tmp_path)

    assert any("Vendor delay risk." in line and "[high]" in line for line in lines)
    assert any("Milestone date disagreement." in line for line in lines)
    assert "Active milestone: M1 code complete | status=at_risk" in lines
    # kusto_slo_breach is deliberately not surfaced in this pass.
    assert not any("Latency SLO breached." in line for line in lines)


def test_program_synthesis_exec_summary_context_lines_caps_per_category(monkeypatch, tmp_path) -> None:
    from src.core.program_synthesis import ProgramSynthesisRequest, SynthesisInputItem

    request = ProgramSynthesisRequest(
        program_id="demo",
        as_of=datetime(2026, 5, 31, 12, 0, tzinfo=timezone.utc),
        items=tuple(
            SynthesisInputItem(category="strategic_risk", item_id=f"risk-{i}", summary=f"Risk {i}.")
            for i in range(10)
        ),
    )
    monkeypatch.setattr(
        "src.core.program_synthesis.assemble_program_synthesis_request",
        lambda program_id, **kwargs: request,
    )

    lines = report_ai._program_synthesis_exec_summary_context_lines("demo", tmp_path, limit=4)

    assert len(lines) == 4


def test_program_synthesis_exec_summary_context_lines_degrades_on_failure(monkeypatch, tmp_path) -> None:
    # Best-effort: a failure in the underlying accessor must never break
    # exec-summary generation, only degrade to no supplemental lines.
    def _raise(program_id, **kwargs):
        raise RuntimeError("fact store unavailable")

    monkeypatch.setattr("src.core.program_synthesis.assemble_program_synthesis_request", _raise)

    lines = report_ai._program_synthesis_exec_summary_context_lines("demo", tmp_path)

    assert lines == ()


@pytest.mark.parametrize("milestone_status", ("at_risk", "completed"))
def test_program_synthesis_blurb_context_lines_scopes_by_workstream(monkeypatch, milestone_status) -> None:
    # ADF-W2.9: workstream-scoped analog of the exec-summary enrichment --
    # a risk/milestone linked to a DIFFERENT workstream must not leak into
    # this section's blurb context.
    from src.core.models_v2 import RiskCategory, RiskEntry, RiskImpact, RiskProbability, RiskStatus
    from src.core.program_reality import ProgramReality, RealityConflict

    def _risk(risk_id: str, *, workstream_ids: tuple[str, ...]) -> RiskEntry:
        return RiskEntry(
            id=risk_id, program_id="demo", title=f"Risk {risk_id}", description="Something at risk.",
            probability=RiskProbability.LIKELY, impact=RiskImpact.HIGH, category=RiskCategory.EXTERNAL,
            owner_alias="alice", mitigation_plan=None, mitigation_due_date=None,
            linked_workstream_ids=workstream_ids, linked_work_item_ids=(), linked_milestone_ids=(),
            linked_claim_ids=(), linked_action_ids=(), status=RiskStatus.OPEN,
            identified_date=date(2026, 1, 1), identified_in_vertex_issue=None, last_reviewed_date=None, entity_refs=(),
        )

    matched_risk = SimpleNamespace(record=_risk("risk-in-scope", workstream_ids=("ws-deployment",)), fact_id="fact-risk-1")
    unmatched_risk = SimpleNamespace(record=_risk("risk-out-of-scope", workstream_ids=("ws-other",)), fact_id="fact-risk-2")

    matched_milestone = SimpleNamespace(
        record=SimpleNamespace(name="M1", status=milestone_status, target_date=None, linked_workstream_ids=("ws-deployment",)),
        fact_id="fact-1",
    )
    unmatched_milestone = SimpleNamespace(
        record=SimpleNamespace(name="M2", status="on_track", target_date=None, linked_workstream_ids=("ws-other",)),
        fact_id="fact-2",
    )
    matched_conflict = RealityConflict(
        conflict_id="conf-1", entity_refs=("WI:101",), family="icm_vs_evidence_risk", open=True, description="In-scope disagreement.",
    )
    unmatched_conflict = RealityConflict(
        conflict_id="conf-2", entity_refs=("WI:999",), family="icm_vs_evidence_risk", open=True, description="Out-of-scope disagreement.",
    )
    mock_reality = SimpleNamespace(
        risks=lambda: (matched_risk, unmatched_risk),
        milestones=lambda: (matched_milestone, unmatched_milestone),
        conflicts=lambda open_only=True: (matched_conflict, unmatched_conflict),
    )
    monkeypatch.setattr(ProgramReality, "load", lambda program_id, **kwargs: mock_reality)

    lines = report_ai._program_synthesis_blurb_context_lines(
        "demo", Path("unused"), workstream_ids=("ws-deployment",), item_ids={101},
    )

    assert any("risk-in-scope" in line or "Risk risk-in-scope" in line for line in lines)
    assert not any("risk-out-of-scope" in line for line in lines)
    assert f"Milestone: M1 | status={milestone_status}" in lines
    assert not any("M2" in line for line in lines)
    assert any("In-scope disagreement." in line for line in lines)
    assert not any("Out-of-scope disagreement." in line for line in lines)


def test_program_synthesis_blurb_context_lines_degrades_on_failure(tmp_path) -> None:
    programs_root = tmp_path / "programs"
    program_root = programs_root / "demo"
    program_root.mkdir(parents=True)
    (program_root / "program.yaml").write_text("[]\n", encoding="utf-8")

    lines = report_ai._program_synthesis_blurb_context_lines(
        "demo", programs_root, workstream_ids=("ws-1",), item_ids={101},
    )
    assert lines == ()


def test_program_synthesis_blurb_context_lines_empty_scope_short_circuits() -> None:
    # No workstream_ids AND no item_ids -- nothing could ever match, so skip
    # the accessor calls entirely rather than doing pointless work.
    lines = report_ai._program_synthesis_blurb_context_lines(
        "demo", Path("unused"), workstream_ids=(), item_ids=set(),
    )
    assert lines == ()


def test_build_workstream_source_footnote_renders_source_dates_and_dedups() -> None:
    bundle = WorkstreamEvidenceBundle(
        lane_id="ws1",
        ado_signals=(
            Signal(
                id="ado-1",
                timestamp=datetime(2026, 6, 18, 18, 0, tzinfo=timezone.utc),
                source="ado",
                program_id="demo",
                workstream_id="ws1",
                entity_refs=(),
                text="ADO status refreshed.",
                raw_ref="ado:1",
                confidence=Confidence.HIGH,
            ),
        ),
        kusto_metrics=(
            Signal(
                id="kusto-1",
                timestamp=datetime(2026, 6, 17, 18, 0, tzinfo=timezone.utc),
                source="kusto_kpi",
                program_id="demo",
                workstream_id="ws1",
                entity_refs=(),
                text="Error budget at 92%.",
                raw_ref="kusto:1",
                confidence=Confidence.HIGH,
            ),
        ),
        icm_blockers=(),
        ado_comments=(),
        m365_evidence=WorkstreamEvidence(
            lane_id="ws1",
            synthesized_at=datetime(2026, 6, 18, 9, 0, tzinfo=timezone.utc),
            risk_level=RiskLevel.MEDIUM,
            etas=(),
            blocking_items=(),
            owners=("owner@example.com",),
            source_refs=(
                SourceRef(
                    source_type="workiq_transcript",
                    description="Acme Weekly standup transcript",
                    source_date=date(2026, 6, 16),
                    author="Owner",
                ),
                SourceRef(
                    source_type="workiq_transcript",
                    description="Acme Weekly standup transcript",
                    source_date=date(2026, 6, 16),
                    author="Owner",
                ),
            ),
            raw_excerpts=(),
            confidence=0.88,
            narrative_summary="Blocked on validation.",
        ),
        freshness_by_source={
            "ado": datetime(2026, 6, 18, 18, 0, tzinfo=timezone.utc),
            "kusto": datetime(2026, 6, 17, 18, 0, tzinfo=timezone.utc),
            "m365": datetime(2026, 6, 18, 9, 0, tzinfo=timezone.utc),
        },
    )

    footnote = report_ai._build_workstream_source_footnote(
        bundle,
        bundle.m365_evidence.source_refs,
    )

    assert footnote == (
        "Signal sources: ADO tracking (2026-06-18); "
        "Acme Weekly standup transcript (2026-06-16); "
        "Kusto telemetry (2026-06-17)."
    )


def test_boost_evidence_confidence_from_corroboration_raises_transient_confidence() -> None:
    evidence = WorkstreamEvidence(
        lane_id="ws1",
        synthesized_at=datetime(2026, 6, 18, 9, 0, tzinfo=timezone.utc),
        risk_level=RiskLevel.MEDIUM,
        etas=(),
        blocking_items=("ADO:123456",),
        owners=("owner@example.com",),
        source_refs=(),
        raw_excerpts=("Blocked on burn-in completion.",),
        confidence=0.62,
        narrative_summary="Deployment remains blocked on burn-in sign-off.",
    )

    boosted, notes = report_ai._boost_evidence_confidence_from_corroboration(
        evidence,
        ado_signals=(),
        ado_comments=(
            Signal(
                id="ado/comment/1",
                timestamp=datetime(2026, 6, 18, 10, 0, tzinfo=timezone.utc),
                source="ado/comment",
                program_id="demo",
                workstream_id="ws1",
                entity_refs=(),
                text="Blocked until burn-in sign-off lands.",
                raw_ref="ado:comment:1",
                confidence=Confidence.HIGH,
            ),
        ),
        kusto_metrics=(
            Signal(
                id="kusto/1",
                timestamp=datetime(2026, 6, 18, 11, 0, tzinfo=timezone.utc),
                source="kusto",
                program_id="demo",
                workstream_id="ws1",
                entity_refs=(),
                text="Deployment blocked in burn-in queue this week.",
                raw_ref="kusto:1",
                confidence=Confidence.HIGH,
            ),
        ),
        icm_blockers=(),
    )

    assert boosted.confidence == 0.82
    assert notes == (
        "blocked agreement across m365, ado, kusto raised confidence to 0.82",
    )
