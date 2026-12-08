from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from src.core.projections.program_views import current_state
from src.core.workspace_paths import PROGRAMS_ROOT


@dataclass(frozen=True, slots=True)
class FieldLockRecord:
    entity_id: str
    field: str
    locked_value: Any
    valid_until: datetime | None
    lock_event_id: str


def load_field_locks(
    program_id: str,
    *,
    programs_root: Path = PROGRAMS_ROOT,
    as_of: datetime | None = None,
) -> tuple[FieldLockRecord, ...]:
    rows = current_state(program_id, programs_root=programs_root).get("field_locks", [])
    locks: list[FieldLockRecord] = []
    for row in rows:
        valid_until = _parse_datetime(row.get("valid_until"))
        if as_of is not None and valid_until is not None and valid_until <= as_of:
            continue
        locked_value = row.get("locked_value")
        if isinstance(locked_value, str):
            try:
                locked_value = json.loads(locked_value)
            except json.JSONDecodeError:
                pass
        locks.append(
            FieldLockRecord(
                entity_id=str(row["entity_id"]),
                field=str(row["field"]),
                locked_value=locked_value,
                valid_until=valid_until,
                lock_event_id=str(row["lock_event_id"]),
            )
        )
    return tuple(locks)


class FieldLockStore:
    def __init__(
        self,
        program_id: str,
        *,
        programs_root: Path = PROGRAMS_ROOT,
    ) -> None:
        self.program_id = program_id
        self.programs_root = programs_root

    def load(self, *, as_of: datetime | None = None) -> tuple[FieldLockRecord, ...]:
        return load_field_locks(
            self.program_id,
            programs_root=self.programs_root,
            as_of=as_of,
        )

    def get(
        self,
        entity_id: str,
        field: str,
        *,
        as_of: datetime | None = None,
    ) -> FieldLockRecord | None:
        return next(
            (
                lock
                for lock in self.load(as_of=as_of)
                if lock.entity_id == entity_id and lock.field == field
            ),
            None,
        )


def _parse_datetime(value: object) -> datetime | None:
    if value in (None, ""):
        return None
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
