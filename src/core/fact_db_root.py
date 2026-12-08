from __future__ import annotations

import os
from pathlib import Path

from src.core.workspace_paths import PROGRAMS_ROOT


def _resolve_fact_db_root(
    programs_root: Path | None,
    *,
    canonical: bool = False,
) -> Path | None:
    if os.environ.get("VERTEX_DB_PATH"):
        return None
    if programs_root == PROGRAMS_ROOT:
        return None
    if programs_root is None:
        return None
    if programs_root.name == "programs":
        return programs_root.parent / "vertex-db" if canonical else programs_root.parent
    return programs_root
