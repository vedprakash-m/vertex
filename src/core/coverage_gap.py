from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from collections.abc import Collection
from typing import Iterable, Mapping

from src.core.models import Confidence, WorkItem
from src.core.models_v2 import Signal, Workstream
from src.core.work_item_states import TERMINAL_WORK_ITEM_STATES


_INITIAL_STATES = {"new", "proposed"}
_INACTIVE_WORKSTREAM_STATES = {"dormant", "closed"}
_ITEM_REF_RE = re.compile(r"\bWI[:#\s-]?(\d+)\b", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class CoverageGap:
    work_item_id: int
    title: str
    state: str
    assigned_to: str | None
    confidence: Confidence = Confidence.NONE


def coverage_gap_confidence_label(gap: CoverageGap) -> str:
    return f"{gap.confidence.value.lower()} confidence"


def build_coverage_gaps(
    items: tuple[WorkItem, ...],
    *,
    approved_signals: tuple[Signal, ...],
    narratives: Mapping[str, str] | Iterable[str],
    as_of: datetime,
    min_age_days: int = 7,
    covered_item_ids: Collection[int] = (),
    workstreams: tuple[Workstream, ...] = (),
) -> tuple[CoverageGap, ...]:
    resolved_covered_item_ids = set(int(item_id) for item_id in covered_item_ids)
    resolved_covered_item_ids.update(_item_refs_from_signals(approved_signals))
    resolved_covered_item_ids.update(_item_refs_from_narratives(narratives))
    gaps: list[CoverageGap] = []
    for item in items:
        if not _is_gap_candidate(
            item,
            as_of=as_of,
            min_age_days=min_age_days,
            workstreams=workstreams,
        ):
            continue
        if item.id in resolved_covered_item_ids:
            continue
        gaps.append(
            CoverageGap(
                work_item_id=item.id,
                title=item.title,
                state=item.state,
                assigned_to=item.assigned_to,
                confidence=Confidence.HIGH,
            )
        )
    return tuple(sorted(gaps, key=lambda gap: gap.work_item_id))


def _is_gap_candidate(
    item: WorkItem,
    *,
    as_of: datetime,
    min_age_days: int,
    workstreams: tuple[Workstream, ...],
) -> bool:
    normalized_state = item.state.strip().lower()
    if normalized_state in _INITIAL_STATES or normalized_state in TERMINAL_WORK_ITEM_STATES:
        return False
    if _belongs_only_to_inactive_workstreams(item, workstreams):
        return False
    changed_date = item.custom_fields.get("changed_date")
    if isinstance(changed_date, str):
        parsed = datetime.fromisoformat(changed_date)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        age_days = max(0, (as_of.astimezone(timezone.utc) - parsed.astimezone(timezone.utc)).days)
        if age_days < min_age_days:
            return False
    return True


def _belongs_only_to_inactive_workstreams(
    item: WorkItem,
    workstreams: tuple[Workstream, ...],
) -> bool:
    matching = tuple(
        workstream
        for workstream in workstreams
        if any(_area_path_matches(item.area_path, path) for path in workstream.area_paths)
    )
    return bool(matching) and all(
        workstream.status.strip().lower() in _INACTIVE_WORKSTREAM_STATES
        for workstream in matching
    )


def _area_path_matches(item_area_path: str, configured_area_path: str) -> bool:
    normalized_item = item_area_path.strip().rstrip("\\").lower()
    normalized_configured = configured_area_path.strip().rstrip("\\").lower()
    return normalized_item == normalized_configured or normalized_item.startswith(f"{normalized_configured}\\")


def _item_refs_from_signals(signals: tuple[Signal, ...]) -> set[int]:
    item_ids: set[int] = set()
    for signal in signals:
        for ref in signal.entity_refs:
            match = _ITEM_REF_RE.search(ref)
            if match is not None:
                item_ids.add(int(match.group(1)))
    return item_ids


def _item_refs_from_narratives(narratives: Mapping[str, str] | Iterable[str]) -> set[int]:
    values = narratives.values() if isinstance(narratives, Mapping) else narratives
    item_ids: set[int] = set()
    for content in values:
        for match in _ITEM_REF_RE.finditer(content):
            item_ids.add(int(match.group(1)))
    return item_ids