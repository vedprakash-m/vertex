from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from src.core import relo_w6


_REPO_ROOT = Path(__file__).resolve().parents[2]
_CANDIDATE_SHA = "a" * 40
_VALID_L12_REF = "specs/k13/L12-decision-CAP-v33-20261207-L12.md"
_ALL_T3_AND_AUTHORITY_PREDICATES = (
    "independent_labeling_available",
    "mandatory_vision_sources_available",
    "scheduled_identity_available",
    "autonomy_evidence_available",
    "fixed_targets_passed",
    "ratified_budgets_passed",
    "non_forceable_gates_passed",
    "mandatory_sources_no_waiver",
    "scheduled_recoverable_operation",
    "operators_proficient",
    "closed_loop_functions_certified",
    "quality_adjusted_human_impact_lcb_above_080",
)


def _valid_evidence(*, decision_ref: str = _VALID_L12_REF) -> dict[str, Any]:
    return {
        "engineering_passed": True,
        "safety_passed": True,
        "source_workflows_passed": True,
        "operator_workflows_passed": True,
        "independent_labeling_available": False,
        "mandatory_vision_sources_available": False,
        "scheduled_identity_available": False,
        "autonomy_evidence_available": False,
        "fixed_targets_passed": False,
        "ratified_budgets_passed": False,
        "non_forceable_gates_passed": False,
        "mandatory_sources_no_waiver": False,
        "scheduled_recoverable_operation": False,
        "operators_proficient": False,
        "closed_loop_functions_certified": False,
        "quality_adjusted_human_impact_lcb_above_080": False,
        "containment_survives": True,
        "hybrid_inventory_complete": False,
        "inflight_state_drained": False,
        "stores_dispositioned": False,
        "evidence_preserved": True,
        "product_vision_owner_decision_ref": decision_ref,
    }


def _acceptance_record(
    *,
    program_id: str = "acme",
    candidate_sha: str = _CANDIDATE_SHA,
    record_id: str = "acc-acme-001",
    owner_status: str = "approved",
    decision_ref: str = _VALID_L12_REF,
    evidence_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    owner: dict[str, Any]
    if owner_status == "approved":
        owner = {
            "status": "approved",
            "approved_by": "owner@example.test",
            "approved_at": "2026-12-08T00:00:00Z",
            "approval_ref": "PR-T2-001",
        }
    else:
        owner = {
            "status": owner_status,
            "approved_by": None,
            "approved_at": None,
            "approval_ref": None,
        }
    evidence = _valid_evidence(decision_ref=decision_ref)
    if evidence_overrides:
        evidence.update(evidence_overrides)
    return {
        "schema_version": relo_w6.SCHEMA_VERSION,
        "record_id": record_id,
        "program_id": program_id,
        "candidate_sha": candidate_sha,
        "requested_terminal_state": "ADVISORY_OPERATIONAL",
        "captured_at": "2026-12-08T00:00:00Z",
        "owner_disposition": owner,
        "artifacts": [],
        "profile_id": "synthetic-t2-profile",
        "evidence": evidence,
    }


def _collect_withheld(measurements: dict[str, Any]) -> list[str]:
    return [
        str(item)
        for key, value in measurements.items()
        if "withheld" in key and isinstance(value, list)
        for item in value
    ]


def _trusted_binding(record: dict[str, Any]) -> relo_w6.W6TerminalTrustedBinding:
    return relo_w6.W6TerminalTrustedBinding(
        program_id=record["program_id"],
        candidate_sha=record["candidate_sha"],
        acceptance_record_id=record["record_id"],
        acceptance_record_sha256=(
            relo_w6.w6_terminal_acceptance_record_sha256(record)
        ),
        packet_binding_sha256=relo_w6.w6_terminal_packet_binding_sha256(record),
        product_vision_owner_decision_ref=(
            record["evidence"]["product_vision_owner_decision_ref"]
        ),
    )


def test_packet_builder_and_verify_relo_cli_report_advisory_operational(tmp_path: Path) -> None:
    record = _acceptance_record()
    binding = _trusted_binding(record)
    packet = relo_w6.build_w6_terminal_evidence_packet(
        [record],
        trusted_binding=binding,
        requested_terminal_state="ADVISORY_OPERATIONAL",
    )

    verification = relo_w6.verify_w6_packet(
        packet,
        trusted_terminal_binding=binding,
    )
    assert verification.classification == "ADVISORY_OPERATIONAL"
    assert verification.measurements.get("product_vision_complete") is False

    packet_path = tmp_path / "advisory_packet.json"
    packet_path.write_text(json.dumps(packet), encoding="utf-8")

    proc = subprocess.run(
        [
            sys.executable,
            str(_REPO_ROOT / "scripts" / "verify_relo.py"),
            "--repo-root",
            str(_REPO_ROOT),
            "--spec",
            str(_REPO_ROOT / "specs" / "vertex-tech-spec.md"),
            "--terminal-state",
            "--w6-evidence",
            str(packet_path),
            "--w6-program",
            binding.program_id,
            "--w6-candidate-sha",
            binding.candidate_sha,
            "--w6-acceptance-record",
            binding.acceptance_record_id,
            "--w6-acceptance-record-sha256",
            binding.acceptance_record_sha256,
            "--w6-packet-binding-sha256",
            binding.packet_binding_sha256,
            "--w6-product-vision-ref",
            binding.product_vision_owner_decision_ref,
            "--json",
        ],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    payload = json.loads(proc.stdout)
    terminal = payload["w6_terminal_evidence"]
    assert terminal["terminal_state"] == "ADVISORY_OPERATIONAL"
    assert terminal["assessment"] == "ADVISORY_OPERATIONAL"


@pytest.mark.parametrize("bad_ref", ["x", "CAP-fake", "specs/k13/other-decision.md", ""])
def test_packet_builder_and_verifier_reject_fake_or_mismatched_l12_decision_ref(bad_ref: str) -> None:
    valid_record = _acceptance_record()
    binding = _trusted_binding(valid_record)
    bad_record = _acceptance_record(decision_ref=bad_ref)
    with pytest.raises(ValueError):
        relo_w6.build_w6_terminal_evidence_packet(
            [bad_record],
            trusted_binding=binding,
            requested_terminal_state="ADVISORY_OPERATIONAL",
        )

    valid_packet = relo_w6.build_w6_terminal_evidence_packet(
        [valid_record],
        trusted_binding=binding,
        requested_terminal_state="ADVISORY_OPERATIONAL",
    )
    tampered = copy.deepcopy(valid_packet)
    tampered["evidence"]["product_vision_owner_decision_ref"] = bad_ref
    tampered_result = relo_w6.verify_w6_packet(
        tampered,
        trusted_terminal_binding=binding,
    )
    assert tampered_result.classification != "ADVISORY_OPERATIONAL"


@pytest.mark.parametrize("owner_status", ["pending", "rejected"])
def test_packet_builder_and_verifier_reject_non_approved_owner_disposition(owner_status: str) -> None:
    record = _acceptance_record(owner_status=owner_status)
    valid_record = _acceptance_record()
    binding = _trusted_binding(valid_record)
    with pytest.raises(ValueError):
        relo_w6.build_w6_terminal_evidence_packet(
            [record],
            trusted_binding=binding,
            requested_terminal_state="ADVISORY_OPERATIONAL",
        )

    valid_packet = relo_w6.build_w6_terminal_evidence_packet(
        [valid_record],
        trusted_binding=binding,
        requested_terminal_state="ADVISORY_OPERATIONAL",
    )
    tampered = copy.deepcopy(valid_packet)
    tampered["owner_disposition"] = {
        "status": owner_status,
        "approved_by": None,
        "approved_at": None,
        "approval_ref": None,
    }
    tampered_result = relo_w6.verify_w6_packet(
        tampered,
        trusted_terminal_binding=binding,
    )
    assert tampered_result.classification != "ADVISORY_OPERATIONAL"


@pytest.mark.parametrize(
    ("field", "tampered_value"),
    [
        ("program_id", "other_program"),
        ("candidate_sha", "b" * 40),
        ("acceptance_record_id", "acc-tampered-999"),
        ("packet_id", f"acc-tampered-999:{'a' * 40}"),
    ],
)
def test_verifier_rejects_tampered_program_candidate_or_record_binding(
    field: str,
    tampered_value: str,
) -> None:
    record = _acceptance_record()
    binding = _trusted_binding(record)
    valid_packet = relo_w6.build_w6_terminal_evidence_packet(
        [record],
        trusted_binding=binding,
        requested_terminal_state="ADVISORY_OPERATIONAL",
    )
    tampered = copy.deepcopy(valid_packet)
    tampered[field] = tampered_value

    result = relo_w6.verify_w6_packet(
        tampered,
        trusted_terminal_binding=binding,
    )
    assert result.classification != "ADVISORY_OPERATIONAL"
    terminal = relo_w6.terminal_state_from_evidence(
        tampered,
        trusted_binding=binding,
    )
    assert terminal["terminal_state"] != "ADVISORY_OPERATIONAL"


def test_advisory_operational_lists_all_withheld_metrics_and_capabilities() -> None:
    record = _acceptance_record()
    binding = _trusted_binding(record)
    packet = relo_w6.build_w6_terminal_evidence_packet(
        [record],
        trusted_binding=binding,
        requested_terminal_state="ADVISORY_OPERATIONAL",
    )
    result = relo_w6.verify_w6_packet(
        packet,
        trusted_terminal_binding=binding,
    )
    assert result.classification == "ADVISORY_OPERATIONAL"
    withheld = _collect_withheld(result.measurements)
    for predicate in _ALL_T3_AND_AUTHORITY_PREDICATES:
        assert predicate in withheld, f"PR-L10 requires listing withheld predicate {predicate!r}"

    partial_record = _acceptance_record(
        evidence_overrides={"fixed_targets_passed": True},
    )
    partial_binding = _trusted_binding(partial_record)
    partial_packet = relo_w6.build_w6_terminal_evidence_packet(
        [partial_record],
        trusted_binding=partial_binding,
        requested_terminal_state="ADVISORY_OPERATIONAL",
    )
    partial_result = relo_w6.verify_w6_packet(
        partial_packet,
        trusted_terminal_binding=partial_binding,
    )
    partial_withheld = _collect_withheld(partial_result.measurements)
    assert "fixed_targets_passed" not in partial_withheld
    assert "ratified_budgets_passed" in partial_withheld
