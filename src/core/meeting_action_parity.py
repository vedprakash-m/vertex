"""Observe-only parity checker for the two action-extraction pipelines (RELO-W4.5 / OD-12).

Compares normalized outputs of the meeting pipeline (``MeetingAction``) and the
signal pipeline (``ActionItem``) for the same source. Pure and deterministic:
it never mutates inputs, performs no I/O, and never gates publication.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from src.core.meeting_action import MeetingAction
from src.core.models_v2 import ActionItem


@dataclass(frozen=True, slots=True)
class NormalizedAction:
    key: str
    owner_alias: str | None
    due_date: date | None
    work_item_ids: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class ParityFinding:
    kind: str
    key: str
    a_value: str | None
    b_value: str | None


def _key(text: str) -> str:
    return " ".join(text.split()).lower()


def normalize_meeting_actions(actions: tuple[MeetingAction, ...]) -> tuple[NormalizedAction, ...]:
    return tuple(NormalizedAction(
        _key(a.commitment), a.owner_alias, a.due_date,
        (a.linked_work_item_id,) if a.linked_work_item_id is not None else (),
    ) for a in actions)


def normalize_action_items(items: tuple[ActionItem, ...]) -> tuple[NormalizedAction, ...]:
    return tuple(NormalizedAction(
        _key(i.text), i.owner_alias, i.due_date, tuple(sorted(set(i.linked_work_item_ids))),
    ) for i in items)


def _identity(action: NormalizedAction) -> tuple[str | None, tuple[int, ...]]:
    return action.owner_alias, tuple(sorted(set(action.work_item_ids)))


def _index(actions: tuple[NormalizedAction, ...]) -> dict[str, dict[tuple[str | None, tuple[int, ...], date | None], NormalizedAction]]:
    indexed: dict[str, dict[tuple[str | None, tuple[int, ...], date | None], NormalizedAction]] = {}
    for action in actions:
        owner, refs = _identity(action)
        indexed.setdefault(action.key, {}).setdefault((owner, refs, action.due_date), action)
    return indexed


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value is not None else None


def _refs(value: tuple[int, ...]) -> str | None:
    return ",".join(map(str, value)) if value else None


def check_action_parity(
    a: tuple[NormalizedAction, ...], b: tuple[NormalizedAction, ...]
) -> tuple[ParityFinding, ...]:
    """Compare distinct owner/work-item commitments; owners are compared raw."""
    left, right = _index(a), _index(b)
    findings: list[ParityFinding] = []
    def compare(x: NormalizedAction, y: NormalizedAction) -> None:
        key = x.key
        if x.owner_alias != y.owner_alias:
            findings.append(ParityFinding("owner_mismatch", key, x.owner_alias, y.owner_alias))
        if x.due_date != y.due_date:
            findings.append(ParityFinding("due_mismatch", key, _iso(x.due_date), _iso(y.due_date)))
        if _identity(x)[1] != _identity(y)[1]:
            findings.append(ParityFinding("work_item_mismatch", key, _refs(_identity(x)[1]), _refs(_identity(y)[1])))

    for key in left.keys() | right.keys():
        xs, ys = dict(left.get(key, {})), dict(right.get(key, {}))
        for identity in tuple(xs):
            if identity in ys:
                compare(xs.pop(identity), ys.pop(identity))
        for identity in sorted(xs, key=lambda value: (value[2] or date.max, value[0] or "", value[1])):
            if identity not in xs:
                continue
            candidates = sorted(
                (other for other in ys if other[:2] == identity[:2]),
                key=lambda value: (value[2] or date.max),
            )
            if candidates:
                compare(xs.pop(identity), ys.pop(candidates[0]))
        for identity in tuple(xs):
            candidates = [other for other in ys if other[1] == identity[1]]
            if len(candidates) == 1 and sum(other[1] == identity[1] for other in xs) == 1:
                compare(xs.pop(identity), ys.pop(candidates[0]))
        for identity in tuple(xs):
            candidates = [other for other in ys if other[0] == identity[0]]
            if len(candidates) == 1 and sum(other[0] == identity[0] for other in xs) == 1:
                compare(xs.pop(identity), ys.pop(candidates[0]))
        if len(xs) == len(ys) == 1:
            compare(xs.pop(next(iter(xs))), ys.pop(next(iter(ys))))
        for action in xs.values():
            findings.append(ParityFinding("missing_in_b", key, key, None))
        for action in ys.values():
            findings.append(ParityFinding("missing_in_a", key, None, key))
    return tuple(sorted(findings, key=lambda f: (f.kind, f.key, f.a_value or "", f.b_value or "")))
