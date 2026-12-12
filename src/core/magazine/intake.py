from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Mapping


def import_intake_read(
    intake_root: Path,
    summary: Mapping[str, object],
) -> Mapping[str, object]:
    """Validate and import one intake index or content read without external effects."""
    raise NotImplementedError("AIN P4 implementation pending.")


def build_intake_vetting_proposals(
    intake_root: Path,
) -> tuple[Mapping[str, object], ...]:
    """Build undecided or reopened intake vetting proposals."""
    raise NotImplementedError("AIN P4 implementation pending.")


def decide_intake_rows(
    intake_root: Path,
    decisions: tuple[Mapping[str, object], ...],
    *,
    login: Mapping[str, object],
    decided_at: datetime,
) -> tuple[Mapping[str, object], ...]:
    """Record valid human intake decisions and return status-script rows."""
    raise NotImplementedError("AIN P4 implementation pending.")


def import_intake_status_result(
    intake_root: Path,
    result: Mapping[str, object],
) -> tuple[Mapping[str, object], ...]:
    """Validate a Ved-run intake status result and close successful rows."""
    raise NotImplementedError("AIN P4 implementation pending.")


def intake_item_binding_state(
    intake_root: Path,
    issue_intake: str,
    bound_item_ids: tuple[str, ...],
) -> Mapping[str, object]:
    """Return freshness, completeness and missing-row blockers for bound items."""
    raise NotImplementedError("AIN P4 implementation pending.")
