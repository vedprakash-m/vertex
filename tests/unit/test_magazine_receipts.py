from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from dataclasses import replace

import pytest

from src.core.ledger.source_refs import OperatorAssertionRef
from src.core.magazine.models import PageIdentity, PagePin
from src.core.magazine.normalize import normalize_canvas_json, normalize_observation
from src.core.magazine.receipts import (
    MetricObservation,
    IntentOperation,
    ObservationOutcome,
    SaveIntent,
    latest_receipt,
    load_metric_observations,
    load_receipts,
    metric_totals,
    record_draft,
    record_metrics,
    record_pin,
    record_publish,
    record_check,
    record_intent,
    readiness,
    record_sent,
)


SITE = "https://acme.invalid/sites/wins"
PAGE = {
    "site": SITE,
    "list_id": "pages-list",
    "item_id": "12",
    "file_name": "issue.aspx",
}
RECORDED = OperatorAssertionRef(
    asserted_by="test-operator",
    asserted_at=datetime(2027, 1, 19, 18, 31, tzinfo=timezone.utc),
    principal="test-principal",
)
EXPECTED_PAYLOAD = {
    "title": "Synthetic wins",
    "topic": "Edition 1",
    "description": "Synthetic description",
    "banner": {"url": "/sites/wins/banner.png", "alt": "Synthetic banner"},
    "sections": [
        {
            "columns": 1,
            "zone_emphasis": "none",
            "web_parts": [
                {
                    "type": "text",
                    "text": "Synthetic content",
                    "links": [],
                    "styles": [],
                }
            ],
        }
    ],
}


def _readback(
    observation_id: str,
    *,
    observed_at: str = "2027-01-19T18:30:00Z",
    version: str = "2.0",
    payload: dict[str, object] | None = None,
    published: bool = False,
    newer_draft: bool = False,
    approved: bool = True,
    render_digest: str | None = None,
    analytics: dict[str, object] | None = None,
) -> dict[str, object]:
    publication = {
        "published_version": version if published else None,
        "latest_published_version": version if published else None,
        "published_at": "2027-01-19T18:00:00Z" if published else None,
        "approved": approved if published else None,
    }
    if render_digest is not None:
        publication["render_digest"] = render_digest
    return {
        "schema_version": "1.0",
        "observation_id": observation_id,
        "observed_at": observed_at,
        "page": PAGE.copy(),
        "page_version": version,
        "has_newer_draft": newer_draft,
        "publication": publication,
        "checkout": None,
        "payload": payload or EXPECTED_PAYLOAD,
        "render_digest": render_digest,
        "analytics": analytics or {},
    }


def _load(path: Path) -> list[dict[str, object]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_pin_refuses_another_page_and_duplicate_observation_is_a_noop(
    tmp_path: Path,
) -> None:
    path = tmp_path / "receipts.jsonl"
    wrong = _readback("obs-wrong")
    wrong["page"] = {**PAGE, "item_id": "99"}
    with pytest.raises(ValueError, match="page identity"):
        record_pin(path, wrong, expected_page=PAGE, recorded=RECORDED)

    first = record_pin(path, _readback("obs-pin"), expected_page=PAGE, recorded=RECORDED)
    identity = PageIdentity(**PAGE)
    duplicate = record_pin(
        path,
        _readback("obs-pin"),
        expected_page=PagePin(identity=identity),
        recorded=RECORDED,
    )

    assert duplicate == first
    assert duplicate.page == identity
    assert duplicate.page_version == "2.0"
    assert len(_load(path)) == 1
    assert _load(path)[0]["outcome"] == "match"
    assert load_receipts(path) == (first,)


def test_pin_preserves_raw_layout_fingerprint(tmp_path: Path) -> None:
    path = tmp_path / "receipts.jsonl"
    readback = _readback("obs-layout")
    payload = readback["payload"]
    assert isinstance(payload, dict)
    payload["layout"] = "<div>pinned layout</div>"

    pin = record_pin(path, readback, expected_page=PAGE, recorded=RECORDED)

    assert pin.layout_fingerprint == hashlib.sha256(
        b"<div>pinned layout</div>"
    ).hexdigest()


def test_pin_accepts_normalized_observation_without_raw_layout(
    tmp_path: Path,
) -> None:
    observation = normalize_observation(_readback("obs-normalized"))
    pin = record_pin(
        tmp_path / "receipts.jsonl",
        observation,
        expected_page=PAGE,
        recorded=RECORDED,
    )
    assert pin.layout_fingerprint is None


def test_draft_readback_closes_matching_save_intent(tmp_path: Path) -> None:
    path = tmp_path / "receipts.jsonl"
    readback = _readback("obs-pin")
    payload = readback["payload"]
    assert isinstance(payload, dict)
    payload["layout"] = "<div>pinned layout</div>"
    pin = record_pin(path, readback, expected_page=PAGE, recorded=RECORDED)
    assert pin.layout_fingerprint is not None
    intent = SaveIntent(
        schema_version="2.0",
        intent_id="intent-save",
        operation=IntentOperation.SAVE,
        principal=str(RECORDED.principal),
        created_at=RECORDED.asserted_at,
        expires_at=RECORDED.asserted_at + timedelta(hours=24),
        page=pin.page,
        pin_epoch=pin.pin_epoch,
        expected_version=pin.page_version or "2.0",
        layout_fingerprint=pin.layout_fingerprint,
        payload_fingerprint="f" * 64,
        render_digest="e" * 64,
        recorded=RECORDED,
    )
    record_intent(path, intent)
    draft_readback = _readback(
        "obs-draft-intent",
        version="2.1",
        render_digest="e" * 64,
    )
    draft_payload = draft_readback["payload"]
    assert isinstance(draft_payload, dict)
    draft_payload["layout"] = "<div>pinned layout</div>"
    draft_readback.update({
        "intent_id": intent.intent_id,
        "payload_fingerprint": intent.payload_fingerprint,
        "layout_fingerprint": intent.layout_fingerprint,
        "outcome": ObservationOutcome.MATCH.value,
    })

    draft = record_draft(
        path,
        draft_readback,
        expected_page=pin.page,
        expected_projection=normalize_canvas_json(EXPECTED_PAYLOAD, SITE),
        render_digest=intent.render_digest,
        recorded=RECORDED,
    )

    assert draft.intent_id == intent.intent_id
    assert readiness(
        load_receipts(path, include_intents=True), now=RECORDED.asserted_at
    ).open_intents == ()


def test_draft_readback_rejects_non_string_intent_id(tmp_path: Path) -> None:
    readback = _readback("obs-invalid-intent", render_digest="render-a")
    readback["intent_id"] = 42
    with pytest.raises(ValueError, match="intent_id"):
        record_draft(
            tmp_path / "receipts.jsonl",
            readback,
            expected_page=PAGE,
            expected_projection=normalize_canvas_json(EXPECTED_PAYLOAD, SITE),
            render_digest="render-a",
            recorded=RECORDED,
        )


def test_load_receipts_returns_empty_for_absent_and_empty_files(tmp_path: Path) -> None:
    path = tmp_path / "receipts.jsonl"
    assert load_receipts(path) == ()
    path.write_text("", encoding="utf-8")
    assert load_receipts(path) == ()


def test_load_receipts_defaults_legacy_draft_committed_to_false(tmp_path: Path) -> None:
    path = tmp_path / "receipts.jsonl"
    legacy = {
        "schema_version": "3.0", "record_type": "observation", "kind": "draft",
        "intent_id": "intent-legacy", "observed_at": "2027-01-19T18:30:00Z",
        "outcome": "failed", "version": "2.1", "pin_epoch": 1, "page": PAGE,
    }
    path.write_text(json.dumps(legacy) + "\n", encoding="utf-8")
    assert load_receipts(path)[0].draft_committed is False
    path.write_text(json.dumps({**legacy, "draft_committed": None}) + "\n", encoding="utf-8")
    assert load_receipts(path)[0].draft_committed is None


def test_load_receipts_skips_known_non_receipt_journal_rows(
    tmp_path: Path,
) -> None:
    path = tmp_path / "receipts.jsonl"
    receipt = record_pin(
        path,
        _readback("obs-pin"),
        expected_page=PAGE,
        recorded=RECORDED,
    )
    with path.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {
                    "schema_version": "3.0",
                    "record_type": "ved_minutes",
                    "step": "approve-save",
                    "elapsed_seconds": 1,
                    "recorded_at": RECORDED.asserted_at.isoformat(),
                }
            )
            + "\n"
        )

    assert load_receipts(path) == (receipt,)


def test_load_receipts_preserves_append_order_for_equal_times(tmp_path: Path) -> None:
    path = tmp_path / "receipts.jsonl"
    first = record_pin(path, _readback("obs-first"), expected_page=PAGE, recorded=RECORDED)
    second = record_pin(path, _readback("obs-second"), expected_page=PAGE, recorded=RECORDED)

    assert load_receipts(path) == (first, second)
    assert latest_receipt(load_receipts(path), "pin") == second


def test_load_receipts_ignores_non_observation_lifecycle_rows(
    tmp_path: Path,
) -> None:
    path = tmp_path / "receipts.jsonl"
    pin = record_pin(
        path,
        _readback("obs-pin"),
        expected_page=PAGE,
        recorded=RECORDED,
    )
    with path.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {
                    "schema_version": "3.0",
                    "record_type": "send_attempt",
                    "attempt_id": "send-1",
                }
            )
            + "\n"
        )
        handle.write(
            json.dumps(
                {
                    "schema_version": "3.0",
                    "record_type": "qa",
                    "result": "pass",
                }
            )
            + "\n"
        )

    assert load_receipts(path) == (pin,)
    assert load_receipts(path, include_intents=True) == (pin,)


def test_load_receipts_refuses_corrupt_jsonl_without_modification(tmp_path: Path) -> None:
    path = tmp_path / "receipts.jsonl"
    corrupt = b'{"schema_version":"1.0"\n'
    path.write_bytes(corrupt)

    with pytest.raises(json.JSONDecodeError):
        load_receipts(path)
    assert path.read_bytes() == corrupt


def test_draft_failure_then_match_uses_latest_observation_order(
    tmp_path: Path,
) -> None:
    path = tmp_path / "receipts.jsonl"
    expected = normalize_canvas_json(EXPECTED_PAYLOAD, SITE)
    changed = dict(EXPECTED_PAYLOAD)
    changed["title"] = "Changed"

    failed = record_draft(
        path,
        _readback("obs-fail", observed_at="2027-01-19T18:31:00Z", payload=changed),
        expected_page=PAGE,
        expected_projection=expected,
        render_digest="render-a",
        recorded=RECORDED,
    )
    matched = record_draft(
        path,
        _readback(
            "obs-match",
            observed_at="2027-01-19T18:32:00Z",
            render_digest="render-a",
        ),
        expected_page=PAGE,
        expected_projection=expected,
        render_digest="render-a",
        recorded=RECORDED,
    )
    later_failure = record_draft(
        path,
        _readback(
            "obs-later-fail",
            observed_at="2027-01-19T18:33:00Z",
            payload=changed,
            render_digest="render-a",
        ),
        expected_page=PAGE,
        expected_projection=expected,
        render_digest="render-a",
        recorded=RECORDED,
    )

    assert failed.result == "fail"
    assert matched.result == "match"
    assert matched.page_version == "2.0"
    assert latest_receipt([matched, failed, later_failure], "draft") == later_failure


def test_draft_readback_at_expected_version_is_no_change(tmp_path: Path) -> None:
    path = tmp_path / "receipts.jsonl"
    record_pin(path, _readback("obs-pin"), expected_page=PAGE, recorded=RECORDED)
    draft = record_draft(
        path,
        _readback("obs-no-change", render_digest="render-a"),
        expected_page=PAGE,
        expected_projection=normalize_canvas_json(EXPECTED_PAYLOAD, SITE),
        render_digest="render-a",
        recorded=RECORDED,
    )
    assert draft.result == "no_change"
    assert latest_receipt(load_receipts(path), "draft") == draft


def test_check_matches_projection_without_advancing_expected_version(
    tmp_path: Path,
) -> None:
    path = tmp_path / "receipts.jsonl"
    pin = record_pin(
        path, _readback("obs-pin"), expected_page=PAGE, recorded=RECORDED
    )
    check = record_check(
        path,
        _readback("obs-check", version="2.1"),
        expected_page=PAGE,
        expected_projection=normalize_canvas_json(EXPECTED_PAYLOAD, SITE),
        render_digest="render-a",
        recorded=RECORDED,
    )
    assert check.mode == "check"
    assert check.result == "match"
    assert check.pin_epoch == pin.pin_epoch
    assert latest_receipt(load_receipts(path), "pin") == pin


def test_publish_does_not_require_save_script_digest(tmp_path: Path) -> None:
    path = tmp_path / "receipts.jsonl"
    published = record_publish(
        path,
        _readback("obs-publish", published=True),
        expected_page=PAGE,
        expected_projection=normalize_canvas_json(EXPECTED_PAYLOAD, SITE),
        archive_digest="archive-a",
        render_digest="render-a",
        recorded=RECORDED,
    )
    assert published.result == "match"


def test_readiness_requires_new_pin_after_publish_and_fresh_post_publish_check(
    tmp_path: Path,
) -> None:
    path = tmp_path / "receipts.jsonl"
    record_pin(path, _readback("obs-pin"), expected_page=PAGE, recorded=RECORDED)
    record_draft(
        path,
        _readback(
            "obs-draft",
            observed_at="2027-01-19T18:31:00Z",
            version="2.1",
            render_digest="render-a",
        ),
        expected_page=PAGE,
        expected_projection=normalize_canvas_json(EXPECTED_PAYLOAD, SITE),
        render_digest="render-a",
        recorded=RECORDED,
    )
    record_check(
        path,
        _readback("obs-precheck", observed_at="2027-01-19T18:32:00Z"),
        expected_page=PAGE,
        expected_projection=normalize_canvas_json(EXPECTED_PAYLOAD, SITE),
        render_digest="render-a",
        recorded=RECORDED,
    )
    assert readiness(load_receipts(path), now=RECORDED.asserted_at).ready_to_publish
    record_publish(
        path,
        _readback(
            "obs-publish",
            observed_at="2027-01-19T18:33:00Z",
            version="3.0",
            published=True,
        ),
        expected_page=PAGE,
        expected_projection=normalize_canvas_json(EXPECTED_PAYLOAD, SITE),
        archive_digest="archive-a",
        render_digest="render-a",
        recorded=RECORDED,
    )
    after_publish = readiness(load_receipts(path), now=RECORDED.asserted_at)
    assert after_publish.ready_for_save is False
    assert after_publish.ready_to_send is False
    record_check(
        path,
        _readback(
            "obs-postcheck",
            observed_at="2027-01-19T18:34:00Z",
            version="3.0",
            published=True,
        ),
        expected_page=PAGE,
        expected_projection=normalize_canvas_json(EXPECTED_PAYLOAD, SITE),
        render_digest="render-a",
        recorded=RECORDED,
    )
    assert readiness(load_receipts(path), now=RECORDED.asserted_at).ready_to_send


@pytest.mark.parametrize(
    ("mutation", "reason"),
    [
        ({"published": False}, "published"),
        ({"published": True, "approved": False}, "approval"),
        ({"published": True, "newer_draft": True}, "newer draft"),
    ],
)
def test_publish_refuses_without_positive_provider_evidence(
    tmp_path: Path, mutation: dict[str, object], reason: str,
) -> None:
    with pytest.raises(ValueError, match=reason):
        record_publish(
            tmp_path / "receipts.jsonl",
            _readback("obs-publish", **mutation),  # type: ignore[arg-type]
            expected_page=PAGE,
            expected_projection=normalize_canvas_json(EXPECTED_PAYLOAD, SITE),
            archive_digest="archive-a",
            render_digest="render-a",
            recorded=RECORDED,
        )


@pytest.mark.parametrize(
    ("published", "latest", "current", "published_at"),
    [
        ("2.0", "1.0", "2.0", "2027-01-19T18:00:00Z"),
        ("2.0", "2.0", "3.0", "2027-01-19T18:00:00Z"),
        ("draft", "draft", "draft", "2027-01-19T18:00:00Z"),
        ("2.1", "2.1", "2.1", "2027-01-19T18:00:00Z"),
        ("2.0", "2.0", "2.0", None),
    ],
)
def test_publish_rejects_invalid_version_evidence(
    tmp_path: Path,
    published: str,
    latest: str,
    current: str,
    published_at: str | None,
) -> None:
    readback = _readback("obs-publish", published=True, version=current)
    publication = readback["publication"]
    assert isinstance(publication, dict)
    publication.update({
        "published_version": published,
        "latest_published_version": latest,
        "published_at": published_at,
    })
    with pytest.raises(ValueError):
        record_publish(
            tmp_path / "receipts.jsonl",
            readback,
            expected_page=PAGE,
            expected_projection=normalize_canvas_json(EXPECTED_PAYLOAD, SITE),
            archive_digest="archive-a",
            render_digest="render-a",
            recorded=RECORDED,
        )


def test_publish_match_is_bound_to_release_and_send_requires_latest_match(
    tmp_path: Path,
) -> None:
    path = tmp_path / "receipts.jsonl"
    publish = record_publish(
        path,
        _readback("obs-publish", published=True, render_digest="render-a"),
        expected_page=PAGE,
        expected_projection=normalize_canvas_json(EXPECTED_PAYLOAD, SITE),
        archive_digest="archive-a",
        render_digest="render-a",
        recorded=RECORDED,
    )

    sent = record_sent(
        path,
        "sent",
        archive_digest="archive-a",
        publish_observation_id=publish.observation_id,
        audience_id="engineering",
        active_minutes=35,
        recorded=RECORDED,
    )
    assert sent.result == "sent"
    assert sent.archive_digest == "archive-a"

    with pytest.raises(ValueError, match="latest publish"):
        record_sent(
            path,
            "sent",
            archive_digest="archive-other",
            publish_observation_id="obs-other",
            audience_id="engineering",
            active_minutes=1,
            recorded=RECORDED,
        )


def test_metrics_deduplicate_and_exclude_publication_day(tmp_path: Path) -> None:
    path = tmp_path / "metrics.jsonl"
    metrics = record_metrics(
        path,
        _readback(
            "obs-metrics",
            published=True,
            analytics={
                "views_daily": [
                    {"interval": "2027-01-19", "value": 99, "complete": True},
                    {"interval": "2027-01-20", "value": 5, "complete": True},
                    {"interval": "2027-01-21", "value": 7, "complete": False},
                ],
                "unique_viewers_daily": [
                    {"interval": "2027-01-20", "value": 3, "complete": True},
                    {"interval": "2027-01-21", "value": 4, "complete": True},
                ],
                "unique_viewers_lifetime": {
                    "interval": "lifetime",
                    "value": 18,
                    "complete": True,
                },
            },
        ),
        recorded=RECORDED,
    )
    repeated = record_metrics(
        path,
        _readback(
            "obs-metrics",
            published=True,
            analytics={
                "views_daily": [
                    {"interval": "2027-01-20", "value": 5, "complete": True},
                ],
            },
        ),
        recorded=RECORDED,
    )

    assert all(isinstance(metric, MetricObservation) for metric in metrics)
    assert repeated == ()
    totals = metric_totals(
        metrics,
        published_at=datetime(2027, 1, 19, 18, 0, tzinfo=timezone.utc),
    )
    assert totals["views"] == 5
    assert totals["complete_days"] == 1
    assert totals["unique_viewers_daily"] is None
    assert totals["unique_viewers_lifetime"] == 18
    assert load_metric_observations(path) == metrics


def test_metric_observation_id_rejects_conflicting_rows(tmp_path: Path) -> None:
    path = tmp_path / "metrics.jsonl"
    first = _readback(
        "obs-metric-conflict",
        published=True,
        analytics={
            "views_daily": {
                "interval": "2027-01-20",
                "value": 5,
                "complete": True,
            },
        },
    )
    record_metrics(path, first, recorded=RECORDED)
    changed = _readback(
        "obs-metric-conflict",
        published=True,
        analytics={
            "views_daily": {
                "interval": "2027-01-20",
                "value": 6,
                "complete": True,
            },
        },
    )
    with pytest.raises(ValueError, match="already bound"):
        record_metrics(path, changed, recorded=RECORDED)


def test_metrics_accept_verified_publication_while_newer_draft_exists(
    tmp_path: Path,
) -> None:
    metrics = record_metrics(
        tmp_path / "metrics.jsonl",
        _readback(
            "obs-newer-draft",
            published=True,
            newer_draft=True,
            analytics={
                "unique_viewers_lifetime": {
                    "interval": "lifetime",
                    "value": 9,
                    "complete": True,
                },
            },
        ),
        recorded=RECORDED,
    )
    assert metrics[0].value == 9


def test_load_metric_observations_handles_empty_and_corrupt_files(
    tmp_path: Path,
) -> None:
    path = tmp_path / "metrics.jsonl"
    assert load_metric_observations(path) == ()
    path.write_text("", encoding="utf-8")
    assert load_metric_observations(path) == ()
    path.write_bytes(b'{"schema_version":"1.0"\n')
    with pytest.raises(json.JSONDecodeError):
        load_metric_observations(path)


@pytest.mark.parametrize(
    "record",
    [
        {"schema_version": "3.0"},
        {"mode": "other"},
        {"result": "other"},
        {"page": []},
        {"recorded": []},
        {"active_minutes": "one"},
    ],
)
def test_malformed_receipt_history_is_rejected(
    tmp_path: Path, record: dict[str, object],
) -> None:
    path = tmp_path / "receipts.jsonl"
    base = _readback("obs-pin")
    record_pin(path, base, expected_page=PAGE, recorded=RECORDED)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload.update(record)
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    with pytest.raises(ValueError):
        record_pin(path, _readback("obs-next"), expected_page=PAGE, recorded=RECORDED)


def test_duplicate_draft_observation_rejects_changed_content(tmp_path: Path) -> None:
    path = tmp_path / "receipts.jsonl"
    draft = record_draft(
        path,
        _readback("obs-draft", render_digest="render-a"),
        expected_page=PAGE,
        expected_projection=normalize_canvas_json(EXPECTED_PAYLOAD, SITE),
        render_digest="render-a",
        recorded=RECORDED,
    )
    with pytest.raises(ValueError, match="already bound"):
        record_draft(
            path,
            _readback(
                "obs-draft",
                observed_at="2027-01-20T00:00:00Z",
                payload={**EXPECTED_PAYLOAD, "title": "Later changed"},
                render_digest="render-a",
            ),
            expected_page=PAGE,
            expected_projection=normalize_canvas_json(EXPECTED_PAYLOAD, SITE),
            render_digest="render-a",
            recorded=RECORDED,
        )
    assert len(path.read_text(encoding="utf-8").splitlines()) == 1


def test_receipt_writer_rejects_invalid_operator(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="OperatorAssertionRef"):
        record_pin(
            tmp_path / "receipts.jsonl",
            _readback("obs-pin"),
            expected_page=PAGE,
            recorded=object(),  # type: ignore[arg-type]
        )


@pytest.mark.parametrize("result", ["", "match", "other"])
def test_send_rejects_invalid_result(tmp_path: Path, result: str) -> None:
    with pytest.raises(ValueError, match="Send result"):
        record_sent(
            tmp_path / "receipts.jsonl",
            result,
            archive_digest="archive-a",
            publish_observation_id="obs-publish",
            audience_id="engineering",
            active_minutes=1,
            recorded=RECORDED,
        )


def test_send_rejects_negative_active_minutes(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="active_minutes"):
        record_sent(
            tmp_path / "receipts.jsonl",
            "sent",
            archive_digest="archive-a",
            publish_observation_id="obs-publish",
            audience_id="engineering",
            active_minutes=-1,
            recorded=RECORDED,
        )


def test_unknown_send_warns_and_failed_send_does_not_claim_sent(
    tmp_path: Path,
) -> None:
    path = tmp_path / "receipts.jsonl"
    publish = record_publish(
        path,
        _readback("obs-publish", published=True, render_digest="render-a"),
        expected_page=PAGE,
        expected_projection=normalize_canvas_json(EXPECTED_PAYLOAD, SITE),
        archive_digest="archive-a",
        render_digest="render-a",
        recorded=RECORDED,
    )

    with pytest.warns(RuntimeWarning, match="unknown"):
        unknown = record_sent(
            path,
            "unknown",
            archive_digest="archive-a",
            publish_observation_id=publish.observation_id,
            audience_id="engineering",
            active_minutes=None,
            recorded=RECORDED,
        )
    assert unknown.result == "unknown"
    assert latest_receipt([publish, unknown], "send") == unknown


@pytest.mark.parametrize(
    "analytics",
    [
        {"views_daily": "bad"},
        {"views_daily": [{"interval": "2027-01-20", "value": True, "complete": True}]},
        {"views_daily": [{"interval": 5, "value": 1, "complete": True}]},
        {"views_daily": [{"interval": "2027-01-20", "value": 1, "complete": 1}]},
    ],
)
def test_metrics_reject_invalid_analytics(
    tmp_path: Path, analytics: dict[str, object],
) -> None:
    with pytest.raises(ValueError):
        record_metrics(
            tmp_path / "metrics.jsonl",
            _readback("obs-metrics", published=True, analytics=analytics),
            recorded=RECORDED,
        )


def test_complete_metric_supersedes_incomplete_and_exact_day_is_not_viewed(
    tmp_path: Path,
) -> None:
    del tmp_path
    published_at = datetime(2027, 1, 19, 18, tzinfo=timezone.utc)
    incomplete = MetricObservation(
        page=PAGE,
        observation_id="obs-incomplete",
        observed_at=datetime(2027, 1, 20, tzinfo=timezone.utc),
        published_at=published_at,
        metric="views_daily",
        interval="2027-01-20",
        value=2,
        complete=False,
    )
    publication_day = replace(incomplete, interval="2027-01-19", complete=True)
    complete = replace(
        incomplete,
        observation_id="obs-complete",
        observed_at=datetime(2027, 1, 21, tzinfo=timezone.utc),
        value=8,
        complete=True,
    )
    later_incomplete = replace(
        incomplete,
        observation_id="obs-later-incomplete",
        observed_at=datetime(2027, 1, 22, tzinfo=timezone.utc),
        value=3,
    )

    totals = metric_totals(
        [incomplete, complete, later_incomplete, publication_day],
        published_at=published_at,
    )
    assert totals["views"] == 8
    assert totals["complete_days"] == 1

    assert metric_totals([], published_at=published_at) == {
        "views": None,
        "complete_days": 0,
        "unique_viewers_daily": None,
        "unique_viewers_lifetime": None,
    }


def test_non_json_receipt_and_metric_journals_are_rejected(tmp_path: Path) -> None:
    receipts = tmp_path / "receipts.jsonl"
    receipts.write_text("[]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Receipt journal"):
        record_pin(
            receipts,
            _readback("obs-pin"),
            expected_page=PAGE,
            recorded=RECORDED,
        )

    metrics = tmp_path / "metrics.jsonl"
    metrics.write_text("[]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Metric journal"):
        record_metrics(
            metrics,
            _readback("obs-metrics", published=True),
            recorded=RECORDED,
        )


def test_invalid_interval_is_not_counted_as_a_complete_day() -> None:
    published_at = datetime(2027, 1, 19, 18, tzinfo=timezone.utc)
    totals = metric_totals(
        [
            MetricObservation(
                PAGE,
                "obs-metrics",
                datetime(2027, 1, 20, tzinfo=timezone.utc),
                published_at,
                "views_daily",
                "unknown",
                7,
                True,
            )
        ],
        published_at=published_at,
    )
    assert totals["views"] is None
