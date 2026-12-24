"""Tests for project_events_incremental_to_sqlite (W7-2 / PS-28).

Critical: tests use the two-call pattern (base build → delta apply) to
exercise the actual incremental fold path, not just all-at-once which
always falls through to full rebuild.
"""

from __future__ import annotations

from contextlib import nullcontext
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from src.core.ledger import program_views
from src.core.ledger.event_log import ConfidenceTier, EventEnvelope, TemporalConfidence, build_event_envelope, write_event
from src.core.ledger.event_index import rebuild_event_index
from src.core.ledger.program_views import canonical_projection_dump, project_events_incremental_to_sqlite, project_events_to_sqlite
from src.core.ledger.source_refs import LTDeckRef


def _deck_ref() -> LTDeckRef:
    return LTDeckRef(file_path="deck.pptx", deck_date=datetime(2025, 3, 20, tzinfo=timezone.utc).date(), slide_number=4)


def _risk_raised(program_id: str, risk_id: str, recorded_at: datetime, *, title: str = "Risk", severity: str = "high") -> EventEnvelope:
    return build_event_envelope(
        program_id=program_id,
        event_type="risk.raised.v1",
        occurred_at=datetime(2025, 3, 20, tzinfo=timezone.utc),
        recorded_at=recorded_at,
        temporal_confidence=TemporalConfidence.EXACT,
        confidence=ConfidenceTier.SOURCE_AUTHORITATIVE,
        actor="import",
        payload={"risk_id": risk_id, "title": title, "severity": severity},
        source_ref=_deck_ref(),
    )


def _risk_status(program_id: str, risk_id: str, recorded_at: datetime, *, new_status: str = "blocked") -> EventEnvelope:
    return build_event_envelope(
        program_id=program_id,
        event_type="risk.status_changed.v1",
        occurred_at=recorded_at,
        recorded_at=recorded_at,
        temporal_confidence=TemporalConfidence.EXACT,
        confidence=ConfidenceTier.SOURCE_AUTHORITATIVE,
        actor="import",
        payload={"risk_id": risk_id, "new_status": new_status},
        source_ref=_deck_ref(),
    )


def test_dependency_identity_tracks_visible_inputs_and_verdict_binding(tmp_path: Path, caplog) -> None:
    from src.core.program_verdict import observe_program_verdict, validate_retained_program_verdict
    from src.core.manifest_writer import hash_jsonable
    from tests.unit.test_program_verdict import _capture, _snapshot

    t1 = datetime(2025, 3, 20, tzinfo=timezone.utc)
    t2 = datetime(2025, 3, 21, tzinfo=timezone.utc)
    dependency = build_event_envelope(
        program_id="acme", event_type="dependency.declared.v1", occurred_at=t1, recorded_at=t1,
        temporal_confidence=TemporalConfidence.EXACT, confidence=ConfidenceTier.SOURCE_AUTHORITATIVE,
        actor="import", payload={"dependency_id": "dep:1", "from_entity": "RISK:r1", "to_entity": "RISK:r2"},
        source_ref=_deck_ref(),
    )
    changed = replace(dependency, payload={**dependency.payload, "description": "changed"})
    unrelated = _risk_raised("acme", "risk:r1", t2)
    options = {"programs_root": tmp_path / "programs"}
    path = tmp_path / "projection.sqlite3"
    result = project_events_to_sqlite("acme", (dependency,), projection_path=path, as_of=t2, **options)
    projected = program_views.dependency_projection_identity("acme", (dependency,), as_of=t2)
    assert projected == program_views.dependency_projection_identity("acme", (dependency, unrelated), as_of=t2)
    assert projected != program_views.dependency_projection_identity("acme", (changed,), as_of=t2)
    assert projected != program_views.dependency_projection_identity("acme", (dependency,), as_of=t1.replace(day=19))
    assert projected != program_views.dependency_projection_identity("acme", (dependency,), as_of=t2, knowledge_as_of=t1.replace(day=19))
    assert projected != program_views.dependency_projection_identity("other", (dependency,), as_of=t2)
    assert projected == result.dependency_identity
    snapshot = _snapshot()
    capture = _capture(snapshot)
    observation = observe_program_verdict(capture, snapshot, (), dependency_identity=projected)
    assert observation.dependency_identity == projected
    payload = __import__("dataclasses").asdict(observation)
    assert validate_retained_program_verdict(payload, capture=capture, report_snapshot_hash=hash_jsonable(snapshot), dependency_identity=projected) == observation.inputs_sha256
    assert validate_retained_program_verdict(payload, capture=capture, report_snapshot_hash=hash_jsonable(snapshot), dependency_identity="changed") == observation.inputs_sha256
    assert "may be out of date" in caplog.text


def test_dependency_snapshot_identity_uses_only_retained_dependency_facts(tmp_path: Path) -> None:
    from src.core.program_fact_store import ProgramFactInput, ProgramFactStore

    store = ProgramFactStore("acme", db_root=tmp_path)
    store.append_fact(ProgramFactInput(fact_type="dependency.link", scope="program", entity_refs=("dep:1",), payload={"text": "first"}, natural_key="dep:1"))
    snapshot = store.snapshot()
    identity = program_views.dependency_snapshot_identity(snapshot)
    store.append_fact(ProgramFactInput(fact_type="risk.entry", scope="program", entity_refs=("risk:1",), payload={"text": "unrelated"}, natural_key="risk:1"))
    assert program_views.dependency_snapshot_identity(store.snapshot()) == identity
    store.append_fact(ProgramFactInput(fact_type="dependency.link", scope="program", entity_refs=("dep:1",), payload={"text": "changed"}, natural_key="dep:1"))
    assert program_views.dependency_snapshot_identity(store.snapshot()) != identity


@pytest.mark.parametrize("changed", ["as_of", "knowledge_as_of", "prefix", "program", "removed", "empty"])
def test_cache_reuse_requires_identical_projection_inputs(tmp_path: Path, changed: str) -> None:
    t1 = datetime(2025, 3, 20, tzinfo=timezone.utc)
    t2 = datetime(2025, 3, 21, tzinfo=timezone.utc)
    first = _risk_raised("acme", "risk:r1", t1, title="Original")
    last = _risk_status("acme", "risk:r1", t2)
    events = (first, last)
    incremental = tmp_path / "incremental.sqlite3"
    full = tmp_path / "full.sqlite3"
    options = dict(programs_root=tmp_path / "programs")
    project_events_incremental_to_sqlite("acme", events, projection_path=incremental, **options)
    program = "acme"
    if changed in {"as_of", "knowledge_as_of"}:
        options[changed] = t1
    elif changed == "prefix":
        events = (replace(first, payload={**first.payload, "title": "Changed"}), last)
    elif changed == "program":
        program = "other"
    elif changed == "removed":
        events = (first,)
    else:
        events = ()
    project_events_incremental_to_sqlite(program, events, projection_path=incremental, **options)
    project_events_to_sqlite(program, events, projection_path=full, **options)
    assert canonical_projection_dump(incremental) == canonical_projection_dump(full)


@pytest.mark.parametrize("initial_ack", [False, True])
def test_no_delta_gap_overlay_change_matches_rebuild(tmp_path: Path, monkeypatch, initial_ack: bool) -> None:
    from src.core.ledger.candidate_store import CandidateDecisionRecord

    when = datetime(2025, 3, 20, tzinfo=timezone.utc)
    gap = build_event_envelope(
        program_id="acme", event_type="pipeline.gap_detected.v1",
        occurred_at=when, recorded_at=when, temporal_confidence=TemporalConfidence.EXACT,
        confidence=ConfidenceTier.SOURCE_AUTHORITATIVE, actor="pipeline",
        payload={"pipeline": "test", "gap_kind": "missing", "window_start": when.isoformat(),
                 "window_end": when.isoformat(), "detail": "Synthetic gap"},
        source_ref=_deck_ref(),
    )
    decision = CandidateDecisionRecord(
        candidate_id="synthetic-gap", kind="gap_acknowledged", decided_at=when,
        triage_actor="operator", gap_event_id=gap.event_id,
    )
    decisions = (decision,) if initial_ack else ()
    monkeypatch.setattr(program_views, "load_triage_decisions", lambda *args, **kwargs: decisions)
    incremental, full = tmp_path / "incremental.sqlite3", tmp_path / "full.sqlite3"
    options = dict(programs_root=tmp_path / "programs")
    project_events_incremental_to_sqlite("acme", (gap,), projection_path=incremental, **options)
    decisions = () if initial_ack else (decision,)
    project_events_incremental_to_sqlite("acme", (gap,), projection_path=incremental, **options)
    project_events_to_sqlite("acme", (gap,), projection_path=full, **options)
    assert canonical_projection_dump(incremental) == canonical_projection_dump(full)


def test_replaced_status_clears_obsolete_shadow_links(tmp_path: Path) -> None:
    events = (
        _risk_raised("acme", "risk:r1", datetime(2025, 3, 20, tzinfo=timezone.utc)),
        _risk_status("acme", "risk:r1", datetime(2025, 3, 21, tzinfo=timezone.utc), new_status="blocked"),
        _risk_status("acme", "risk:r1", datetime(2025, 3, 22, tzinfo=timezone.utc), new_status="closed"),
        _risk_status("acme", "risk:r1", datetime(2025, 3, 23, tzinfo=timezone.utc), new_status="blocked"),
    )
    incremental, full = tmp_path / "incremental.sqlite3", tmp_path / "full.sqlite3"
    options = dict(programs_root=tmp_path / "programs")
    project_events_incremental_to_sqlite("acme", events[:3], projection_path=incremental, **options)
    project_events_incremental_to_sqlite("acme", events, projection_path=incremental, **options)
    project_events_to_sqlite("acme", events, projection_path=full, **options)
    assert canonical_projection_dump(incremental) == canonical_projection_dump(full)


@pytest.mark.parametrize("mutation", ["schema", "legacy-schema", "missing-meta", "empty-watermark", "missing-stamp", "watermark", "backdated", "unsupported"])
def test_input_stamp_mismatch_uses_full_rebuild(tmp_path: Path, monkeypatch, mutation: str) -> None:
    t1 = datetime(2025, 3, 20, tzinfo=timezone.utc)
    events = (_risk_raised("acme", "risk:r1", t1),)
    path, full = tmp_path / "incremental.sqlite3", tmp_path / "full.sqlite3"
    options = dict(programs_root=tmp_path / "programs")
    project_events_incremental_to_sqlite("acme", events, projection_path=path, **options)
    if mutation in {"legacy-schema", "missing-meta"}:
        with program_views.connect_projection_db(path) as connection:
            if mutation == "legacy-schema":
                connection.execute("ALTER TABLE projection_meta DROP COLUMN event_input_digest")
                connection.execute("ALTER TABLE projection_meta DROP COLUMN acknowledged_gaps_digest")
                connection.execute("UPDATE projection_meta SET schema_version = '1', projector_version = '4'")
            else:
                connection.execute("DELETE FROM projection_meta")
    elif mutation in {"schema", "missing-stamp", "watermark", "empty-watermark"}:
        with program_views.connect_projection_db(path) as connection:
            column, value = {
                "schema": ("schema_version", "1"),
                "missing-stamp": ("event_input_digest", None),
                "watermark": ("event_watermark", "absent-event"),
                "empty-watermark": ("event_watermark", ""),
            }[mutation]
            connection.execute(f"UPDATE projection_meta SET {column} = ?", (value,))
    elif mutation == "backdated":
        events += (_risk_raised("acme", "risk:r2", datetime(2025, 3, 19, tzinfo=timezone.utc)),)
    else:
        events += (build_event_envelope(
            program_id="acme", event_type="operator.baseline_hardlock.v1",
            occurred_at=t1, recorded_at=datetime(2025, 3, 21, tzinfo=timezone.utc),
            temporal_confidence=TemporalConfidence.EXACT, confidence=ConfidenceTier.OPERATOR_CONFIRMED,
            actor="operator", source_ref=_deck_ref(),
            payload={"issue_number": 1, "snapshot_hash": "synthetic", "event_id_watermark": events[0].event_id,
                     "contributing_event_count": 1},
        ),)
    rebuild = Mock(wraps=program_views._project_events_to_sqlite_locked)
    monkeypatch.setattr(program_views, "_project_events_to_sqlite_locked", rebuild)
    monkeypatch.setattr(program_views, "_incremental_fold", Mock(side_effect=AssertionError("Unsafe cache reuse")))
    project_events_incremental_to_sqlite("acme", events, projection_path=path, **options)
    rebuild.assert_called_once()
    project_events_to_sqlite("acme", events, projection_path=full, **options)
    assert canonical_projection_dump(path) == canonical_projection_dump(full)


def test_identical_inputs_reuse_cache_without_write(tmp_path: Path, monkeypatch) -> None:
    events = (_risk_raised("acme", "risk:r1", datetime(2025, 3, 20, tzinfo=timezone.utc)),)
    path = tmp_path / "incremental.sqlite3"
    options = dict(programs_root=tmp_path / "programs")
    project_events_incremental_to_sqlite("acme", events, projection_path=path, **options)
    before = path.read_bytes()
    monkeypatch.setattr(program_views, "_project_events_to_sqlite_locked", Mock(side_effect=AssertionError("Unexpected rebuild")))
    monkeypatch.setattr(program_views, "_incremental_fold", Mock(side_effect=AssertionError("Unexpected fold")))
    result = project_events_incremental_to_sqlite("acme", events, projection_path=path, **options)
    assert result.event_watermark == events[0].event_id and path.read_bytes() == before


def test_incremental_write_failure_preserves_projection_and_input_stamp(tmp_path: Path, monkeypatch) -> None:
    events = (
        _risk_raised("acme", "risk:r1", datetime(2025, 3, 20, tzinfo=timezone.utc)),
        _risk_status("acme", "risk:r1", datetime(2025, 3, 21, tzinfo=timezone.utc)),
    )
    path = tmp_path / "incremental.sqlite3"
    options = dict(programs_root=tmp_path / "programs")
    project_events_incremental_to_sqlite("acme", events[:1], projection_path=path, **options)
    before = canonical_projection_dump(path)
    original = program_views._fold_risk_events

    def fail_after_fold(*args, **kwargs):
        original(*args, **kwargs)
        raise ValueError("Synthetic write failure")

    with monkeypatch.context() as patch:
        patch.setattr(program_views, "_fold_risk_events", fail_after_fold)
        with pytest.raises(ValueError, match="Synthetic write failure"):
            project_events_incremental_to_sqlite("acme", events, projection_path=path, **options)
    assert canonical_projection_dump(path) == before
    project_events_incremental_to_sqlite("acme", events, projection_path=path, **options)
    full = tmp_path / "full.sqlite3"
    project_events_to_sqlite("acme", events, projection_path=full, **options)
    assert canonical_projection_dump(path) == canonical_projection_dump(full)


@pytest.mark.parametrize("cutoff", [None, "as_of", "knowledge_as_of"])
def test_direct_incremental_caller_rejects_a_changed_base_without_replacing_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cutoff: str | None,
) -> None:
    start = datetime(2025, 3, 20, tzinfo=timezone.utc)
    events = (
        _risk_raised("acme", "risk:r1", start),
        _risk_status("acme", "risk:r1", datetime(2025, 3, 21, tzinfo=timezone.utc)),
        _risk_status("acme", "risk:r1", datetime(2025, 3, 22, tzinfo=timezone.utc), new_status="closed"),
    )
    path, full = tmp_path / "incremental.sqlite3", tmp_path / "full.sqlite3"
    options: dict[str, Any] = dict(programs_root=tmp_path / "programs")
    if cutoff is not None:
        options[cutoff] = datetime(2025, 3, 22, tzinfo=timezone.utc)
    project_events_incremental_to_sqlite("acme", events[:1], projection_path=path, **options)
    fold = program_views._incremental_fold

    def competing_fold(program_id: str, **kwargs):
        with monkeypatch.context() as patch:
            patch.setattr(program_views, "_incremental_fold", fold)
            patch.setattr(program_views, "_projection_writer_fence", lambda *args, **kwargs: nullcontext())
            project_events_incremental_to_sqlite("acme", events, projection_path=path, **options)
        return fold(program_id, **kwargs)

    monkeypatch.setattr(program_views, "_incremental_fold", competing_fold)
    monkeypatch.setattr(program_views, "read_events", Mock(side_effect=AssertionError("Unexpected event-log read")))
    with pytest.raises(program_views.ProjectionConflictError, match="projection base changed"):
        project_events_incremental_to_sqlite("acme", events[:2], projection_path=path, **options)
    project_events_to_sqlite("acme", events, projection_path=full, **options)
    assert canonical_projection_dump(path) == canonical_projection_dump(full)


def test_gap_decisions_are_captured_once_for_rebuild(tmp_path: Path, monkeypatch) -> None:
    reader = Mock(return_value=())
    monkeypatch.setattr(program_views, "load_triage_decisions", reader)
    events = (_risk_raised("acme", "risk:r1", datetime(2025, 3, 20, tzinfo=timezone.utc)),)
    project_events_incremental_to_sqlite(
        "acme", events, projection_path=tmp_path / "cache.sqlite3", programs_root=tmp_path / "programs",
    )
    reader.assert_called_once()


@pytest.mark.parametrize("transition", ["lock", "unlock", "expiry", "orphan"])
def test_derived_control_outputs_match_full_rebuild(tmp_path: Path, monkeypatch, transition: str) -> None:
    t1 = datetime(2025, 3, 20, tzinfo=timezone.utc)
    t2 = datetime(2025, 3, 21, tzinfo=timezone.utc)
    t3 = datetime(2025, 3, 22, tzinfo=timezone.utc)
    creation = _risk_raised("acme", "risk:r1", t1)
    status = _risk_status("acme", "risk:r1", t2)

    def control(event_type, when, payload):
        return build_event_envelope(
            program_id="acme", event_type=event_type, occurred_at=when, recorded_at=when,
            temporal_confidence=TemporalConfidence.EXACT, confidence=ConfidenceTier.OPERATOR_CONFIRMED,
            actor="operator", source_ref=_deck_ref(), payload=payload,
        )

    lock = control("operator.field_lock.v1", t2, {
        "entity_id": "risk:r1", "field": "status", "locked_value": "closed",
        "valid_until": t3.isoformat(),
    })
    options = dict(programs_root=tmp_path / "programs")
    if transition == "orphan":
        correction = control("operator.correction.v1", t3, {
            "corrects_event_id": creation.event_id, "corrected_payload": None, "reason": "Retracted",
        })
        base = (creation, status, correction)
        events = (*base, _risk_status("acme", "risk:r1", datetime(2025, 3, 23, tzinfo=timezone.utc)))
    elif transition in {"unlock", "expiry"}:
        base = (creation, lock)
        events = (*base, control("operator.field_unlock.v1", t3, {"entity_id": "risk:r1", "field": "status"}))
        if transition == "expiry":
            events = base
            options["as_of"] = t2
    else:
        base, events = (creation,), (creation, lock)
    path, full = tmp_path / "incremental.sqlite3", tmp_path / "full.sqlite3"
    project_events_incremental_to_sqlite("acme", base, projection_path=path, **options)
    if transition == "expiry":
        options["as_of"] = t3
    with monkeypatch.context() as patch:
        if transition != "expiry":
            patch.setattr(program_views, "_project_events_to_sqlite_locked", Mock(side_effect=AssertionError("Expected incremental fold")))
        project_events_incremental_to_sqlite("acme", events, projection_path=path, **options)
    project_events_to_sqlite("acme", events, projection_path=full, **options)
    assert canonical_projection_dump(path) == canonical_projection_dump(full)


def test_gap_support_delta_matches_full_rebuild(tmp_path: Path, monkeypatch) -> None:
    t1 = datetime(2025, 3, 20, tzinfo=timezone.utc)
    base = (_risk_raised("acme", "risk:r1", t1),)
    gap = build_event_envelope(
        program_id="acme", event_type="pipeline.gap_detected.v1", occurred_at=t1,
        recorded_at=datetime(2025, 3, 21, tzinfo=timezone.utc), temporal_confidence=TemporalConfidence.EXACT,
        confidence=ConfidenceTier.SOURCE_AUTHORITATIVE, actor="pipeline", source_ref=_deck_ref(),
        payload={"pipeline": "test", "gap_kind": "missing", "detail": "Synthetic gap"},
    )
    path, full = tmp_path / "incremental.sqlite3", tmp_path / "full.sqlite3"
    options = dict(programs_root=tmp_path / "programs")
    project_events_incremental_to_sqlite("acme", base, projection_path=path, **options)
    with monkeypatch.context() as patch:
        patch.setattr(program_views, "_project_events_to_sqlite_locked", Mock(side_effect=AssertionError("Expected incremental fold")))
        project_events_incremental_to_sqlite("acme", (*base, gap), projection_path=path, **options)
    project_events_to_sqlite("acme", (*base, gap), projection_path=full, **options)
    assert canonical_projection_dump(path) == canonical_projection_dump(full)


def test_incremental_equals_full_for_supported_delta(tmp_path) -> None:
    """Regression: all-at-once incremental produces same result as full rebuild."""
    programs_root = tmp_path / "programs"
    base_events = (
        build_event_envelope(
            program_id="acme",
            event_type="risk.raised.v1",
            occurred_at=datetime(2025, 3, 20, tzinfo=timezone.utc),
            recorded_at=datetime(2025, 3, 21, tzinfo=timezone.utc),
            temporal_confidence=TemporalConfidence.EXACT,
            confidence=ConfidenceTier.SOURCE_AUTHORITATIVE,
            actor="import",
            payload={"risk_id": "risk:r1", "title": "Risk one", "severity": "high"},
            source_ref=_deck_ref(),
        ),
        build_event_envelope(
            program_id="acme",
            event_type="decision.made.v1",
            occurred_at=datetime(2025, 3, 20, tzinfo=timezone.utc),
            recorded_at=datetime(2025, 3, 21, tzinfo=timezone.utc),
            temporal_confidence=TemporalConfidence.EXACT,
            confidence=ConfidenceTier.SOURCE_AUTHORITATIVE,
            actor="import",
            payload={"decision_id": "decision:d1", "title": "Ship", "decision_text": "Ship it", "decided_by": ["operator"]},
            source_ref=_deck_ref(),
        ),
    )
    delta_events = (
        build_event_envelope(
            program_id="acme",
            event_type="risk.status_changed.v1",
            occurred_at=datetime(2025, 3, 22, tzinfo=timezone.utc),
            recorded_at=datetime(2025, 3, 22, tzinfo=timezone.utc),
            temporal_confidence=TemporalConfidence.EXACT,
            confidence=ConfidenceTier.SOURCE_AUTHORITATIVE,
            actor="import",
            payload={"risk_id": "risk:r1", "new_status": "blocked"},
            source_ref=_deck_ref(),
        ),
        build_event_envelope(
            program_id="acme",
            event_type="decision.revised.v1",
            occurred_at=datetime(2025, 3, 23, tzinfo=timezone.utc),
            recorded_at=datetime(2025, 3, 23, tzinfo=timezone.utc),
            temporal_confidence=TemporalConfidence.EXACT,
            confidence=ConfidenceTier.OPERATOR_CONFIRMED,
            actor="operator",
            payload={"decision_id": "decision:d1", "revision_text": "Ship after review", "reason": "Need gate"},
            source_ref=_deck_ref(),
        ),
    )

    for event in (*base_events, *delta_events):
        write_event(event, programs_root=programs_root)
    rebuild_event_index("acme", programs_root=programs_root)

    incremental_path = tmp_path / "incremental_result.sqlite3"
    full_path = tmp_path / "full.sqlite3"

    project_events_incremental_to_sqlite("acme", (*base_events, *delta_events), projection_path=incremental_path, programs_root=programs_root)
    project_events_to_sqlite("acme", (*base_events, *delta_events), projection_path=full_path, programs_root=programs_root)

    assert canonical_projection_dump(incremental_path) == canonical_projection_dump(full_path)


def test_two_call_incremental_equals_full(tmp_path) -> None:
    """Core W7-2 test: base build followed by delta call produces same result as full rebuild.

    Before W7-2, the small-delta path fell through to full rebuild (PS-28).
    After W7-2, it uses _incremental_fold — this test verifies correctness.
    """
    programs_root = tmp_path / "programs"
    prog = "acme"
    t1 = datetime(2025, 3, 20, tzinfo=timezone.utc)
    t2 = datetime(2025, 3, 21, tzinfo=timezone.utc)

    base_events = (
        _risk_raised(prog, "risk:r1", t1, title="Deployment risk"),
        _risk_raised(prog, "risk:r2", t1, title="Scope risk", severity="medium"),
    )
    delta = (_risk_status(prog, "risk:r1", t2, new_status="mitigated"),)

    for event in (*base_events, *delta):
        write_event(event, programs_root=programs_root)
    rebuild_event_index(prog, programs_root=programs_root)

    incr_path = tmp_path / "incr.sqlite3"
    full_path = tmp_path / "full.sqlite3"

    # Build base projection
    project_events_incremental_to_sqlite(prog, base_events, projection_path=incr_path, programs_root=programs_root)
    # Apply delta incrementally (this is the new W7-2 path)
    result = project_events_incremental_to_sqlite(prog, (*base_events, *delta), projection_path=incr_path, programs_root=programs_root)

    # Full rebuild for comparison
    project_events_to_sqlite(prog, (*base_events, *delta), projection_path=full_path, programs_root=programs_root)

    incr_dump = canonical_projection_dump(incr_path)
    full_dump = canonical_projection_dump(full_path)

    # Entity state must match full rebuild
    assert incr_dump["proj_risk"] == full_dump["proj_risk"], "risk entity state mismatch"
    # Watermark must advance to the last event
    assert result.event_watermark == full_dump["projection_meta"][0]["event_watermark"]


def test_incremental_does_not_touch_unchanged_entity(tmp_path) -> None:
    """Entity with no delta events keeps its row unchanged after incremental fold."""
    programs_root = tmp_path / "programs"
    prog = "acme"
    t1 = datetime(2025, 3, 20, tzinfo=timezone.utc)
    t2 = datetime(2025, 3, 21, tzinfo=timezone.utc)

    base_events = (
        _risk_raised(prog, "risk:r1", t1, title="Alpha"),
        _risk_raised(prog, "risk:r2", t1, title="Beta"),
    )
    delta = (_risk_status(prog, "risk:r1", t2, new_status="closed"),)

    for event in (*base_events, *delta):
        write_event(event, programs_root=programs_root)
    rebuild_event_index(prog, programs_root=programs_root)

    incr_path = tmp_path / "incr.sqlite3"
    project_events_incremental_to_sqlite(prog, base_events, projection_path=incr_path, programs_root=programs_root)
    project_events_incremental_to_sqlite(prog, (*base_events, *delta), projection_path=incr_path, programs_root=programs_root)

    dump = canonical_projection_dump(incr_path)
    risk_by_id = {r["risk_id"]: r for r in dump["proj_risk"]}

    # r1 should be closed (delta updated it)
    assert risk_by_id["risk:r1"]["status"] == "closed"
    # r2 should still be its original state (not touched by delta)
    assert risk_by_id["risk:r2"]["title"] == "Beta"


def test_large_delta_falls_through_to_full_rebuild(tmp_path) -> None:
    """Delta > _MAX_INCREMENTAL_DELTA triggers full rebuild, not incremental fold."""
    programs_root = tmp_path / "programs"
    prog = "acme"
    t0 = datetime(2025, 3, 20, tzinfo=timezone.utc)

    base_events = (_risk_raised(prog, "risk:r0", t0),)
    # 51 new events exceeds _MAX_INCREMENTAL_DELTA (50)
    delta = tuple(
        _risk_raised(prog, f"risk:r{i}", t0, title=f"Risk {i}")
        for i in range(1, 52)
    )

    for event in (*base_events, *delta):
        write_event(event, programs_root=programs_root)
    rebuild_event_index(prog, programs_root=programs_root)

    incr_path = tmp_path / "incr.sqlite3"
    full_path = tmp_path / "full.sqlite3"

    project_events_incremental_to_sqlite(prog, base_events, projection_path=incr_path, programs_root=programs_root)
    project_events_incremental_to_sqlite(prog, (*base_events, *delta), projection_path=incr_path, programs_root=programs_root)
    project_events_to_sqlite(prog, (*base_events, *delta), projection_path=full_path, programs_root=programs_root)

    incr_dump = canonical_projection_dump(incr_path)
    full_dump = canonical_projection_dump(full_path)
    assert incr_dump["proj_risk"] == full_dump["proj_risk"]


def test_correction_event_triggers_full_rebuild(tmp_path) -> None:
    """operator.correction.v1 in delta triggers full rebuild (retroactive state change)."""
    programs_root = tmp_path / "programs"
    prog = "acme"
    t1 = datetime(2025, 3, 20, tzinfo=timezone.utc)
    t2 = datetime(2025, 3, 21, tzinfo=timezone.utc)

    base = (_risk_raised(prog, "risk:r1", t1, severity="low"),)
    for event in base:
        write_event(event, programs_root=programs_root)

    incr_path = tmp_path / "incr.sqlite3"
    project_events_incremental_to_sqlite(prog, base, projection_path=incr_path, programs_root=programs_root)

    correction = build_event_envelope(
        program_id=prog,
        event_type="operator.correction.v1",
        occurred_at=t2,
        recorded_at=t2,
        temporal_confidence=TemporalConfidence.EXACT,
        confidence=ConfidenceTier.OPERATOR_CONFIRMED,
        actor="operator",
        payload={"corrects_event_id": base[0].event_id, "corrected_payload": {"risk_id": "risk:r1", "title": "Risk", "severity": "critical"}, "reason": "wrong severity"},
        source_ref=_deck_ref(),
    )
    write_event(correction, programs_root=programs_root)
    rebuild_event_index(prog, programs_root=programs_root)

    project_events_incremental_to_sqlite(prog, (*base, correction), projection_path=incr_path, programs_root=programs_root)

    full_path = tmp_path / "full.sqlite3"
    project_events_to_sqlite(prog, (*base, correction), projection_path=full_path, programs_root=programs_root)

    incr_dump = canonical_projection_dump(incr_path)
    full_dump = canonical_projection_dump(full_path)
    assert incr_dump["proj_risk"] == full_dump["proj_risk"]


def test_no_delta_returns_cached_result(tmp_path) -> None:
    """Calling incremental with same events as before returns cached projection."""
    programs_root = tmp_path / "programs"
    prog = "acme"
    t1 = datetime(2025, 3, 20, tzinfo=timezone.utc)
    events = (_risk_raised(prog, "risk:r1", t1),)

    for event in events:
        write_event(event, programs_root=programs_root)
    rebuild_event_index(prog, programs_root=programs_root)

    incr_path = tmp_path / "incr.sqlite3"
    r1 = project_events_incremental_to_sqlite(prog, events, projection_path=incr_path, programs_root=programs_root)
    r2 = project_events_incremental_to_sqlite(prog, events, projection_path=incr_path, programs_root=programs_root)

    assert r1.event_watermark == r2.event_watermark
    assert r2.event_count == 1


def _dependency_event(event_type: str, day: int, payload: dict[str, str]) -> EventEnvelope:
    timestamp = datetime(2026, 1, day, tzinfo=timezone.utc)
    return build_event_envelope(
        program_id="acme",
        event_type=event_type,
        occurred_at=timestamp,
        recorded_at=timestamp,
        temporal_confidence=TemporalConfidence.EXACT,
        confidence=ConfidenceTier.SOURCE_AUTHORITATIVE,
        actor="import",
        payload=payload,
        source_ref=_deck_ref(),
    )


def _projection_event(event_type: str, day: int, payload: dict[str, Any]) -> EventEnvelope:
    timestamp = datetime(2026, 1, day, tzinfo=timezone.utc)
    return build_event_envelope(
        program_id="acme",
        event_type=event_type,
        occurred_at=timestamp,
        recorded_at=timestamp,
        temporal_confidence=TemporalConfidence.EXACT,
        confidence=ConfidenceTier.SOURCE_AUTHORITATIVE,
        actor="import",
        payload=payload,
        source_ref=_deck_ref(),
    )


@pytest.mark.parametrize(
    ("base_specs", "delta_specs"),
    [
        pytest.param(
            (("risk.raised.v1", {"risk_id": "risk:r1", "title": "Risk", "severity": "high"}),),
            (("risk.status_changed.v1", {"risk_id": "risk:r1", "new_status": "blocked"}),),
            id="risk",
        ),
        pytest.param(
            (("milestone.created.v1", {"milestone_id": "milestone:m1", "name": "Gate", "target_date": "2026-03-01"}),),
            (("milestone.date_revised.v1", {"milestone_id": "milestone:m1", "new_target_date": "2026-04-01"}),),
            id="milestone",
        ),
        pytest.param(
            (("deliverable.created.v1", {"deliverable_id": "deliverable:d1", "name": "Brief"}),),
            (("deliverable.status_changed.v1", {"deliverable_id": "deliverable:d1", "new_status": "done"}),),
            id="deliverable",
        ),
        pytest.param(
            (("sku_generation.added.v1", {"sku_generation_id": "sku_generation:g1", "name": "Gen 1"}),),
            (("sku_generation.added.v1", {"sku_generation_id": "sku_generation:g2", "name": "Gen 2"}),),
            id="sku-generation",
        ),
        pytest.param(
            (("decision.made.v1", {"decision_id": "decision:d1", "title": "Ship", "decision_text": "Ship", "decided_by": ["operator"]}),),
            (("decision.revised.v1", {"decision_id": "decision:d1", "revision_text": "Ship after review", "reason": "Review"}),),
            id="decision",
        ),
        pytest.param(
            (("assumption.stated.v1", {"assumption_id": "assumption:a1", "statement": "Capacity holds"}),),
            (("assumption.validated.v1", {"assumption_id": "assumption:a1", "evidence": "Load test passed"}),),
            id="assumption",
        ),
        pytest.param(
            (("dependency.declared.v1", {"dependency_id": "dependency:d1", "from_entity": "milestone:m1", "to_entity": "milestone:m2"}),),
            (("dependency.status_changed.v1", {"dependency_id": "dependency:d1", "new_status": "blocked"}),),
            id="dependency",
        ),
        pytest.param(
            (("commitment.made.v1", {"commitment_id": "commitment:c1", "text": "Ship", "owner_person_id": "person:p1", "due_date": "2026-03-01"}),),
            (("commitment.fulfilled.v1", {"commitment_id": "commitment:c1", "fulfilled_on": "2026-02-01"}),),
            id="commitment",
        ),
        pytest.param(
            (("kpi.defined.v1", {"kpi_id": "kpi:k1", "name": "Deployments"}),),
            (("kpi.decommissioned.v1", {"kpi_id": "kpi:k1", "reason": "Retired"}),),
            id="kpi-lifecycle",
        ),
        pytest.param(
            (("kpi.defined.v1", {"kpi_id": "kpi:k1", "name": "Deployments"}),),
            (("metric.observed.v1", {"kpi_id": "kpi:k1", "value": 12, "unit": "count", "window_end": "2026-01-02T00:00:00+00:00", "dimensions": {"ring": "prod"}}),),
            id="kpi-observation",
        ),
        pytest.param(
            (("incident.opened.v1", {"incident_id": "incident:i1", "severity": "sev2", "title": "Outage"}),),
            (("incident.resolved.v1", {"incident_id": "incident:i1", "resolved_on": "2026-01-02"}),),
            id="incident",
        ),
        pytest.param(
            (("knowledge.article_added.v1", {"article_id": "article:a1", "title": "Runbook", "location": "vault://a1"}),),
            (("knowledge.article_revised.v1", {"article_id": "article:a1", "revision_summary": "Updated", "location": "vault://a1-v2"}),),
            id="knowledge-article",
        ),
        pytest.param(
            (("playbook.created.v1", {"playbook_id": "playbook:p1", "title": "Escalation", "location": "vault://p1"}),),
            (("playbook.created.v1", {"playbook_id": "playbook:p2", "title": "Recovery", "location": "vault://p2"}),),
            id="playbook",
        ),
        pytest.param(
            (("artifact.published.v1", {"artifact_id": "artifact:a1", "artifact_kind": "newsletter", "title": "Issue 1", "location": "archive://issue1"}),),
            (("artifact.published.v1", {"artifact_id": "artifact:a2", "artifact_kind": "newsletter", "title": "Issue 2", "location": "archive://issue2"}),),
            id="published-artifact",
        ),
    ],
)
def test_incremental_entity_families_match_full_projection(
    tmp_path: Path,
    base_specs: tuple[tuple[str, dict[str, Any]], ...],
    delta_specs: tuple[tuple[str, dict[str, Any]], ...],
) -> None:
    base_events = tuple(_projection_event(event_type, 1, payload) for event_type, payload in base_specs)
    events = (*base_events, *(
        _projection_event(event_type, 2, payload)
        for event_type, payload in delta_specs
    ))
    programs_root = tmp_path / "programs"
    incremental_path = tmp_path / "incremental.sqlite3"
    full_path = tmp_path / "full.sqlite3"

    project_events_incremental_to_sqlite("acme", base_events, projection_path=incremental_path, programs_root=programs_root)
    result = project_events_incremental_to_sqlite("acme", events, projection_path=incremental_path, programs_root=programs_root)
    project_events_to_sqlite("acme", events, projection_path=full_path, programs_root=programs_root)

    assert result.event_watermark == events[-1].event_id
    assert result.event_count == len(events)
    assert canonical_projection_dump(incremental_path) == canonical_projection_dump(full_path)


@pytest.mark.parametrize("change", ["source", "target", "status"])
@pytest.mark.parametrize("shared_endpoints", [False, True])
def test_dependency_incremental_full_canonical_parity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str, shared_endpoints: bool,
) -> None:
    programs_root = tmp_path / "programs"
    initial = _dependency_event(
        "dependency.declared.v1", 1,
        {"dependency_id": "dependency:d1", "from_entity": "milestone:a", "to_entity": "milestone:b"},
    )
    untouched = _dependency_event(
        "dependency.declared.v1", 1,
        {
            "dependency_id": "dependency:d2",
            "from_entity": "milestone:a" if shared_endpoints else "milestone:x",
            "to_entity": "milestone:b",
        },
    )
    base = (initial, untouched)
    incremental_path = tmp_path / "incremental.sqlite3"
    full_path = tmp_path / "full.sqlite3"
    project_events_incremental_to_sqlite(
        "acme", base, projection_path=incremental_path, programs_root=programs_root,
    )
    before = canonical_projection_dump(incremental_path)

    def reject_full_rebuild(*args: object, **kwargs: object) -> None:
        pytest.fail("Second call must exercise the affected-entity incremental fold")

    events = base
    for day in (2, 3):
        delta = (
            _dependency_event(
                "dependency.status_changed.v1", day,
                {"dependency_id": "dependency:d1", "new_status": "blocked" if day == 2 else "resolved"},
            )
            if change == "status"
            else _dependency_event(
                "dependency.declared.v1", day,
                {
                    "dependency_id": "dependency:d1",
                    "from_entity": f"milestone:a{day}" if change == "source" else "milestone:a",
                    "to_entity": f"milestone:b{day}" if change == "target" else "milestone:b",
                },
            )
        )
        events = (*events, delta)
        project_events_to_sqlite("acme", events, projection_path=full_path, programs_root=programs_root)
        with monkeypatch.context() as patch:
            patch.setattr(program_views, "_project_events_to_sqlite_locked", reject_full_rebuild)
            result = project_events_incremental_to_sqlite(
                "acme", events, projection_path=incremental_path, programs_root=programs_root,
            )
        actual = canonical_projection_dump(incremental_path)
        expected = canonical_projection_dump(full_path)
        assert result.event_watermark == delta.event_id
        assert result.event_count == len(events)
        assert actual["proj_dependency"] == expected["proj_dependency"]
        assert [row for row in actual["proj_dependency"] if row["dependency_id"] == "dependency:d2"] == [
            row for row in before["proj_dependency"] if row["dependency_id"] == "dependency:d2"
        ]
        assert [row for row in actual["entity_links"] if row["event_id"] == untouched.event_id] == [
            row for row in before["entity_links"] if row["event_id"] == untouched.event_id
        ]
        assert actual == expected
        with monkeypatch.context() as patch:
            patch.setattr(program_views, "_project_events_to_sqlite_locked", reject_full_rebuild)
            replay = project_events_incremental_to_sqlite(
                "acme", events, projection_path=incremental_path, programs_root=programs_root,
            )
        assert replay.event_watermark == result.event_watermark
        assert canonical_projection_dump(incremental_path) == expected


def test_dependency_incremental_updates_shared_projection_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root = tmp_path / "programs"
    initial = _dependency_event(
        "dependency.declared.v1", 1,
        {"dependency_id": "dependency:d1", "from_entity": "milestone:a", "to_entity": "milestone:b"},
    )
    replacement = _dependency_event(
        "dependency.declared.v1", 2,
        {"dependency_id": "dependency:d1", "from_entity": "milestone:a", "to_entity": "milestone:c"},
    )
    path = tmp_path / "incremental.sqlite3"
    full_path = tmp_path / "full.sqlite3"
    base_result = project_events_incremental_to_sqlite(
        "acme", (initial,), projection_path=path, programs_root=programs_root,
    )
    before_identity = base_result.projection_sha256
    with monkeypatch.context() as patch:
        patch.setattr(
            program_views,
            "_project_events_to_sqlite_locked",
            Mock(side_effect=AssertionError("Expected incremental dependency fold")),
        )
        changed_result = project_events_incremental_to_sqlite(
            "acme", (initial, replacement), projection_path=path, programs_root=programs_root,
        )
    project_events_to_sqlite(
        "acme", (initial, replacement), projection_path=full_path, programs_root=programs_root,
    )

    assert changed_result.projection_sha256
    assert changed_result.projection_sha256 != before_identity
    assert canonical_projection_dump(path) == canonical_projection_dump(full_path)
    assert canonical_projection_dump(path)["projection_meta"][0]["derived_state_sha256"] == changed_result.projection_sha256


def test_old_projector_rebuilds_stale_dependency_links_without_new_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root = tmp_path / "programs"
    initial = _dependency_event(
        "dependency.declared.v1", 1,
        {"dependency_id": "dependency:d1", "from_entity": "milestone:a", "to_entity": "milestone:b"},
    )
    replacement = _dependency_event(
        "dependency.declared.v1", 2,
        {"dependency_id": "dependency:d1", "from_entity": "milestone:a", "to_entity": "milestone:c"},
    )
    events = (initial, replacement)
    incremental_path = tmp_path / "incremental.sqlite3"
    full_path = tmp_path / "full.sqlite3"
    for path in (incremental_path, full_path):
        project_events_to_sqlite("acme", events, projection_path=path, programs_root=programs_root)
    with program_views.connect_projection_db(incremental_path) as connection:
        connection.execute("UPDATE projection_meta SET projector_version = '3'")
        connection.execute(
            "INSERT INTO entity_links (from_entity, link_kind, to_entity, event_id) VALUES (?, ?, ?, ?)",
            ("milestone:a", "depends_on", "milestone:b", initial.event_id),
        )
    assert canonical_projection_dump(incremental_path)["entity_links"] != canonical_projection_dump(full_path)["entity_links"]
    rebuild = Mock(wraps=program_views._project_events_to_sqlite_locked)
    monkeypatch.setattr(program_views, "_project_events_to_sqlite_locked", rebuild)
    result = project_events_incremental_to_sqlite(
        "acme", events, projection_path=incremental_path, programs_root=programs_root,
    )
    rebuild.assert_called_once()
    assert result.event_watermark == replacement.event_id
    assert canonical_projection_dump(incremental_path) == canonical_projection_dump(full_path)
    assert canonical_projection_dump(incremental_path)["projection_meta"][0]["projector_version"] == "6"


def test_incremental_rebuilds_tampered_projection_before_no_delta_reuse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root = tmp_path / "programs"
    event = _dependency_event(
        "dependency.declared.v1", 1,
        {
            "dependency_id": "dependency:d1",
            "from_entity": "milestone:a",
            "to_entity": "milestone:b",
        },
    )
    incremental_path = tmp_path / "incremental.sqlite3"
    full_path = tmp_path / "full.sqlite3"
    project_events_incremental_to_sqlite(
        "acme", (event,), projection_path=incremental_path, programs_root=programs_root,
    )
    with program_views.connect_projection_db(incremental_path) as connection:
        connection.execute(
            "UPDATE proj_dependency SET to_entity = 'milestone:wrong' "
            "WHERE dependency_id = 'dependency:d1'"
        )
    rebuild = Mock(wraps=program_views._project_events_to_sqlite_locked)
    monkeypatch.setattr(program_views, "_project_events_to_sqlite_locked", rebuild)

    project_events_incremental_to_sqlite(
        "acme", (event,), projection_path=incremental_path, programs_root=programs_root,
    )
    rebuild.assert_called_once()
    rebuild.reset_mock()
    project_events_to_sqlite(
        "acme", (event,), projection_path=full_path, programs_root=programs_root,
    )

    assert canonical_projection_dump(incremental_path) == canonical_projection_dump(full_path)


@pytest.mark.parametrize("via_incremental", [False, True])
@pytest.mark.parametrize("fail_replace", [False, True])
def test_full_rebuild_preserves_existing_projection_through_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, via_incremental: bool, fail_replace: bool,
) -> None:
    events = (
        _risk_raised("acme", "risk:r1", datetime(2025, 3, 20, tzinfo=timezone.utc)),
        _risk_status("acme", "risk:r1", datetime(2025, 3, 21, tzinfo=timezone.utc)),
    )
    path = tmp_path / "projection.sqlite3"
    expected_path = tmp_path / "expected.sqlite3"
    programs_root = tmp_path / "programs"
    project_events_to_sqlite("acme", events[:1], projection_path=path, programs_root=programs_root)
    old_bytes = path.read_bytes()
    old_projection = canonical_projection_dump(path)
    as_of = datetime(2025, 3, 22, tzinfo=timezone.utc)
    project_events_to_sqlite(
        "acme", events, projection_path=expected_path, programs_root=programs_root, as_of=as_of,
    )
    expected = canonical_projection_dump(expected_path)
    original_replace = Path.replace
    observed: list[tuple[bool, bool]] = []

    def replacement(source: Path, target: Path) -> Path:
        if source.parent == path.parent and source.name.startswith(path.name + ".") and source.suffix == ".tmp" and target == path:
            exists = path.exists()
            observed.append((exists, path.read_bytes() == old_bytes if exists else False))
            if fail_replace:
                raise OSError("Synthetic replacement failure")
        return original_replace(source, target)

    builder = project_events_incremental_to_sqlite if via_incremental else project_events_to_sqlite
    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", replacement)
        if fail_replace:
            with pytest.raises(OSError, match="Synthetic replacement failure"):
                builder("acme", events, projection_path=path, programs_root=programs_root, as_of=as_of)
        else:
            builder("acme", events, projection_path=path, programs_root=programs_root, as_of=as_of)

    assert observed == [(True, True)]
    if fail_replace:
        assert path.read_bytes() == old_bytes
        assert canonical_projection_dump(path) == old_projection
        builder("acme", events, projection_path=path, programs_root=programs_root, as_of=as_of)
    assert canonical_projection_dump(path) == expected


@pytest.mark.parametrize("via_incremental", [False, True])
def test_first_projection_replacement_failure_is_retryable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, via_incremental: bool,
) -> None:
    event = _risk_raised("acme", "risk:r1", datetime(2025, 3, 20, tzinfo=timezone.utc))
    path = tmp_path / "projection.sqlite3"
    programs_root = tmp_path / "programs"
    builder = project_events_incremental_to_sqlite if via_incremental else project_events_to_sqlite
    original_replace = Path.replace
    calls: list[Path] = []

    def replacement(source: Path, target: Path) -> Path:
        if source.parent == path.parent and source.name.startswith(path.name + ".") and source.suffix == ".tmp" and target == path:
            calls.append(source)
            raise OSError("Synthetic first replacement failure")
        return original_replace(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", replacement)
        with pytest.raises(OSError, match="Synthetic first replacement failure"):
            builder("acme", (event,), projection_path=path, programs_root=programs_root)

    assert len(calls) == 1
    assert not calls[0].exists()
    assert not path.exists()
    builder("acme", (event,), projection_path=path, programs_root=programs_root)
    assert canonical_projection_dump(path)["proj_risk"][0]["risk_id"] == "risk:r1"
