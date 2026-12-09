"""QG Validation Matrix — validates that every implemented quality gate is:
1. Defined in the codebase (quality_gates.py or confirm.py)
2. Covered by unit tests
3. Classified as forceable or hard-block

This contract test prevents silent gate regressions: adding a gate
without test coverage, or changing its forceable classification
without updating this registry.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

from src.core.quality_gates.gate_registry import (
    CONTRACT_ONLY_GATE_REFERENCES,
    RUNTIME_GATE_REFERENCES,
)


REPO_ROOT = Path(__file__).resolve().parents[2]
SPEC_REFERENCE_SNAPSHOT = REPO_ROOT / "tests" / "contracts" / "spec_reference_snapshot.md"


def _read_quality_gates_source() -> str:
    """Concatenate all source under the quality_gates package.

    quality_gates was a single module; D-09 split it into a package, so gate
    definitions are spread across ``src/core/quality_gates/*.py``. Reading the
    whole package keeps this contract robust to further cluster peels.
    """
    package_dir = REPO_ROOT / "src/core/quality_gates"
    return "\n".join(sorted(p.read_text(encoding="utf-8") for p in package_dir.glob("*.py")))


def _read_confirm_source() -> str:
    """Concatenate confirm.py and its confirm_stages package.

    The confirm decomposition (D-25) moved some gate definitions (e.g. QG-CE1's
    calibration gate) out of confirm.py into ``src/commands/confirm_stages/*.py``,
    so the gate-scan must include that package too.
    """
    parts = [(REPO_ROOT / "src/commands/confirm.py").read_text(encoding="utf-8")]
    stages_dir = REPO_ROOT / "src/commands/confirm_stages"
    parts.extend(sorted(p.read_text(encoding="utf-8") for p in stages_dir.glob("*.py")))
    return "\n".join(parts)


# Compatibility views retain the contract test's tuple-based assertions while
# the production registry owns the IDs, descriptions and test anchors.
QG_REGISTRY = [
    (reference.id, reference.forceable, reference.test_anchor)
    for reference in RUNTIME_GATE_REFERENCES
]
CONTRACT_ONLY_QG_REGISTRY = [
    (reference.id, reference.forceable, reference.test_anchor)
    for reference in CONTRACT_ONLY_GATE_REFERENCES
]


def test_all_registered_qg_ids_exist_in_code() -> None:
    """Every runtime gate in the registry must be defined in quality_gates.py or confirm.py."""
    qg_source = _read_quality_gates_source()
    confirm_source = _read_confirm_source()
    combined = qg_source + "\n" + confirm_source

    missing: list[str] = []
    for gate_id, _, _ in QG_REGISTRY:
        if f'"{gate_id}"' not in combined:
            missing.append(gate_id)

    assert missing == [], (
        f"QG registry contains gates not found in code: {missing}"
    )


def test_all_qg_gates_in_code_are_registered() -> None:
    """Every QG gate defined in quality_gates.py must appear in the registry.
    Prevents adding gates without registering them here."""
    qg_source = _read_quality_gates_source()

    # Extract gate IDs from both positional and keyword-arg GateEvaluation calls:
    #   GateEvaluation("QG-N", ...)      — positional first arg
    #   GateEvaluation(gate_id="QG-N", ...)  — keyword arg
    positional = re.compile(r'GateEvaluation\(\s*"(QG-[^"]+)"')
    keyword = re.compile(r'gate_id\s*=\s*"(QG-[^"]+)"')
    code_gates = set(positional.findall(qg_source)) | set(keyword.findall(qg_source))

    registered_gates = {gate_id for gate_id, _, _ in QG_REGISTRY}

    unregistered = sorted(code_gates - registered_gates)
    assert unregistered == [], (
        f"QG gates in code but not in registry: {unregistered}"
    )


def test_all_registered_qg_gates_have_test_coverage() -> None:
    """Every runtime or contract-only gate in the registry must be tested in the test suite."""
    test_files = [
        REPO_ROOT / "tests/unit/test_quality_gates.py",
        REPO_ROOT / "tests/unit/test_quality_gate_editorial.py",
        REPO_ROOT / "tests/unit/test_commands_confirm.py",
        REPO_ROOT / "tests/unit/test_chart_quality_gates.py",
        REPO_ROOT / "tests/unit/test_persona_checker.py",
        REPO_ROOT / "tests/unit/test_qg26_external_dependency.py",
        REPO_ROOT / "tests/contracts/test_ws5b_ai_telemetry_contract.py",
        REPO_ROOT / "tests/contracts/test_ws1_kpi_degradation_gate_contract.py",
        REPO_ROOT / "tests/contracts/test_dm_ci_gate_contract_registry.py",
        REPO_ROOT / "tests/golden/test_ledger_projection.py",
        REPO_ROOT / "tests/golden/test_knowledge_context.py",
        REPO_ROOT / "tests/unit/test_quality_gates_workiq.py",
    ]
    test_sources = []
    for tf in test_files:
        if tf.exists():
            test_sources.append(tf.read_text(encoding="utf-8"))
    combined_tests = "\n".join(test_sources)

    untested: list[str] = []
    for gate_id, _, search_term in [*QG_REGISTRY, *CONTRACT_ONLY_QG_REGISTRY]:
        if search_term not in combined_tests:
            untested.append(gate_id)

    assert untested == [], (
        f"QG gates without test coverage: {untested}"
    )


def test_all_contract_only_qg_ids_are_listed_in_spec() -> None:
    """CI-only gates must appear in the public canonical technical specification."""
    spec_source = (REPO_ROOT / "specs" / "vertex-tech-spec.md").read_text(encoding="utf-8")
    reference_source = SPEC_REFERENCE_SNAPSHOT.read_text(encoding="utf-8")

    missing: list[str] = []
    for gate_id, _, _ in CONTRACT_ONLY_QG_REGISTRY:
        if gate_id not in reference_source:
            missing.append(gate_id)

    assert "spec_reference_snapshot.md#runtime-quality-gates" in spec_source
    assert missing == [], (
        f"Contract-only QG registry contains gates not found in generated spec reference: {missing}"
    )


def _gate_call_text(source: str, gate_id_pos: int) -> str:
    """
    Given the position of a gate_id string in source, find the enclosing
    GateEvaluation(...) call text using paren-depth tracking.
    Returns the full call text or '' if not found.
    """
    pre = source[:gate_id_pos]
    call_start = pre.rfind("GateEvaluation")
    if call_start == -1:
        return ""
    depth = 0
    started = False
    for i in range(call_start, len(source)):
        ch = source[i]
        if ch == "(":
            depth += 1
            started = True
        elif ch == ")":
            depth -= 1
            if started and depth == 0:
                return source[call_start : i + 1] if gate_id_pos <= i else ""
    return ""


def _literal_call_arg(call: ast.Call, name: str, position: int) -> object:
    for keyword in call.keywords:
        if keyword.arg == name:
            return ast.literal_eval(keyword.value)
    if position < len(call.args):
        return ast.literal_eval(call.args[position])
    raise LookupError(name)


def _runtime_failure_gate_registry(gate_ids: set[str]) -> dict[str, tuple[bool, int]]:
    registry: dict[str, set[tuple[bool, int]]] = {}
    package_dir = REPO_ROOT / "src/core/quality_gates"
    for path in package_dir.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if not isinstance(node.func, ast.Name) or node.func.id != "GateEvaluation":
                continue
            try:
                gate_id = _literal_call_arg(node, "gate_id", 0)
                passed = _literal_call_arg(node, "passed", 1)
                exit_code = _literal_call_arg(node, "exit_code", 3)
                forceable = _literal_call_arg(node, "forceable", 4)
            except (LookupError, ValueError):
                forceable = False
                try:
                    gate_id = _literal_call_arg(node, "gate_id", 0)
                    passed = _literal_call_arg(node, "passed", 1)
                    exit_code = _literal_call_arg(node, "exit_code", 3)
                except (LookupError, ValueError):
                    continue
            if gate_id in gate_ids and passed is False:
                registry.setdefault(str(gate_id), set()).add((bool(forceable), int(exit_code)))

    inconsistent = {gate_id: values for gate_id, values in registry.items() if len(values) != 1}
    assert inconsistent == {}, f"Inconsistent runtime gate contracts: {inconsistent}"
    return {gate_id: values.pop() for gate_id, values in registry.items()}


def _generated_gate_registry(gate_ids: set[str]) -> dict[str, tuple[bool, int]]:
    spec_source = SPEC_REFERENCE_SNAPSHOT.read_text(encoding="utf-8")
    section = re.search(
        r"^## Runtime Quality Gates\s*$\n(?P<body>.*?)(?=^## Contract-Only Quality Gates\b)",
        spec_source,
        flags=re.MULTILINE | re.DOTALL,
    )
    assert section is not None

    registry: dict[str, tuple[bool, int]] = {}
    for line in section.group("body").splitlines():
        if not line.startswith("| **"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        gate_id = cells[0].strip("*")
        if gate_id not in gate_ids:
            continue
        forceable = {"Yes": True, "No": False, "**No**": False}[cells[2]]
        registry[gate_id] = (forceable, int(cells[3]))
    return registry


def test_tech_spec_gate_table_matches_runtime_registry() -> None:
    gate_ids = {
        "QG-17",
        *(f"CG-{index:02d}" for index in range(1, 10)),
        "QG-23",
    }

    assert _generated_gate_registry(gate_ids) == _runtime_failure_gate_registry(gate_ids)


def test_gate_scan_ignores_ids_outside_gate_calls() -> None:
    source = 'GateEvaluation(gate_id="QG-20", forceable=True)\ngate_ids = ("QG-21",)'

    assert _gate_call_text(source, source.index('"QG-21"')) == ""


def test_forceable_classification_matches_code() -> None:
    """The forceable flag in the registry must match the code's forceable kwarg.
    Checks the GateEvaluation calls for each gate.  Uses paren-depth tracking
    to handle multi-line calls where message strings may contain ')' characters."""
    qg_source = _read_quality_gates_source()
    confirm_source = _read_confirm_source()
    combined_source = qg_source + "\n" + confirm_source

    code_forceable: dict[str, bool] = {}
    for gate_id in {gid for gid, _, _ in QG_REGISTRY}:
        escaped = re.escape(gate_id)
        pat = re.compile(rf'"{escaped}"')
        is_forceable = False
        for match in pat.finditer(combined_source):
            call_text = _gate_call_text(combined_source, match.start())
            if not call_text or "GateEvaluation" not in call_text:
                continue
            if "forceable=True" in call_text or "forceable=forceable" in call_text:
                is_forceable = True
        code_forceable[gate_id] = is_forceable

    mismatches: list[str] = []
    for gate_id, expected_forceable, _ in QG_REGISTRY:
        if gate_id not in code_forceable:
            continue  # Gate may be in confirm.py; skip
        code_is_forceable = code_forceable[gate_id]
        if code_is_forceable != expected_forceable:
            mismatches.append(
                f"{gate_id}: registry says forceable={expected_forceable}, "
                f"code says forceable={code_is_forceable}"
            )

    assert mismatches == [], (
        f"QG forceable classification mismatches: {mismatches}"
    )