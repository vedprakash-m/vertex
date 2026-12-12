from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal


@dataclass(frozen=True, slots=True)
class ReplyRecord:
    batch_id: str
    code: str
    packet_id: str
    owner_entity_id: str
    verdict: Literal["yes", "no", "edit"]
    sender: str
    received_on: date
    message_reference: str
    path: Literal["original", "operator_confirmation"]


def load_replies(path: Path) -> tuple[ReplyRecord, ...]:
    """Load a validated, immutable reply batch journal."""
    ...


def append_replies(path: Path, replies: tuple[ReplyRecord, ...]) -> bool:
    """Append a new reply batch once, rejecting duplicate or conflicting rows."""
    ...


__all__ = ["ReplyRecord", "append_replies", "load_replies"]
