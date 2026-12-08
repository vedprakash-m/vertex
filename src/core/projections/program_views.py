from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from src.core.ledger.candidate_store import load_triage_decisions
from src.core.ledger.event_log import read_events
from src.core.ledger.program_views import (
    canonical_projection_dump,
    get_current_projection_path,
    project_events_to_memory,
    project_program_events,
)
from src.core.workspace_paths import PROGRAMS_ROOT


def current_state(
    program_id: str,
    *,
    programs_root: Path = PROGRAMS_ROOT,
) -> dict[str, list[dict[str, Any]]]:
    projection_path = get_current_projection_path(program_id, programs_root=programs_root)
    if not projection_path.exists():
        project_program_events(program_id, programs_root=programs_root)
    return canonical_projection_dump(projection_path)


def as_of(
    program_id: str,
    at: datetime,
    *,
    programs_root: Path = PROGRAMS_ROOT,
    knowledge_as_of: datetime | None = None,
) -> dict[str, list[dict[str, Any]]]:
    return project_events_to_memory(
        program_id,
        read_events(program_id, programs_root=programs_root),
        as_of=at,
        knowledge_as_of=knowledge_as_of,
        triage_decisions=load_triage_decisions(program_id, programs_root=programs_root),
    )


def timeline(
    program_id: str,
    *,
    programs_root: Path = PROGRAMS_ROOT,
) -> tuple[dict[str, Any], ...]:
    return tuple(
        event.to_dict()
        for event in sorted(
            read_events(program_id, programs_root=programs_root),
            key=lambda item: (item.recorded_at, item.event_id),
        )
    )


def diff(
    program_id: str,
    before_at: datetime,
    after_at: datetime,
    *,
    programs_root: Path = PROGRAMS_ROOT,
) -> dict[str, Any]:
    before = as_of(program_id, before_at, programs_root=programs_root)
    after = as_of(program_id, after_at, programs_root=programs_root)
    tables: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for table in sorted(before.keys() | after.keys()):
        if table == "projection_meta":
            continue
        before_rows = {row_key(row): row for row in before.get(table, [])}
        after_rows = {row_key(row): row for row in after.get(table, [])}
        added = [after_rows[key] for key in sorted(after_rows.keys() - before_rows.keys())]
        removed = [before_rows[key] for key in sorted(before_rows.keys() - after_rows.keys())]
        changed = [
            {**after_rows[key], "before": before_rows[key]}
            for key in sorted(before_rows.keys() & after_rows.keys())
            if before_rows[key] != after_rows[key]
        ]
        if added or removed or changed:
            tables[table] = {"added": added, "removed": removed, "changed": changed}
    return {
        "from": before_at.isoformat(),
        "to": after_at.isoformat(),
        "tables": tables,
    }


def row_key(row: dict[str, Any]) -> str:
    identity = tuple(
        (key, row.get(key))
        for key in row
        if key.endswith("_id")
    )
    if identity:
        return json.dumps(identity, sort_keys=True, separators=(",", ":"))
    return json.dumps(row, sort_keys=True, separators=(",", ":"))
