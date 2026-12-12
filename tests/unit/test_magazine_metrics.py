from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
from unittest.mock import patch

import pytest

from src.core.magazine.metrics import (
    EngagementRow,
    render_engagement_markdown,
    rewrite_engagement,
    summarize_engagement,
)
from src.core.magazine.models import PageIdentity, ResolvedPerson
from src.core.magazine.receipts import MetricObservation
from src.core.magazine.store import load_edition, load_plan, resolve_issue


FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "magazine"
PUBLISHED_AT = datetime(2027, 1, 19, 18, tzinfo=timezone.utc)
PAGE = PageIdentity(
    site="https://acme.invalid",
    list_id="site-pages",
    item_id="page-1",
    file_name="Example.aspx",
)


def _issue():
    edition = load_edition(FIXTURE_ROOT / "acme", "acme_wins")
    plan = load_plan(FIXTURE_ROOT / "acme", "acme_wins", 1)
    def resolve_person(ref: str, **_kwargs) -> ResolvedPerson:
        entity_id = ref.removeprefix("person:")
        return ResolvedPerson(entity_id, entity_id.replace("_", " ").title())

    with (
        patch(
            "src.core.magazine.store._registry_documents",
            return_value=((), (), {}, FIXTURE_ROOT),
        ),
        patch(
            "src.core.magazine.store._resolve_person",
            side_effect=resolve_person,
        ),
    ):
        return resolve_issue(FIXTURE_ROOT / "acme", edition, plan)


def _metric(
    *,
    metric: str,
    interval: str,
    value: int,
    complete: bool = True,
    observed_at: datetime | None = None,
    observation_id: str = "metrics-1",
) -> MetricObservation:
    return MetricObservation(
        page=PAGE,
        observation_id=observation_id,
        observed_at=observed_at or (PUBLISHED_AT + timedelta(days=1)),
        published_at=PUBLISHED_AT,
        metric=metric,
        interval=interval,
        value=value,
        complete=complete,
    )


def _view_days(count: int) -> list[MetricObservation]:
    return [
        _metric(
            metric="views_daily",
            interval=(PUBLISHED_AT.date() + timedelta(days=offset)).isoformat(),
            value=offset,
            observed_at=PUBLISHED_AT + timedelta(days=offset),
            observation_id=f"metrics-{offset}",
        )
        for offset in range(1, count + 1)
    ]


def test_summarize_engagement_excludes_publication_day_and_daily_uniques() -> None:
    observations = [
        _metric(
            metric="views_daily",
            interval=PUBLISHED_AT.date().isoformat(),
            value=999,
        ),
        *_view_days(30),
        _metric(
            metric="unique_viewers_daily",
            interval="2027-01-20",
            value=500,
        ),
        _metric(
            metric="unique_viewers_lifetime",
            interval="lifetime",
            value=18,
        ),
    ]

    row = summarize_engagement(
        _issue(),
        observations,
        prior_owner_ids={"person_a"},
        published_at=PUBLISHED_AT,
    )

    assert row == EngagementRow(
        issue=1,
        views_t7=28,
        views_t30=465,
        unique_viewers_lifetime=18,
        wins_published=3,
        new_authors=1,
        adoptions_recorded=1,
    )


def test_complete_observation_supersedes_later_incomplete_and_repeats() -> None:
    complete = _metric(
        metric="views_daily",
        interval="2027-01-20",
        value=1,
        observed_at=PUBLISHED_AT + timedelta(days=2),
        observation_id="complete",
    )
    later_incomplete = replace(
        complete,
        observation_id="incomplete",
        observed_at=PUBLISHED_AT + timedelta(days=3),
        complete=False,
        value=2,
    )
    later_complete = replace(
        complete,
        observation_id="complete-later",
        observed_at=PUBLISHED_AT + timedelta(days=4),
        value=1,
    )
    observations = [
        later_incomplete,
        complete,
        complete,
        later_complete,
        *_view_days(7)[1:],
    ]

    row = summarize_engagement(
        _issue(),
        observations,
        prior_owner_ids=frozenset(),
        published_at=PUBLISHED_AT,
    )

    assert row.views_t7 == 28


def test_missing_or_incomplete_window_is_unknown() -> None:
    observations = _view_days(7)
    observations[6] = replace(observations[6], complete=False)

    row = summarize_engagement(
        _issue(),
        observations,
        prior_owner_ids=frozenset(),
        published_at=PUBLISHED_AT,
    )

    assert row.views_t7 is None
    assert row.views_t30 is None


def test_summarize_engagement_rejects_invalid_observations() -> None:
    with pytest.raises(ValueError, match="UTC offset"):
        summarize_engagement(
            _issue(),
            (),
            prior_owner_ids=frozenset(),
            published_at=PUBLISHED_AT.replace(tzinfo=None),
        )
    with pytest.raises(ValueError, match="negative"):
        summarize_engagement(
            _issue(),
            (_metric(
                metric="views_daily",
                interval="2027-01-20",
                value=-1,
            ),),
            prior_owner_ids=frozenset(),
            published_at=PUBLISHED_AT,
        )


def test_summarize_engagement_keeps_first_publication_anchor_across_correction() -> None:
    corrected = _metric(
        metric="views_daily",
        interval="2027-01-20",
        value=4,
        observed_at=PUBLISHED_AT + timedelta(days=2),
    )
    corrected = replace(corrected, published_at=PUBLISHED_AT + timedelta(hours=1))

    row = summarize_engagement(
        _issue(),
        (corrected,),
        prior_owner_ids=frozenset(),
        published_at=PUBLISHED_AT,
    )
    assert row.views_t7 is None


def test_rewrite_engagement_upserts_one_sorted_row(tmp_path: Path) -> None:
    path = tmp_path / "engagement.md"
    older = EngagementRow(2, 10, 40, 20, 2, 1, 3)
    current = EngagementRow(1, 7, 28, 8, 2, 2, 1)

    rewrite_engagement(path, (older,))
    rewrite_engagement(path, (current, replace(current, views_t7=11)))

    rendered = path.read_text(encoding="utf-8")
    assert rendered == render_engagement_markdown(
        (current, older, replace(current, views_t7=11))
    )
    assert "| 1 | 11 | 28 | 8 | 2 | 2 | 1 |" in rendered
    assert "| 2 | 10 | 40 | 20 | 2 | 1 | 3 |" in rendered
    assert "Unknown" in render_engagement_markdown(
        (EngagementRow(3, None, None, None, 0, 0, 0),)
    )
    path.write_text(
        render_engagement_markdown(
            (EngagementRow(3, None, None, None, 0, 0, 0),)
        ),
        encoding="utf-8",
    )
    rewrite_engagement(path, ())
    assert "Unknown" in path.read_text(encoding="utf-8")
