from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class StatusTrail:
    item_id: str | None
    step: str
    state: str
    detail: str


@dataclass(frozen=True, slots=True)
class IssueStatus:
    program_id: str
    edition_id: str
    issue: int
    trail: tuple[StatusTrail, ...]


@dataclass(frozen=True, slots=True)
class NextAction:
    command: str
    reason: str


def issue_status(
    *,
    program_root: Path,
    edition_id: str,
    issue: int,
) -> IssueStatus:
    """Derive the complete governance trail for one newsletter issue."""


def next_action(status: IssueStatus) -> NextAction:
    """Choose the exact next command from derived newsletter state."""


__all__ = [
    "IssueStatus",
    "NextAction",
    "StatusTrail",
    "issue_status",
    "next_action",
]
