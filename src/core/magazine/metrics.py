from __future__ import annotations

from collections.abc import Mapping, Sequence, Set as AbstractSet
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import os
from pathlib import Path
import re

from src.core.magazine.models import PracticeItem, ResolvedIssue, StoryItem, UpdateItem
from src.core.magazine.receipts import MetricObservation


@dataclass(frozen=True, slots=True)
class EngagementRow:
    issue: int
    views_t7: int | None
    views_t30: int | None
    unique_viewers_lifetime: int | None
    wins_published: int
    new_authors: int
    adoptions_recorded: int


def summarize_engagement(
    issue: ResolvedIssue,
    observations: Sequence[MetricObservation],
    *,
    prior_owner_ids: AbstractSet[str],
    published_at: datetime,
) -> EngagementRow:
    published_at = _ensure_utc(published_at, "published_at")
    for observation in observations:
        if observation.value < 0:
            raise ValueError("metric values cannot be negative.")
        _ensure_utc(
            observation.published_at,
            "observation.published_at",
        )
    latest = _latest_complete_observations(observations)
    published_date = published_at.date()
    windows = {
        days: _complete_view_total(
            latest,
            start=published_date + timedelta(days=1),
            end=published_date + timedelta(days=days),
        )
        for days in (7, 30)
    }
    lifetime_rows = [
        observation
        for observation in latest.values()
        if observation.metric == "unique_viewers_lifetime"
        and observation.interval == "lifetime"
        and observation.complete
    ]
    lifetime = lifetime_rows[0].value if lifetime_rows else None
    wins = tuple(
        resolved
        for resolved in issue.items
        if isinstance(resolved.item, (StoryItem, PracticeItem))
    )
    adoption_labels = set(issue.edition.adoption_row_labels)
    adoptions = sum(
        isinstance(resolved.item, UpdateItem)
        and resolved.item.row_label in adoption_labels
        for resolved in issue.items
    )
    return EngagementRow(
        issue=issue.plan.issue,
        views_t7=windows[7],
        views_t30=windows[30],
        unique_viewers_lifetime=lifetime,
        wins_published=len(wins),
        new_authors=len({resolved.owner.entity_id for resolved in wins} - set(prior_owner_ids)),
        adoptions_recorded=adoptions,
    )


def render_engagement_markdown(rows: Sequence[EngagementRow]) -> str:
    by_issue = {row.issue: row for row in rows}
    lines = [
        "# Engagement",
        "",
        "| Issue | Views T+7 | Views T+30 | Unique viewers (page lifetime) | Wins published | New authors | Adoptions recorded |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in sorted(by_issue.values(), key=lambda value: value.issue):
        lines.append(
            "| {issue} | {t7} | {t30} | {unique} | {wins} | {authors} | {adoptions} |".format(
                issue=row.issue,
                t7=_display_value(row.views_t7),
                t30=_display_value(row.views_t30),
                unique=_display_value(row.unique_viewers_lifetime),
                wins=row.wins_published,
                authors=row.new_authors,
                adoptions=row.adoptions_recorded,
            )
        )
    return "\n".join(lines) + "\n"


def rewrite_engagement(path: Path, rows: Sequence[EngagementRow]) -> Path:
    existing = _parse_engagement_rows(path.read_text(encoding="utf-8")) if path.exists() else ()
    merged = {row.issue: row for row in existing}
    merged.update((row.issue, row) for row in rows)
    content = render_engagement_markdown(tuple(merged.values()))
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def record_metric_summary(
    issue_root: Path,
    summary: Mapping[str, object],
    *,
    release: Mapping[str, object] | None,
    plan: Mapping[str, object],
) -> tuple[dict[str, object], ...]:
    """Validate and append schema 3.0 metric rows for one pinned metrics read."""
    raise NotImplementedError("AIN P4 implementation pending.")


def resolve_metric_anchor(
    issue_root: Path,
    *,
    plan: Mapping[str, object],
    release: Mapping[str, object] | None,
    pin: Mapping[str, object],
) -> datetime:
    """Resolve and retain the verified publish anchor for a Vertex or manual issue."""
    raise NotImplementedError("AIN P4 implementation pending.")


def build_engagement_issue_row(
    issue_root: Path,
    *,
    release: Mapping[str, object] | None,
    plan: Mapping[str, object],
    sent: bool,
    withdrawn: bool,
) -> Mapping[str, object]:
    """Build one immutable engagement row from release-bound or manual evidence."""
    raise NotImplementedError("AIN P4 implementation pending.")


def _latest_complete_observations(
    observations: Sequence[MetricObservation],
) -> dict[tuple[str, str], MetricObservation]:
    latest: dict[tuple[str, str], MetricObservation] = {}
    seen: set[MetricObservation] = set()
    for observation in observations:
        if observation in seen:
            continue
        seen.add(observation)
        key = (observation.metric, observation.interval)
        current = latest.get(key)
        if current is None or (observation.complete and not current.complete):
            latest[key] = observation
        elif (
            current.complete == observation.complete
            and observation.observed_at >= current.observed_at
        ):
            latest[key] = observation
    return latest


def _complete_view_total(
    observations: dict[tuple[str, str], MetricObservation],
    *,
    start: date,
    end: date,
) -> int | None:
    expected = tuple((start + timedelta(days=offset)).isoformat() for offset in range((end - start).days + 1))
    rows = tuple(
        observations.get(("views_daily", interval))
        for interval in expected
    )
    if not rows or any(row is None or not row.complete for row in rows):
        return None
    return sum(row.value for row in rows if row is not None)


def _display_value(value: int | None) -> str:
    return "Unknown" if value is None else str(value)


def _parse_engagement_rows(content: str) -> tuple[EngagementRow, ...]:
    pattern = re.compile(
        r"^\|\s*(\d+)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*"
        r"\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|$"
    )
    rows: list[EngagementRow] = []
    for line in content.splitlines():
        match = pattern.fullmatch(line)
        if match is None:
            continue
        rows.append(
            EngagementRow(
                issue=int(match.group(1)),
                views_t7=_parse_display_value(match.group(2)),
                views_t30=_parse_display_value(match.group(3)),
                unique_viewers_lifetime=_parse_display_value(match.group(4)),
                wins_published=int(match.group(5)),
                new_authors=int(match.group(6)),
                adoptions_recorded=int(match.group(7)),
            )
        )
    return tuple(rows)


def _parse_display_value(value: str) -> int | None:
    normalized = value.strip()
    if normalized.casefold() == "unknown":
        return None
    return int(normalized)


def _ensure_utc(value: datetime, field: str) -> datetime:
    if value.tzinfo is None:
        raise ValueError(f"{field} must include a UTC offset.")
    return value.astimezone(timezone.utc)


__all__ = [
    "EngagementRow",
    "render_engagement_markdown",
    "rewrite_engagement",
    "summarize_engagement",
]
