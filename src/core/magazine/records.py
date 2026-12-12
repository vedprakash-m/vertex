from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class IssueRecords:
    """Schema-v3 records that define one newsletter issue's lifecycle."""

    receipts: tuple[Mapping[str, object], ...] = ()
    replies: tuple[Mapping[str, object], ...] = ()
    reply_excerpts: tuple[Mapping[str, object], ...] = ()
    approvals: tuple[Mapping[str, object], ...] = ()
    metrics: tuple[Mapping[str, object], ...] = ()
    releases: tuple[Mapping[str, object], ...] = ()


@dataclass(frozen=True, slots=True)
class EditionRecords:
    """Schema-v3 records that define newsletter intake and edition state."""

    receipts: tuple[Mapping[str, object], ...] = ()
    decisions: tuple[Mapping[str, object], ...] = ()
    reads: tuple[Mapping[str, object], ...] = ()


def load_issue(
    program_root: Path,
    edition_id: str,
    issue: int,
) -> IssueRecords:
    """Load and validate all schema-v3 records for one issue."""
    raise NotImplementedError("Issue record loading is implemented in LIFE P1.")


def load_edition(
    program_root: Path,
    edition_id: str,
) -> EditionRecords:
    """Load and validate all schema-v3 records for one edition."""
    raise NotImplementedError("Edition record loading is implemented in LIFE P1.")


__all__ = [
    "EditionRecords",
    "IssueRecords",
    "load_edition",
    "load_issue",
]
