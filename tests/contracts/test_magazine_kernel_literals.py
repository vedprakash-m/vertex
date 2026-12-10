from __future__ import annotations

import ast
from pathlib import Path
import re


MAGAZINE_ROOT = Path(__file__).resolve().parents[2] / "src" / "core" / "magazine"
FORBIDDEN_VALUES = (
    "acme",
    "program_b",
    "person_a",
    "person_b",
    "acme.invalid",
    "program-b.invalid",
    "Acme TPM",
)
PALETTE_VALUE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def test_magazine_kernel_has_no_program_configuration_literals() -> None:
    violations: list[str] = []
    for path in MAGAZINE_ROOT.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                continue
            value = node.value
            if any(forbidden in value for forbidden in FORBIDDEN_VALUES):
                violations.append(f"{path.name}: {value!r}")
            if PALETTE_VALUE.fullmatch(value):
                violations.append(f"{path.name}: palette {value!r}")

    assert violations == []
