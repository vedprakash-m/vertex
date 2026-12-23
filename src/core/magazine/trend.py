from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path


def render_engagement_trend(
    rows: tuple[Mapping[str, object], ...],
) -> str:
    """Render sent, manual-publication or withdrawn issues with same-window deltas."""
    by_issue = {
        issue: row
        for row in rows
        if row.get("sent") or row.get("publication") == "manual publish"
        for issue in (_int_issue(row),)
    }
    ordered = tuple(by_issue[issue] for issue in sorted(by_issue))
    header = (
        "# Engagement trend",
        "",
        (
            "| Issue | Publication | Anchor | Views T+7 | Views T+30 | "
            "Unique viewers T+7 | Unique viewers T+30 | "
            "Unique viewers (page lifetime, includes reviewers) | Wins | "
            "New authors | Adoptions | Ved minutes |"
        ),
        "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    )
    previous: Mapping[str, object] | None = None
    rendered = list(header)
    for row in ordered:
        if row.get("withdrawn"):
            rendered.append(
                f"| {row['issue']} | withdrawn | {row['anchor']} | "
                + " | ".join(("withdrawn",) * 9)
                + " |"
            )
            previous = row
            continue
        values = (
            _delta(row, previous, "views_t7"),
            _delta(row, previous, "views_t30"),
            _delta(row, previous, "unique_viewers_t7"),
            _delta(row, previous, "unique_viewers_t30"),
            _value(row, "unique_viewers_lifetime"),
            _value(row, "wins_published"),
            _value(row, "new_authors"),
            _value(row, "adoptions_recorded"),
            _value(row, "ved_minutes"),
        )
        rendered.append(
            "| "
            + " | ".join((
                _value(row, "issue"),
                _value(row, "publication"),
                _value(row, "anchor"),
                *values,
            ))
            + " |"
        )
        previous = row
    return "\n".join(rendered) + "\n"


def rewrite_engagement_trend(
    engagement_path: Path,
    rows: tuple[Mapping[str, object], ...],
) -> Path:
    """Atomically rewrite engagement.md with metric and trend columns."""
    content = render_engagement_trend(rows)
    engagement_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = engagement_path.with_name(f".{engagement_path.name}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, engagement_path)
    finally:
        temporary.unlink(missing_ok=True)
    return engagement_path


def _value(row: Mapping[str, object], key: str) -> str:
    value = row.get(key)
    if value is None:
        return "unknown"
    return str(value)


def _int_issue(row: Mapping[str, object]) -> int:
    value = row.get("issue")
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(  # noqa: TRY004
            "Engagement trend issue must be an integer."
        )
    return value


def _delta(
    row: Mapping[str, object],
    previous: Mapping[str, object] | None,
    key: str,
) -> str:
    current = row.get(key)
    value = _value(row, key)
    if previous is None:
        return value
    prior = previous.get(key)
    if (
        current is None
        or (previous is not None and previous.get("withdrawn") is True)
        or prior is None
        or isinstance(current, bool)
        or isinstance(prior, bool)
        or not isinstance(current, int)
        or not isinstance(prior, int)
    ):
        return f"{value} (unknown)"
    absolute = current - prior
    absolute_text = f"{absolute:+d}" if absolute else "0"
    if prior == 0:
        percent = "n/a"
    else:
        percent = f"{absolute / prior * 100:+.1f}".rstrip("0").rstrip(".") + "%"
    return f"{value} ({absolute_text}, {percent})"
