"""Contract test: every tier decision reaches a durable sink (ADF-W0.7).

Verifies that one deterministic hit and one frontier call each produce a
durable ``TierDecisionRecord`` row in the program's tier-decision store, and
that the rows survive a simulated restart (fresh read).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest

import src.core.measurement_store as measurement_store
from src.ai.tiered_router import (
    RouteOutcome,
    RouteResult,
    Tier,
    TierDecision,
    register_decision_sink,
    reset_recorded_decisions,
    sink_failure_count,
)
from src.core.measurement_store import (
    TierDecisionSinkConfig,
    make_tier_decision_sink,
    read_measurements,
    tier_decision_store_path,
)
from src.core.policy_loader import AIFeaturePolicy


def _policy(frontier_eligible: bool) -> AIFeaturePolicy:
    return AIFeaturePolicy(
        max_tokens=800,
        temperature=0.2,
        model_tier="frontier",
        tier0_confidence_threshold=0.5,
        deterministic_first=True,
        frontier_eligible=frontier_eligible,
    )


def test_deterministic_hit_and_frontier_call_produce_durable_rows(tmp_path: Path) -> None:
    reset_recorded_decisions()
    config = TierDecisionSinkConfig(
        program_id="acme",
        edition_id="acme_weekly",
        run_id="run-contract",
        execution_mode="enforce",
        policy_version="1",
        programs_root=tmp_path,
    )
    sink = make_tier_decision_sink(config)
    register_decision_sink(sink)
    try:
        # Deterministic hit: lower tier answers with high confidence.
        result: RouteResult[str] = _route_deterministic_hit()
        assert result.decision.tier is Tier.DETERMINISTIC
        assert result.decision.outcome is RouteOutcome.DETERMINISTIC_HIT

        # Frontier call: no lower tier hits, frontier invoked.
        result2: RouteResult[str] = _route_frontier_call()
        assert result2.decision.tier is Tier.FRONTIER
        assert result2.decision.outcome is RouteOutcome.FRONTIER_CALL
    finally:
        from src.ai.tiered_router import unregister_decision_sink

        unregister_decision_sink(sink)

    # Durable rows exist and survive a fresh read (simulated restart).
    store = tier_decision_store_path("acme", programs_root=tmp_path)
    rows = read_measurements(store)
    assert len(rows) == 2
    tiers = [r["chosen_tier"] for r in rows]
    outcomes = [r["outcome"] for r in rows]
    assert "deterministic" in tiers
    assert "frontier" in tiers
    assert "deterministic_hit" in outcomes
    assert "frontier_call" in outcomes
    # Each row carries schema version, execution mode, and a valid checksum.
    from src.core.measurement_store import compute_record_checksum, verify_record_checksum

    for row in rows:
        assert row["schema_version"] == "1"
        assert row["execution_mode"] == "enforce"
        assert row["run_id"] == "run-contract"
        assert row["program_id"] == "acme"
        body = {k: v for k, v in row.items() if k != "record_checksum"}
        assert row["record_checksum"] == compute_record_checksum(body)
        assert verify_record_checksum(row) is True


def test_streaming_beyond_ring_capacity_persists_every_decision(tmp_path: Path) -> None:
    """The diagnostic ring must never be the durable measurement boundary."""
    reset_recorded_decisions()
    sink = make_tier_decision_sink(
        TierDecisionSinkConfig(
            program_id="acme", edition_id=None, run_id="long-run", execution_mode="enforce", programs_root=tmp_path
        )
    )
    register_decision_sink(sink)
    try:
        for _ in range(3_000):
            _route_deterministic_hit()
    finally:
        from src.ai.tiered_router import unregister_decision_sink

        unregister_decision_sink(sink)
    assert len(read_measurements(tier_decision_store_path("acme", programs_root=tmp_path))) == 3_000


def test_sink_failure_is_counted_without_breaking_routing() -> None:
    reset_recorded_decisions()

    def broken_sink(_decision: TierDecision) -> None:
        raise OSError("disk full")

    register_decision_sink(broken_sink)
    try:
        result = _route_deterministic_hit()
    finally:
        from src.ai.tiered_router import unregister_decision_sink

        unregister_decision_sink(broken_sink)
    assert result.value == "det-answer"
    assert sink_failure_count() == 1


@pytest.mark.parametrize("after_write", [False, True])
def test_durable_sink_failure_is_counted_without_breaking_routing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, after_write: bool,
) -> None:
    reset_recorded_decisions()
    append = measurement_store.append_measurement

    def fail_write(path: Path, record: object) -> None:
        if after_write:
            append(path, record)
        raise OSError("synthetic write failure")

    monkeypatch.setattr(measurement_store, "append_measurement", fail_write)
    sink = make_tier_decision_sink(
        TierDecisionSinkConfig(
            program_id="acme", edition_id=None, run_id="failure-run",
            execution_mode="enforce", programs_root=tmp_path,
        )
    )
    captured: list[TierDecision] = []
    register_decision_sink(sink)
    register_decision_sink(captured.append)
    try:
        result = _route_deterministic_hit()
    finally:
        from src.ai.tiered_router import unregister_decision_sink

        unregister_decision_sink(sink)
        unregister_decision_sink(captured.append)

    assert result.value == "det-answer"
    assert sink_failure_count() == 1
    assert len(captured) == 1
    rows = read_measurements(tier_decision_store_path("acme", programs_root=tmp_path))
    assert len(rows) == int(after_write)


def test_durable_sink_failure_marks_run_health_degraded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.alerts import read_alerts
    from src.core.cockpit_builder import _build_reliability_summary
    from src.core.measurement_store import read_tier_measurement_failures

    reset_recorded_decisions()

    def fail_write(_path: Path, _record: object) -> None:
        raise OSError("synthetic write failure")

    monkeypatch.setattr(measurement_store, "append_measurement", fail_write)
    sink = make_tier_decision_sink(
        TierDecisionSinkConfig(
            program_id="acme",
            edition_id="acme_weekly",
            run_id="failure-run",
            execution_mode="enforce",
            programs_root=tmp_path,
        )
    )
    register_decision_sink(sink)
    try:
        result = _route_deterministic_hit()
    finally:
        from src.ai.tiered_router import unregister_decision_sink

        unregister_decision_sink(sink)

    assert result.value == "det-answer"
    failures = read_tier_measurement_failures("acme", programs_root=tmp_path)
    assert len(failures) == 1
    assert failures[0]["tier_measurement_failure_count"] == 1
    assert failures[0]["run_id"] == "failure-run"
    assert failures[0]["health_status"] == "degraded"
    alerts = read_alerts("acme", programs_root=tmp_path)
    assert any(alert.category == "tier_measurement_failure" for alert in alerts)

    summary, findings = _build_reliability_summary(
        "acme",
        programs_root=tmp_path,
        observed_at=datetime.now(timezone.utc),
        events=(),
    )
    assert summary.tier_measurement_failure_count == 1
    finding = next(item for item in findings if item.finding_id == "reliability.tier_measurement.degraded")
    assert finding.status == "warn"
    assert "failure-run" in finding.detail


def test_double_tier_health_persistence_failure_preserves_original_error_and_run_health(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.cockpit_builder import _build_reliability_summary

    reset_recorded_decisions()
    monkeypatch.setattr(
        measurement_store,
        "append_measurement",
        Mock(side_effect=OSError("synthetic primary write failure")),
    )
    monkeypatch.setattr(
        measurement_store,
        "append_jsonl_line",
        Mock(side_effect=RuntimeError("synthetic failure-store error")),
    )
    monkeypatch.setattr(
        "src.core.alerts.append_or_suppress_alert",
        Mock(side_effect=RuntimeError("synthetic alert error")),
    )
    sink = make_tier_decision_sink(
        TierDecisionSinkConfig(
            program_id="acme",
            edition_id="acme_weekly",
            run_id="double-failure-run",
            execution_mode="enforce",
            programs_root=tmp_path,
        )
    )
    decision = TierDecision(
        feature="test_feature",
        tier=Tier.DETERMINISTIC,
        outcome=RouteOutcome.DETERMINISTIC_HIT,
        confidence=1.0,
        frontier_called=False,
        trace_id="double-failure-run",
        recorded_at="2026-07-11T12:07:00+00:00",
    )

    with pytest.raises(OSError, match="synthetic primary write failure"):
        sink(decision)

    summary, findings = _build_reliability_summary(
        "acme",
        programs_root=tmp_path,
        observed_at=datetime.now(timezone.utc),
        events=(),
    )

    assert summary.tier_measurement_failure_count == 1
    finding = next(
        item
        for item in findings
        if item.finding_id == "reliability.tier_measurement.degraded"
    )
    assert "in-process" in finding.detail
    assert "double-failure-run" in finding.detail


def test_in_process_health_failure_cannot_mask_original_tier_sink_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        measurement_store,
        "append_measurement",
        Mock(side_effect=OSError("synthetic primary write failure")),
    )
    monkeypatch.setattr(
        measurement_store,
        "append_jsonl_line",
        Mock(side_effect=RuntimeError("synthetic failure-store error")),
    )
    monkeypatch.setattr(
        "src.core.alerts.append_or_suppress_alert",
        Mock(side_effect=RuntimeError("synthetic alert error")),
    )
    monkeypatch.setattr(
        measurement_store,
        "_record_in_process_tier_measurement_failure",
        Mock(side_effect=RuntimeError("synthetic in-process retention error")),
    )
    sink = make_tier_decision_sink(
        TierDecisionSinkConfig(
            program_id="acme",
            edition_id=None,
            run_id="in-process-failure-run",
            execution_mode="enforce",
            programs_root=tmp_path,
        )
    )
    decision = TierDecision(
        feature="test_feature",
        tier=Tier.DETERMINISTIC,
        outcome=RouteOutcome.DETERMINISTIC_HIT,
        confidence=1.0,
        frontier_called=False,
        trace_id="in-process-failure-run",
        recorded_at="2026-07-11T12:08:00+00:00",
    )

    with pytest.raises(OSError, match="synthetic primary write failure"):
        sink(decision)


def test_durable_sink_failure_excludes_surviving_row_from_efficiency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.cockpit_builder import _build_economics_summary

    reset_recorded_decisions()
    append = measurement_store.append_measurement

    def write_then_fail(path: Path, record: object) -> None:
        append(path, record)
        raise OSError("synthetic post-write failure")

    monkeypatch.setattr(measurement_store, "append_measurement", write_then_fail)
    sink = make_tier_decision_sink(
        TierDecisionSinkConfig(
            program_id="acme",
            edition_id=None,
            run_id="failure-after-write",
            execution_mode="enforce",
            programs_root=tmp_path,
        )
    )
    register_decision_sink(sink)
    try:
        _route_deterministic_hit()
    finally:
        from src.ai.tiered_router import unregister_decision_sink

        unregister_decision_sink(sink)

    summary, findings = _build_economics_summary(
        "acme",
        programs_root=tmp_path,
        observed_at=datetime.now(timezone.utc),
    )

    assert summary.cache_hit_rate is None
    finding = next(item for item in findings if item.finding_id == "economics.tier_decisions.degraded")
    assert finding.status == "warn"
    assert "failure-after-write" in finding.detail


def test_tier_measurement_failure_store_rejects_invalid_typed_row(tmp_path: Path) -> None:
    import json

    from src.core.measurement_store import (
        MeasurementReadError,
        compute_record_checksum,
        read_tier_measurement_failures,
        tier_measurement_failure_store_path,
    )

    path = tier_measurement_failure_store_path("acme", programs_root=tmp_path)
    path.parent.mkdir(parents=True)
    payload = {
        "schema_version": "1",
        "program_id": "acme",
        "edition_id": None,
        "run_id": "failure-run",
        "feature": "test_feature",
        "execution_mode": "enforce",
        "tier_measurement_failure_count": True,
        "health_status": "degraded",
        "recorded_at": "2026-01-01T00:00:00+00:00",
        "failure_class": "OSError",
    }
    payload["record_checksum"] = compute_record_checksum(payload)
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    with pytest.raises(MeasurementReadError, match="invalid tier measurement failure record"):
        read_tier_measurement_failures("acme", programs_root=tmp_path)


def _route_deterministic_hit() -> RouteResult[str]:
    from src.ai.tiered_router import TierResult, route_through_tiers

    return route_through_tiers(
        "test_feature",
        deterministic_fn=lambda: TierResult(value="det-answer", confidence=0.99),
        frontier_fn=lambda: "frontier-answer",
        policy=_policy(frontier_eligible=True),
    )


def _route_frontier_call() -> RouteResult[str]:
    from src.ai.tiered_router import route_through_tiers

    return route_through_tiers(
        "test_feature",
        deterministic_fn=lambda: None,
        frontier_fn=lambda: "frontier-answer",
        policy=_policy(frontier_eligible=True),
    )
