from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import TypeVar


_T = TypeVar("_T")
_CLOSED_INTENT_OUTCOMES = {"closed", "cancelled", "abandoned"}
_CLOSED_DRAFT_OUTCOMES = {
    "match",
    "mismatch",
    "failed",
    "fail",
    "no_change",
    "abandoned",
}


def _field(row: object, name: str) -> object:
    if isinstance(row, Mapping):
        return row.get(name)
    return getattr(row, name, None)


def _value(value: object) -> object:
    return value.value if hasattr(value, "value") else value


def _intent_id(row: object) -> str | None:
    value = _field(row, "intent_id")
    return value if isinstance(value, str) and value else None


def _is_save_intent(row: object) -> bool:
    operation = _value(_field(row, "operation"))
    return _field(row, "record_type") == "intent" and operation in {None, "save"}


def _is_closing_draft_observation(row: object) -> bool:
    if _field(row, "record_type") != "observation":
        return False
    kind = _value(_field(row, "kind")) or _value(_field(row, "mode"))
    outcome = _value(_field(row, "outcome")) or _value(_field(row, "result"))
    return kind == "draft" and outcome in _CLOSED_DRAFT_OUTCOMES


def latest_closing_draft_observation(
    rows: Iterable[object],
    intent_id: str,
) -> object | None:
    latest: object | None = None
    for row in rows:
        if (
            _intent_id(row) == intent_id
            and _is_closing_draft_observation(row)
        ):
            latest = row
    return latest


def open_save_intents(rows: Iterable[_T]) -> tuple[_T, ...]:
    journal = tuple(rows)
    states: dict[str, tuple[int, _T]] = {}
    closed: set[str] = set()
    for index, row in enumerate(journal):
        intent_id = _intent_id(row)
        if intent_id is None:
            continue
        if _is_save_intent(row):
            states[intent_id] = (index, row)
        elif _is_closing_draft_observation(row):
            closed.add(intent_id)
    opened: list[_T] = []
    for intent_id, (_, row) in states.items():
        outcome = _value(_field(row, "outcome"))
        if intent_id not in closed and outcome not in _CLOSED_INTENT_OUTCOMES:
            opened.append(row)
    return tuple(opened)


def save_intent_outcome(rows: Iterable[object], intent: object) -> str:
    journal = tuple(rows)
    intent_id = _intent_id(intent)
    if intent_id is None:
        return "open"
    if latest_closing_draft_observation(journal, intent_id) is not None:
        return "closed"
    outcome = _value(_field(intent, "outcome"))
    return str(outcome) if outcome is not None else "open"
