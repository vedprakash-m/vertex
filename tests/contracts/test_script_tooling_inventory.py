from __future__ import annotations

import re
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
INVENTORY_PATH = REPO_ROOT / "governance" / "script-tooling-inventory.md"


def _inventory_rows() -> dict[str, str]:
    text = INVENTORY_PATH.read_text(encoding="utf-8")
    return {
        match.group(1): match.group(2).strip()
        for match in re.finditer(
            r"^\| `([^`]+)` \| ([^|]+?) \|",
            text,
            flags=re.MULTILINE,
        )
    }


def test_inventory_covers_every_top_level_script() -> None:
    script_paths = sorted(
        f"scripts/{path.name}"
        for path in (REPO_ROOT / "scripts").glob("*.py")
    )

    rows = _inventory_rows()

    assert set(rows) == set(script_paths)


def test_inventory_statuses_are_explicit() -> None:
    allowed = {"active", "on-demand", "historical", "retired"}

    assert {status.lower() for status in _inventory_rows().values()} <= allowed


def test_inventory_identifies_applied_migration_and_extraction_scripts() -> None:
    rows = _inventory_rows()
    historical = {
        "scripts/extract_report_pipeline.py",
        "scripts/phase0_parity_check.py",
        "scripts/phase4a_parity_check.py",
        "scripts/phase5_gather_deletions.py",
        "scripts/phase5_test_migrations.py",
        "scripts/regen_source_contract_gap.py",
        "scripts/update_tech_spec_wi81.py",
    }

    assert all(rows[path].lower() == "historical" for path in historical)


def test_inventory_does_not_mark_superseded_verifiers_active() -> None:
    rows = _inventory_rows()

    assert rows["scripts/check_coverage_baseline.py"].lower() != "active"
    assert rows["scripts/verify_gap_register.py"].lower() != "active"
