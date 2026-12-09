"""Prep checks for SP-2 generated gate and config references."""

from __future__ import annotations

import importlib.util
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = REPO_ROOT / "tests" / "contracts" / "spec_reference_snapshot.md"
TECH_SPEC = REPO_ROOT / "specs" / "vertex-tech-spec.md"
UX_SPEC = REPO_ROOT / "specs" / "vertex-ux-spec.md"


def _load_generator():
    script = REPO_ROOT / "scripts" / "generate_spec_references.py"
    spec = importlib.util.spec_from_file_location("generate_spec_references", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_generated_reference_snapshot_is_current() -> None:
    generator = _load_generator()

    assert SNAPSHOT.read_text(encoding="utf-8") == generator.render_reference_snapshot()


def test_generated_reference_covers_runtime_gates_and_typed_config() -> None:
    generator = _load_generator()
    rendered = generator.render_reference_snapshot()

    assert "| **QG-17** |" in rendered
    assert "| **CG-01** |" in rendered
    assert "| **QG-40** |" in rendered
    assert "### `EditionConfig`" in rendered
    assert "| `name` | `str` | Yes |" in rendered


def test_generated_reference_cites_cli_exit_authority() -> None:
    rendered = _load_generator().render_reference_snapshot()

    assert "## CLI Exit-Code Authority" in rendered
    assert "tests/contracts/cli_reference_snapshot.md" in rendered
    assert "Failure exit" in rendered


def test_canonical_specs_cite_generated_references_instead_of_duplicates() -> None:
    tech = TECH_SPEC.read_text(encoding="utf-8")
    ux = UX_SPEC.read_text(encoding="utf-8")

    generated_path = "../tests/contracts/spec_reference_snapshot.md"
    cli_path = "../tests/contracts/cli_reference_snapshot.md"

    assert f"{generated_path}#runtime-quality-gates" in tech
    assert f"{generated_path}#typed-config-reference" in tech
    assert cli_path in tech
    assert cli_path in ux
    assert "| Gate | Check | Forceable | Exit Code |" not in tech
    assert "| Code | Meaning | Typical Trigger |" not in ux
