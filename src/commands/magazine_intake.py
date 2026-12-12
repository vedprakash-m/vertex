from __future__ import annotations

from pathlib import Path
from typing import Optional


def intake_import(
    program: str,
    edition: str,
    *,
    read_id: Optional[str] = None,
    status_result: bool = False,
    intent_id: Optional[str] = None,
    file: Optional[Path] = None,
) -> None:
    """Handle `magazine intake import` for read or Ved-run status-result input."""
    raise NotImplementedError("AIN P4 implementation pending.")


def intake_vet(
    program: str,
    edition: str,
    *,
    propose: bool = False,
) -> None:
    """Handle agent proposals or Ved's TTY-only intake decisions."""
    raise NotImplementedError("AIN P4 implementation pending.")


def metrics_command(
    program: str,
    edition: str,
    issue: int,
    file: Path | None = None,
) -> None:
    """Record analytics for one published issue."""
    raise NotImplementedError("AIN P4 implementation pending.")


def trend_command(
    program: str,
    edition: str,
    issue: int,
) -> None:
    """Compute the engagement trend for one published issue."""
    raise NotImplementedError("AIN P4 implementation pending.")
