from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from src.core.magazine.models import GateResult


@dataclass(frozen=True, slots=True)
class LintProposal:
    item_id: str | None
    path: str
    reason: str
    original: str
    replacement: str


@dataclass(frozen=True, slots=True)
class LintReport:
    issue: int
    gate_results: tuple[GateResult, ...]
    proposals: tuple[LintProposal, ...]
    proposals_path: Path


def run_lint(
    *,
    program_root: Path,
    edition_id: str,
    issue: int,
    editorial_rules: object,
    registry_names: tuple[str, ...],
) -> LintReport:
    """Run authoring gates and write source-safe lint proposals."""


__all__ = ["LintProposal", "LintReport", "run_lint"]
