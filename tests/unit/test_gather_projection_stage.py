from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.commands.gather_pipeline.models import ProjectionStageInput
from src.commands.gather_pipeline.projection_stage import run_projection_stage
from src.core.models import RiskLevel, WorkItem
from src.core.models_v2 import ADOConfig, AIConfig, Program


def _demo_program(*, ai_enabled: bool = False) -> Program:
    return Program(
        schema_version="2.0",
        id="demo",
        name="Demo",
        ado=ADOConfig(
            organization="your-org",
            project="One",
            area_paths=("One\\Demo",),
            work_item_types=("Feature",),
            excluded_states=("Removed",),
            date_window_days=14,
            api_timeout_seconds=30,
        ),
        ai=AIConfig(enabled=True, budget_usd_per_run=1.0) if ai_enabled else None,
    )


def _demo_item(current_time: datetime) -> WorkItem:
    return WorkItem(
        id=101,
        type="Feature",
        title="Demo",
        state="Active",
        assigned_to="Owner",
        assigned_to_email="owner@example.com",
        area_path="One\\Demo",
        iteration_path="One\\Iteration",
        target_date=None,
        risk_level=RiskLevel.UNKNOWN,
        tags=["EXAMPLETAG1"],
        custom_fields={},
        fetched_at=current_time,
    )


def test_run_projection_stage_dry_run_skips_trajectory_writes(tmp_path: Path) -> None:
    current_time = datetime(2026, 6, 5, 12, 0, tzinfo=timezone.utc)
    trajectory_store = SimpleNamespace(
        append=lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("trajectory write during dry run")),
    )

    result = run_projection_stage(
        ProjectionStageInput(
            program=_demo_program(),
            program_id="demo",
            workstreams=(),
            items=(_demo_item(current_time),),
            signal_store=SimpleNamespace(),
            trajectory_store=trajectory_store,
            as_of=current_time,
            programs_root=tmp_path,
            include_dependency_scout=False,
            background_synthesis_runner=None,
            resolve_workstream_id=lambda area_path, workstreams: None,
            dry_run=True,
        )
    )

    assert result.trajectory_updates == 0
    assert result.dependency_proposals_refreshed == 0
    assert result.background_proposals == 0


def test_run_projection_stage_skips_dependency_refresh_when_disabled(monkeypatch, tmp_path: Path) -> None:
    current_time = datetime(2026, 6, 5, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(
        "src.commands.gather_pipeline.projection_stage.refresh_dependency_scout_state",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("dependency refresh called")),
    )

    result = run_projection_stage(
        ProjectionStageInput(
            program=_demo_program(),
            program_id="demo",
            workstreams=(),
            items=(_demo_item(current_time),),
            signal_store=SimpleNamespace(),
            trajectory_store=SimpleNamespace(append=lambda *args, **kwargs: False),
            as_of=current_time,
            programs_root=tmp_path,
            include_dependency_scout=False,
            background_synthesis_runner=None,
            resolve_workstream_id=lambda area_path, workstreams: None,
        )
    )

    assert result.dependency_proposals_refreshed == 0
    assert result.dependency_detail is None


def test_run_projection_stage_skips_synthesis_when_ai_disabled(monkeypatch, tmp_path: Path) -> None:
    current_time = datetime(2026, 6, 5, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(
        "src.commands.gather_pipeline.projection_stage.evaluate_background_synthesis_triggers",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("synthesis triggers evaluated")),
    )

    result = run_projection_stage(
        ProjectionStageInput(
            program=_demo_program(ai_enabled=False),
            program_id="demo",
            workstreams=(),
            items=(_demo_item(current_time),),
            signal_store=SimpleNamespace(),
            trajectory_store=SimpleNamespace(append=lambda *args, **kwargs: False),
            as_of=current_time,
            programs_root=tmp_path,
            include_dependency_scout=False,
            background_synthesis_runner=None,
            resolve_workstream_id=lambda area_path, workstreams: None,
        )
    )

    assert result.background_proposals == 0
    assert result.synthesis_detail is None


def test_run_projection_stage_uses_injected_synthesis_runner(monkeypatch, tmp_path: Path) -> None:
    current_time = datetime(2026, 6, 5, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(
        "src.commands.gather_pipeline.projection_stage.evaluate_background_synthesis_triggers",
        lambda *args, **kwargs: (
            SimpleNamespace(workstream_id="demo.slice", reasons=("low vitality",)),
        ),
    )
    calls: list[tuple[str, str]] = []

    def _runner(program_id: str, workstream_id: str, programs_root: Path, as_of: datetime) -> bool:
        calls.append((program_id, workstream_id))
        return True

    result = run_projection_stage(
        ProjectionStageInput(
            program=_demo_program(ai_enabled=True),
            program_id="demo",
            workstreams=(),
            items=(_demo_item(current_time),),
            signal_store=SimpleNamespace(),
            trajectory_store=SimpleNamespace(append=lambda *args, **kwargs: False),
            as_of=current_time,
            programs_root=tmp_path,
            include_dependency_scout=False,
            background_synthesis_runner=_runner,
            resolve_workstream_id=lambda area_path, workstreams: None,
        )
    )

    assert calls == [("demo", "demo.slice")]
    assert result.background_proposals == 1


@pytest.mark.parametrize("failure_point", ["settings", "report", "archive", "aggregates"])
def test_vitality_failure_preserves_leakage_and_returns_bounded_error(
    monkeypatch, tmp_path: Path, failure_point: str,
) -> None:
    from src.commands.gather_pipeline import projection_stage as stage
    from src.core.failure_taxonomy import FailureCategory
    from src.core.models_v2 import Workstream

    current_time = datetime(2026, 6, 5, 12, 0, tzinfo=timezone.utc)
    (tmp_path / "demo").mkdir()
    (tmp_path / "demo" / "program.yaml").write_text("schema_version: '2.0'\n", encoding="utf-8")
    workstreams = (Workstream(id="demo", name="Demo", area_paths=("One\\Demo",)),)

    def fail(*_args, **_kwargs):
        raise RuntimeError("private provider details")

    access = []

    class BrokenAggregates:
        scored_items = ()

        @property
        def workstream_aggregates(self):
            access.append("aggregates")
            fail()

    if failure_point == "settings":
        monkeypatch.setattr(stage, "vitality_settings_from_program", fail)
    else:
        def report(*args, **kwargs):
            access.append("report")
            if failure_point == "report":
                fail()
            return BrokenAggregates() if failure_point == "aggregates" else SimpleNamespace(
                scored_items=(), workstream_aggregates=(),
            )

        monkeypatch.setattr(
            stage, "generate_background_vitality_artifacts",
            report,
        )
        if failure_point == "archive":
            monkeypatch.setattr(stage, "load_recent_workstream_vitality_scores", fail)
    monkeypatch.setattr(stage, "load_item_trajectories", lambda *args, **kwargs: {})
    monkeypatch.setattr(stage, "detect_background_leakage", lambda *args, **kwargs: SimpleNamespace(
        signal_counts_by_item={101: 2}, leakage_counts_by_item={101: 2},
    ))
    monkeypatch.setattr(stage, "build_eta_slips_by_workstream", lambda *args, **kwargs: {"demo": 2})
    calls = []

    result = run_projection_stage(ProjectionStageInput(
        program=_demo_program(ai_enabled=True), program_id="demo", workstreams=workstreams,
        items=(_demo_item(current_time),), signal_store=SimpleNamespace(),
        trajectory_store=SimpleNamespace(append=lambda *args, **kwargs: False),
        as_of=current_time, programs_root=tmp_path, include_dependency_scout=False,
        background_synthesis_runner=lambda *args: calls.append(args) or True,
        resolve_workstream_id=lambda area_path, workstreams: "demo",
    ))

    assert result.background_proposals == 1
    assert len(calls) == 1
    assert result.vitality_error is not None
    assert result.vitality_error.source == "vitality"
    assert result.vitality_error.stage == "synthesis"
    assert result.vitality_error.failure_category is FailureCategory.UNKNOWN
    assert "private" not in result.vitality_error.message
    if failure_point == "aggregates":
        assert access == ["report", "aggregates"]


@pytest.mark.parametrize("failure_kind", ["exit", "broken_str"])
def test_vitality_exit_propagates_and_broken_exception_string_is_unknown(
    monkeypatch, tmp_path: Path, failure_kind: str,
) -> None:
    import typer

    from src.commands.gather_pipeline import projection_stage as stage
    from src.core.failure_taxonomy import FailureCategory
    from src.core.models_v2 import Workstream

    current_time = datetime(2026, 6, 5, 12, 0, tzinfo=timezone.utc)
    (tmp_path / "demo").mkdir()
    (tmp_path / "demo" / "program.yaml").write_text("schema_version: '2.0'\n", encoding="utf-8")
    workstreams = (Workstream(id="demo", name="Demo", area_paths=("One\\Demo",)),)

    class BrokenStringError(RuntimeError):
        def __str__(self) -> str:
            raise RuntimeError("cannot render exception")

    exception = typer.Exit(7) if failure_kind == "exit" else BrokenStringError()

    def fail(*_args, **_kwargs):
        raise exception

    monkeypatch.setattr(stage, "generate_background_vitality_artifacts", fail)
    monkeypatch.setattr(stage, "load_item_trajectories", lambda *args, **kwargs: {})
    monkeypatch.setattr(stage, "detect_background_leakage", lambda *args, **kwargs: SimpleNamespace(
        signal_counts_by_item={101: 2}, leakage_counts_by_item={101: 2},
    ))
    monkeypatch.setattr(stage, "build_eta_slips_by_workstream", lambda *args, **kwargs: {"demo": 2})
    calls = []
    stage_input = ProjectionStageInput(
        program=_demo_program(ai_enabled=True), program_id="demo", workstreams=workstreams,
        items=(_demo_item(current_time),), signal_store=SimpleNamespace(),
        trajectory_store=SimpleNamespace(append=lambda *args, **kwargs: False),
        as_of=current_time, programs_root=tmp_path, include_dependency_scout=False,
        background_synthesis_runner=lambda *args: calls.append(args) or True,
        resolve_workstream_id=lambda area_path, workstreams: "demo",
    )
    if failure_kind == "exit":
        with pytest.raises(typer.Exit) as caught:
            run_projection_stage(stage_input)
        assert caught.value is exception
        assert calls == []
    else:
        result = run_projection_stage(stage_input)
        assert result.vitality_error is not None
        assert result.vitality_error.failure_category is FailureCategory.UNKNOWN
        assert result.background_proposals == 1
        assert len(calls) == 1


def test_trajectory_failure_is_not_a_vitality_warning(tmp_path: Path) -> None:
    current_time = datetime(2026, 6, 5, 12, 0, tzinfo=timezone.utc)

    def fail(*_args):
        raise OSError("disk failure")

    with pytest.raises(OSError, match="disk failure"):
        run_projection_stage(ProjectionStageInput(
            program=_demo_program(ai_enabled=True), program_id="demo", workstreams=(),
            items=(_demo_item(current_time),), signal_store=SimpleNamespace(),
            trajectory_store=SimpleNamespace(append=fail), as_of=current_time, programs_root=tmp_path,
            include_dependency_scout=False, background_synthesis_runner=None,
            resolve_workstream_id=lambda area_path, workstreams: None,
        ))


def test_vitality_aggregate_reason_and_leakage_failure(monkeypatch, tmp_path: Path) -> None:
    from src.commands.gather_pipeline import projection_stage as stage
    from src.core.models_v2 import VitalityAggregate, Workstream

    current_time = datetime(2026, 6, 5, 12, 0, tzinfo=timezone.utc)
    (tmp_path / "demo").mkdir()
    (tmp_path / "demo" / "program.yaml").write_text("schema_version: '2.0'\n", encoding="utf-8")
    workstreams = (Workstream(id="demo", name="Demo", area_paths=("One\\Demo",)),)
    aggregate = VitalityAggregate(
        scope_id="demo", scope_type="workstream", total_items=1, fresh_items=0, avg_richness=0,
        total_leakage=0, workiq_signal_count=0, leakage_ratio=0, composite_score=20,
    )
    monkeypatch.setattr(stage, "generate_background_vitality_artifacts", lambda *args, **kwargs: SimpleNamespace(
        scored_items=(), workstream_aggregates=(aggregate,),
    ))
    monkeypatch.setattr(stage, "load_recent_workstream_vitality_scores", lambda *args, **kwargs: {})
    monkeypatch.setattr(stage, "has_sustained_low_vitality", lambda *args, **kwargs: True)
    assert stage.evaluate_background_vitality_reasons(
        "demo", workstreams=workstreams, as_of=current_time, programs_root=tmp_path,
    ) == {"demo": "vitality 20 stayed below 40"}
    monkeypatch.setattr(stage, "detect_background_leakage", lambda *args, **kwargs: SimpleNamespace(
        signal_counts_by_item={}, leakage_counts_by_item={},
    ))
    assert stage.evaluate_background_synthesis_triggers(
        "demo", program=_demo_program(), workstreams=workstreams, items=(_demo_item(current_time),),
        as_of=current_time, programs_root=tmp_path, resolve_workstream_id=lambda *_: "demo",
        trajectories_by_item={},
    )[0].reasons == ("vitality 20 stayed below 40",)

    def fail(*_args, **_kwargs):
        raise RuntimeError("leakage failure")

    monkeypatch.setattr(stage, "detect_background_leakage", fail)
    errors = []
    with pytest.raises(RuntimeError, match="leakage failure"):
        stage.evaluate_background_synthesis_triggers(
            "demo", program=_demo_program(), workstreams=workstreams, items=(_demo_item(current_time),),
            as_of=current_time, programs_root=tmp_path, resolve_workstream_id=lambda *_: "demo",
            trajectories_by_item={}, vitality_error_sink=errors,
        )
    assert errors == []
