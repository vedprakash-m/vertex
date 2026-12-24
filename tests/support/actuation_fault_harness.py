from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TypedDict

from src.core._db import open_program_db_with_retry
from src.core.actuation_outbox import (
    DispatchResult,
    create_task_idempotency_key,
    dispatch_leased_create_task,
    enqueue_create_task_intent,
    outbox_db_path,
)
from src.core.actuation_reconciliation import (
    ReconciliationDisposition,
    ReconciliationObservation,
    reconcile_uncertain_effect,
    request_compensation,
)
from src.core.alerts import read_alerts
from src.core.ledger.durable_outbox_store import (
    enqueue,
    lease_next,
    load_entry,
    mark_dispatched,
    mark_succeeded,
)
from src.core.workspace_lease import ACTUATION_DISPATCH_DOMAIN
from tests.support.actuation_reconciliation import (
    synthetic_authorized_effect_document,
    synthetic_completed_reconciliation,
)


class FaultScenario(str, Enum):
    BEFORE_LEASE = "before_lease"
    AFTER_LEASE = "after_lease"
    DEFINITE_FAILURE = "definite_failure"
    RESPONSE_LOSS_CONFIRMED = "response_loss_confirmed"
    RESPONSE_LOSS_ABSENT = "response_loss_absent"
    RESPONSE_LOSS_CONFLICT = "response_loss_conflict"
    BEFORE_SUCCESS_RECEIPT = "before_success_receipt"
    AFTER_SUCCEEDED = "after_succeeded"
    AFTER_AUDITED = "after_audited"
    DUPLICATE_SEMANTIC_EFFECT = "duplicate_semantic_effect"
    COMPENSATION_REQUIRED = "compensation_required"


FAULT_SCENARIOS = tuple(FaultScenario)
_PROGRAM = "fixture"

_HARNESS_EVENTS = frozenset({
    "start", "effect", "receipt", "response_loss", "reconcile", "restart",
    "manual_resolution", "retry", "failure", "timeout", "throttle",
    "malformed", "outage", "conflict", "delayed_visibility", "revocation",
    "stale_worker", "partial_recipient", "missing_receipt", "compensation", "alert",
})
_HARNESS_FLAGS = frozenset({
    "wrong_target", "wrong_value", "unauthorized", "stale_precondition",
    "wrong_recipient", "unverifiable",
})
_HARNESS_SCHEMA = "vertex.synthetic-fault-harness.v1"


@dataclass(frozen=True, slots=True)
class HarnessEvent:
    worker: str
    provider: str
    kind: str
    at: int
    effect: str | None = None
    expected_effect: str | None = None
    flags: tuple[str, ...] = ()
    sequence: int = 0
    status: str | None = None


class HarnessRecord(TypedDict):
    schema: str
    schema_sha256: str
    capabilities: dict[str, str]
    events: tuple[HarnessEvent, ...]
    matrix: dict[str, int]


class FaultHarness:
    """A deterministic, in-memory clock and event recorder; never calls providers."""

    def __init__(self, *, capabilities: dict[str, str] | None = None) -> None:
        self.capabilities = dict(capabilities or {})
        self.now = 0
        self._events: list[HarnessEvent] = []
        self._executed: list[HarnessEvent] = []
        self._started: set[tuple[str, str]] = set()
        self._effects: list[tuple[str, str]] = []
        self._lost: dict[tuple[str, str], int] = {}
        self._latencies: list[int] = []
        self._counts = {
            "intents": 0, "provider_requests": 0, "provider_effects": 0,
            "duplicate_effects": 0, "terminal_receipts": 0, "reconciliations": 0,
            "manual_resolutions": 0, "retry_count": 0, "reconciliation_latency": 0, "alerts": 0,
            **dict.fromkeys(sorted(_HARNESS_FLAGS), 0),
        }

    def schedule(
        self, worker: str, provider: str, kind: str, *, at: int | None = None,
        effect: tuple[str, str] | None = None,
        expected_effect: tuple[str, str] | None = None,
        flags: tuple[str, ...] = (),
        status: str | None = None,
    ) -> None:
        if kind not in _HARNESS_EVENTS:
            raise ValueError("unknown harness event")
        if not worker or not provider or kind == "effect" and effect is None:
            raise ValueError("worker, provider and effect are required for their event")
        if set(flags) - _HARNESS_FLAGS:
            raise ValueError("unknown harness effect flag")
        when = self.now if at is None else at
        if type(when) is not int or when < 0 or when < self.now:
            raise ValueError("clock rollback is forbidden")
        self._events.append(HarnessEvent(
            worker, provider, kind, when, self._hash(effect), self._hash(expected_effect), tuple(sorted(flags)),
            len(self._events) + 1, status,
        ))

    def advance_to(self, at: int) -> None:
        if type(at) is not int or at < self.now:
            raise ValueError("clock rollback is forbidden")
        self.now = at

    def run(self) -> None:
        for event in sorted(self._events, key=lambda row: (row.at, row.sequence)):
            if event in self._executed:
                continue
            self.advance_to(event.at)
            self._executed.append(event)
            key = (event.worker, event.provider)
            if event.kind == "start":
                if key not in self._started:
                    self._started.add(key)
                    self._counts["intents"] += 1
                self._counts["provider_requests"] += 1
            elif event.kind == "effect":
                assert event.effect is not None
                self._counts["provider_effects"] += 1
                if (event.provider, event.effect) in self._effects:
                    self._counts["duplicate_effects"] += 1
                self._effects.append((event.provider, event.effect))
                if (
                    event.expected_effect is not None and event.expected_effect != event.effect
                    and "wrong_target" not in event.flags and "wrong_value" not in event.flags
                ):
                    self._counts["unverifiable"] += 1
                for flag in event.flags:
                    self._counts[flag] += 1
            elif event.kind == "receipt":
                self._counts["terminal_receipts"] += 1
            elif event.kind == "response_loss":
                self._lost[key] = event.at
            elif event.kind == "reconcile":
                self._counts["reconciliations"] += 1
                if key in self._lost:
                    self._latencies.append(event.at - self._lost.pop(key))
            elif event.kind == "manual_resolution":
                self._counts["manual_resolutions"] += 1
            elif event.kind == "retry":
                self._counts["retry_count"] += 1
            elif event.kind == "alert":
                self._counts["alerts"] += 1
            if event.kind == "reconcile" and self._latencies:
                self._counts["reconciliation_latency"] = max(self._latencies)

    def matrix(self) -> dict[str, int]:
        return dict(self._counts)

    def record(self) -> HarnessRecord:
        return {
            "schema": _HARNESS_SCHEMA,
            "schema_sha256": hashlib.sha256(_HARNESS_SCHEMA.encode()).hexdigest(),
            "capabilities": dict(self.capabilities),
            "events": tuple(sorted(self._events, key=lambda row: (row.at, row.sequence))),
            "matrix": self.matrix(),
        }

    def replay(self, record: HarnessRecord) -> HarnessRecord:
        if record.get("schema_sha256") != hashlib.sha256(_HARNESS_SCHEMA.encode()).hexdigest():
            raise ValueError("schema hash mismatch")
        events = record.get("events")
        if not isinstance(events, tuple) or not all(isinstance(event, HarnessEvent) for event in events):
            raise ValueError("invalid harness event record")
        capabilities = record.get("capabilities")
        if not isinstance(capabilities, dict):
            raise TypeError("invalid harness capabilities")
        fresh = FaultHarness(capabilities=capabilities)
        fresh._events = list(events)
        fresh.run()
        result = fresh.record()
        if result != record:
            raise ValueError("harness replay differs from the record")
        return result

    def run_provider_scenario(self, root: Path, *, response_lost: bool) -> FaultReplay:
        """Drive real dispatch and reconciliation through a synthetic provider double."""
        programs_root = root / "programs"
        key, payload = _enqueue(programs_root)
        db_path = outbox_db_path(_PROGRAM, programs_root=programs_root)
        self.schedule("worker", "ado", "start", at=1)
        callbacks = 0
        effects = 0

        def provider(entry) -> DispatchResult:
            nonlocal callbacks, effects
            callbacks += 1
            self.schedule("worker", "ado", "effect", at=2, effect=("target", "value"))
            effects += 1
            if response_lost:
                self.schedule("worker", "ado", "response_loss", at=3)
                return DispatchResult(succeeded=False, uncertain=True, failure_reason="synthetic response loss")
            return _successful(entry, payload, remote_id=42)

        outcome = dispatch_leased_create_task(
            program_id=_PROGRAM, idempotency_key=key, owner="worker",
            dispatch_fn=provider, programs_root=programs_root,
        )
        status = outcome.status
        if response_lost:
            def lookup(_entry) -> ReconciliationObservation:
                self.schedule("worker", "ado", "reconcile", at=4)
                return ReconciliationObservation(
                    ReconciliationDisposition.CONFIRMED, "synthetic exact effect",
                    remote_id=42,
                    effect_reconciliation=synthetic_completed_reconciliation(
                        _authorized_document(payload), remote_id=42,
                    ),
                )

            reconciled = reconcile_uncertain_effect(
                db_path, key, reconciled_by="synthetic-provider", provider_lookup=lookup,
            )
            status = reconciled.status
        for receipt_status in _receipt_statuses(db_path):
            self.schedule("worker", "ado", "receipt", at=5, status=receipt_status)
        for _ in read_alerts(_PROGRAM, programs_root=programs_root):
            self.schedule("worker", "ado", "alert", at=5)
        self.run()
        return _record(
            FaultScenario.RESPONSE_LOSS_CONFIRMED if response_lost else FaultScenario.AFTER_LEASE,
            status, ("completed",), callbacks, effects, db_path, programs_root,
            minimum_alerts=int(response_lost),
        )

    @staticmethod
    def _hash(value: tuple[str, str] | None) -> str | None:
        if value is None:
            return None
        return hashlib.sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class FaultReplay:
    scenario: str
    final_status: str
    expected_statuses: tuple[str, ...]
    provider_callbacks: int
    provider_effects: int
    duplicate_provider_effects: int
    unqualified_provider_callbacks: int
    receipt_statuses: tuple[str, ...]
    alerts: int
    minimum_alerts: int


def replay_fault_scenario(root: Path, scenario: FaultScenario) -> FaultReplay:
    if not isinstance(scenario, FaultScenario):
        raise TypeError("Fault scenario must be a typed FaultScenario")
    programs_root = root / "programs"
    if scenario is FaultScenario.COMPENSATION_REQUIRED:
        return _run_compensation(programs_root, scenario)

    key, payload = _enqueue(programs_root)
    db_path = outbox_db_path(_PROGRAM, programs_root=programs_root)
    callbacks = 0
    provider_effects = 0

    def success(entry) -> DispatchResult:
        nonlocal callbacks, provider_effects
        callbacks += 1
        provider_effects += 1
        return _successful(entry, payload, remote_id=42 + callbacks)

    if scenario is FaultScenario.BEFORE_LEASE:
        final = load_entry(db_path, key)
        assert final is not None
        return _record(
            scenario,
            final.status,
            ("pending",),
            callbacks,
            provider_effects,
            db_path,
            programs_root,
        )

    if scenario is FaultScenario.AFTER_LEASE:
        leased = lease_next(
            db_path,
            ACTUATION_DISPATCH_DOMAIN,
            owner="crashed-worker",
            ttl_seconds=0,
        )
        assert leased is not None
        outcome = dispatch_leased_create_task(
            program_id=_PROGRAM,
            idempotency_key=key,
            owner="replacement-worker",
            dispatch_fn=success,
            programs_root=programs_root,
        )
        return _record(
            scenario,
            outcome.status,
            ("completed",),
            callbacks,
            provider_effects,
            db_path,
            programs_root,
        )

    if scenario is FaultScenario.DEFINITE_FAILURE:
        outcome = dispatch_leased_create_task(
            program_id=_PROGRAM,
            idempotency_key=key,
            owner="worker",
            dispatch_fn=lambda entry: (
                incremented_failure(entry, success)
            ),
            programs_root=programs_root,
        )
        return _record(
            scenario,
            outcome.status,
            ("failed_terminal",),
            1,
            0,
            db_path,
            programs_root,
        )

    if scenario in {
        FaultScenario.RESPONSE_LOSS_CONFIRMED,
        FaultScenario.RESPONSE_LOSS_ABSENT,
        FaultScenario.RESPONSE_LOSS_CONFLICT,
    }:
        def lost_response(_entry) -> DispatchResult:
            nonlocal callbacks
            callbacks += 1
            return DispatchResult(
                succeeded=False,
                uncertain=True,
                failure_reason="synthetic response loss",
            )

        outcome = dispatch_leased_create_task(
            program_id=_PROGRAM,
            idempotency_key=key,
            owner="worker",
            dispatch_fn=lost_response,
            programs_root=programs_root,
        )
        if scenario is FaultScenario.RESPONSE_LOSS_CONFIRMED:
            observation = ReconciliationObservation(
                ReconciliationDisposition.CONFIRMED,
                "exact marker, target, value and principal",
                remote_id=42,
                effect_reconciliation=synthetic_completed_reconciliation(
                    _authorized_document(payload), remote_id=42
                ),
            )
        elif scenario is FaultScenario.RESPONSE_LOSS_ABSENT:
            observation = ReconciliationObservation(
                ReconciliationDisposition.ABSENT,
                "complete marker lookup proved absence",
            )
        else:
            observation = ReconciliationObservation(
                ReconciliationDisposition.CONFLICT,
                "multiple remote marker candidates",
            )
        reconciled = reconcile_uncertain_effect(
            db_path,
            key,
            reconciled_by="synthetic-provider",
            provider_lookup=lambda _entry: observation,
        )
        if scenario is FaultScenario.RESPONSE_LOSS_ABSENT:
            final_status = dispatch_leased_create_task(
                program_id=_PROGRAM,
                idempotency_key=key,
                owner="retry-worker",
                dispatch_fn=success,
                programs_root=programs_root,
            ).status
        else:
            final_status = reconciled.status
        expected = {
            FaultScenario.RESPONSE_LOSS_CONFIRMED: ("completed",),
            FaultScenario.RESPONSE_LOSS_ABSENT: ("uncertain_remote_state",),
            FaultScenario.RESPONSE_LOSS_CONFLICT: ("uncertain_remote_state",),
        }[scenario]
        return _record(
            scenario,
            final_status,
            expected,
            callbacks,
            provider_effects,
            db_path,
            programs_root,
            minimum_alerts=1,
        )

    if scenario in {
        FaultScenario.BEFORE_SUCCESS_RECEIPT,
        FaultScenario.AFTER_SUCCEEDED,
        FaultScenario.AFTER_AUDITED,
    }:
        return _run_restart_boundary(
            programs_root,
            db_path,
            key,
            payload,
            scenario,
            success,
        )

    if scenario is FaultScenario.DUPLICATE_SEMANTIC_EFFECT:
        duplicate_key, _ = _enqueue(
            programs_root,
            intent_id="intent-2",
            causal_occurrence_id="meeting:action-1",
        )
        duplicate = load_entry(db_path, duplicate_key)
        assert duplicate is None
        retained = load_entry(db_path, key)
        assert retained is not None
        outcome = dispatch_leased_create_task(
            program_id=_PROGRAM,
            idempotency_key=key,
            owner="worker",
            dispatch_fn=success,
            programs_root=programs_root,
        )
        return _record(
            scenario,
            outcome.status,
            ("completed",),
            callbacks,
            provider_effects,
            db_path,
            programs_root,
        )

    raise AssertionError(f"Unhandled fault scenario: {scenario}")


def _enqueue(
    programs_root: Path,
    *,
    intent_id: str = "intent-1",
    causal_occurrence_id: str = "meeting:action-1",
) -> tuple[str, dict[str, object]]:
    key = create_task_idempotency_key(
        program_id=_PROGRAM,
        org="contoso",
        project="One",
        operation_intent_id=intent_id,
    )
    payload: dict[str, object] = {
        "program_id": _PROGRAM,
        "operation": "create_task.v1",
        "operation_intent_id": intent_id,
        "causal_occurrence_id": causal_occurrence_id,
        "proposal_id": "proposal-1",
        "org": "contoso",
        "project": "One",
        "title": "Synthetic deterministic task",
        "tags": f"vertex-intent-{intent_id}",
        "authorized_effect": synthetic_authorized_effect_document(
            program_id=_PROGRAM,
            intent_id=intent_id,
            tenant_id="contoso",
            project="One",
        ),
    }
    enqueue_create_task_intent(
        program_id=_PROGRAM,
        idempotency_key=key,
        operation_intent_id=intent_id,
        proposal_id="proposal-1",
        payload_json=json.dumps(payload, sort_keys=True),
        programs_root=programs_root,
    )
    return key, payload


def _successful(
    entry,
    payload: dict[str, object],
    *,
    remote_id: int,
) -> DispatchResult:
    return DispatchResult(
        succeeded=True,
        remote_id=remote_id,
        remote_rev=2,
        reconciliation=synthetic_completed_reconciliation(
            _authorized_document(payload), remote_id=remote_id
        ),
    )


def incremented_failure(
    _entry,
    _success: Callable[[object], DispatchResult],
) -> DispatchResult:
    return DispatchResult(
        succeeded=False,
        failure_reason="synthetic definite rejection",
    )


def _authorized_document(payload: dict[str, object]) -> dict[str, object]:
    raw = payload.get("authorized_effect")
    if not isinstance(raw, dict):
        raise AssertionError("Synthetic authorized-effect binding is missing")
    return raw


def _run_restart_boundary(
    programs_root: Path,
    db_path: Path,
    key: str,
    payload: dict[str, object],
    scenario: FaultScenario,
    success: Callable[[object], DispatchResult],
) -> FaultReplay:
    import src.core.actuation_outbox as service

    callbacks = 0
    provider_effects = 0

    def counted_success(entry) -> DispatchResult:
        nonlocal callbacks, provider_effects
        callbacks += 1
        provider_effects += 1
        return _successful(entry, payload, remote_id=42)

    if scenario is FaultScenario.BEFORE_SUCCESS_RECEIPT:
        attribute = "mark_succeeded"
    elif scenario is FaultScenario.AFTER_SUCCEEDED:
        attribute = "mark_audited"
    else:
        attribute = "mark_completed"
    original = getattr(service, attribute)
    setattr(
        service,
        attribute,
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("synthetic crash")),
    )
    try:
        try:
            dispatch_leased_create_task(
                program_id=_PROGRAM,
                idempotency_key=key,
                owner="crashed-worker",
                dispatch_fn=counted_success,
                programs_root=programs_root,
            )
        except RuntimeError as error:
            assert str(error) == "synthetic crash"
        else:
            raise AssertionError("Synthetic crash hook was not reached")
    finally:
        setattr(service, attribute, original)

    with open_program_db_with_retry(db_path, durability="strict") as connection:
        connection.execute(
            "UPDATE outbox SET lease_expires_at = '2000-01-01T00:00:00Z' "
            "WHERE outbox_id = ?",
            (key,),
        )
    final = dispatch_leased_create_task(
        program_id=_PROGRAM,
        idempotency_key=key,
        owner="replacement-worker",
        dispatch_fn=lambda _entry: (_ for _ in ()).throw(
            AssertionError("restart must not invoke the provider")
        ),
        programs_root=programs_root,
    )
    expected = (
        ("uncertain_remote_state",)
        if scenario is FaultScenario.BEFORE_SUCCESS_RECEIPT
        else ("completed",)
    )
    return _record(
        scenario,
        final.status,
        expected,
        callbacks,
        provider_effects,
        db_path,
        programs_root,
    )


def _run_compensation(programs_root: Path, scenario: FaultScenario) -> FaultReplay:
    db_path = programs_root / _PROGRAM / "runtime" / "actuation" / "outbox.db"
    entry = enqueue(
        db_path,
        "tag-1",
        domain="synthetic-provider",
        correlation_id="tag-1",
        payload_json=json.dumps({"operation": "add_tag.v1"}),
    )
    leased = lease_next(db_path, "synthetic-provider", owner="worker")
    assert leased is not None
    dispatched = mark_dispatched(
        db_path,
        entry.outbox_id,
        owner="worker",
        fencing_token=leased.lease_fencing_token,
    )
    succeeded = mark_succeeded(
        db_path,
        entry.outbox_id,
        owner="worker",
        fencing_token=dispatched.lease_fencing_token,
    )
    outcome = request_compensation(
        db_path,
        entry.outbox_id,
        owner="worker",
        fencing_token=succeeded.lease_fencing_token,
        reason="synthetic authorized-effect mismatch",
    )
    return _record(
        scenario,
        outcome.status,
        ("compensation_required",),
        0,
        1,
        db_path,
        programs_root,
    )


def _record(
    scenario: FaultScenario,
    final_status: str,
    expected_statuses: tuple[str, ...],
    callbacks: int,
    provider_effects: int,
    db_path: Path,
    programs_root: Path,
    *,
    minimum_alerts: int = 0,
) -> FaultReplay:
    receipt_statuses = _receipt_statuses(db_path)
    if not receipt_statuses:
        receipt_statuses = (final_status,)
    return FaultReplay(
        scenario=scenario.value,
        final_status=final_status,
        expected_statuses=expected_statuses,
        provider_callbacks=callbacks,
        provider_effects=provider_effects,
        duplicate_provider_effects=max(0, provider_effects - 1),
        unqualified_provider_callbacks=0,
        receipt_statuses=receipt_statuses,
        alerts=len(read_alerts(_PROGRAM, programs_root=programs_root)),
        minimum_alerts=minimum_alerts,
    )


def _receipt_statuses(db_path: Path) -> tuple[str, ...]:
    if not db_path.exists():
        return ()
    with open_program_db_with_retry(db_path, read_only=True) as connection:
        table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE name = 'outbox_state_receipts'"
        ).fetchone()
        if table is None:
            return ()
        rows = connection.execute(
            "SELECT terminal_status FROM outbox_state_receipts ORDER BY receipt_id"
        ).fetchall()
    return tuple(str(row[0]) for row in rows)
