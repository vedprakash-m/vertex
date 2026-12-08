from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from src.core.ledger.event_log import (
    ConfidenceTier,
    TemporalConfidence,
    build_event_envelope,
    write_event,
)
from src.core.ledger.source_refs import OperatorAssertionRef
from src.core.projections.program_views import as_of, current_state, diff, timeline
from src.core.protection.field_lock_store import FieldLockStore


def _event(
    *,
    event_type: str,
    occurred_at: datetime,
    recorded_at: datetime,
    payload: dict[str, object],
):
    return build_event_envelope(
        program_id="acme",
        event_type=event_type,
        occurred_at=occurred_at,
        recorded_at=recorded_at,
        temporal_confidence=TemporalConfidence.EXACT,
        confidence=ConfidenceTier.OPERATOR_CONFIRMED,
        actor="operator",
        payload=payload,
        source_ref=OperatorAssertionRef(
            asserted_by="operator",
            asserted_at=recorded_at,
        ),
    )


def test_projection_query_views_cover_current_as_of_timeline_and_diff(tmp_path: Path) -> None:
    first_at = datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc)
    second_at = datetime(2026, 6, 2, 9, 0, tzinfo=timezone.utc)
    write_event(
        _event(
            event_type="risk.raised.v1",
            occurred_at=first_at,
            recorded_at=first_at,
            payload={"risk_id": "risk:r1", "title": "Risk one", "severity": "high"},
        ),
        programs_root=tmp_path,
    )
    write_event(
        _event(
            event_type="risk.status_changed.v1",
            occurred_at=second_at,
            recorded_at=second_at,
            payload={"risk_id": "risk:r1", "new_status": "resolved"},
        ),
        programs_root=tmp_path,
    )

    before = as_of("acme", first_at, programs_root=tmp_path)
    after = current_state("acme", programs_root=tmp_path)
    events = timeline("acme", programs_root=tmp_path)
    changes = diff("acme", first_at, second_at, programs_root=tmp_path)

    assert before["proj_risk"][0]["status"] == "open"
    assert after["proj_risk"][0]["status"] == "resolved"
    assert [row["event_id"] for row in events] == [
        event["event_id"] for event in events
    ]
    assert changes["tables"]["proj_risk"]["changed"][0]["risk_id"] == "risk:r1"


def test_field_lock_store_reads_typed_active_projection_rows(tmp_path: Path) -> None:
    at = datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc)
    write_event(
        _event(
            event_type="operator.field_lock.v1",
            occurred_at=at,
            recorded_at=at,
            payload={
                "entity_id": "risk:r1",
                "field": "status",
                "locked_value": "open",
                "valid_until": "2026-06-30T00:00:00+00:00",
                "reason": "operator freeze",
            },
        ),
        programs_root=tmp_path,
    )

    store = FieldLockStore("acme", programs_root=tmp_path)
    locks = store.load(as_of=at)

    assert len(locks) == 1
    assert locks[0].entity_id == "risk:r1"
    assert locks[0].field == "status"
    assert store.get("risk:r1", "status", as_of=at) == locks[0]
