from __future__ import annotations

import json
from pathlib import Path

from scripts.derive_l2_traceability import derive


def _write_synthetic_prd(path: Path) -> None:
    fr_rows = "\n".join(
        f"| RVX-FR-{index:02d} | T{index:02d} | G{((index - 1) % 8) + 1} |"
        for index in range(1, 21)
    )
    scenario_rows = "\n".join(
        f"| RVX-T{index:02d} | Synthetic assertion {index:02d} |"
        for index in range(1, 45)
    )
    path.write_text(
        "**Version:** 1.0\n\n"
        "## 19.4 Launch acceptance\n\n"
        "**Traceability.**\n\n"
        "| Requirement | Acceptance scenarios | Gates |\n"
        "|---|---|---|\n"
        f"{fr_rows}\n\n"
        "**Acceptance scenarios.**\n\n"
        "| ID | Scenario and required assertion |\n"
        "|---|---|\n"
        f"{scenario_rows}\n",
        encoding="utf-8",
    )


def test_synthetic_traceability_counts_coverage_and_results_separately(tmp_path: Path) -> None:
    prd = tmp_path / "vertex-prd.md"
    _write_synthetic_prd(prd)
    evidence = tmp_path / "evidence.json"
    evidence.write_text(
        json.dumps(
            {
                "RVX-T01": {"status": "passed", "evidence": "tests/unit/test_l2_traceability.py"},
                "RVX-T02": {"status": "failed", "evidence": "tests/unit/test_l2_traceability.py"},
            }
        ),
        encoding="utf-8",
    )

    result = derive(prd, evidence_records=evidence)

    assert result["coverage"]["requirements"] == {"total": 20, "mapped": 20}
    assert result["coverage"]["scenarios"] == {"total": 44, "mapped": 2}
    assert result["results"]["passed"] == 1
    assert result["results"]["failed"] == 1
    assert result["results"]["missing"] == 42
    assert len(result["requirements"]) == 20
    assert len(result["scenarios"]) == 44


def test_real_prd_19_4_matrix_contains_20_requirements_and_44_scenarios() -> None:
    prd = Path(__file__).resolve().parents[2] / "specs" / "vertex-prd.md"
    result = derive(prd)

    assert result["coverage"]["requirements"]["total"] == 20
    assert result["coverage"]["scenarios"]["total"] == 44


def test_text_only_scenario_mention_is_not_coverage(tmp_path: Path) -> None:
    prd = tmp_path / "vertex-prd.md"
    _write_synthetic_prd(prd)
    tests_root = tmp_path / "tests"
    tests_root.mkdir()
    (tests_root / "test_docs.py").write_text(
        "# RVX-T01 appears only in documentation text.\n",
        encoding="utf-8",
    )

    result = derive(prd, repo_root=tmp_path)

    scenario = next(row for row in result["scenarios"] if row["id"] == "RVX-T01")
    assert scenario["coverage"] is False


def test_structured_scenario_marker_is_coverage(tmp_path: Path) -> None:
    prd = tmp_path / "vertex-prd.md"
    _write_synthetic_prd(prd)
    tests_root = tmp_path / "tests"
    tests_root.mkdir()
    (tests_root / "test_marker.py").write_text(
        'import pytest\n\n@pytest.mark.rvx_scenario("RVX-T01")\ndef test_t01():\n    assert True\n',
        encoding="utf-8",
    )

    result = derive(prd, repo_root=tmp_path)

    scenario = next(row for row in result["scenarios"] if row["id"] == "RVX-T01")
    assert scenario["coverage"] is True
    assert "tests/test_marker.py" in scenario["mappings"][0]


def test_passed_evidence_requires_pointer(tmp_path: Path) -> None:
    prd = tmp_path / "vertex-prd.md"
    _write_synthetic_prd(prd)
    evidence = tmp_path / "evidence.json"
    evidence.write_text(
        json.dumps({"RVX-T01": {"status": "passed"}}),
        encoding="utf-8",
    )

    try:
        derive(prd, repo_root=tmp_path, evidence_records=evidence)
    except ValueError as exc:
        assert "evidence pointer" in str(exc)
    else:
        raise AssertionError("passed evidence without a pointer was accepted")


def test_launch_manifest_has_one_row_per_requirement(tmp_path: Path) -> None:
    prd = tmp_path / "vertex-prd.md"
    _write_synthetic_prd(prd)

    from scripts.derive_l2_traceability import derive_launch_manifest

    manifest = derive_launch_manifest(prd, repo_root=tmp_path)

    assert manifest["schema_version"] == "1"
    assert len(manifest["rows"]) == 20
    assert all(row["authority"] and row["snapshot_binding"] for row in manifest["rows"])


def test_en_dash_range_expands_scenarios() -> None:
    from scripts.derive_l2_traceability import _parse_scenario_references

    assert _parse_scenario_references("T39–T44") == [
        "RVX-T39",
        "RVX-T40",
        "RVX-T41",
        "RVX-T42",
        "RVX-T43",
        "RVX-T44",
    ]
