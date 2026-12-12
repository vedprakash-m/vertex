from __future__ import annotations

from pathlib import Path
from typing import Callable, Mapping, Any


def approve_save(
    program_root: Path,
    *,
    program_id: str,
    edition_id: str,
    issue: int,
    is_tty: Callable[[], bool],
    prompt: Callable[[str], str],
) -> Mapping[str, Any]:
    """Run the human-only save approval flow and issue the approved save bundle."""
    ...


def approve_release(
    program_root: Path,
    *,
    program_id: str,
    edition_id: str,
    issue: int,
    is_tty: Callable[[], bool],
    prompt: Callable[[str], str],
) -> Mapping[str, Any]:
    """Run the human-only release approval flow and create the bound archive revision."""
    ...


def send_flow(
    program_root: Path,
    *,
    program_id: str,
    edition_id: str,
    issue: int,
    is_tty: Callable[[], bool],
    prompt: Callable[[str], str],
) -> Mapping[str, Any]:
    """Run the human-only send check, then record the operator-reported outcome."""
    ...


__all__ = ["approve_release", "approve_save", "send_flow"]
