"""Public read-plan and readback contracts for the magazine Ved-run lane."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal


ReadPurpose = Literal[
    "pin",
    "check",
    "publish",
    "metrics",
    "intake-index",
    "intake-content",
]
ReadRunner = Literal["agent", "console"]


@dataclass(frozen=True, slots=True)
class ReadRequest:
    """One validated page or intake read request."""

    program_id: str
    edition_id: str
    issue: int | None
    purpose: ReadPurpose
    page_url: str | None = None
    item_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ReadPlan:
    """Immutable read plan written beneath the contained browser or intake root."""

    read_id: str
    purpose: ReadPurpose
    pin_epoch: int
    issued_at: datetime
    expires_at: datetime
    runner: ReadRunner
    urls: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class ReadSummary:
    """Validated v3 summary before receipt recording."""

    read_id: str
    purpose: ReadPurpose
    pin_epoch: int
    observed_at: datetime
    runner: ReadRunner
    calls: tuple[Mapping[str, object], ...]
    fields: Mapping[str, object]
    summary_digest: str


def resolve_read_plan(
    request: ReadRequest,
    *,
    programs_root: Path,
    now: datetime,
) -> ReadPlan:
    """Resolve and validate one purpose-specific read plan."""
    raise NotImplementedError("RW P2 implementation pending")


def write_read_program(
    plan: ReadPlan,
    *,
    programs_root: Path,
) -> tuple[Path, Path]:
    """Write plan.json and the selected guest or console wrapper."""
    raise NotImplementedError("RW P2 implementation pending")


def load_read_summary(
    plan: ReadPlan,
    source: Path | Mapping[str, object],
) -> ReadSummary:
    """Contain, parse and validate one read summary without persisting it."""
    raise NotImplementedError("RW P2 implementation pending")


def verify_summary_digest(summary: ReadSummary) -> None:
    """Verify the canonical v3 summary digest."""
    raise NotImplementedError("RW P2 implementation pending")


def ingest_readback(
    *,
    source: Path,
    issue_root: Path,
    maximum_bytes: int,
) -> Path:
    """Validate one ingress file and copy the exact accepted bytes."""
    raise NotImplementedError("RW P2 implementation pending")


def find_download(
    *,
    downloads_dir: Path,
    kind: Literal["read", "save"],
    identifier: str,
    issued_at: datetime,
    maximum_bytes: int,
) -> Path:
    """Find the newest exact-prefix download after issuance."""
    raise NotImplementedError("RW P2 implementation pending")


__all__ = [
    "ReadPlan",
    "ReadRequest",
    "ReadRunner",
    "ReadPurpose",
    "ReadSummary",
    "find_download",
    "ingest_readback",
    "load_read_summary",
    "resolve_read_plan",
    "verify_summary_digest",
    "write_read_program",
]
