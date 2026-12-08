"""Prep checks for SP-2 generated gate and config references."""

from __future__ import annotations

import importlib.util
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = REPO_ROOT / "tests" / "contracts" / "spec_reference_snapshot.md"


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


def test_generated_reference_does_not_guess_e4_exit_codes() -> None:
    rendered = _load_generator().render_reference_snapshot()

    assert "CLI exit-code semantics are intentionally absent until E-4 freezes" in rendered
    assert "Failure exit" in rendered
