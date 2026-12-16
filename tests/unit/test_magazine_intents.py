from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

import pytest

import src.core.magazine.bundle as magazine_bundle
from src.core.ledger.source_refs import OperatorAssertionRef
from src.core.magazine.bundle import DRAFT_VISIBILITY_ANSWER, DraftVisibilityApproval, issue_save_script
from src.core.magazine.models import PageIdentity, PagePin
from src.core.magazine.receipts import (
    IntentOperation,
    ObservationMode,
    ObservationOutcome,
    SaveIntent,
    close_intent,
    latest_observation,
    load_intents,
    load_receipts,
    readiness,
    record_intent,
    record_pin,
)


NOW = datetime(2027, 1, 19, 18, 30, tzinfo=timezone.utc)
PAGE = PageIdentity(
    site="https://acme.invalid/sites/wins",
    list_id="pages-list",
    item_id="12",
    file_name="issue.aspx",
)
RECORDED = OperatorAssertionRef(
    asserted_by="test-operator",
    asserted_at=NOW,
    principal="operator@example.invalid",
)
FINGERPRINT = "a" * 64


def _intent(*, intent_id: str = "intent-1") -> SaveIntent:
    return SaveIntent(
        schema_version="2.0",
        intent_id=intent_id,
        operation=IntentOperation.SAVE,
        principal="operator@example.invalid",
        created_at=NOW,
        expires_at=NOW + timedelta(hours=24),
        page=PAGE,
        pin_epoch=1,
        expected_version="2.0",
        layout_fingerprint=FINGERPRINT,
        payload_fingerprint=FINGERPRINT,
        render_digest=FINGERPRINT,
        recorded=RECORDED,
    )


def _artifacts(payload: dict[str, object]):
    class Mode:
        value = "issue"

    class Manifest:
        render_digest = FINGERPRINT

    class Artifacts:
        mode = Mode()
        payload_json = json.dumps(payload, sort_keys=True).encode("utf-8")
        manifest = Manifest()

    return Artifacts()


def test_intent_is_append_only_and_conflicting_reuse_is_rejected(
    tmp_path: Path,
) -> None:
    path = tmp_path / "receipts.jsonl"
    intent = _intent()

    assert record_intent(path, intent) == intent
    assert record_intent(path, intent) == intent
    assert load_intents(path) == (intent,)
    assert len(path.read_text(encoding="utf-8").splitlines()) == 1

    with pytest.raises(ValueError, match="already bound"):
        record_intent(path, replace(intent, expected_version="3.0"))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda intent: replace(intent, schema_version="1.0"), "schema version"),
        (lambda intent: replace(intent, operation="other"), "save intents"),
        (lambda intent: replace(intent, intent_id=""), "ID"),
        (lambda intent: replace(intent, principal=""), "principal"),
        (
            lambda intent: replace(
                intent, created_at=intent.created_at.replace(tzinfo=None)
            ),
            "UTC offset",
        ),
        (
            lambda intent: replace(intent, expires_at=intent.created_at),
            "expiry",
        ),
        (
            lambda intent: replace(
                intent, expires_at=intent.created_at + timedelta(hours=25)
            ),
            "24 hours",
        ),
        (lambda intent: replace(intent, pin_epoch=0), "pin_epoch"),
        (lambda intent: replace(intent, render_digest="z" * 64), "SHA-256"),
    ],
)
def test_record_intent_rejects_invalid_bindings(
    tmp_path: Path,
    change,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        record_intent(tmp_path / "receipts.jsonl", change(_intent()))


def test_close_intent_requires_exact_binding_and_appends_v2_observation(
    tmp_path: Path,
) -> None:
    path = tmp_path / "receipts.jsonl"
    intent = record_intent(path, _intent())

    observation = close_intent(
        path,
        intent_id=intent.intent_id,
        observation_id="observation-1",
        outcome=ObservationOutcome.MATCH,
        observed_at=NOW + timedelta(minutes=2),
        page=PAGE,
        page_version="2.1",
        payload_fingerprint=intent.payload_fingerprint,
        layout_fingerprint=intent.layout_fingerprint,
        render_digest=intent.render_digest,
        recorded=RECORDED,
    )

    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert rows[1]["record_type"] == "observation"
    assert rows[1]["schema_version"] == "2.0"
    assert rows[1]["intent_id"] == intent.intent_id
    assert rows[1]["outcome"] == "match"
    assert observation.pin_epoch == intent.pin_epoch
    assert readiness(load_receipts(path), now=NOW).open_intents == ()

    with pytest.raises(ValueError, match="already closed|open intent"):
        close_intent(
            path,
            intent_id=intent.intent_id,
            observation_id="observation-2",
            outcome=ObservationOutcome.MATCH,
            observed_at=NOW + timedelta(minutes=3),
            page=PAGE,
            page_version="2.1",
            payload_fingerprint=intent.payload_fingerprint,
            layout_fingerprint=intent.layout_fingerprint,
            render_digest=intent.render_digest,
            recorded=RECORDED,
        )


def test_close_intent_rejects_target_fingerprint_or_epoch_drift(
    tmp_path: Path,
) -> None:
    path = tmp_path / "receipts.jsonl"
    intent = record_intent(path, _intent())

    with pytest.raises(ValueError, match="binding|fingerprint"):
        close_intent(
            path,
            intent_id=intent.intent_id,
            observation_id="observation-bad",
            outcome=ObservationOutcome.MATCH,
            observed_at=NOW + timedelta(minutes=1),
            page=PAGE,
            page_version="2.1",
            payload_fingerprint="b" * 64,
            layout_fingerprint=intent.layout_fingerprint,
            render_digest=intent.render_digest,
            recorded=RECORDED,
        )
    assert readiness(
        load_receipts(path, include_intents=True), now=NOW
    ).open_intents == (intent,)


def test_latest_observation_filters_old_epochs_and_readiness_reports_expiry(
    tmp_path: Path,
) -> None:
    path = tmp_path / "receipts.jsonl"
    older = close_intent(
        path,
        intent_id=record_intent(path, _intent(intent_id="old-intent")).intent_id,
        observation_id="old-observation",
        outcome=ObservationOutcome.MATCH,
        observed_at=NOW,
        page=PAGE,
        page_version="2.1",
        payload_fingerprint=FINGERPRINT,
        layout_fingerprint=FINGERPRINT,
        render_digest=FINGERPRINT,
        recorded=RECORDED,
    )
    current_intent = record_intent(path, _intent(intent_id="current-intent"))
    current = close_intent(
        path,
        intent_id=current_intent.intent_id,
        observation_id="current-observation",
        outcome=ObservationOutcome.FAIL,
        observed_at=NOW + timedelta(minutes=1),
        page=PAGE,
        page_version="2.1",
        payload_fingerprint=FINGERPRINT,
        layout_fingerprint=FINGERPRINT,
        render_digest=FINGERPRINT,
        recorded=RECORDED,
    )

    assert latest_observation(
        load_receipts(path), ObservationMode.DRAFT, pin_epoch=1
    ) == current
    state = readiness(load_receipts(path), now=NOW + timedelta(hours=25))
    assert older.pin_epoch == current.pin_epoch == 1
    assert state.ready_for_save is False
    assert state.open_intents == ()
    assert "failed" not in " ".join(state.blocked_by)


def test_readiness_releases_expired_open_intent_for_retry(
    tmp_path: Path,
) -> None:
    path = tmp_path / "receipts.jsonl"
    intent = record_intent(path, _intent())

    state = readiness(
        load_receipts(path, include_intents=True),
        now=NOW + timedelta(hours=25),
    )
    assert state.open_intents == ()
    assert state.ready_for_save is False
    assert all("expired save intent" not in reason for reason in state.blocked_by)


def test_latest_pin_epoch_wins_over_delayed_observation_time(
    tmp_path: Path,
) -> None:
    path = tmp_path / "receipts.jsonl"
    readback = {
        "schema_version": "1.0",
        "observation_id": "pin-one",
        "observed_at": NOW.isoformat(),
        "page": {
            "site": PAGE.site,
            "list_id": PAGE.list_id,
            "item_id": PAGE.item_id,
            "file_name": PAGE.file_name,
        },
        "page_version": "2.0",
        "has_newer_draft": False,
        "publication": {
            "published_version": None,
            "latest_published_version": None,
            "published_at": None,
            "approved": None,
        },
        "checkout": None,
        "payload": {
            "title": "Synthetic",
            "topic": "",
            "description": "",
            "banner": {"url": "", "alt": ""},
            "sections": [],
        },
        "analytics": {},
    }
    first = record_pin(
        path, readback, expected_page=PagePin(PAGE), recorded=RECORDED
    )
    delayed = {
        **readback,
        "observation_id": "pin-two",
        "observed_at": (NOW - timedelta(minutes=1)).isoformat(),
        "page_version": "2.1",
    }
    second = record_pin(
        path, delayed, expected_page=PagePin(PAGE), recorded=RECORDED
    )

    state = readiness(load_receipts(path, include_intents=True), now=NOW)
    assert first.pin_epoch == 1
    assert second.pin_epoch == 2
    assert state.latest_pin == second
    assert state.pin_epoch == 2


def test_save_script_binds_intent_and_uses_sharepoint_body_shape(
    tmp_path: Path,
) -> None:
    del tmp_path
    payload = {
        "schema_version": "1.0",
        "title": "Synthetic title",
        "topic": "Synthetic topic",
        "description": "Synthetic description",
        "banner": {"url": "/banner.png", "alt": "Banner"},
        "canvas": [{"controlType": 4}],
        "layout": json.dumps([{
            "webPartData": {
                "properties": {
                    "title": "Synthetic title",
                    "topicHeader": "Synthetic topic",
                    "showTopicHeader": True,
                }
            }
        }], separators=(",", ":"), sort_keys=True),
    }
    sharepoint_payload = {
        "Title": payload["title"],
        "BannerImageUrl": payload["banner"]["url"],  # type: ignore[index]
        "TopicHeader": "Synthetic topic",
        "CanvasContent1": '[{"controlType":4},{"controlType":0,"htmlAttributes":["modifiedDescription"],"pageSettingsSlice":{"isDefaultDescription":false}}]',
        "LayoutWebpartsContent": payload["layout"],
        "Description": payload["description"],
    }
    intent = replace(
        _intent(),
        payload_fingerprint=hashlib.sha256(
            json.dumps(
                sharepoint_payload, separators=(",", ":"), sort_keys=True
            ).encode("utf-8")
        ).hexdigest(),
    )
    approval = DraftVisibilityApproval(
        approval_id="approval-1",
        page_pin=PagePin(PAGE),
        expected_version=intent.expected_version,
        render_digest=intent.render_digest,
        answer=DRAFT_VISIBILITY_ANSWER,
        recorded_at=NOW,
        recorded=RECORDED,
    )
    source = issue_save_script(
        _artifacts(payload),
        PagePin(PAGE),
        intent.expected_version,
        intent.render_digest,
        intent,
        approval,
    ).decode("utf-8")

    assert "const INTENT = " in source
    assert '"Title":"Synthetic title"' in source
    assert '"TopicHeader":"Synthetic topic"' in source
    assert '"BannerImageUrl":"/banner.png"' in source
    assert '"CanvasContent1":' in source
    assert '"Description":"Synthetic description"' in source
    assert "$expand=CheckoutUser" in source
    assert "CheckoutUser/Id,CheckoutUser/Title" in source
    assert "/driveItem/analytics/allTime" not in source
    assert "getActivitiesByInterval" not in source
    assert "did not verify the pinned version and fields" in source
    assert hashlib.sha256(source.encode("utf-8")).hexdigest()


def test_save_script_rejects_each_stale_binding() -> None:
    payload = {
        "title": "Title",
        "topic": "Topic",
        "description": "Description",
        "banner": {"url": "/banner.png", "alt": "Banner"},
        "canvas": [],
    }
    sharepoint = magazine_bundle._sharepoint_payload(payload)
    intent = replace(
        _intent(),
        payload_fingerprint=hashlib.sha256(
            magazine_bundle._compact_json(sharepoint).encode("utf-8")
        ).hexdigest(),
    )
    approval = DraftVisibilityApproval(
        approval_id="approval-stale",
        page_pin=PagePin(PAGE),
        expected_version=intent.expected_version,
        render_digest=intent.render_digest,
        answer=DRAFT_VISIBILITY_ANSWER,
        recorded_at=NOW,
        recorded=RECORDED,
    )
    cases = (
        (replace(intent, page=replace(PAGE, item_id="13")), "page"),
        (replace(intent, expected_version="3.0"), "expected_version"),
        (replace(intent, render_digest="b" * 64), "render_digest"),
        (replace(intent, principal=""), "principal"),
        (replace(intent, payload_fingerprint="c" * 64), "payload_fingerprint"),
    )
    for changed, message in cases:
        with pytest.raises(ValueError, match=message):
            issue_save_script(
                _artifacts(payload),
                PagePin(PAGE),
                intent.expected_version,
                intent.render_digest,
                changed,
                approval,
            )


def test_sharepoint_payload_rejects_missing_canvas_and_preserves_api_shape() -> None:
    api_payload = {
        "Title": "Title",
        "CanvasContent1": "[]",
        "LayoutWebpartsContent": "",
        "BannerImageUrl": "/banner.png",
    }
    assert magazine_bundle._sharepoint_payload(api_payload) == {
        **api_payload, "TopicHeader": "", "Description": "",
        "CanvasContent1": '[{"controlType":0,"htmlAttributes":["modifiedDescription"],"pageSettingsSlice":{"isDefaultDescription":false}}]',
    }
    with pytest.raises(ValueError, match="canvas"):
        magazine_bundle._sharepoint_payload({"title": "Title"})


def test_read_program_templates_separate_guest_and_console_io() -> None:
    templates = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "core"
        / "magazine"
        / "templates"
    )
    guest = (templates / "read_guest.js").read_text(encoding="utf-8")
    console = (templates / "read_console.js").read_text(encoding="utf-8")
    assert "fetch(" not in guest
    assert "tab.goto(" in guest
    assert "fetch(" in console
    assert 'method: "GET"' in console
