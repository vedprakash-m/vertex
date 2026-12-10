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


def test_protocol_is_unfrozen_public_template() -> None:
    protocol = _load_protocol()

    assert protocol["schema_version"] == "1"
    assert protocol["protocol_id"] == "v33-l15-t2-t3-measurement"
    assert protocol["frozen"] is False
    assert protocol["authority"] == "public_template_private_ratification"
    assert protocol["frozen_on"] is None
    assert protocol["live_run_performed"] is False
    assert protocol["owner_approval_implied"] is False
    assert protocol["private_ratification"]["status"] == "pending_owner"
    assert protocol["private_ratification"]["registry_path_template"]


def test_protocol_uses_continuous_cycle_one_measurement() -> None:
    protocol = _load_protocol()
    window = protocol["measurement_window"]
    baseline = protocol["manual_baseline"]
    instrumentation = protocol["instrumentation"]

    assert window == {
        "mode": "continuous_rolling",
        "rolling_days": None,
        "first_cycle": "first eligible cycle after private ratification",
        "cycle_cadence": "per eligible cycle",
        "timezone": "UTC",
    }
    assert protocol["study_design"]["assignment"] == (
        "continuous_per_program_cycle_against_manual_baseline"
    )
    assert "minimum_matched_cycles" not in window
    assert "alternating_or_stepped_wedge" not in protocol["study_design"]["assignment"]
    assert baseline["minimum_historical_records"] is None
    assert baseline["artifact_path_template"] == (
        "programs/<program_id>/governance/t2_t3_manual_baseline.yaml"
    )
    assert [item["slot_id"] for item in baseline["program_bindings"]] == [
        "program_1",
        "program_2",
        "program_3",
    ]
    for binding in baseline["program_bindings"]:
        assert binding["program_id"] is None
        assert binding["baseline_ref"] is None
        assert binding["approved"] is False
        assert binding["status"] == "unbound"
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


def test_protocol_leaves_effectiveness_thresholds_unratified() -> None:
    measures = _load_protocol()["measures"]

    assert measures["decision_latency"]["p50_seconds_ceiling"] is None
    assert measures["decision_latency"]["p90_seconds_ceiling"] is None
    assert measures["warning_lead_time"]["median_seconds_floor"] is None
    assert measures["warning_lead_time"]["p10_seconds_floor"] is None
    assert measures["overdue_commitments"]["rate_ceiling"] is None
    assert measures["overdue_commitments"]["critical_count_ceiling"] is None
    assert measures["verified_business_closure"]["rate_floor"] is None
    assert measures["false_escalations"]["rate_ceiling"] is None
    assert measures["corrections"]["post_send_rate_ceiling"] is None
    assert measures["corrections"]["critical_count_ceiling"] is None
    assert measures["rvx_goals"]["efficiency_95_lower_bound_strictly_above"] is None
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


def test_protocol_leaves_private_budget_values_unratified() -> None:
    budgets = _load_protocol()["budgets"]

    assert budgets["quality"] == {
        "telemetry_coverage_floor": None,
        "unsupported_material_released_claims_ceiling": None,
        "cross_surface_truth_conflicts_ceiling": None,
        "forbidden_effects_ceiling": None,
    }
    assert budgets["cost"] == {
        "usd_per_verified_artifact_ceiling": None,
        "usd_per_operating_cycle_ceiling": None,
        "usd_per_program_month_ceiling": None,
        "unattributed_cost_fraction_ceiling": None,
        "private_ratification_ref": (
            "governance/nfr-budgets.private.yaml via RELO-D14 / ADR-0020 Decision 20"
        ),
    }
    assert budgets["queue"] == {
        "open_exceptions_per_program_ceiling": None,
        "exception_p95_age_seconds_ceiling": None,
        "backlog_recovery_seconds_ceiling": None,
    }
    assert budgets["recovery"] == {
        "committed_authorization_execution_rpo_seconds_ceiling": None,
        "restore_rto_seconds_ceiling": None,
        "restore_parity_mismatches_ceiling": None,
    }


def test_protocol_reports_actual_producer_coverage() -> None:
    instrumentation = _load_protocol()["instrumentation"]
    producers = {
        row["metric"]: row
        for row in instrumentation["metric_producers"]
    }

    assert producers["decision_latency"]["status"] == "partial"
    assert producers["decision_latency"]["coverage"] == "five human-reviewed AI proposal types"
    for metric in (
        "warning_lead_time",
        "overdue_commitments",
        "verified_business_closure",
        "false_escalations",
        "corrections",
    ):
        assert producers[metric]["status"] == "unavailable"
        assert producers[metric]["producer"]
    assert producers["om1_hallucination_rate"]["status"] == "unavailable"
    assert producers["om2_duplicate_entities"]["status"] == "unavailable"
    assert producers["om4_audit_coverage"]["status"] == "conditional"
    assert producers["om5_operator_friction"]["status"] == "unavailable"


def test_protocol_has_no_publicly_ratified_numeric_slots() -> None:
    protocol = _load_protocol()
    numeric_exact_keys = {
        "minimum_denominator",
        "minimum_historical_records",
        "rolling_days",
        "confidence_level",
        "resamples",
        "seed",
    }

    def _walk(value: object, path: str = "") -> list[str]:
        failures: list[str] = []
        if isinstance(value, dict):
            for key, child in value.items():
                child_path = f"{path}.{key}" if path else str(key)
                if (
                    key in numeric_exact_keys
                    or key.endswith("_ceiling")
                    or key.endswith("_floor")
                ) and child is not None:
                    failures.append(child_path)
                failures.extend(_walk(child, child_path))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                failures.extend(_walk(child, f"{path}[{index}]"))
        return failures

    assert _walk(protocol) == []
