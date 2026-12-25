from __future__ import annotations

from datetime import datetime, timezone

from src.core.action_extractor_basic import extract_actions_from_signals, normalize_action_owner_alias
from src.core.models import Confidence
from src.core.models_v2 import ActionStatus, Signal, SignalClass


def test_extract_actions_from_signals_builds_proposed_action_with_due_date_and_refs() -> None:
    signal = Signal(
        id="signal-1",
        timestamp=datetime(2026, 5, 10, 9, 0, tzinfo=timezone.utc),
        source="workiq/email",
        program_id="acme",
        workstream_id="deployment",
        entity_refs=("WI:1001",),
        text="Action: follow up with rowan by 2026-05-14 on WI:1001 to confirm the ramp packet.",
        raw_ref=None,
        confidence=Confidence.MEDIUM,
        metadata=None,
        thread_id=None,
    )

    actions = extract_actions_from_signals((signal,), program_id="acme")

    assert len(actions) == 1
    assert actions[0].status is ActionStatus.PROPOSED
    assert actions[0].owner_alias == "rowan"
    assert actions[0].due_date is not None and actions[0].due_date.isoformat() == "2026-05-14"
    assert actions[0].linked_work_item_ids == (1001,)
    assert actions[0].source_signal_id == "signal-1"


def test_extract_actions_from_signals_ignores_non_action_text() -> None:
    signal = Signal(
        id="signal-2",
        timestamp=datetime(2026, 5, 10, 9, 0, tzinfo=timezone.utc),
        source="ado/revision",
        program_id="acme",
        workstream_id="deployment",
        entity_refs=("WI:1001",),
        text="WI:1001 target date moved to 2026-05-14.",
        raw_ref=None,
        confidence=Confidence.HIGH,
        metadata=None,
        thread_id=None,
    )

    assert extract_actions_from_signals((signal,), program_id="acme") == ()


def test_extract_actions_from_signals_uses_unknown_for_sender_and_dedupes_semantic_duplicates() -> None:
    first = Signal(
        id="signal-3",
        timestamp=datetime(2026, 5, 10, 9, 0, tzinfo=timezone.utc),
        source="workiq/email",
        program_id="acme",
        workstream_id="deployment",
        entity_refs=(),
        text="Need to confirm the checkpoint by May 20.",
        raw_ref=None,
        confidence=Confidence.MEDIUM,
        metadata={"sender_alias": "owner"},
        thread_id=None,
    )
    second = Signal(
        id="signal-4",
        timestamp=datetime(2026, 5, 10, 10, 0, tzinfo=timezone.utc),
        source="workiq/email",
        program_id="acme",
        workstream_id="deployment",
        entity_refs=(),
        text="Need to confirm the checkpoint by May 20.",
        raw_ref=None,
        confidence=Confidence.MEDIUM,
        metadata={"sender_alias": "owner"},
        thread_id=None,
    )

    actions = extract_actions_from_signals((first, second), program_id="acme")

    assert len(actions) == 1
    assert {action.owner_alias for action in actions} == {"unknown"}
    assert actions[0].due_date is not None and actions[0].due_date.isoformat() == "2026-05-20"


def test_distinct_unknown_actions_are_not_merged() -> None:
    signal = Signal(
        id="unknown", timestamp=datetime(2026, 5, 10, tzinfo=timezone.utc),
        source="workiq/email", program_id="acme", workstream_id=None, entity_refs=(),
        text="Need to confirm the checkpoint. Need to publish the checklist.", raw_ref=None,
        confidence=Confidence.MEDIUM, metadata={"sender_alias": "owner"},
    )
    actions = extract_actions_from_signals((signal,), "acme")
    assert len(actions) == 2
    assert actions[0].id != actions[1].id
    assert {action.owner_alias for action in actions} == {"unknown"}


def test_explicit_owner_wins_over_sender_alias() -> None:
    signal = Signal(
        id="explicit", timestamp=datetime(2026, 5, 10, tzinfo=timezone.utc),
        source="workiq/email", program_id="acme", workstream_id=None, entity_refs=(),
        text="Action: follow up with casey.", raw_ref=None, confidence=Confidence.MEDIUM,
        metadata={"sender_alias": "owner"},
    )
    assert extract_actions_from_signals((signal,), "acme")[0].owner_alias == "casey"


def test_explicit_marker_owner_email_wins_over_sender_alias() -> None:
    signal = Signal(
        id="explicit-marker", timestamp=datetime(2026, 5, 10, tzinfo=timezone.utc),
        source="workiq/email", program_id="acme", workstream_id=None, entity_refs=(),
        text="Action: confirm the checkpoint | owner=casey@example.com", raw_ref=None,
        confidence=Confidence.MEDIUM, metadata={"sender_alias": "owner"},
    )
    assert extract_actions_from_signals((signal,), "acme")[0].owner_alias == "casey"


def test_normalize_action_owner_alias_rejects_empty_values() -> None:
    assert normalize_action_owner_alias(None) is None
    assert normalize_action_owner_alias("@example.com") is None


def test_standalone_mentions_win_and_email_domains_or_addresses_are_not_mentions() -> None:
    signal = Signal(
        id="mentions", timestamp=datetime(2026, 5, 10, tzinfo=timezone.utc),
        source="workiq/email", program_id="acme", workstream_id=None, entity_refs=(),
        text="Action: confirm with @casey; reply to help@example.com", raw_ref=None,
        confidence=Confidence.MEDIUM, metadata={"sender_alias": "owner"},
    )
    assert extract_actions_from_signals((signal,), "acme")[0].owner_alias == "casey"
    from dataclasses import replace
    assert extract_actions_from_signals((replace(signal, text="Action: reply to help@example.com"),), "acme")[0].owner_alias == "unknown"
    assert extract_actions_from_signals((replace(signal, text="Action: check @example.com"),), "acme")[0].owner_alias == "unknown"
    assert extract_actions_from_signals((replace(signal, text="Action: confirm with @casey.smith"),), "acme")[0].owner_alias == "casey.smith"


def test_extract_actions_from_signals_supports_hyphenated_follow_up_phrasing() -> None:
    signal = Signal(
        id="signal-follow-up",
        timestamp=datetime(2026, 5, 10, 9, 0, tzinfo=timezone.utc),
        source="workiq/transcript",
        program_id="acme",
        workstream_id="deployment",
        entity_refs=("WI:1001",),
        text="Follow-up with Rowan by May 20 on WI:1001 to confirm the checkpoint.",
        raw_ref=None,
        confidence=Confidence.MEDIUM,
        metadata=None,
        thread_id=None,
    )

    actions = extract_actions_from_signals((signal,), program_id="acme")

    assert len(actions) == 1
    assert actions[0].owner_alias == "rowan"
    assert actions[0].due_date is not None and actions[0].due_date.isoformat() == "2026-05-20"
    assert actions[0].linked_work_item_ids == (1001,)


def test_extract_actions_from_signals_prefers_mitigation_signal_over_status_duplicate() -> None:
    status_signal = Signal(
        id="signal-status",
        timestamp=datetime(2026, 5, 10, 9, 0, tzinfo=timezone.utc),
        source="workiq/email",
        program_id="acme",
        workstream_id="deployment",
        entity_refs=("WI:1001",),
        text="Action: follow up with rowan by 2026-05-14 on WI:1001 to confirm the ramp packet.",
        raw_ref=None,
        confidence=Confidence.MEDIUM,
        metadata={"signal_class": SignalClass.STATUS.value},
        thread_id=None,
    )
    mitigation_signal = Signal(
        id="signal-mitigation",
        timestamp=datetime(2026, 5, 10, 8, 0, tzinfo=timezone.utc),
        source="workiq/transcript",
        program_id="acme",
        workstream_id="deployment",
        entity_refs=("WI:1001",),
        text="Action: follow up with rowan by 2026-05-14 on WI:1001 to confirm the ramp packet.",
        raw_ref=None,
        confidence=Confidence.MEDIUM,
        metadata={"signal_class": SignalClass.MITIGATION.value},
        thread_id=None,
    )

    actions = extract_actions_from_signals((status_signal, mitigation_signal), program_id="acme")

    assert len(actions) == 1
    assert actions[0].source_signal_id == "signal-mitigation"