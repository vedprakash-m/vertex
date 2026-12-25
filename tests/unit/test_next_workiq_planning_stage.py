from datetime import date, datetime, timezone

from src.commands.gather_pipeline.workiq_planning_stage import _build_workiq_query_plans
from src.core.m365_registry_store import M365RegistryArtifact
from src.core.models_v2 import ADOConfig, M365Config, Program, TeamsMeetingSeries, Workstream, WorkstreamSignalSources


def _program() -> Program:
    return Program(
        schema_version="3.0", id="acme", name="acme",
        ado=ADOConfig(organization="example", project="example", area_paths=(),
                      work_item_types=(), excluded_states=(), date_window_days=14),
        m365=M365Config(enabled=True),
    )


def test_authored_subjects_remain_separate_terms_but_invalid_series_is_not_read() -> None:
    workstream = Workstream(
        id="acme", name="acme",
        signal_sources=WorkstreamSignalSources(
            teams_meeting_series=(TeamsMeetingSeries(display_name="Synthetic"), TeamsMeetingSeries(
                display_name="Synthetic series", series_id="invalid/id")),
            email_subject_filters=("casey", "owner_one"),
        ),
    )
    plans = _build_workiq_query_plans(program=_program(), workstreams=(workstream,))
    series = next(plan for plan in plans if plan.query_name.startswith("meeting_series:"))
    assert series.native_id == "invalid/id"
    assert "invalid_identity" in series.query_name
    subject = next(plan for plan in plans if plan.query_name == "subject_filter:acme")
    assert subject.direct_terms == ("casey", "owner_one")
    assert '"casey" OR "owner_one"' in subject.question


def test_invalid_registry_series_keeps_safe_plan_identity_and_native_id_is_absent() -> None:
    today = date(2026, 12, 24)
    artifact = M365RegistryArtifact(
        artifact_id="artifact", artifact_type="meeting_series", inferred_workstream="acme",
        confidence=0.95, confidence_source="router", pm_confirmed=True,
        promoted_to_workstreams_yaml=False, first_seen=today, last_seen=today,
        display_name="Synthetic series", series_id="invalid/id",
    )
    workstream = Workstream(id="acme", name="acme")
    plans = _build_workiq_query_plans(program=_program(), workstreams=(workstream,),
                                      registry_artifacts=(artifact,),
                                      as_of=datetime(2026, 12, 24, tzinfo=timezone.utc))
    series = [plan for plan in plans if plan.query_name.startswith("meeting_series:")]
    assert len(series) == 1
    assert series[0].query_name == "meeting_series:acme:invalid_identity"
    assert series[0].native_id is None
