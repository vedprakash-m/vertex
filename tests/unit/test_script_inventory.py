from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
INVENTORY_PATH = REPO_ROOT / "governance" / "script-inventory.md"


def test_l2_scripts_are_in_active_inventory() -> None:
    content = INVENTORY_PATH.read_text(encoding="utf-8")
    active_section = content.split("## Active", 1)[1].split("## Operator-only", 1)[0]
    assert "`scripts/derive_l2_traceability.py`" in active_section
    assert "`scripts/derive_relo_progress.py`" in active_section


def test_inventory_has_name_free_supported_classes() -> None:
    content = INVENTORY_PATH.read_text(encoding="utf-8")
    assert "## Active" in content
    assert "## Operator-only" in content
    assert "## Legacy / archive" in content
    assert "personal owners" in content
