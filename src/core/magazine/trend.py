from __future__ import annotations

from pathlib import Path
from typing import Mapping


def render_engagement_trend(
    rows: tuple[Mapping[str, object], ...],
) -> str:
    """Render one sent or withdrawn issue per row with same-window deltas."""
    raise NotImplementedError("AIN P4 implementation pending.")


def rewrite_engagement_trend(
    engagement_path: Path,
    rows: tuple[Mapping[str, object], ...],
) -> Path:
    """Atomically rewrite engagement.md with metric and trend columns."""
    raise NotImplementedError("AIN P4 implementation pending.")
