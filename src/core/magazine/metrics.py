from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from src.core.jsonl_utils import append_jsonl_lines, read_jsonl_records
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
    raw = _mapping(summary, "summary")
    if raw.get("schema_version") != "3.0":
        raise ValueError("Metrics summary must use schema_version 3.0.")
    if raw.get("purpose") != "metrics":
        raise ValueError("Metrics summary purpose must be metrics.")
    read_id = _text(raw.get("read_id"), "read_id")
    observed_at = _wire_datetime(raw.get("observed_at"), "observed_at")
    fields = _summary_fields(raw)
    _require_metrics_binding(release, plan)
    expected_page = (
        _release_page(release)
        if release is not None
        else _page(pin=_safe_mapping(raw.get("pin")))
    )
    if (
        _is_manual(plan)
        and not (issue_root / "metric_anchor.json").exists()
        and raw.get("pin") is None
    ):
        raise ValueError("Manual metrics require the retained first pin.")
    actual_page = _page(value=fields.get("page"), pin=None)
    if expected_page is not None and actual_page != expected_page:
        raise ValueError("Metrics read belongs to another page.")
    anchor = resolve_metric_anchor(
        issue_root,
        plan=plan,
        release=release,
        pin=dict(raw),
    )

    rows: list[dict[str, object]] = []
    for key in ("lifetime", "daily", "window_aggregates"):
        if (
            key in fields
            and isinstance(fields[key], str)
            and fields[key] != "error"
        ):
            raise ValueError(f"Unsupported metrics {key} result.")

    lifetime = fields.get("lifetime")
    if isinstance(lifetime, Mapping):
        rows.append(
            _metric_row(
                read_id,
                observed_at,
                field="lifetime",
                identifier="lifetime",
                payload=lifetime,
            )
        )
    elif lifetime not in (None, "error"):
        raise ValueError("Metrics lifetime must be an object, error or null.")

    daily = fields.get("daily")
    if isinstance(daily, Sequence) and not isinstance(daily, (str, bytes, bytearray)):
        for position, payload in enumerate(daily):
            if not isinstance(payload, Mapping):
                raise ValueError(  # noqa: TRY004
                    f"Metrics daily row {position} must be an object."
                )
            rows.append(
                _metric_row(
                    read_id,
                    observed_at,
                    field="day",
                    identifier=_text(payload.get("date"), f"daily[{position}].date"),
                    payload=payload,
                )
            )
    elif daily not in (None, "error"):
        raise ValueError("Metrics daily must be an array, error or null.")

    windows = fields.get("window_aggregates")
    if isinstance(windows, Mapping):
        for identifier, payload in windows.items():
            if payload is None or payload == "error":
                continue
            rows.append(
                _metric_row(
                    read_id,
                    observed_at,
                    field="window",
                    identifier=_text(identifier, "window"),
                    payload=_mapping(payload, f"window_aggregates.{identifier}"),
                )
            )
    elif windows not in (None, "error"):
        raise ValueError("Metrics window_aggregates must be an object, error or null.")

    # The anchor is validated before appending, but never included as a provider row.
    if anchor > observed_at:
        raise ValueError("Metrics observation precedes the publication anchor.")
    existing = _load_metric_rows(issue_root)
    prior = tuple(row for row in existing if row.get("read_id") == read_id)
    current = tuple(rows)
    if prior:
        if prior != current:
            raise ValueError(f"read_id {read_id!r} is already bound to different metrics.")
        return tuple(dict(row) for row in prior)

    path = issue_root / "metrics.jsonl"
    append_jsonl_lines(
        path,
        (
            json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n"
            for row in current
        ),
    )
    return tuple(dict(row) for row in current)


def resolve_metric_anchor(
    issue_root: Path,
    *,
    plan: Mapping[str, object],
    release: Mapping[str, object] | None,
    pin: Mapping[str, object],
) -> datetime:
    """Resolve and retain the verified publish anchor for a Vertex or manual issue."""
    path = issue_root / "metric_anchor.json"
    raw_pin = _mapping(pin, "pin")
    published_version = None
    if path.exists():
        retained = _mapping(
            json.loads(path.read_text(encoding="utf-8")),
            "retained metric anchor",
        )
        retained_page = _page(value=retained.get("page"))
        pin_fields = _summary_fields(raw_pin)
        actual_page = _page(
            value=raw_pin.get("page", pin_fields.get("page"))
        )
        if (
            retained_page is not None
            and actual_page is not None
            and retained_page != actual_page
        ):
            raise ValueError("Metric anchor pin belongs to another page.")
        if (
            _is_manual(plan)
            and "version" in raw_pin
            and "latest_published_version" in raw_pin
            and manual_pin_published_version(raw_pin) is None
        ):
            raise ValueError("Manual first pin is missing published version evidence.")
        return _wire_datetime(retained.get("published_at"), "metric anchor published_at")
    _require_metrics_binding(release, plan)
    if _is_manual(plan):
        published_version = manual_pin_published_version(raw_pin)
        candidate = manual_pin_publication_time(raw_pin)
        if candidate is None:
            raise ValueError("Manual first pin is missing published_at.")
        if published_version is None:
            raise ValueError("Manual first pin is missing published version evidence.")
        expected_page = _page(value=raw_pin.get("page"), pin=None)
    else:
        candidate = _release_value(release, "published_at")
        expected_page = _release_page(release)
    published_at = _wire_datetime(candidate, "published_at")
    pin_fields = _summary_fields(raw_pin)
    actual_page = _page(
        value=raw_pin.get("page", pin_fields.get("page")),
        pin=None,
    )
    if expected_page is not None and actual_page != expected_page:
        raise ValueError("Metric anchor pin belongs to another page.")
    anchor: dict[str, object] = {
        "schema_version": "3.0",
        "published_at": published_at.isoformat(),
        "publication": "manual" if _is_manual(plan) else "vertex",
        "page": {
            "site": actual_page[0],
            "list_id": actual_page[1],
            "item_id": actual_page[2],
            "file_name": actual_page[3],
        } if actual_page is not None else None,
    }
    if published_version is not None:
        anchor["published_version"] = published_version
    _write_json_atomic(path, anchor)
    return published_at


def manual_pin_published_version(pin: Mapping[str, object]) -> str | None:
    published = pin.get("latest_published_version")
    current = pin.get("version")
    if (
        not isinstance(published, str)
        or re.fullmatch(r"[1-9][0-9]*\.0", published) is None
        or not isinstance(current, str)
        or re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", current) is None
        or current.split(".")[0] != published.split(".")[0]
    ):
        return None
    return published


def manual_pin_publication_time(pin: Mapping[str, object]) -> object:
    return pin.get("latest_published_version_at") or pin.get("published_at")


def build_engagement_issue_row(
    issue_root: Path,
    *,
    release: Mapping[str, object] | None,
    plan: Mapping[str, object],
    sent: bool,
    withdrawn: bool,
) -> Mapping[str, object]:
    """Build one immutable engagement row from release-bound or manual evidence."""
    if withdrawn:
        anchor = resolve_metric_anchor(
            issue_root,
            plan=plan,
            release=release,
            pin={},
        )
        return {
            "issue": _nonnegative_int(plan.get("issue"), "issue", minimum=1),
            "publication": "manual publish" if _is_manual(plan) else "vertex",
            "anchor": anchor.isoformat(),
            "views_t7": None,
            "views_t30": None,
            "unique_viewers_t7": None,
            "unique_viewers_t30": None,
            "unique_viewers_lifetime": None,
            "wins_published": "n/a",
            "new_authors": "n/a",
            "adoptions_recorded": "n/a",
            "ved_minutes": plan.get("ved_minutes"),
            "sent": bool(sent),
            "withdrawn": True,
        }
    _require_metrics_binding(release, plan)
    anchor = resolve_metric_anchor(
        issue_root,
        plan=plan,
        release=release,
        pin={},
    )
    rows = _load_metric_rows(issue_root)
    latest = _latest_metric_rows(rows)
    windows = {
        days: _metric_window(latest, anchor=anchor, days=days)
        for days in (7, 30)
    }
    manual = _is_manual(plan)
    release_items = _release_items(release) if not manual else ()
    wins = tuple(item for item in release_items if item.get("kind") in {"story", "practice"})
    adoption_labels_value = _release_value(release, "adoption_row_labels")
    if adoption_labels_value is None:
        adoption_labels_value = plan.get("adoption_row_labels")
    adoption_labels = set(
        _strings(adoption_labels_value, "adoption_row_labels")
    )
    prior_owners = set(_strings(plan.get("prior_owner_ids"), "prior_owner_ids"))
    current_owners: set[str] = set()
    for item in wins:
        owner = item.get("owner_entity_id")
        if isinstance(owner, str) and owner.strip():
            current_owners.add(owner.strip())
    adoptions = sum(
        item.get("kind") == "update" and item.get("row_label") in adoption_labels
        for item in release_items
    )
    ved_minutes = plan.get("ved_minutes")
    if ved_minutes is not None:
        ved_minutes = _nonnegative_int(ved_minutes, "ved_minutes")
    return {
        "issue": _nonnegative_int(plan.get("issue"), "issue", minimum=1),
        "publication": "manual publish" if manual else "vertex",
        "anchor": anchor.isoformat(),
        "views_t7": windows[7][0],
        "views_t30": windows[30][0],
        "unique_viewers_t7": _window_unique(latest, "7"),
        "unique_viewers_t30": _window_unique(latest, "30"),
        "unique_viewers_lifetime": _lifetime_unique(latest),
        "wins_published": "n/a" if manual else len(wins),
        "new_authors": "n/a" if manual else len(current_owners - prior_owners),
        "adoptions_recorded": "n/a" if manual else adoptions,
        "ved_minutes": ved_minutes,
        "sent": bool(sent),
        "withdrawn": bool(withdrawn),
    }


def _summary_fields(summary: Mapping[str, object]) -> Mapping[str, object]:
    fields = summary.get("fields")
    return dict(summary) if fields is None else _mapping(fields, "summary.fields")


def _mapping(value: object, field: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{field} must be an object.")  # noqa: TRY004
    return value


def _safe_mapping(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be non-empty text.")
    return value.strip()


def _wire_datetime(value: object, field: str) -> datetime:
    raw = _text(value, field)
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as error:
        raise ValueError(f"{field} must be an ISO-8601 timestamp.") from error
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a UTC offset.")
    return parsed.astimezone(UTC)


def _nonnegative_int(value: object, field: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{field} must be an integer >= {minimum}.")
    return value


def _strings(value: object, field: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        raise ValueError(f"{field} must be an array.")  # noqa: TRY004
    return tuple(_text(item, field) for item in value)


def _is_manual(plan: Mapping[str, object]) -> bool:
    return plan.get("publication") == "manual"


def _require_metrics_binding(
    release: Mapping[str, object] | None,
    plan: Mapping[str, object],
) -> None:
    if not isinstance(plan, Mapping):
        raise ValueError("plan must be an object.")  # noqa: TRY004
    publication = plan.get("publication")
    if publication not in {"manual", "vertex"}:
        raise ValueError("plan publication must be manual or vertex.")
    if publication == "manual":
        if release is not None:
            raise ValueError("Manual metrics cannot bind to a release.")
        return
    if release is None:
        raise ValueError("Vertex metrics require a verified release.")
    if release.get("verified") is not True:
        raise ValueError("Vertex metrics require a verified release.")
    if _release_page(release) is None:
        raise ValueError("Verified release is missing its page pin.")
    if release.get("withdrawn") is True:
        raise ValueError("Latest release is withdrawn.")


def _release_value(release: Mapping[str, object] | None, field: str) -> object:
    if release is None:
        return None
    value = release.get(field)
    manifest = release.get("manifest")
    if value is None and isinstance(manifest, Mapping):
        value = manifest.get(field)
    return value


def _page(
    *,
    value: object = None,
    pin: Mapping[str, object] | None = None,
) -> tuple[str, str, str, str] | None:
    if value is None and pin is not None:
        value = pin.get("page")
    if value is None:
        return None
    raw = _mapping(value, "page")
    return (
        _text(raw.get("site"), "page.site"),
        _text(raw.get("list_id"), "page.list_id"),
        _text(raw.get("item_id"), "page.item_id"),
        _text(raw.get("file_name"), "page.file_name"),
    )


def _release_page(release: Mapping[str, object] | None) -> tuple[str, str, str, str] | None:
    if release is None:
        return None
    page_pin = _release_value(release, "page_pin")
    identity = _mapping(page_pin, "release page_pin").get("identity") if page_pin is not None else None
    if identity is None:
        binding = release.get("binding")
        if isinstance(binding, Mapping):
            bound_pin = binding.get("page_pin")
            if isinstance(bound_pin, Mapping):
                identity = bound_pin.get("identity")
    return _page(value=identity)


def _release_items(release: Mapping[str, object] | None) -> tuple[Mapping[str, object], ...]:
    value = _release_value(release, "items")
    if value is None:
        artifacts = _release_value(release, "artifacts")
        if isinstance(artifacts, Mapping):
            value = artifacts.get("items")
    if value is None:
        return ()
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        raise ValueError("Release items must be an array.")  # noqa: TRY004
    return tuple(_mapping(item, "release item") for item in value)


def _metric_row(
    read_id: str,
    observed_at: datetime,
    *,
    field: str,
    identifier: str,
    payload: Mapping[str, object],
) -> dict[str, object]:
    complete = payload.get("complete")
    if not isinstance(complete, bool):
        raise ValueError(  # noqa: TRY004
            f"Metrics {field} complete must be boolean."
        )
    values = {
        key: (
            None
            if payload.get(key) is None
            else _nonnegative_int(payload.get(key), f"{field}.{key}")
        )
        for key in ("views", "unique_viewers")
    }
    return {
        "schema_version": "3.0",
        "read_id": read_id,
        "observed_at": observed_at.isoformat(),
        field: identifier,
        **values,
        "complete": complete,
    }


def _load_metric_rows(issue_root: Path) -> tuple[Mapping[str, object], ...]:
    path = issue_root / "metrics.jsonl"
    rows = read_jsonl_records(path, repair_corruption=False)
    for row in rows:
        if row.get("schema_version") != "3.0":
            raise ValueError("Pre-v3 metrics records are refused.")
    return tuple(rows)


def _latest_metric_rows(
    rows: Sequence[Mapping[str, object]],
) -> dict[tuple[str, str], Mapping[str, object]]:
    latest: dict[tuple[str, str], Mapping[str, object]] = {}
    for row in rows:
        field = next((name for name in ("day", "lifetime", "window") if name in row), None)
        if field is None:
            continue
        key = (field, str(row[field]))
        observed = _wire_datetime(row.get("observed_at"), "metric observed_at")
        current = latest.get(key)
        if (
            current is None
            or observed >= _wire_datetime(current.get("observed_at"), "metric observed_at")
        ):
            latest[key] = row
    return latest


def _complete_count(
    row: Mapping[str, object] | None,
    field: str,
    *,
    ended_at: datetime | None = None,
) -> int | None:
    if row is None or row.get("complete") is not True:
        return None
    if ended_at is not None:
        observed_at = _wire_datetime(row.get("observed_at"), "metric observed_at")
        if ended_at > observed_at:
            return None
    value = row.get(field)
    return None if value is None else _nonnegative_int(value, f"metric {field}")


def _metric_window(
    latest: Mapping[tuple[str, str], Mapping[str, object]],
    *,
    anchor: datetime,
    days: int,
) -> tuple[int | None, int | None]:
    views: list[int] = []
    uniques: list[int] = []
    for offset in range(1, days + 1):
        day = anchor.date() + timedelta(days=offset)
        row = latest.get(("day", day.isoformat()))
        ended_at = datetime.combine(
            day + timedelta(days=1), datetime.min.time(), UTC
        )
        view = _complete_count(row, "views", ended_at=ended_at)
        unique = _complete_count(row, "unique_viewers", ended_at=ended_at)
        if view is None:
            return None, None
        views.append(view)
        if unique is not None:
            uniques.append(unique)
    return sum(views), sum(uniques) if len(uniques) == days else None


def _window_unique(
    latest: Mapping[tuple[str, str], Mapping[str, object]],
    window: str,
) -> int | None:
    return _complete_count(latest.get(("window", window)), "unique_viewers")


def _lifetime_unique(
    latest: Mapping[tuple[str, str], Mapping[str, object]],
) -> int | None:
    return _complete_count(latest.get(("lifetime", "lifetime")), "unique_viewers")


def _write_json_atomic(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, sort_keys=True, separators=(",", ":"))
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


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
    return value.astimezone(UTC)


__all__ = [
    "EngagementRow",
    "build_engagement_issue_row",
    "record_metric_summary",
    "render_engagement_markdown",
    "resolve_metric_anchor",
    "rewrite_engagement",
    "summarize_engagement",
]
