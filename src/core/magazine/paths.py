from __future__ import annotations

from pathlib import Path


def resolve_program_root(programs_root: Path, program_id: str) -> Path:
    """Resolve a validated program root below the programs directory."""


def resolve_magazine_root(programs_root: Path, program_id: str) -> Path:
    """Resolve a validated magazine root below one program."""


def resolve_magazine_path(
    programs_root: Path,
    program_id: str,
    *parts: str,
) -> Path:
    """Resolve and contain a magazine path after links and junctions."""


def resolve_edition_root(
    programs_root: Path,
    program_id: str,
    edition_id: str,
) -> Path:
    """Resolve a validated newsletter edition root."""


def resolve_issue_root(
    programs_root: Path,
    program_id: str,
    edition_id: str,
    issue: int,
) -> Path:
    """Resolve a validated newsletter issue root."""


def resolve_ingress_file(source: Path, *, maximum_bytes: int) -> Path:
    """Validate one operator-selected ingress file and return its resolved path."""


__all__ = [
    "resolve_edition_root",
    "resolve_ingress_file",
    "resolve_issue_root",
    "resolve_magazine_path",
    "resolve_magazine_root",
    "resolve_program_root",
]
