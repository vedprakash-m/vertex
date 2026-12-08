from __future__ import annotations

from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
PRD_PATH = REPO_ROOT / "specs" / "vertex-prd.md"
CLI_SNAPSHOT_PATH = REPO_ROOT / "tests" / "contracts" / "cli_reference_snapshot.md"

_BOUND_RELO_GATES: dict[str, tuple[tuple[str, str], ...]] = {
    "RELO-QG-02": (
        ("src/core/context_compiler.py", "DeterministicContextCompiler"),
        ("tests/unit/test_context_compiler.py", "hard_excluded"),
    ),
    "RELO-QG-05": (
        ("src/commands/confirm_stages/claim_resolution.py", "claim"),
        ("tests/unit/test_confirm_claim_resolution.py", "claim"),
    ),
    "RELO-QG-06": (
        ("src/commands/report_email.py", "_build_preview_eml_bytes"),
        ("tests/contracts/test_relo_output_release.py", "blocked_draft"),
    ),
    "RELO-QG-07": (
        ("src/ai/cost_guard.py", "reserve_call"),
        ("tests/unit/test_ai_cost_guard.py", "reserve"),
    ),
    "RELO-QG-14": (
        ("pyproject.toml", "perf"),
        ("tests/unit/test_relo_w6_qualification.py", "ratified_budgets"),
    ),
    "RELO-QG-18": (
        ("tests/contracts/test_relo_authority_matrix.py", "authority"),
    ),
}
_E4_ROW_PROOFS: dict[str, tuple[str, str]] = {
    "PRD-G09": ("test_e4_remediation_gate_contract.py", "test_every_remediation_gate"),
    "PRD-G14": ("test_e4_remediation_gate_contract.py", "test_unimplemented_alert_delivery"),
    "PRD-G21": ("test_e4_config_contracts.py", "test_signal_auto_approval_floor"),
    "TSA-G33": ("test_e4_config_contracts.py", "test_uil_ado_is_not_an_orphan"),
    "TSB-G40": ("test_e4_config_contracts.py", "test_context_snapshot_accepts_programs_root"),
    "TSC-G05": ("test_e4_exit_contracts.py", "test_report_runtime_errors_are_blocks"),
    "TSC-G09": ("test_e4_config_contracts.py", "test_gather_backend_is_not_an_operator"),
    "TSC-G10": ("test_e4_config_contracts.py", "test_nudge_legacy_hygiene_keys"),
    "TSC-G11": ("test_e4_config_contracts.py", "test_nudge_full_hygiene_defaults"),
    "TSC-G12": ("test_e4_config_contracts.py", "test_kusto_knowledge_queries_preserve"),
    "TSD-G19": ("test_e4_exit_contracts.py", "test_previous_snapshot_walks_back"),
    "UX-G20": ("test_e4_exit_contracts.py", "test_doctor_context_uses_canonical_exit"),
    "TSC-G15": ("test_e4_config_contracts.py", "test_kusto_empty_row_fallback"),
    "TSC-G21": ("test_e4_config_contracts.py", "test_ado_field_mapping_uses_program_ttl"),
    "TSC-G22": ("test_e4_config_contracts.py", "test_vertex_charts_environment_flag"),
    "TSC-G24": ("test_e4_config_contracts.py", "test_config_loader_uses_shared"),
    "TSC-G26": ("test_e4_config_contracts.py", "test_template_contract_rejects_unknown_family"),
    "TSC-G28": ("test_e4_config_contracts.py", "test_verify_activation_defaults"),
}


def _prd_row(identifier: str) -> str:
    prefix = (
        f"| {identifier} "
        if identifier.startswith("RELO-QG-")
        else f"| {identifier} |"
    )
    rows = [
        line
        for line in PRD_PATH.read_text(encoding="utf-8").splitlines()
        if line.startswith(prefix)
    ]
    assert len(rows) == 1, f"Expected exactly one PRD row for {identifier}, found {len(rows)}"
    return rows[0]


@pytest.mark.parametrize("gate_number", range(1, 25))
def test_every_remediation_gate_is_bound_or_explicitly_planned(gate_number: int) -> None:
    gate_id = f"RELO-QG-{gate_number:02d}"
    row = _prd_row(gate_id)
    bound = _BOUND_RELO_GATES.get(gate_id)
    if bound is not None:
        for relative_path, marker in bound:
            content = (REPO_ROOT / relative_path).read_text(encoding="utf-8")
            assert marker in content, f"{gate_id} proof marker {marker!r} missing from {relative_path}"
        return
    assert "(open:" in row, f"{gate_id} is neither bound to code/tests nor marked open"


@pytest.mark.parametrize("invariant_number", range(1, 30))
def test_every_relo_invariant_has_proof_or_planned_full_form(invariant_number: int) -> None:
    invariant_id = f"INV-RELO-{invariant_number}"
    row = _prd_row(invariant_id)

    assert "tests/" in row or "open:" in row, (
        f"{invariant_id} lacks a test binding or explicit planned full form"
    )


def test_unimplemented_alert_delivery_command_is_not_advertised() -> None:
    snapshot = CLI_SNAPSHOT_PATH.read_text(encoding="utf-8")

    assert "alerts deliver" not in snapshot


@pytest.mark.parametrize(("gap_id", "proof"), sorted(_E4_ROW_PROOFS.items()))
def test_every_e4_gap_row_has_a_behavioral_proof(
    gap_id: str,
    proof: tuple[str, str],
) -> None:
    file_name, marker = proof
    matches = list(REPO_ROOT.rglob(file_name))

    assert len(matches) == 1, f"{gap_id} proof file {file_name!r} is missing or ambiguous"
    assert marker in matches[0].read_text(encoding="utf-8"), (
        f"{gap_id} proof marker {marker!r} is missing"
    )
