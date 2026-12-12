"""Command handlers for magazine read, record and draft-ingestion surfaces."""
from __future__ import annotations

from pathlib import Path


def read_command(
    program: str,
    edition: str,
    issue: int | None,
    purpose: str,
    page_url: str | None,
    items: str | None,
) -> None:
    """Issue one contained read plan and the configured read wrapper."""
    raise NotImplementedError("RW P2 command implementation pending")


def record_read_command(
    program: str,
    edition: str,
    read_id: str,
    file: Path | None,
) -> None:
    """Validate and record one page, metrics or intake read."""
    raise NotImplementedError("RW P2 command implementation pending")


def record_draft_command(
    program: str,
    edition: str,
    issue: int,
    intent_id: str,
    file: Path | None,
) -> None:
    """Validate and reconcile one Ved-run save download."""
    raise NotImplementedError("RW P2 command implementation pending")


__all__ = [
    "read_command",
    "record_draft_command",
    "record_read_command",
]
