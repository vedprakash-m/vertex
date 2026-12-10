from __future__ import annotations

import json
from pathlib import Path

import yaml

from scripts.derive_relo_progress import _prd_gate_drift, derive, main


def _write_ledger(path: Path, cards: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True)
    path.write_text(
        yaml.safe_dump({"schema_version": "1", "work_items": cards}, sort_keys=False),
        encoding="utf-8",
    )


def test_derive_separates_parent_child_and_all_row_accounting(tmp_path: Path) -> None:
    _write_ledger(
        tmp_path / "governance" / "relo-work-packages.yaml",
        [
            {"id": "RELO-W1.1", "status": "completed", "class": "AGENT_READY", "depends_on": []},
            {"id": "RELO-W1.2", "status": "planned", "class": "NEEDS_JUDGMENT", "depends_on": ["RELO-W1.3"]},
            {
                "id": "RELO-W1.2a",
                "status": "completed",
                "class": "AGENT_READY",
                "depends_on": [],
                "definition": {"parent_id": "RELO-W1.2"},
            },
            {
                "id": "RELO-W1.2b",
                "status": "partial",
                "class": "NEEDS_JUDGMENT",
                "depends_on": [],
                "definition": {"parent_id": "RELO-W1.2"},
            },
            {"id": "RELO-W1.3", "status": "partial", "class": "NEEDS_JUDGMENT", "depends_on": []},
            {"id": "RELO-W2.1", "status": "blocked", "class": "NEEDS_DECISION", "depends_on": []},
        ],
    )

    result = derive(tmp_path)

    assert result["all_rows"] == {
        "total": 6,
        "completed": 2,
        "ratio": 0.3333,
        "open": 4,
    }
    assert result["implementation_children"] == {
        "total": 2,
        "completed": 1,
        "ratio": 0.5,
        "open": 1,
    }
    assert result["acceptance_parents"] == {
        "total": 4,
        "completed": 1,
        "ratio": 0.25,
        "open": 3,
    }
    assert result["acceptance_parent_by_status"] == {
        "blocked": 1,
        "completed": 1,
        "partial": 1,
        "planned": 1,
    }
    assert result["open_parent_by_class"] == {
        "NEEDS_DECISION": 1,
        "NEEDS_JUDGMENT": 2,
    }
    assert result["shared_unresolved_dependencies"] == [
        {
            "id": "RELO-W1.3",
            "open_parent_blockers": 1,
            "status": "partial",
            "class": "NEEDS_JUDGMENT",
        }
    ]
    assert result["open_children"] == ["RELO-W1.2b"]


def test_main_emits_human_without_collapsing_layers(
    tmp_path: Path, capsys,
) -> None:
    ledger = tmp_path / "governance" / "relo-work-packages.yaml"
    _write_ledger(
        ledger,
        [{"id": "RELO-W1.1", "status": "completed", "class": "AGENT_READY", "depends_on": []}],
    )

    assert main(["--repo-root", str(tmp_path), "--format", "human"]) == 0
    output = capsys.readouterr().out
    assert "Implementation children" in output
    assert "Acceptance parents" in output
    assert "All ledger rows (diagnostic only)" in output


def test_main_emits_machine_readable_json(tmp_path: Path, capsys) -> None:
    _write_ledger(
        tmp_path / "governance" / "relo-work-packages.yaml",
        [{"id": "RELO-W1.1", "status": "completed", "class": "AGENT_READY", "depends_on": []}],
    )

    assert main(["--repo-root", str(tmp_path), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert set(payload) == {
        "all_rows",
        "implementation_children",
        "acceptance_parents",
        "acceptance_parent_by_status",
        "open_parent_by_class",
        "shared_unresolved_dependencies",
        "open_children",
        "rvx_gate_rows",
    }


def test_repository_prd_gate_rows_match_deriver_contract() -> None:
    repo_root = Path(__file__).resolve().parents[2]

    assert _prd_gate_drift(repo_root) == []


def test_rvx_gate_rows_are_separate_from_relo_parent_counts(tmp_path: Path) -> None:
    cards = [
        {"id": "RELO-W1.1", "status": "completed", "class": "AGENT_READY", "depends_on": []},
        {"id": "RELO-W1.2", "status": "planned", "class": "NEEDS_JUDGMENT", "depends_on": []},
        {"id": "RVX-G1", "status": "planned", "class": "NEEDS_DECISION", "depends_on": [], "applicable": True},
        {"id": "RVX-G2", "status": "planned", "class": "NEEDS_DECISION", "depends_on": []},
    ]
    _write_ledger(tmp_path / "governance" / "relo-work-packages.yaml", cards)

    result = derive(tmp_path)

    assert result["all_rows"]["total"] == 2
    assert result["acceptance_parents"]["total"] == 2
    assert len(result["rvx_gate_rows"]) == 8
    assert {row["id"] for row in result["rvx_gate_rows"]} == {
        "RVX-G1",
        "RVX-G2",
        "RVX-G3",
        "RVX-G4",
        "RVX-G5",
        "RVX-G6",
        "RVX-G7",
        "RVX-G8",
    }


def test_missing_ledger_fails_closed(tmp_path: Path) -> None:
    try:
        derive(tmp_path)
    except ValueError as exc:
        assert "relo-work-packages.yaml" in str(exc)
    else:
        raise AssertionError("missing ledger was treated as zero progress")


def test_invalid_gate_status_or_missing_evidence_fails_closed(tmp_path: Path) -> None:
    _write_ledger(
        tmp_path / "governance" / "relo-work-packages.yaml",
        [{"id": "RVX-G1", "status": "promoted", "applicable": True, "evidence": "tests/unit/test_l2_traceability.py", "depends_on": []}],
    )

    try:
        derive(tmp_path)
    except ValueError as exc:
        assert "gate status" in str(exc)
    else:
        raise AssertionError("invalid gate status was accepted")


def test_completed_gate_without_evidence_fails_closed(tmp_path: Path) -> None:
    _write_ledger(
        tmp_path / "governance" / "relo-work-packages.yaml",
        [{"id": "RVX-G1", "status": "completed", "applicable": True, "depends_on": []}],
    )

    try:
        derive(tmp_path)
    except ValueError as exc:
        assert "evidence pointer" in str(exc)
    else:
        raise AssertionError("completed gate without evidence was accepted")
