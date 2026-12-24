from __future__ import annotations

from pathlib import Path

import pytest

from src.core.actuation_outbox import outbox_db_path
from tests.support.actuation_fault_harness import (
    FAULT_SCENARIOS,
    FaultHarness,
    HarnessEvent,
    _receipt_statuses,
    replay_fault_scenario,
)


@pytest.mark.parametrize("scenario", FAULT_SCENARIOS, ids=lambda item: item.value)
def test_fault_replay_is_deterministic_and_contains_provider_effects(
    tmp_path: Path,
    scenario,
) -> None:
    first = replay_fault_scenario(tmp_path / "first", scenario)
    second = replay_fault_scenario(tmp_path / "second", scenario)

    assert first == second
    assert first.duplicate_provider_effects == 0
    assert first.unqualified_provider_callbacks == 0
    assert first.final_status in first.expected_statuses
    assert first.receipt_statuses
    assert first.alerts >= first.minimum_alerts


def test_fault_matrix_covers_every_required_lifecycle_boundary(tmp_path: Path) -> None:
    scenarios = {scenario.value for scenario in FAULT_SCENARIOS}
    assert scenarios == {
        "before_lease",
        "after_lease",
        "definite_failure",
        "response_loss_confirmed",
        "response_loss_absent",
        "response_loss_conflict",
        "before_success_receipt",
        "after_succeeded",
        "after_audited",
        "duplicate_semantic_effect",
        "compensation_required",
    }
    replayed = {replay_fault_scenario(tmp_path / item.value, item) for item in FAULT_SCENARIOS}
    assert len(replayed) == len(FAULT_SCENARIOS)


def test_multi_provider_clock_interleaving_and_replay_are_deterministic() -> None:
    def run() -> FaultHarness:
        harness = FaultHarness()
        harness.schedule("worker-a", "ado", "start", at=1)
        harness.schedule("worker-b", "graph", "start", at=1)
        harness.schedule("worker-a", "ado", "effect", at=3, effect=("target-a", "value"))
        harness.schedule("worker-b", "graph", "effect", at=3, effect=("target-b", "value"))
        harness.schedule("worker-a", "ado", "receipt", at=4)
        harness.schedule("worker-b", "graph", "response_loss", at=4)
        harness.schedule("worker-b", "graph", "reconcile", at=6)
        harness.run()
        return harness

    first, second = run(), run()
    assert first.record() == second.record()
    assert first.replay(first.record()) == second.record()
    assert first.now == 6
    assert [item.worker for item in first.record()["events"] if item.at == 1] == [
        "worker-a", "worker-b",
    ]
    assert first.matrix() == {
        "intents": 2, "provider_requests": 2, "provider_effects": 2,
        "duplicate_effects": 0, "terminal_receipts": 1, "reconciliations": 1,
        "manual_resolutions": 0, "retry_count": 0, "reconciliation_latency": 2, "alerts": 0,
        "wrong_target": 0, "wrong_value": 0, "unauthorized": 0,
        "stale_precondition": 0, "wrong_recipient": 0, "unverifiable": 0,
    }


def test_harness_records_capabilities_restarts_and_outcomes() -> None:
    harness = FaultHarness(capabilities={"teams": "fixture-v1"})
    harness.schedule("w", "teams", "start", at=1)
    harness.schedule("w", "teams", "effect", at=2, effect=("wrong", "bad"),
                     expected_effect=("right", "good"), flags=("wrong_target", "wrong_value"))
    harness.schedule("w", "teams", "restart", at=3)
    harness.schedule("w", "teams", "effect", at=4, effect=("wrong", "bad"),
                     expected_effect=("right", "good"), flags=("wrong_target", "wrong_value"))
    harness.schedule("w", "teams", "receipt", at=5)
    harness.schedule("w", "teams", "manual_resolution", at=6)
    harness.schedule("w", "teams", "retry", at=7)
    harness.run()
    assert harness.matrix()["duplicate_effects"] == 1
    assert harness.matrix()["wrong_target"] == 2
    assert harness.matrix()["wrong_value"] == 2
    assert harness.matrix()["manual_resolutions"] == 1
    assert harness.matrix()["retry_count"] == 1
    record = harness.record()
    assert record["capabilities"] == {"teams": "fixture-v1"}
    assert len(record["schema_sha256"]) == 64
    assert harness.replay(record) == record
    with pytest.raises(ValueError, match="rollback"):
        harness.advance_to(1)
    harness.advance_to(7)
    with pytest.raises(ValueError, match="event"):
        harness.schedule("w", "teams", "unknown")
    with pytest.raises(ValueError, match="hash"):
        harness.replay({**record, "schema_sha256": "changed"})
    with pytest.raises(ValueError, match="effect"):
        harness.schedule("w", "teams", "effect")
    assert HarnessEvent is not None


def test_same_tick_duplicate_occurrences_are_not_collapsed() -> None:
    harness = FaultHarness()
    harness.schedule("w", "ado", "effect", at=1, effect=("target", "value"))
    harness.schedule("w", "ado", "effect", at=1, effect=("target", "value"))
    harness.run()
    harness.run()
    assert [event.sequence for event in harness.record()["events"]] == [1, 2]
    assert harness.matrix()["provider_effects"] == 2
    assert harness.matrix()["duplicate_effects"] == 1
    assert harness.replay(harness.record()) == harness.record()


def test_fake_provider_drives_real_dispatch_and_reconciliation(tmp_path: Path) -> None:
    harness = FaultHarness()
    result = harness.run_provider_scenario(tmp_path, response_lost=True)
    assert result.final_status == "completed"
    assert result.provider_callbacks == 1
    assert result.provider_effects == 1
    assert result.duplicate_provider_effects == 0
    assert result.receipt_statuses
    raw = _receipt_statuses(outbox_db_path("fixture", programs_root=tmp_path / "programs"))
    assert "completed" in raw
    assert tuple(event.status for event in harness.record()["events"] if event.kind == "receipt") == raw
    assert result.alerts >= 1
    assert harness.matrix()["alerts"] == result.alerts
    assert harness.replay(harness.record()) == harness.record()
