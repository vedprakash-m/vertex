from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from src.core.magazine.models import EditionConfig
from src.core.magazine.records import EditionRecords, IssueRecords


@dataclass(frozen=True, slots=True)
class LifecycleNext:
    """Executable command or external handoff derived by the lifecycle."""

    actor: str
    kind: str
    argv: tuple[str, ...] = ()
    inputs: Mapping[str, object] = field(default_factory=dict)
    handoff: Mapping[str, object] | None = None
    why: str = ""


@dataclass(frozen=True, slots=True)
class Lifecycle:
    """Derived issue positions, blockers and single next action."""

    position: Mapping[str, object]
    blockers: tuple[str, ...] = ()
    next: LifecycleNext | None = None


@dataclass(frozen=True, slots=True)
class EditionLifecycle:
    """Derived edition intake position and single next action."""

    position: Mapping[str, object]
    blockers: tuple[str, ...] = ()
    next: LifecycleNext | None = None


def evaluate(
    records: IssueRecords,
    items: object,
    config: EditionConfig,
    now: datetime,
) -> Lifecycle:
    """Derive issue positions and the next permitted action."""
    raise NotImplementedError("Issue lifecycle evaluation is implemented in LIFE P1.")


def evaluate_edition(
    records: EditionRecords,
    config: EditionConfig,
    now: datetime,
) -> EditionLifecycle:
    """Derive edition intake position and the next permitted action."""
    raise NotImplementedError("Edition lifecycle evaluation is implemented in LIFE P1.")


__all__ = [
    "EditionLifecycle",
    "Lifecycle",
    "LifecycleNext",
    "evaluate",
    "evaluate_edition",
]
