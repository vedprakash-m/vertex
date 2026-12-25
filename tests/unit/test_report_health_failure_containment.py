from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.commands import report_health
from src.commands.report_pipeline import assemble_stage
from src.core.exceptions import ConfigError, StateError
from src.core.models import AttributionTier, Confidence, DimensionRisk, EvidencePacket, RiskLevel
from src.core.pipeline import StageContext
from src.core.stages import render_stage
from tests.unit.test_report_deck_reality_consolidation import _risk_assessment


AS_OF = datetime(2026, 10, 24, tzinfo=timezone.utc)


def _dimension(risk: RiskLevel) -> DimensionRisk:
    return DimensionRisk(
        name="Delivery", risk=risk, summary="Synthetic dimension",
        evidence=EvidencePacket(
            work_item_id=1, revisions=(), comments=(), enrichments=(), confidence=Confidence.HIGH,
            tier=AttributionTier.TIER1, summary_for_reviewer="Synthetic evidence",
        ),
    )


@pytest.mark.parametrize("risk", [RiskLevel.LOW, RiskLevel.HIGH, RiskLevel.DONE])
@pytest.mark.parametrize("failure_stage", ["load", "risks", "injected"])
def test_failed_risk_access_never_returns_a_health_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, risk: RiskLevel, failure_stage: str,
) -> None:
    failure = ConfigError("Risk authority invalid; preserve state and repair configuration.")
    reality = Mock()
    reality.risks.side_effect = failure
    loader = Mock(side_effect=failure) if failure_stage == "load" else Mock(return_value=reality)
    monkeypatch.setattr(report_health.ProgramReality, "load", loader)
    with pytest.raises(ConfigError) as raised:
        report_health._build_health_summary(
            (_dimension(risk),), None, program_id="fixture", programs_root=tmp_path / "programs",
            archive_root=tmp_path / "archive", as_of=AS_OF, healthy_streak=5,
            reality=reality if failure_stage == "injected" else None,
        )
    assert raised.value is failure
    if failure_stage == "injected":
        loader.assert_not_called()
    else:
        loader.assert_called_once_with(
            "fixture", programs_root=tmp_path / "programs", archive_root=tmp_path / "archive",
        )
    assert not list(tmp_path.iterdir())


def test_successful_empty_risk_register_preserves_valid_low_health(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    reality = Mock()
    reality.risks.return_value = ()
    monkeypatch.setattr(report_health.ProgramReality, "load", Mock(return_value=reality))
    health = report_health._build_health_summary(
        (_dimension(RiskLevel.LOW),), None, program_id="fixture",
        programs_root=tmp_path / "programs", as_of=AS_OF, healthy_streak=5,
    )
    assert health.overall_risk is RiskLevel.LOW
    assert health.healthy_streak == 5
    reality.risks.assert_called_once_with()
    assert not list(tmp_path.iterdir())


def test_selected_empty_risk_result_does_not_reload_current_reality(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    loader = Mock(side_effect=AssertionError("Use the selected empty result"))
    monkeypatch.setattr(report_health.ProgramReality, "load", loader)
    health = report_health._build_health_summary(
        (_dimension(RiskLevel.LOW),), None, risks=(), use_selected_empty_risks=True,
        program_id="fixture", programs_root=tmp_path / "programs",
        archive_root=tmp_path / "archive", as_of=AS_OF, healthy_streak=5,
    )
    assert health.overall_risk is RiskLevel.LOW
    assert health.healthy_streak == 5
    assert health.risk_register_summary is None
    loader.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_explicit_known_risk_and_assessment_do_not_trigger_an_unrelated_reload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    loader = Mock(side_effect=AssertionError("Use the explicitly supplied risk assessment"))
    monkeypatch.setattr(report_health.ProgramReality, "load", loader)
    assessment = _risk_assessment()
    health = report_health._build_health_summary(
        (_dimension(RiskLevel.HIGH),), None, risks=(assessment.record,), risk_assessments=(assessment,),
        program_id="fixture", programs_root=tmp_path / "programs", as_of=AS_OF,
    )
    assert health.overall_risk is RiskLevel.HIGH
    assert health.risk_register_truth_level == assessment.truth_level.value
    assert health.risk_register_disputed is True
    loader.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_risk_render_fallback_keeps_its_existing_empty_reload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    assessment = _risk_assessment()
    loader = Mock(return_value=SimpleNamespace(risks=lambda: (assessment,)))
    monkeypatch.setattr(report_health.ProgramReality, "load", loader)
    legacy = Mock(return_value=())
    monkeypatch.setattr(render_stage, "_load_current_risks", legacy)
    calls = []

    def build_health(*args, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise ValueError("Synthetic render-shaping failure")
        return report_health._build_health_summary(*args, **kwargs)

    ctx = StageContext(
        programs_root=tmp_path / "programs", archive_root=tmp_path / "archive",
        data_as_of=AS_OF, risk_assessments=(),
        resolved_v2=SimpleNamespace(program=SimpleNamespace(id="fixture")),
    )
    health = render_stage._build_health_summary_with_risk_fallback(
        ctx, SimpleNamespace(build_health_summary=build_health), (_dimension(RiskLevel.LOW),), None,
        risks=(), use_selected_empty_risks=True, program_id="fixture",
        programs_root=tmp_path / "programs", archive_root=tmp_path / "archive", as_of=AS_OF,
    )
    assert health.risk_render_warning == render_stage._RISK_RENDER_WARNING
    assert health.risk_register_summary is not None
    assert not calls[1].get("use_selected_empty_risks", False)
    legacy.assert_called_once_with("fixture", programs_root=tmp_path / "programs", archive_root=tmp_path / "archive")
    loader.assert_called_once_with("fixture", programs_root=tmp_path / "programs", archive_root=tmp_path / "archive")


def test_fallback_risk_presentation_is_pinned_with_warning(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.commands.report_health import _draft_risk_presentation, _overlay_draft_risk_presentation

    assessment = _risk_assessment()
    monkeypatch.setattr(report_health.ProgramReality, "load", Mock(return_value=SimpleNamespace(risks=lambda: (assessment,))))
    monkeypatch.setattr(render_stage, "_load_current_risks", Mock(return_value=()))
    calls = []

    def build_health(*args, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise ValueError("Synthetic render-shaping failure")
        return report_health._build_health_summary(*args, **kwargs)

    ctx = StageContext(
        programs_root=tmp_path / "programs", data_as_of=AS_OF, risk_assessments=(),
        resolved_v2=SimpleNamespace(program=SimpleNamespace(id="fixture")),
    )
    health = render_stage._build_health_summary_with_risk_fallback(
        ctx, SimpleNamespace(build_health_summary=build_health), (_dimension(RiskLevel.LOW),), None,
        risks=(), use_selected_empty_risks=True, program_id="fixture", programs_root=tmp_path / "programs", as_of=AS_OF,
    )
    state = assemble_stage._to_jsonable(_draft_risk_presentation(health))
    assert state["risk_render_warning"] == render_stage._RISK_RENDER_WARNING
    assert state["risk_register_summary"] == health.risk_register_summary
    assert state["risk_register_truth_level"] == assessment.truth_level.value
    confirm_health = report_health._build_health_summary(
        (_dimension(RiskLevel.LOW),), None, use_selected_empty_risks=True,
        program_id="fixture", programs_root=tmp_path / "programs",
    )
    overlaid = _overlay_draft_risk_presentation(confirm_health, state)
    assert {key: getattr(overlaid, key) for key in state} == state
    assert overlaid.overall_risk == confirm_health.overall_risk == RiskLevel.LOW
    assert overlaid.verdict_risk == confirm_health.verdict_risk == RiskLevel.LOW
    assert overlaid.verdict_reason_codes == confirm_health.verdict_reason_codes
    assert _overlay_draft_risk_presentation(confirm_health, {}) is confirm_health
    assert _overlay_draft_risk_presentation(confirm_health, {"risk_register_summary": None}).risk_register_summary is None


@pytest.mark.parametrize(("field", "invalid"), [
    ("risk_register_summary", []), ("risk_register_truth_level", 1), ("risk_register_disputed", 1),
    ("risk_register_stale_evidence", "false"), ("risk_register_includes_unconfirmed_sources", {}),
    ("risk_render_warning", False),
])
def test_malformed_pinned_risk_field_warns_and_preserves_old_page(field: str, invalid: object) -> None:
    from src.commands.report_health import _draft_risk_presentation_warning, _overlay_draft_risk_presentation

    health = report_health._build_health_summary((_dimension(RiskLevel.LOW),), None, use_selected_empty_risks=True)
    state = {"risk_register_summary": "Pinned line", "risk_register_truth_level": "human_confirmed",
             "risk_register_disputed": True, "risk_register_stale_evidence": True,
             "risk_register_includes_unconfirmed_sources": True, "risk_render_warning": "Pinned warning"}
    state[field] = invalid
    assert _overlay_draft_risk_presentation(health, state) is health
    assert "malformed" in _draft_risk_presentation_warning(state).lower()
    assert _draft_risk_presentation_warning({}) is None


def test_unknown_truth_level_is_absent_without_discarding_pinned_line() -> None:
    from src.commands.report_health import _draft_risk_presentation_warning, _overlay_draft_risk_presentation

    health = report_health._build_health_summary((_dimension(RiskLevel.LOW),), None, use_selected_empty_risks=True)
    state = {"risk_register_summary": "Pinned line", "risk_register_truth_level": "unknown", "risk_register_disputed": True}
    assert _draft_risk_presentation_warning(state) is None
    overlaid = _overlay_draft_risk_presentation(health, state)
    assert overlaid.risk_register_summary == "Pinned line"
    assert overlaid.risk_register_truth_level is None
    assert overlaid.risk_register_disputed is True


def test_continuity_renders_escaped_warning_without_a_risk_line() -> None:
    from jinja2 import Environment, FileSystemLoader
    from src.core.jinja_filters import configure_jinja_environment

    root = Path(__file__).resolve().parents[2]
    environment = Environment(loader=FileSystemLoader(root / "templates"), autoescape=False)
    configure_jinja_environment(environment)
    health = report_health._build_health_summary((_dimension(RiskLevel.LOW),), None, use_selected_empty_risks=True)
    from dataclasses import replace
    health = replace(health, risk_render_warning="Warning <img onerror>")
    rendered = environment.get_template("partials/continuity_exec_summary.j2").render(
        health=health, report=SimpleNamespace(exec_summary_text=""), milestone_rows=(),
    )
    assert "Warning &lt;img onerror&gt;" in rendered
    assert "<img" not in rendered


@pytest.mark.parametrize("selected_empty", [False, True])
def test_legacy_risk_render_shaping_failure_still_propagates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, selected_empty: bool,
) -> None:
    failure = ValueError("Synthetic legacy render-shaping failure")
    legacy = Mock(side_effect=AssertionError("Legacy render failure must not activate fallback"))
    monkeypatch.setattr(render_stage, "_load_current_risks", legacy)
    ctx = StageContext(
        programs_root=tmp_path / "programs", archive_root=tmp_path / "archive",
        data_as_of=AS_OF, risk_assessments=None,
        resolved_v2=SimpleNamespace(program=SimpleNamespace(id="fixture")),
        risk_legacy_empty_selected=selected_empty,
    )
    support = SimpleNamespace(build_health_summary=Mock(side_effect=failure))

    with pytest.raises(ValueError) as raised:
        render_stage._build_health_summary_with_risk_fallback(
            ctx, support, (_dimension(RiskLevel.LOW),), None, risks=(),
            **({"use_selected_empty_risks": True} if selected_empty else {}),
            program_id="fixture", programs_root=tmp_path / "programs",
            archive_root=tmp_path / "archive", as_of=AS_OF,
        )

    assert raised.value is failure
    legacy.assert_not_called()


@pytest.mark.parametrize("error_type", [ConfigError, StateError, RuntimeError])
def test_render_health_does_not_replace_typed_risk_access_failure_with_legacy_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error_type: type[Exception],
) -> None:
    failure = error_type("Synthetic risk-access failure")
    monkeypatch.setattr(report_health.ProgramReality, "load", Mock(side_effect=failure))
    legacy = Mock(side_effect=AssertionError("Do not bypass failed risk authority"))
    monkeypatch.setattr(render_stage, "_load_current_risks", legacy)
    ctx = StageContext(
        programs_root=tmp_path / "programs", archive_root=tmp_path / "archive",
        data_as_of=AS_OF, risk_assessments=(),
        resolved_v2=SimpleNamespace(program=SimpleNamespace(id="fixture")),
    )
    support = SimpleNamespace(build_health_summary=report_health._build_health_summary)
    with pytest.raises(error_type) as raised:
        render_stage._build_health_summary_with_risk_fallback(
            ctx, support, (_dimension(RiskLevel.LOW),), None, program_id="fixture",
            programs_root=tmp_path / "programs", archive_root=tmp_path / "archive", as_of=AS_OF,
        )
    assert raised.value is failure
    legacy.assert_not_called()
    assert not list(tmp_path.iterdir())
