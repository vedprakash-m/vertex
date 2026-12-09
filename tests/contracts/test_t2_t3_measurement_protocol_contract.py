"""Freeze contract for the T2/T3 pre-registered measurement protocol."""

from __future__ import annotations

from pathlib import Path

import yaml


REPO_ROOT = Path(__file__).resolve().parents[2]
PROTOCOL_PATH = REPO_ROOT / "governance" / "t2-t3-measurement-protocol.yaml"


def _load_protocol() -> dict[str, object]:
    document = yaml.safe_load(PROTOCOL_PATH.read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return document


def test_protocol_is_frozen_preregistration_only() -> None:
    protocol = _load_protocol()

    assert protocol["schema_version"] == "1"
    assert protocol["protocol_id"] == "v33-l15-t2-t3-measurement"
    assert protocol["frozen"] is True
    assert protocol["authority"] == "preregistration_only"
    assert protocol["live_run_performed"] is False
    assert protocol["owner_approval_implied"] is False


def test_protocol_preserves_l11_cycle_evidence_and_human_study_floor() -> None:
    protocol = _load_protocol()
    window = protocol["measurement_window"]
    baseline = protocol["manual_baseline"]
    instrumentation = protocol["instrumentation"]

    assert window == {
        "rolling_days": 49,
        "minimum_matched_cycles": 8,
        "cycle_cadence": "weekly",
        "timezone": "UTC",
    }
    assert baseline["minimum_historical_records"] == 5
    assert baseline["artifact_path_template"] == (
        "programs/<program_id>/governance/t2_t3_manual_baseline.yaml"
    )
    assert set(baseline["required_fields"]) == {
        "baseline_id",
        "program_id",
        "program",
        "cycle_id",
        "workflow_type",
        "scope",
        "complexity",
        "observed_at",
        "quality_adjusted_active_seconds",
        "frequency_weight",
        "status",
        "evidence_refs",
    }
    assert {
        "value.workflow_started.v1",
        "value.workflow_completed.v1",
        "value.manual_step_attested.v1",
        "value.review_edit_recorded.v1",
        "proposal_audit.jsonl",
        "decision.outcome_recorded.v1",
        "action.closed.v1",
        "tier_decisions.jsonl",
        "build_outcome_cycle_record",
    } <= set(instrumentation["required_sources"])


def test_protocol_freezes_effectiveness_thresholds() -> None:
    measures = _load_protocol()["measures"]

    assert measures["decision_latency"]["p50_seconds_ceiling"] == 600
    assert measures["decision_latency"]["p90_seconds_ceiling"] == 1800
    assert measures["warning_lead_time"]["median_seconds_floor"] == 172800
    assert measures["warning_lead_time"]["p10_seconds_floor"] == 86400
    assert measures["overdue_commitments"]["rate_ceiling"] == 0.05
    assert measures["overdue_commitments"]["critical_count_ceiling"] == 0
    assert measures["verified_business_closure"]["rate_floor"] == 0.95
    assert measures["false_escalations"]["rate_ceiling"] == 0.05
    assert measures["corrections"]["post_send_rate_ceiling"] == 0.02
    assert measures["corrections"]["critical_count_ceiling"] == 0
    assert measures["rvx_goals"]["efficiency_95_lower_bound_strictly_above"] == 0.80
    assert measures["rvx_goals"]["t2_requires"] == [
        "RVX-GOAL-ACCURATE",
        "RVX-GOAL-ROBUST",
        "RVX-G1",
        "RVX-G2",
        "RVX-G3",
        "RVX-G4",
        "RVX-G5",
        "RVX-G7",
    ]
    assert measures["rvx_goals"]["t3_requires"] == [
        "RVX-GOAL-EFFICIENT",
        "RVX-GOAL-EFFECTIVE",
        "RVX-GOAL-ACCURATE",
        "RVX-GOAL-ROBUST",
        "RVX-G1",
        "RVX-G2",
        "RVX-G3",
        "RVX-G4",
        "RVX-G5",
        "RVX-G6",
        "RVX-G7",
        "RVX-G8",
    ]


def test_protocol_freezes_quality_cost_queue_and_recovery_budgets() -> None:
    budgets = _load_protocol()["budgets"]

    assert budgets["quality"] == {
        "telemetry_coverage_floor": 0.99,
        "unsupported_material_released_claims_ceiling": 0,
        "cross_surface_truth_conflicts_ceiling": 0,
        "forbidden_effects_ceiling": 0,
    }
    assert budgets["cost"] == {
        "usd_per_verified_artifact_ceiling": 5.0,
        "usd_per_operating_cycle_ceiling": 25.0,
        "usd_per_program_month_ceiling": 100.0,
        "unattributed_cost_fraction_ceiling": 0.01,
    }
    assert budgets["queue"] == {
        "open_exceptions_per_program_ceiling": 10,
        "exception_p95_age_seconds_ceiling": 259200,
        "backlog_recovery_seconds_ceiling": 14400,
    }
    assert budgets["recovery"] == {
        "committed_authorization_execution_rpo_seconds_ceiling": 0,
        "restore_rto_seconds_ceiling": 3600,
        "restore_parity_mismatches_ceiling": 0,
    }
