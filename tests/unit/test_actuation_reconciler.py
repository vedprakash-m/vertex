from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Event

import pytest

from src.core.actuation_outbox import (
    DispatchResult,
    create_task_idempotency_key,
    dispatch_leased_create_task,
    enqueue_create_task_intent,
    outbox_db_path,
    reconcile_uncertain_create_task,
)
from src.core.actuation_reconciliation import (
    AuthorizedEffect,
    ReconciliationDisposition,
    ReconciliationObservation,
    _semantic_reconciliation_payload,
    reconcile_uncertain_effect,
    request_compensation,
)
from src.core.ledger.durable_outbox_store import (
    _STATE_RECEIPTS_SQL,
    OutboxError,
    enqueue,
    lease_next,
    load_entry,
    load_latest_receipt,
    mark_dispatched,
    mark_failed_terminal,
    mark_succeeded,
    mark_uncertain_remote_state,
)
from src.core._db import open_program_db_with_retry
from src.core.workspace_lease import ACTUATION_DISPATCH_DOMAIN
from tests.support.actuation_reconciliation import synthetic_authorized_effect_document
from tests.support.actuation_reconciliation import synthetic_completed_reconciliation


def _uncertain_create(programs_root: Path) -> tuple[str, Path]:
    key = create_task_idempotency_key(
        program_id="fixture",
        org="org",
        project="project",
        operation_intent_id="intent-1",
    )
    payload = {
        "program_id": "fixture",
        "operation": "create_task.v1",
        "operation_intent_id": "intent-1",
        "proposal_id": "proposal-1",
        "org": "org",
        "project": "project",
        "title": "Synthetic item",
        "authorized_effect": synthetic_authorized_effect_document(),
    }
    enqueue_create_task_intent(
        program_id="fixture",
        idempotency_key=key,
        operation_intent_id="intent-1",
        proposal_id="proposal-1",
        payload_json=json.dumps(payload),
        programs_root=programs_root,
    )
    outcome = dispatch_leased_create_task(
        program_id="fixture",
        idempotency_key=key,
        owner="worker",
        dispatch_fn=lambda entry: DispatchResult(
            succeeded=False,
            uncertain=True,
            failure_reason="synthetic response loss",
        ),
        programs_root=programs_root,
    )
    assert outcome.status == "uncertain_remote_state"
    return key, outbox_db_path("fixture", programs_root=programs_root)


def test_reconciliation_semantic_payload_falls_back_to_authorized_value() -> None:
    authorized = AuthorizedEffect.from_dict(
        synthetic_authorized_effect_document(operation="add_comment.v1")
    )

    payload = _semantic_reconciliation_payload(
        authorized,
        {"desired_effect": []},
    )

    assert payload == authorized.desired_value


@pytest.mark.parametrize(
    "change", ["missing_effect", "missing_causal", "mismatched_effect"]
)
def test_uncertain_reconciliation_refuses_rebound_semantic_identity(
    tmp_path: Path, change: str,
) -> None:
    key, db_path = _uncertain_create(tmp_path / "programs")
    entry = load_entry(db_path, key)
    assert entry is not None
    payload = json.loads(entry.payload_json)
    payload["target_identity"] = "origin1:retained"
    payload["approved_remote_marker"] = "vertex-effect-retained"
    payload["semantic_effect_id"] = "sek1:retained"
    payload["causal_occurrence_id"] = "meeting:action-1"
    if change == "missing_effect":
        payload.pop("semantic_effect_id")
    elif change == "missing_causal":
        payload.pop("causal_occurrence_id")
    with open_program_db_with_retry(db_path, durability="strict") as connection:
        connection.execute(
            "UPDATE outbox SET payload_json = ? WHERE outbox_id = ?",
            (json.dumps(payload, sort_keys=True), key),
        )

    with pytest.raises(
        OutboxError,
        match="semantic effect identity|causal occurrence|semantic identity",
    ):
        reconcile_uncertain_effect(
            db_path,
            key,
            reconciled_by="synthetic-provider",
            provider_lookup=lambda _entry: ReconciliationObservation(
                disposition=ReconciliationDisposition.ABSENT,
                reason="must not be reached",
            ),
        )


@pytest.mark.parametrize(
    ("observation", "expected_status", "expected_remote_id"),
    [
        (
            ReconciliationObservation(
                disposition=ReconciliationDisposition.CONFIRMED,
                remote_id=41,
                reason="one exact marker match",
            ),
            "completed",
            41,
        ),
        (
            ReconciliationObservation(
                disposition=ReconciliationDisposition.ABSENT,
                reason="complete lookup found no marker",
            ),
            "uncertain_remote_state",
            None,
        ),
    ],
)
def test_reconcile_uncertain_effect_records_authoritative_terminal_outcome(
    tmp_path: Path,
    observation: ReconciliationObservation,
    expected_status: str,
    expected_remote_id: int | None,
) -> None:
    key, db_path = _uncertain_create(tmp_path)

    outcome = reconcile_uncertain_effect(
        db_path,
        key,
        reconciled_by="synthetic-double",
        provider_lookup=lambda entry: (
            replace(
                observation,
                effect_reconciliation=synthetic_completed_reconciliation(
                    synthetic_authorized_effect_document(),
                    remote_id=observation.remote_id or 0,
                ),
            )
            if observation.disposition is ReconciliationDisposition.CONFIRMED
            else observation
        ),
    )

    assert outcome.entry.status == expected_status
    assert outcome.remote_id == expected_remote_id
    receipt = json.loads(load_latest_receipt(db_path, key) or "{}")
    assert receipt["terminal_status"] == expected_status
    assert receipt["reconciled_by"] == "synthetic-double"
    assert receipt["disposition"] == observation.disposition.value


@pytest.mark.parametrize(
    "disposition",
    [
        ReconciliationDisposition.INCONCLUSIVE,
        ReconciliationDisposition.CONFLICT,
    ],
)
def test_reconcile_uncertain_effect_blocks_incomplete_or_conflicting_lookup(
    tmp_path: Path,
    disposition: ReconciliationDisposition,
) -> None:
    key, db_path = _uncertain_create(tmp_path)

    outcome = reconcile_uncertain_effect(
        db_path,
        key,
        reconciled_by="synthetic-double",
        provider_lookup=lambda entry: ReconciliationObservation(
            disposition=disposition,
            reason="provider double cannot prove a unique exact effect",
        ),
    )

    assert outcome.entry.status == "uncertain_remote_state"
    assert outcome.remote_id is None
    receipt = json.loads(load_latest_receipt(db_path, key) or "{}")
    assert receipt["terminal_status"] == "uncertain_remote_state"
    assert receipt["disposition"] == disposition.value


def test_stale_reconciliation_cannot_resolve_a_later_attempt(
    tmp_path: Path,
) -> None:
    key, db_path = _uncertain_create(tmp_path)
    first = load_entry(db_path, key)
    assert first is not None
    callbacks: list[str] = []

    def stale_lookup(_entry):
        absent = reconcile_uncertain_effect(
            db_path,
            key,
            reconciled_by="winner",
            provider_lookup=lambda _current: ReconciliationObservation(
                ReconciliationDisposition.ABSENT,
                "complete lookup found no effect",
            ),
        )
        assert absent.status == "uncertain_remote_state"
        with open_program_db_with_retry(db_path, durability="strict") as connection:
            connection.execute("UPDATE outbox SET lease_fencing_token = lease_fencing_token + 1, "
                               "attempt_count = attempt_count + 1 WHERE outbox_id = ?", (key,))
        return ReconciliationObservation(
            ReconciliationDisposition.ABSENT,
            "stale first lookup",
        )

    with pytest.raises(OutboxError, match="changed during reconciliation"):
        reconcile_uncertain_effect(
            db_path,
            key,
            reconciled_by="stale-worker",
            provider_lookup=stale_lookup,
        )

    retained = load_entry(db_path, key)
    assert retained is not None
    assert retained.status == "uncertain_remote_state"
    assert retained.attempt_count == 2
    assert callbacks == []


def test_adapter_does_not_reconcile_a_new_attempt_after_its_initial_read(tmp_path: Path, monkeypatch) -> None:
    import src.core.actuation_outbox as service

    root = tmp_path / "programs"
    key, db_path = _uncertain_create(root)
    original = service.reconcile_uncertain_effect
    calls: list[str] = []

    def replace_attempt(*args, **kwargs):
        assert original(
            db_path, key, reconciled_by="winner",
            provider_lookup=lambda _entry: ReconciliationObservation(
                ReconciliationDisposition.ABSENT, "verified absent",
            ),
        ).status == "uncertain_remote_state"
        with open_program_db_with_retry(db_path, durability="strict") as connection:
            connection.execute("UPDATE outbox SET lease_fencing_token = lease_fencing_token + 1, "
                               "attempt_count = attempt_count + 1 WHERE outbox_id = ?", (key,))
        return original(*args, **kwargs)

    monkeypatch.setattr(service, "reconcile_uncertain_effect", replace_attempt)
    with pytest.raises(OutboxError, match="changed during reconciliation"):
        reconcile_uncertain_create_task(
            program_id="fixture", idempotency_key=key, reconciled_by="stale",
            marker_lookup=lambda entry: calls.append(entry.outbox_id),
            programs_root=root,
        )
    assert calls == []
    retained = load_entry(db_path, key)
    assert retained is not None and retained.attempt_count == 2


def test_absent_after_dispatch_stays_uncertain_and_records_observation(tmp_path: Path) -> None:
    key, db = _uncertain_create(tmp_path)
    outcome = reconcile_uncertain_effect(
        db, key, reconciled_by="operator",
        provider_lookup=lambda entry: ReconciliationObservation(ReconciliationDisposition.ABSENT, "verified absent"),
    )
    assert outcome.status == "uncertain_remote_state"
    assert outcome.entry.status == "uncertain_remote_state"
    receipt = json.loads(load_latest_receipt(db, key) or "{}")
    assert receipt["disposition"] == "absent"
    assert receipt["terminal_status"] == "uncertain_remote_state"


def test_lease_refuses_legacy_pending_absent_actuation_receipt(tmp_path: Path) -> None:
    db = tmp_path / "outbox.db"
    row = enqueue(db, "legacy", domain=ACTUATION_DISPATCH_DOMAIN, correlation_id="legacy",
                  payload_json=json.dumps({"operation": "create_task.v1"}))
    with open_program_db_with_retry(db, durability="strict") as connection:
        connection.executescript(_STATE_RECEIPTS_SQL)
        connection.execute(
            "INSERT INTO outbox_state_receipts(outbox_id, terminal_status, recorded_at, receipt_json) VALUES (?, ?, ?, ?)",
            ("legacy", "pending", "2026-01-01T00:00:00Z",
             json.dumps({"terminal_status": "pending", "disposition": "absent"})),
        )
    assert lease_next(db, ACTUATION_DISPATCH_DOMAIN, owner="worker") is None
    assert load_entry(db, "legacy") == row
    assert json.loads(load_latest_receipt(db, "legacy") or "{}")["disposition"] == "absent"


def test_load_entry_treats_only_an_empty_database_as_not_queued(tmp_path: Path) -> None:
    import sqlite3

    db = tmp_path / "outbox.sqlite3"
    sqlite3.connect(db).close()
    db.touch()
    assert load_entry(db, "same-key") is None

    with sqlite3.connect(db) as connection:
        connection.execute("CREATE TABLE unrelated (id INTEGER)")
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        load_entry(db, "same-key")


def test_unbound_concurrent_enqueue_reuses_the_same_key(tmp_path: Path, monkeypatch) -> None:
    import src.core.actuation_outbox as service

    root = tmp_path / "programs"
    db = outbox_db_path("fixture", programs_root=root)
    key = "same-key"
    payload = '{"operation":"create_task.v1","operation_intent_id":"intent","unbound":true}'
    original = service.load_entry
    seen = Event()
    ready = Event()

    def racing_load(path, outbox_id):
        result = original(path, outbox_id)
        if not seen.is_set():
            seen.set()
            assert ready.wait(5)
        return result

    monkeypatch.setattr(service, "load_entry", racing_load)

    def enqueue_one(index: int):
        if index == 1:
            assert seen.wait(5)
            ready.set()
        return enqueue_create_task_intent(
            program_id="fixture", idempotency_key=key, operation_intent_id="intent",
            proposal_id="proposal", payload_json=payload, programs_root=root,
        )

    # A deliberately unnormalizable legacy row still has an idempotent key.
    monkeypatch.setattr(service, "_semantic_effect_id", lambda **kwargs: None)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(enqueue_one, index) for index in range(2)]
        entries = [future.result(timeout=10) for future in futures]
    assert entries[0] == entries[1]
    assert load_entry(db, key) == entries[0]


def test_drain_refuses_an_older_unbound_effect_before_provider(tmp_path: Path) -> None:
    from src.core.ledger.durable_outbox_store import bind_effect, enqueue
    from src.core.operation_capabilities import normalize_semantic_payload, semantic_effect_key

    root = tmp_path / "programs"
    db = outbox_db_path("fixture", programs_root=root)
    key = "loser"
    payload_json = json.dumps({
        "program_id": "fixture", "operation": "create_task.v1",
        "operation_intent_id": "intent-1", "org": "org", "project": "project",
        "title": "Synthetic item", "authorized_effect": synthetic_authorized_effect_document(),
    })
    original = enqueue(
        db, key, domain=ACTUATION_DISPATCH_DOMAIN, correlation_id=key, payload_json=payload_json,
    )
    payload = json.loads(original.payload_json)
    effect = semantic_effect_key(
        program_id="fixture", provider="ado", tenant="org", project="project",
        operation="create_task.v1", target_identity="new", causal_occurrence_id="intent-1",
        payload=normalize_semantic_payload("create_task.v1", payload),
    )
    assert bind_effect(db, effect, "winner") == "winner"
    winner = enqueue(
        db, "winner", domain=ACTUATION_DISPATCH_DOMAIN, correlation_id="winner",
        payload_json=original.payload_json,
    )
    calls: list[str] = []

    def dispatch(entry):
        calls.append(entry.outbox_id)
        return DispatchResult(succeeded=False, uncertain=True)

    outcome = dispatch_leased_create_task(
        program_id="fixture", idempotency_key=winner.outbox_id, owner="worker",
        dispatch_fn=dispatch,
        programs_root=root,
    )
    assert calls == ["winner"]
    assert outcome.status == "uncertain_remote_state"
    retained = load_entry(db, key)
    assert retained is not None and retained.status == "failed_terminal"


@pytest.mark.parametrize("operation", [
    "add_comment.v1", "add_tag.v1", "set_field.v1", "teams_message.v1",
    "email_message.v1", "email.v1", "delete_comment.v1", "remove_tag.v1",
    "restore_field.v1",
])
def test_disabled_operations_are_registered_and_never_call_provider(tmp_path: Path, operation: str) -> None:
    from src.core.operation_capabilities import OperationCapability, lookup_capability

    capability = lookup_capability(operation)
    assert isinstance(capability, OperationCapability) and not capability.dispatchable
    root = tmp_path / "programs"
    key = operation
    entry = enqueue_create_task_intent(
        program_id="fixture", idempotency_key=key, operation_intent_id="intent",
        proposal_id="proposal", payload_json=json.dumps({"operation": operation}),
        programs_root=root, operation=operation, target_identity="target",
    )
    assert entry.status == "pending"
    with pytest.raises(OutboxError, match="draft/manual"):
        dispatch_leased_create_task(
            program_id="fixture", idempotency_key=key, owner="worker",
            dispatch_fn=lambda _entry: pytest.fail("disabled operation reached provider"),
            programs_root=root,
        )
    assert load_entry(outbox_db_path("fixture", programs_root=root), key) == entry


def test_reconcile_uncertain_effect_contains_lookup_exception_type_only(
    tmp_path: Path,
) -> None:
    key, db_path = _uncertain_create(tmp_path)

    def fail_lookup(entry):
        raise ConnectionError("provider-double private body")

    outcome = reconcile_uncertain_effect(
        db_path,
        key,
        reconciled_by="synthetic-double",
        provider_lookup=fail_lookup,
    )

    assert outcome.entry.status == "uncertain_remote_state"
    receipt = json.loads(load_latest_receipt(db_path, key) or "{}")
    assert receipt["disposition"] == "inconclusive"
    assert receipt["reason"] == "provider lookup raised ConnectionError"
    assert "private body" not in receipt["reason"]


def test_reconcile_uncertain_effect_refuses_unqualified_operation_before_lookup(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "outbox.db"
    entry = enqueue(
        db_path,
        "comment-1",
        domain=ACTUATION_DISPATCH_DOMAIN,
        correlation_id="comment-1",
        payload_json=json.dumps({"operation": "teams_message.v1"}),
    )
    leased = lease_next(db_path, ACTUATION_DISPATCH_DOMAIN, owner="worker")
    assert leased is not None
    dispatched = mark_dispatched(
        db_path,
        entry.outbox_id,
        owner="worker",
        fencing_token=leased.lease_fencing_token,
    )
    mark_uncertain_remote_state(
        db_path,
        entry.outbox_id,
        owner="worker",
        fencing_token=dispatched.lease_fencing_token,
        reason="synthetic uncertainty",
    )
    calls: list[str] = []

    with pytest.raises(OutboxError, match="marker and reconciliation"):
        reconcile_uncertain_effect(
            db_path,
            entry.outbox_id,
            reconciled_by="synthetic-double",
            provider_lookup=lambda current: calls.append(current.outbox_id)
            or ReconciliationObservation(
                disposition=ReconciliationDisposition.ABSENT,
                reason="not reached",
            ),
        )

    assert calls == []
    retained = load_entry(db_path, entry.outbox_id)
    assert retained is not None and retained.status == "uncertain_remote_state"


def test_disabled_ado_reconciliation_refuses_provider_lookup(tmp_path: Path) -> None:
    db = tmp_path / "outbox.db"
    entry = enqueue(
        db, "comment-1", domain=ACTUATION_DISPATCH_DOMAIN, correlation_id="comment-1",
        payload_json=json.dumps({"operation": "add_comment.v1"}),
    )
    leased = lease_next(db, ACTUATION_DISPATCH_DOMAIN, owner="worker")
    assert leased is not None
    mark_dispatched(db, entry.outbox_id, owner="worker", fencing_token=leased.lease_fencing_token)
    mark_uncertain_remote_state(db, entry.outbox_id, owner="worker", fencing_token=leased.lease_fencing_token,
                                reason="synthetic uncertainty")
    with pytest.raises(OutboxError, match="disabled"):
        reconcile_uncertain_effect(
            db, entry.outbox_id, reconciled_by="operator",
            provider_lookup=lambda entry: pytest.fail("disabled provider lookup reached"),
        )


def test_failure_transition_persists_terminal_receipt(tmp_path: Path) -> None:
    db_path = tmp_path / "outbox.db"
    entry = enqueue(
        db_path,
        "failed-1",
        domain="synthetic",
        correlation_id="failed-1",
        payload_json=json.dumps({"operation": "synthetic.v1"}),
    )
    leased = lease_next(db_path, "synthetic", owner="worker")
    assert leased is not None
    mark_dispatched(
        db_path,
        entry.outbox_id,
        owner="worker",
        fencing_token=leased.lease_fencing_token,
    )

    transition = mark_failed_terminal(
        db_path,
        entry.outbox_id,
        owner="worker",
        fencing_token=leased.lease_fencing_token,
        reason="definite synthetic rejection",
    )

    assert transition.status == "failed_terminal"
    receipt = json.loads(load_latest_receipt(db_path, entry.outbox_id) or "{}")
    assert receipt["terminal_status"] == "failed_terminal"
    assert receipt["reason"] == "definite synthetic rejection"
    assert receipt["attempt_count"] == 1


def test_refused_terminal_transition_does_not_create_receipt_table(
    tmp_path: Path,
) -> None:
    from src.core._db import open_program_db_with_retry

    db_path = tmp_path / "outbox.db"
    entry = enqueue(
        db_path,
        "failed-1",
        domain="synthetic",
        correlation_id="failed-1",
        payload_json=json.dumps({"operation": "synthetic.v1"}),
    )
    leased = lease_next(db_path, "synthetic", owner="worker")
    assert leased is not None

    with pytest.raises(OutboxError, match="lease"):
        mark_failed_terminal(
            db_path,
            entry.outbox_id,
            owner="stale-worker",
            fencing_token=leased.lease_fencing_token,
            reason="stale owner must not receive a receipt",
        )

    with open_program_db_with_retry(db_path, read_only=True) as connection:
        assert connection.execute(
            "SELECT 1 FROM sqlite_master WHERE name='outbox_state_receipts'"
        ).fetchone() is None


def test_failure_receipt_insert_fault_rolls_back_terminal_transition(
    tmp_path: Path,
) -> None:
    import sqlite3

    from src.core._db import open_program_db_with_retry

    db_path = tmp_path / "outbox.db"
    entry = enqueue(
        db_path,
        "failed-1",
        domain="synthetic",
        correlation_id="failed-1",
        payload_json=json.dumps({"operation": "synthetic.v1"}),
    )
    leased = lease_next(db_path, "synthetic", owner="worker")
    assert leased is not None
    dispatched = mark_dispatched(
        db_path,
        entry.outbox_id,
        owner="worker",
        fencing_token=leased.lease_fencing_token,
    )
    with open_program_db_with_retry(db_path) as connection:
        connection.executescript(_STATE_RECEIPTS_SQL)
        connection.execute(
            "CREATE TRIGGER receipt_fault BEFORE INSERT ON outbox_state_receipts "
            "BEGIN SELECT RAISE(ABORT, 'receipt fault'); END"
        )

    with pytest.raises(sqlite3.IntegrityError):
        mark_failed_terminal(
            db_path,
            entry.outbox_id,
            owner="worker",
            fencing_token=leased.lease_fencing_token,
            reason="definite synthetic rejection",
        )

    retained = load_entry(db_path, entry.outbox_id)
    assert retained == dispatched
    assert load_latest_receipt(db_path, entry.outbox_id) is None


def test_request_compensation_is_capability_gated_and_persisted(tmp_path: Path) -> None:
    db_path = tmp_path / "outbox.db"
    entry = enqueue(
        db_path,
        "comment-1",
        domain="synthetic",
        correlation_id="comment-1",
        payload_json=json.dumps({"operation": "add_comment.v1"}),
    )
    leased = lease_next(db_path, "synthetic", owner="worker")
    assert leased is not None
    mark_dispatched(
        db_path,
        entry.outbox_id,
        owner="worker",
        fencing_token=leased.lease_fencing_token,
    )
    succeeded = mark_succeeded(
        db_path,
        entry.outbox_id,
        owner="worker",
        fencing_token=leased.lease_fencing_token,
    )

    compensated = request_compensation(
        db_path,
        entry.outbox_id,
        owner="worker",
        fencing_token=succeeded.lease_fencing_token,
        reason="synthetic recipient/effect mismatch",
    )

    assert compensated.status == "compensation_required"
    receipt = json.loads(load_latest_receipt(db_path, entry.outbox_id) or "{}")
    assert receipt["terminal_status"] == "compensation_required"
    assert receipt["operation"] == "add_comment.v1"


def test_request_compensation_refuses_noncompensable_create(tmp_path: Path) -> None:
    db_path = tmp_path / "outbox.db"
    entry = enqueue(
        db_path,
        "create-1",
        domain="synthetic",
        correlation_id="create-1",
        payload_json=json.dumps({"operation": "create_task.v1"}),
    )
    leased = lease_next(db_path, "synthetic", owner="worker")
    assert leased is not None
    mark_dispatched(
        db_path,
        entry.outbox_id,
        owner="worker",
        fencing_token=leased.lease_fencing_token,
    )
    succeeded = mark_succeeded(
        db_path,
        entry.outbox_id,
        owner="worker",
        fencing_token=leased.lease_fencing_token,
    )

    with pytest.raises(OutboxError, match="no approved compensation"):
        request_compensation(
            db_path,
            entry.outbox_id,
            owner="worker",
            fencing_token=succeeded.lease_fencing_token,
            reason="must remain manual",
        )
    assert load_entry(db_path, entry.outbox_id) == succeeded


def test_reconcile_and_compensation_fail_closed_on_invalid_rows_and_capabilities(tmp_path: Path) -> None:
    db_path = tmp_path / "outbox_invalid.db"
    bad_json = enqueue(
        db_path, "bad-json", domain="synthetic", correlation_id="bad-json", payload_json="{not-json",
    )
    leased_bad = lease_next(db_path, "synthetic", owner="worker")
    assert leased_bad is not None
    mark_dispatched(db_path, bad_json.outbox_id, owner="worker", fencing_token=leased_bad.lease_fencing_token)
    mark_uncertain_remote_state(db_path, bad_json.outbox_id, owner="worker", fencing_token=leased_bad.lease_fencing_token, reason="lost")
    with pytest.raises(OutboxError, match="not valid JSON"):
        reconcile_uncertain_effect(
            db_path, bad_json.outbox_id, reconciled_by="op", provider_lookup=lambda _e: ReconciliationObservation(ReconciliationDisposition.ABSENT, "x"),
        )

    bad_op = enqueue(
        db_path, "bad-op", domain="synthetic", correlation_id="bad-op", payload_json=json.dumps({"operation": "unknown_op.v1"}),
    )
    leased_op = lease_next(db_path, "synthetic", owner="worker")
    assert leased_op is not None
    mark_dispatched(db_path, bad_op.outbox_id, owner="worker", fencing_token=leased_op.lease_fencing_token)
    mark_uncertain_remote_state(db_path, bad_op.outbox_id, owner="worker", fencing_token=leased_op.lease_fencing_token, reason="lost")
    with pytest.raises(OutboxError, match="no registered capability"):
        reconcile_uncertain_effect(
            db_path, bad_op.outbox_id, reconciled_by="op", provider_lookup=lambda _e: ReconciliationObservation(ReconciliationDisposition.ABSENT, "x"),
        )
    with pytest.raises(OutboxError, match="unknown outbox row"):
        request_compensation(db_path, "nonexistent", owner="worker", fencing_token=1, reason="nope")
    with pytest.raises(OutboxError, match="no registered capability"):
        request_compensation(db_path, bad_op.outbox_id, owner="worker", fencing_token=leased_op.lease_fencing_token, reason="nope")

    # Non-dict JSON payload & empty operation guards + provider lookup exceptions/invalid returns
    list_row = enqueue(db_path, "list-json", domain="synthetic", correlation_id="list-json", payload_json="[1, 2]")
    leased_list = lease_next(db_path, "synthetic", owner="worker")
    assert leased_list is not None
    mark_dispatched(db_path, list_row.outbox_id, owner="worker", fencing_token=leased_list.lease_fencing_token)
    mark_uncertain_remote_state(db_path, list_row.outbox_id, owner="worker", fencing_token=leased_list.lease_fencing_token, reason="lost")
    with pytest.raises(OutboxError, match="not an object"):
        reconcile_uncertain_effect(db_path, list_row.outbox_id, reconciled_by="op", provider_lookup=lambda _e: ReconciliationObservation(ReconciliationDisposition.ABSENT, "x"))

    empty_op = enqueue(db_path, "empty-op", domain="synthetic", correlation_id="empty-op", payload_json=json.dumps({"operation": ""}))
    leased_empty = lease_next(db_path, "synthetic", owner="worker")
    assert leased_empty is not None
    mark_dispatched(db_path, empty_op.outbox_id, owner="worker", fencing_token=leased_empty.lease_fencing_token)
    mark_uncertain_remote_state(db_path, empty_op.outbox_id, owner="worker", fencing_token=leased_empty.lease_fencing_token, reason="lost")
    with pytest.raises(OutboxError, match="operation is invalid"):
        reconcile_uncertain_effect(db_path, empty_op.outbox_id, reconciled_by="op", provider_lookup=lambda _e: ReconciliationObservation(ReconciliationDisposition.ABSENT, "x"))

    valid_row = enqueue(
        db_path, "valid-create", domain="synthetic", correlation_id="valid-create",
        payload_json=json.dumps({"operation": "create_task.v1", "org": "o", "project": "p", "operation_intent_id": "i"}),
    )
    leased_valid = lease_next(db_path, "synthetic", owner="worker")
    assert leased_valid is not None
    mark_dispatched(db_path, valid_row.outbox_id, owner="worker", fencing_token=leased_valid.lease_fencing_token)
    with pytest.raises(OutboxError, match="applies only to an uncertain_remote_state"):
        reconcile_uncertain_effect(db_path, valid_row.outbox_id, reconciled_by="op", provider_lookup=lambda _e: ReconciliationObservation(ReconciliationDisposition.ABSENT, "x"))
    mark_uncertain_remote_state(db_path, valid_row.outbox_id, owner="worker", fencing_token=leased_valid.lease_fencing_token, reason="lost")

    raising_outcome = reconcile_uncertain_effect(
        db_path, valid_row.outbox_id, reconciled_by="op", provider_lookup=lambda _e: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    assert raising_outcome.status == "uncertain_remote_state"
    invalid_obs_outcome = reconcile_uncertain_effect(
        db_path, valid_row.outbox_id, reconciled_by="op", provider_lookup=lambda _e: "not-an-obs",  # type: ignore[return-value]
    )
    assert invalid_obs_outcome.status == "uncertain_remote_state"
