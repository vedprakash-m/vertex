from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from src.core.ledger.durable_outbox_store import (
    _SCHEMA_SQL,
    LeaseNoLongerCurrent,
    OutboxError,
    enqueue,
    lease_next,
    list_by_status,
    load_entry,
    mark_audited,
    mark_completed,
    mark_dead_letter,
    mark_dispatched,
    mark_failed_retryable,
    mark_manually_resolved,
    mark_succeeded,
    mark_uncertain_remote_state,
)
from src.core._db import open_program_db_with_retry


def test_receipt_lookup_is_read_only_for_missing_and_legacy_database(tmp_path) -> None:
    from src.core.ledger import durable_outbox_store as store

    missing = tmp_path / "missing" / "outbox.db"
    assert store.load_success_receipt(missing, "key") is None
    assert not missing.parent.exists()
    db = tmp_path / "outbox.db"
    enqueue(db, "key", domain="test", correlation_id="intent", payload_json="{}")
    original = load_entry(db, "key")
    assert store.load_success_receipt(db, "key") is None
    assert load_entry(db, "key") == original
    with open_program_db_with_retry(db, read_only=True) as connection:
        assert connection.execute("SELECT 1 FROM sqlite_master WHERE name='outbox_success_receipts'").fetchone() is None


def test_effect_lookup_does_not_create_missing_binding_table(tmp_path) -> None:
    from src.core.ledger import durable_outbox_store as store

    db = tmp_path / "outbox.db"
    enqueue(db, "key", domain="test", correlation_id="intent", payload_json="{}")
    assert store.load_effect_outbox_id(db, "effect") is None
    with open_program_db_with_retry(db, read_only=True) as connection:
        assert connection.execute("SELECT 1 FROM sqlite_master WHERE name='outbox_effects'").fetchone() is None


@pytest.mark.parametrize("fault", ["insert", "update", "update_new_table", "duplicate"])
def test_success_and_receipt_roll_back_together_on_sqlite_fault(tmp_path, fault) -> None:
    import sqlite3
    from src.core.ledger import durable_outbox_store as store

    db = tmp_path / "outbox.db"
    enqueue(db, "key", domain="test", correlation_id="intent", payload_json="{}")
    leased = lease_next(db, "test", owner="worker")
    before = mark_dispatched(db, "key", owner="worker", fencing_token=leased.lease_fencing_token, remote_request_hash="request")
    with open_program_db_with_retry(db) as connection:
        if fault != "update_new_table":
            connection.execute(store._SUCCESS_RECEIPTS_SQL)
        if fault == "duplicate":
            connection.execute("INSERT INTO outbox_success_receipts VALUES ('key', 'original')")
        else:
            table = "outbox_success_receipts" if fault == "insert" else "outbox"
            verb = "INSERT" if fault == "insert" else "UPDATE"
            connection.execute(
                f"CREATE TRIGGER receipt_fault BEFORE {verb} ON {table} BEGIN SELECT RAISE(ABORT, 'receipt fault'); END",
            )
    with pytest.raises(sqlite3.IntegrityError):
        mark_succeeded(
            db, "key", owner="worker", fencing_token=leased.lease_fencing_token,
            remote_response_hash="response", success_receipt_json='{"remote_id":42}',
        )
    assert load_entry(db, "key") == before
    assert store.load_success_receipt(db, "key") == ("original" if fault == "duplicate" else None)
    if fault == "update_new_table":
        with open_program_db_with_retry(db, read_only=True) as connection:
            assert connection.execute("SELECT 1 FROM sqlite_master WHERE name='outbox_success_receipts'").fetchone() is None


def test_success_receipt_is_append_once_and_retained_through_completion(tmp_path) -> None:
    from src.core.ledger import durable_outbox_store as store

    db = tmp_path / "outbox.db"
    enqueue(db, "key", domain="test", correlation_id="intent", payload_json="{}")
    leased = lease_next(db, "test", owner="worker")
    mark_dispatched(db, "key", owner="worker", fencing_token=leased.lease_fencing_token)
    mark_succeeded(db, "key", owner="worker", fencing_token=leased.lease_fencing_token, success_receipt_json='{"remote_id":42}')
    assert store.load_success_receipt(db, "absent") is None
    mark_audited(db, "key", owner="worker", fencing_token=leased.lease_fencing_token)
    complete = mark_completed(db, "key", owner="worker", fencing_token=leased.lease_fencing_token)
    with pytest.raises(OutboxError):
        mark_succeeded(db, "key", owner="worker", fencing_token=leased.lease_fencing_token, success_receipt_json="replacement")
    assert load_entry(db, "key") == complete
    assert store.load_success_receipt(db, "key") == '{"remote_id":42}'


@pytest.mark.parametrize("invalid", ["missing", "owner", "token", "leased"])
def test_success_receipt_respects_existing_admission_before_creation(tmp_path, invalid) -> None:
    from src.core.ledger import durable_outbox_store as store

    db = tmp_path / "outbox.db"
    enqueue(db, "key", domain="test", correlation_id="intent", payload_json="{}")
    leased = lease_next(db, "test", owner="worker")
    if invalid != "leased":
        mark_dispatched(db, "key", owner="worker", fencing_token=leased.lease_fencing_token)
    before = load_entry(db, "key")
    with pytest.raises((OutboxError, LeaseNoLongerCurrent)):
        mark_succeeded(
            db, "absent" if invalid == "missing" else "key",
            owner="stale" if invalid == "owner" else "worker",
            fencing_token=leased.lease_fencing_token + (invalid == "token"), success_receipt_json="receipt",
        )
    assert load_entry(db, "key") == before
    assert store.load_success_receipt(db, "key") is None


def _expired_dispatch_fixture(tmp_path: Path):
    from src.core.workspace_lease import ACTUATION_DISPATCH_DOMAIN, acquire_lease

    root = tmp_path / "programs"
    db = root / "fixture" / "runtime" / "outbox.db"
    enqueue(db, "key", domain=ACTUATION_DISPATCH_DOMAIN, correlation_id="key", payload_json="{}")
    leased = lease_next(db, ACTUATION_DISPATCH_DOMAIN, owner="old", ttl_seconds=0)
    assert leased is not None
    observed = mark_dispatched(db, "key", owner="old", fencing_token=leased.lease_fencing_token, remote_request_hash="request")
    handle = acquire_lease("fixture", "new", mutation_domain=ACTUATION_DISPATCH_DOMAIN, programs_root=root)
    return root, db, observed, handle


def test_classification_preserves_data_and_fences_old_worker(tmp_path: Path) -> None:
    from dataclasses import replace
    from src.core.ledger import durable_outbox_store as store

    root, db, observed, handle = _expired_dispatch_fixture(tmp_path)
    result = store.classify_expired_dispatched(db, observed, workspace_lease=handle, programs_root=root)
    assert result.status == "uncertain_remote_state"
    assert result.lease_owner == "new"
    assert result.lease_fencing_token == observed.lease_fencing_token + 1
    assert result.failure_reason == "Expired dispatched attempt; remote outcome unknown; manual reconciliation required."
    assert result.updated_at >= observed.updated_at
    assert replace(
        result, status=observed.status, lease_owner=observed.lease_owner,
        lease_fencing_token=observed.lease_fencing_token, failure_reason=observed.failure_reason,
        updated_at=observed.updated_at,
    ) == observed
    receipt = json.loads(store.load_latest_receipt(db, observed.outbox_id) or "{}")
    assert receipt["terminal_status"] == "uncertain_remote_state"
    assert receipt["reason"].startswith("Expired dispatched attempt")
    with pytest.raises(LeaseNoLongerCurrent):
        mark_succeeded(db, "key", owner="old", fencing_token=observed.lease_fencing_token)
    assert lease_next(db, observed.domain, owner="third") is None
    resolved = mark_manually_resolved(db, "key", resolved_by="operator", reason="explicit offline reconciliation")
    assert resolved.status == "manually_resolved"


def test_expired_classification_receipt_fault_preserves_dispatched_row(
    tmp_path: Path,
) -> None:
    import sqlite3

    from src.core.ledger import durable_outbox_store as store

    root, db, observed, handle = _expired_dispatch_fixture(tmp_path)
    with open_program_db_with_retry(db) as connection:
        connection.executescript(store._STATE_RECEIPTS_SQL)
        connection.execute(
            "CREATE TRIGGER classification_receipt_fault "
            "BEFORE INSERT ON outbox_state_receipts "
            "BEGIN SELECT RAISE(ABORT, 'receipt fault'); END"
        )

    with pytest.raises(sqlite3.IntegrityError):
        store.classify_expired_dispatched(
            db,
            observed,
            workspace_lease=handle,
            programs_root=root,
        )

    assert load_entry(db, observed.outbox_id) == observed
    assert store.load_latest_receipt(db, observed.outbox_id) is None


@pytest.mark.parametrize("change", [
    "row_token", "row_owner", "payload", "domain", "correlation", "status",
    "missing_expiry", "changed_expiry", "active", "workspace_token", "workspace_owner", "workspace_expiry", "same_owner",
])
def test_classification_refuses_changed_or_active_fences(tmp_path: Path, change: str) -> None:
    from dataclasses import replace
    from src.core.ledger import durable_outbox_store as store
    from src.core.workspace_lease import get_workspace_lease_db_path

    root, db, observed, handle = _expired_dispatch_fixture(tmp_path)
    alterations = {
        "row_token": ("lease_fencing_token", observed.lease_fencing_token + 1),
        "row_owner": ("lease_owner", "third"),
        "payload": ("payload_json", '{"changed":true}'),
        "domain": ("domain", "other"),
        "correlation": ("correlation_id", "other"),
        "status": ("status", "completed"),
        "missing_expiry": ("lease_expires_at", None),
        "changed_expiry": ("lease_expires_at", "2000-01-01T00:00:00Z"),
        "active": ("lease_expires_at", (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat().replace("+00:00", "Z")),
    }
    if change in alterations:
        column, value = alterations[change]
        with open_program_db_with_retry(db, durability="strict") as connection:
            connection.execute(f"UPDATE outbox SET {column} = ?", (value,))
    elif change == "same_owner":
        handle = replace(handle, owner="old")
        with open_program_db_with_retry(get_workspace_lease_db_path("fixture", programs_root=root), durability="strict") as connection:
            connection.execute("UPDATE workspace_lease SET owner = 'old'")
    else:
        column, value = {
            "workspace_token": ("fencing_token", handle.fencing_token + 1),
            "workspace_owner": ("owner", "third"),
            "workspace_expiry": ("expires_at", "2000-01-01T00:00:00Z"),
        }[change]
        with open_program_db_with_retry(get_workspace_lease_db_path("fixture", programs_root=root), durability="strict") as connection:
            connection.execute(f"UPDATE workspace_lease SET {column} = ?", (value,))
    before = load_entry(db, "key")
    with pytest.raises(LeaseNoLongerCurrent):
        store.classify_expired_dispatched(db, observed, workspace_lease=handle, programs_root=root)
    assert load_entry(db, "key") == before


def test_classification_clock_is_sampled_after_transaction_locks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from contextlib import contextmanager
    from src.core.ledger import durable_outbox_store as store
    from src.core.unit_of_work import open_unit_of_work

    root, db, observed, handle = _expired_dispatch_fixture(tmp_path)
    locked = False

    @contextmanager
    def locking(databases):
        nonlocal locked
        with open_unit_of_work(databases) as transaction:
            locked = True
            yield transaction

    def clock():
        assert locked
        return handle.expires_at + timedelta(seconds=1)

    monkeypatch.setattr(store, "open_unit_of_work", locking, raising=False)
    monkeypatch.setattr(store, "_now", clock)
    before = load_entry(db, "key")
    with pytest.raises(LeaseNoLongerCurrent):
        store.classify_expired_dispatched(db, observed, workspace_lease=handle, programs_root=root)
    assert load_entry(db, "key") == before


def test_workspace_takeover_waits_until_classification_commits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from src.core.ledger import durable_outbox_store as store
    from src.core.workspace_lease import acquire_lease

    root, db, observed, handle = _expired_dispatch_fixture(tmp_path)
    started, finished = Event(), Event()
    original_clock = store._now

    def takeover():
        started.set()
        try:
            acquire_lease("fixture", "third", mutation_domain=handle.mutation_domain, programs_root=root)
        finally:
            finished.set()

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = None

        def clock():
            nonlocal future
            future = pool.submit(takeover)
            assert started.wait(2)
            assert not finished.wait(0.1)
            return original_clock()

        monkeypatch.setattr(store, "_now", clock)
        result = store.classify_expired_dispatched(db, observed, workspace_lease=handle, programs_root=root)
        assert result.status == "uncertain_remote_state"
        assert future is not None
        from src.core.workspace_lease import LeaseHeldByAnotherOwner
        with pytest.raises(LeaseHeldByAnotherOwner):
            future.result(timeout=10)


def test_workspace_takeover_before_classification_rejects_old_handle(tmp_path: Path) -> None:
    from src.core.ledger import durable_outbox_store as store
    from src.core.workspace_lease import acquire_lease, release_lease, read_lease_state

    root, db, observed, old_handle = _expired_dispatch_fixture(tmp_path)
    release_lease(old_handle, programs_root=root)
    current = acquire_lease(
        "fixture", "third", mutation_domain=old_handle.mutation_domain, programs_root=root,
    )
    before = load_entry(db, "key")
    with pytest.raises(LeaseNoLongerCurrent):
        store.classify_expired_dispatched(db, observed, workspace_lease=old_handle, programs_root=root)
    assert load_entry(db, "key") == before
    assert read_lease_state("fixture", mutation_domain=current.mutation_domain, programs_root=root) == current


@pytest.mark.parametrize(
    ("outbox_offset_us", "workspace_offset_us", "classifies"),
    [
        (-500_000, 30_000_000, True),
        (0, 30_000_000, True),
        (1, 30_000_000, False),
        (-10_000_000, -500_000, False),
        (-10_000_000, 0, False),
        (-10_000_000, 1, True),
    ],
)
def test_classification_compares_expiry_instants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    outbox_offset_us: int, workspace_offset_us: int, classifies: bool,
) -> None:
    import src.core.workspace_lease as workspace
    from src.core.ledger import durable_outbox_store as store

    root = tmp_path / "programs"
    db = root / "fixture" / "runtime" / "outbox.db"
    now = datetime(2026, 1, 1, 0, 0, 0, 500_000, tzinfo=timezone.utc)
    outbox_expiry = now + timedelta(microseconds=outbox_offset_us)
    workspace_expiry = now + timedelta(microseconds=workspace_offset_us)
    monkeypatch.setattr(store, "_now", lambda: outbox_expiry - timedelta(seconds=1))
    enqueue(db, "key", domain=workspace.ACTUATION_DISPATCH_DOMAIN, correlation_id="key", payload_json="{}")
    leased = lease_next(db, workspace.ACTUATION_DISPATCH_DOMAIN, owner="old", ttl_seconds=1)
    assert leased is not None
    observed = mark_dispatched(db, "key", owner="old", fencing_token=leased.lease_fencing_token)
    monkeypatch.setattr(workspace, "_now", lambda: workspace_expiry - timedelta(seconds=300))
    handle = workspace.acquire_lease(
        "fixture", "new", mutation_domain=workspace.ACTUATION_DISPATCH_DOMAIN, programs_root=root,
    )
    monkeypatch.setattr(store, "_now", lambda: now)

    if classifies:
        result = store.classify_expired_dispatched(db, observed, workspace_lease=handle, programs_root=root)
        assert result.status == "uncertain_remote_state"
    else:
        with pytest.raises(LeaseNoLongerCurrent):
            store.classify_expired_dispatched(db, observed, workspace_lease=handle, programs_root=root)
        assert load_entry(db, "key") == observed


@pytest.mark.parametrize("replacement", ["reacquired", "renewed"])
def test_classification_refuses_changed_same_owner_workspace_handle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, replacement: str,
) -> None:
    import src.core.workspace_lease as workspace
    from src.core.ledger import durable_outbox_store as store

    root, db, observed, old = _expired_dispatch_fixture(tmp_path)
    monkeypatch.setattr(workspace, "_now", lambda: old.acquired_at + timedelta(seconds=1))
    if replacement == "reacquired":
        workspace.release_lease(old, programs_root=root)
        current = workspace.acquire_lease(
            "fixture", old.owner, mutation_domain=old.mutation_domain, programs_root=root,
        )
    else:
        current = workspace.renew_lease(old, programs_root=root)
    assert current.owner == old.owner and current.fencing_token == old.fencing_token
    assert (current.acquired_at, current.expires_at) != (old.acquired_at, old.expires_at)
    monkeypatch.setattr(store, "_now", lambda: old.acquired_at + timedelta(seconds=2))

    with pytest.raises(LeaseNoLongerCurrent):
        store.classify_expired_dispatched(db, observed, workspace_lease=old, programs_root=root)
    assert load_entry(db, "key") == observed
    assert workspace.read_lease_state("fixture", mutation_domain=old.mutation_domain, programs_root=root) == current


@pytest.mark.parametrize("invalid", ["outbox", "workspace_expiry", "workspace_acquired"])
def test_classification_refuses_timezone_naive_expiry(
    tmp_path: Path, invalid: str,
) -> None:
    from dataclasses import replace
    from src.core.ledger import durable_outbox_store as store

    root, db, observed, handle = _expired_dispatch_fixture(tmp_path)
    if invalid == "outbox":
        with open_program_db_with_retry(db, durability="strict") as connection:
            connection.execute("UPDATE outbox SET lease_expires_at = '2000-01-01T00:00:00'")
        observed = load_entry(db, "key")
        assert observed is not None
    elif invalid == "workspace_expiry":
        handle = replace(handle, expires_at=handle.expires_at.replace(tzinfo=None))
    else:
        handle = replace(handle, acquired_at=handle.acquired_at.replace(tzinfo=None))
    with pytest.raises(LeaseNoLongerCurrent):
        store.classify_expired_dispatched(db, observed, workspace_lease=handle, programs_root=root)
    assert load_entry(db, "key") == observed


@pytest.mark.parametrize("invalid", ["outbox", "workspace_expiry", "workspace_acquired"])
def test_dispatch_fence_refuses_timezone_naive_evidence(tmp_path: Path, invalid: str) -> None:
    from dataclasses import replace
    import src.core.workspace_lease as workspace
    from src.core.ledger import durable_outbox_store as store

    root = tmp_path / "programs"
    db = root / "fixture" / "runtime" / "outbox.db"
    enqueue(db, "key", domain=workspace.ACTUATION_DISPATCH_DOMAIN, correlation_id="key", payload_json="{}")
    handle = workspace.acquire_lease(
        "fixture", "worker", mutation_domain=workspace.ACTUATION_DISPATCH_DOMAIN, programs_root=root,
    )
    original_handle = handle
    observed = lease_next(db, workspace.ACTUATION_DISPATCH_DOMAIN, owner="worker")
    assert observed is not None
    if invalid == "outbox":
        with open_program_db_with_retry(db, durability="strict") as connection:
            connection.execute("UPDATE outbox SET lease_expires_at = REPLACE(lease_expires_at, 'Z', '')")
        observed = load_entry(db, "key")
        assert observed is not None
    elif invalid == "workspace_expiry":
        handle = replace(handle, expires_at=handle.expires_at.replace(tzinfo=None))
    else:
        handle = replace(handle, acquired_at=handle.acquired_at.replace(tzinfo=None))

    with pytest.raises(LeaseNoLongerCurrent):
        store.mark_dispatched_with_workspace_lease(db, observed, workspace_lease=handle, programs_root=root)
    assert load_entry(db, "key") == observed
    assert workspace.read_lease_state(
        "fixture", mutation_domain=workspace.ACTUATION_DISPATCH_DOMAIN, programs_root=root,
    ) == original_handle


def test_old_worker_completion_waits_then_is_fenced(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from src.core.ledger import durable_outbox_store as store

    root, db, observed, handle = _expired_dispatch_fixture(tmp_path)
    started, finished = Event(), Event()
    original_clock = store._now

    def complete():
        started.set()
        try:
            return mark_succeeded(db, "key", owner="old", fencing_token=observed.lease_fencing_token)
        finally:
            finished.set()

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = None

        def clock():
            nonlocal future
            if not started.is_set():
                future = pool.submit(complete)
                assert started.wait(2)
                assert not finished.wait(0.1)
            return original_clock()

        monkeypatch.setattr(store, "_now", clock)
        result = store.classify_expired_dispatched(db, observed, workspace_lease=handle, programs_root=root)
        assert result.status == "uncertain_remote_state"
        assert future is not None
        with pytest.raises(LeaseNoLongerCurrent):
            future.result(timeout=10)


def _db(tmp_path: Path) -> Path:
    return tmp_path / "outbox.sqlite3"


@pytest.mark.parametrize("status", ["pending", "failed_retryable", "leased"])
@pytest.mark.parametrize(
    ("now_us", "deadline_us", "eligible"),
    [(0, 1, False), (1, 0, True), (0, 0, True)],
)
def test_lease_deadlines_compare_instants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    status: str, now_us: int, deadline_us: int, eligible: bool,
) -> None:
    from src.core.ledger import durable_outbox_store as store

    db = _db(tmp_path)
    enqueue(db, "item", domain="test", correlation_id="intent", payload_json="{}")
    base = datetime(2030, 1, 1, tzinfo=timezone.utc)
    now = base + timedelta(microseconds=now_us)
    deadline = (base + timedelta(microseconds=deadline_us)).isoformat().replace("+00:00", "Z")
    with open_program_db_with_retry(db) as connection:
        if status == "leased":
            connection.execute(
                "UPDATE outbox SET status = ?, lease_owner = 'first', lease_fencing_token = 1, "
                "lease_expires_at = ? WHERE outbox_id = 'item'",
                (status, deadline),
            )
        else:
            connection.execute(
                "UPDATE outbox SET status = ?, next_attempt_at = ? WHERE outbox_id = 'item'",
                (status, deadline),
            )
    before = load_entry(db, "item")
    monkeypatch.setattr(store, "_now", lambda: now)

    result = lease_next(db, "test", owner="second")

    if not eligible:
        assert result is None
        assert load_entry(db, "item") == before
    else:
        assert result is not None
        assert before is not None
        assert result.lease_owner == "second"
        assert result.lease_fencing_token == before.lease_fencing_token + 1
        assert result.attempt_count == before.attempt_count + 1
        assert result.lease_expires_at == now + timedelta(seconds=300)


@pytest.mark.parametrize("status", ["pending", "failed_retryable", "leased"])
@pytest.mark.parametrize(
    ("deadline", "eligible"),
    [
        ("2029-12-31T19:00:00.000001-05:00", False),
        ("2030-01-01T05:30:00+05:30", True),
    ],
)
def test_lease_deadlines_respect_utc_offsets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    status: str, deadline: str, eligible: bool,
) -> None:
    from src.core.ledger import durable_outbox_store as store

    db = _db(tmp_path)
    enqueue(db, "item", domain="test", correlation_id="intent", payload_json="{}")
    column = "lease_expires_at" if status == "leased" else "next_attempt_at"
    with open_program_db_with_retry(db) as connection:
        connection.execute(f"UPDATE outbox SET status = ?, {column} = ?", (status, deadline))
    monkeypatch.setattr(store, "_now", lambda: datetime(2030, 1, 1, tzinfo=timezone.utc))

    result = lease_next(db, "test", owner="worker")

    assert (result is not None) is eligible


@pytest.mark.parametrize(
    ("status", "eligible"),
    [("pending", True), ("failed_retryable", True), ("leased", False)],
)
def test_lease_null_deadline_compatibility(tmp_path: Path, status: str, eligible: bool) -> None:
    db = _db(tmp_path)
    enqueue(db, "item", domain="test", correlation_id="intent", payload_json="{}")
    with open_program_db_with_retry(db) as connection:
        connection.execute("UPDATE outbox SET status = ?", (status,))

    result = lease_next(db, "test", owner="worker")

    assert (result is not None) is eligible


@pytest.mark.parametrize(
    "newer",
    ["2030-01-01T00:00:00.000001Z", "2029-12-31T19:00:00.000001-05:00"],
)
def test_lease_selects_oldest_eligible_instant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, newer: str,
) -> None:
    from src.core.ledger import durable_outbox_store as store

    db = _db(tmp_path)
    for key in ("older", "newer", "not-due"):
        enqueue(db, key, domain="test", correlation_id=key, payload_json="{}")
    with open_program_db_with_retry(db) as connection:
        connection.execute("UPDATE outbox SET created_at = ? WHERE outbox_id = 'older'", ("2030-01-01T00:00:00Z",))
        connection.execute("UPDATE outbox SET created_at = ? WHERE outbox_id = 'newer'", (newer,))
        connection.execute(
            "UPDATE outbox SET created_at = ?, next_attempt_at = ? WHERE outbox_id = 'not-due'",
            ("2029-01-01T00:00:00Z", "2030-01-02T00:00:00Z"),
        )
    monkeypatch.setattr(store, "_now", lambda: datetime(2030, 1, 1, 0, 0, 1, tzinfo=timezone.utc))

    result = lease_next(db, "test", owner="worker")

    assert result is not None
    assert result.outbox_id == "older"
    assert load_entry(db, "not-due").status == "pending"


@pytest.mark.parametrize(
    ("status", "column"),
    [
        ("pending", "next_attempt_at"),
        ("failed_retryable", "next_attempt_at"),
        ("leased", "lease_expires_at"),
        ("pending", "created_at"),
        ("leased", "next_attempt_at"),
    ],
)
@pytest.mark.parametrize(
    "invalid", ["invalid-timestamp", "2030-01-01T00:00:00", "0001-01-01T00:00:00+00:01", b"\xff"],
)
def test_lease_refuses_invalid_scheduling_evidence_without_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: str, column: str, invalid: object,
) -> None:
    from src.core.ledger import durable_outbox_store as store

    db = _db(tmp_path)
    for key in ("bad", "valid"):
        enqueue(db, key, domain="test", correlation_id=key, payload_json="{}")
    with open_program_db_with_retry(db) as connection:
        connection.execute(f"UPDATE outbox SET status = ?, {column} = ? WHERE outbox_id = 'bad'", (status, invalid))
        if status == "leased" and column != "lease_expires_at":
            connection.execute(
                "UPDATE outbox SET lease_expires_at = '2029-01-01T00:00:00Z' WHERE outbox_id = 'bad'",
            )
        before = [tuple(row) for row in connection.execute("SELECT * FROM outbox ORDER BY outbox_id")]
    monkeypatch.setattr(store, "_now", lambda: datetime(2030, 1, 1, tzinfo=timezone.utc))

    with pytest.raises(OutboxError, match="scheduling timestamp"):
        try:
            lease_next(db, "test", owner="worker")
        finally:
            with open_program_db_with_retry(db, read_only=True) as connection:
                assert [tuple(row) for row in connection.execute("SELECT * FROM outbox ORDER BY outbox_id")] == before


@pytest.mark.parametrize("status", ["pending", "failed_retryable"])
def test_lease_ignores_invalid_unused_expiry_and_overwrites(tmp_path: Path, status: str) -> None:
    db = _db(tmp_path)
    enqueue(db, "item", domain="test", correlation_id="item", payload_json="{}")
    with open_program_db_with_retry(db) as connection:
        connection.execute("UPDATE outbox SET status = ?, lease_expires_at = 'invalid'", (status,))

    result = lease_next(db, "test", owner="worker")

    assert result is not None
    assert result.lease_owner == "worker"
    assert result.lease_expires_at is not None


def test_lease_ignores_invalid_unused_retry_on_unselected_lease(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.ledger import durable_outbox_store as store

    db = _db(tmp_path)
    for key in ("ready", "future"):
        enqueue(db, key, domain="test", correlation_id=key, payload_json="{}")
    with open_program_db_with_retry(db) as connection:
        connection.execute(
            "UPDATE outbox SET status = 'leased', lease_expires_at = '2030-01-02T00:00:00Z', "
            "next_attempt_at = 'invalid' WHERE outbox_id = 'future'",
        )
    monkeypatch.setattr(store, "_now", lambda: datetime(2030, 1, 1, tzinfo=timezone.utc))

    result = lease_next(db, "test", owner="worker")

    assert result is not None
    assert result.outbox_id == "ready"


def test_lease_deadlines_preserve_valid_retained_retry_on_reclaim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.ledger import durable_outbox_store as store

    db = _db(tmp_path)
    enqueue(db, "item", domain="test", correlation_id="item", payload_json="{}")
    with open_program_db_with_retry(db) as connection:
        connection.execute(
            "UPDATE outbox SET status = 'leased', lease_expires_at = '2029-01-01T00:00:00Z', "
            "next_attempt_at = '2029-12-31T19:00:00-05:00'",
        )
    monkeypatch.setattr(store, "_now", lambda: datetime(2030, 1, 1, tzinfo=timezone.utc))

    result = lease_next(db, "test", owner="worker")

    assert result is not None
    assert result.next_attempt_at == datetime(2030, 1, 1, tzinfo=timezone.utc)
    with open_program_db_with_retry(db, read_only=True) as connection:
        assert connection.execute("SELECT next_attempt_at FROM outbox").fetchone()[0] == "2029-12-31T19:00:00-05:00"


def test_invalid_future_row_refuses_before_leasing_an_earlier_ready_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.ledger import durable_outbox_store as store

    db = _db(tmp_path)
    for key in ("ready", "future"):
        enqueue(db, key, domain="test", correlation_id=key, payload_json="{}")
    with open_program_db_with_retry(db) as connection:
        connection.execute(
            "UPDATE outbox SET created_at = 'invalid', next_attempt_at = '2030-01-02T00:00:00Z' "
            "WHERE outbox_id = 'future'",
        )
        before = [tuple(row) for row in connection.execute("SELECT * FROM outbox ORDER BY outbox_id")]
    monkeypatch.setattr(store, "_now", lambda: datetime(2030, 1, 1, tzinfo=timezone.utc))

    with pytest.raises(OutboxError, match="scheduling timestamp"):
        lease_next(db, "test", owner="worker")

    with open_program_db_with_retry(db, read_only=True) as connection:
        assert [tuple(row) for row in connection.execute("SELECT * FROM outbox ORDER BY outbox_id")] == before


def test_lease_ignores_invalid_evidence_outside_candidate_domain_and_status(tmp_path: Path) -> None:
    db = _db(tmp_path)
    for key, domain in (("ready", "test"), ("other-domain", "other"), ("completed", "test")):
        enqueue(db, key, domain=domain, correlation_id=key, payload_json="{}")
    with open_program_db_with_retry(db) as connection:
        connection.execute(
            "UPDATE outbox SET created_at = 'invalid', next_attempt_at = 'invalid' "
            "WHERE outbox_id IN ('other-domain', 'completed')",
        )
        connection.execute("UPDATE outbox SET status = 'completed' WHERE outbox_id = 'completed'")

    result = lease_next(db, "test", owner="worker")

    assert result is not None
    assert result.outbox_id == "ready"


def test_lease_clock_is_sampled_after_write_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from contextlib import contextmanager
    from src.core.ledger import durable_outbox_store as store

    db = _db(tmp_path)
    enqueue(db, "item", domain="test", correlation_id="intent", payload_json="{}")
    active = []
    actual_open = store.open_program_db

    @contextmanager
    def observe(*args, **kwargs):
        with actual_open(*args, **kwargs) as connection:
            active.append(connection)
            yield connection

    now = datetime(2030, 1, 1, tzinfo=timezone.utc)

    def clock():
        assert active and active[-1].in_transaction
        return now

    monkeypatch.setattr(store, "open_program_db", observe)
    monkeypatch.setattr(store, "_now", clock)
    result = lease_next(db, "test", owner="worker")
    assert result is not None
    assert result.lease_expires_at == now + timedelta(seconds=300)


def test_lease_clock_advances_while_waiting_for_write_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import contextmanager
    from threading import Event
    from src.core.ledger import durable_outbox_store as store

    db = _db(tmp_path)
    enqueue(db, "item", domain="test", correlation_id="intent", payload_json="{}")
    base = datetime(2030, 1, 1, tzinfo=timezone.utc)
    with open_program_db_with_retry(db) as connection:
        connection.execute("UPDATE outbox SET next_attempt_at = '2030-01-01T00:00:00.000001Z'")
    attempted = Event()
    now = [base]
    actual_open = store.open_program_db

    @contextmanager
    def observe(*args, **kwargs):
        with actual_open(*args, **kwargs) as connection:
            connection.set_trace_callback(lambda statement: attempted.set() if statement == "BEGIN IMMEDIATE" else None)
            yield connection

    monkeypatch.setattr(store, "open_program_db", observe)
    monkeypatch.setattr(store, "_now", lambda: now[0])
    with ThreadPoolExecutor(max_workers=1) as executor:
        with open_program_db_with_retry(db, durability="strict") as blocker:
            blocker.execute("BEGIN IMMEDIATE")
            future = executor.submit(lease_next, db, "test", owner="worker")
            assert attempted.wait(5)
            assert not future.done()
            now[0] = base + timedelta(microseconds=1)
        result = future.result(timeout=10)

    assert result is not None
    assert result.lease_expires_at == now[0] + timedelta(seconds=300)


def test_lease_ttl_starts_after_scheduling_scan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core.ledger import durable_outbox_store as store

    db = _db(tmp_path)
    enqueue(db, "item", domain="test", correlation_id="intent", payload_json="{}")
    start = datetime(2030, 1, 1, tzinfo=timezone.utc)
    current = [start]
    parse = store._scheduling_timestamp

    def advance_during_scan(value: object) -> datetime:
        result = parse(value)
        current[0] = start + timedelta(seconds=2)
        return result

    monkeypatch.setattr(store, "_now", lambda: current[0])
    monkeypatch.setattr(store, "_scheduling_timestamp", advance_during_scan)

    leased = lease_next(db, "test", owner="worker", ttl_seconds=1)

    assert leased is not None
    assert leased.lease_expires_at == current[0] + timedelta(seconds=1)
    assert leased.updated_at == current[0]


@pytest.mark.parametrize("successor_owner", ["worker", "other-worker"])
def test_lease_returns_its_own_claim_after_successor_reclaims(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, successor_owner: str,
) -> None:
    from contextlib import contextmanager
    from src.core.ledger import durable_outbox_store as store

    db = _db(tmp_path)
    enqueue(db, "item", domain="test", correlation_id="intent", payload_json="{}")
    actual_open = store.open_program_db
    takeover_pending = [True]
    successor = []

    @contextmanager
    def reclaim_after_commit(*args, **kwargs):
        with actual_open(*args, **kwargs) as connection:
            yield connection
        if takeover_pending[0] and not kwargs.get("read_only"):
            takeover_pending[0] = False
            with actual_open(db) as connection:
                connection.execute("UPDATE outbox SET lease_expires_at = '2000-01-01T00:00:00Z'")
            successor.append(lease_next(db, "test", owner=successor_owner))

    monkeypatch.setattr(store, "open_program_db", reclaim_after_commit)
    claimed = lease_next(db, "test", owner="worker")

    assert claimed is not None
    assert successor[0] is not None
    assert claimed.lease_owner == "worker"
    assert claimed.lease_fencing_token == 1
    assert successor[0].lease_owner == successor_owner
    assert successor[0].lease_fencing_token == 2
    with pytest.raises(LeaseNoLongerCurrent):
        mark_completed(db, "item", owner="worker", fencing_token=claimed.lease_fencing_token)
    assert load_entry(db, "item") == successor[0]


def test_enqueue_starts_pending(tmp_path: Path) -> None:
    db_path = _db(tmp_path)
    entry = enqueue(db_path, "op-1", domain="ado_actuation", correlation_id="intent-1", payload_json="{}")
    assert entry.status == "pending"
    assert entry.attempt_count == 0
    assert entry.lease_fencing_token == 0


def test_lease_next_returns_none_when_empty(tmp_path: Path) -> None:
    db_path = _db(tmp_path)
    assert lease_next(db_path, "ado_actuation", owner="worker-1") is None


def test_lease_next_leases_pending_row_and_bumps_attempt_and_token(tmp_path: Path) -> None:
    db_path = _db(tmp_path)
    enqueue(db_path, "op-1", domain="ado_actuation", correlation_id="intent-1", payload_json="{}")
    leased = lease_next(db_path, "ado_actuation", owner="worker-1")
    assert leased is not None
    assert leased.status == "leased"
    assert leased.lease_owner == "worker-1"
    assert leased.lease_fencing_token == 1
    assert leased.attempt_count == 1


def test_lease_next_does_not_return_already_leased_row(tmp_path: Path) -> None:
    db_path = _db(tmp_path)
    enqueue(db_path, "op-1", domain="ado_actuation", correlation_id="intent-1", payload_json="{}")
    lease_next(db_path, "ado_actuation", owner="worker-1", ttl_seconds=300)
    assert lease_next(db_path, "ado_actuation", owner="worker-2") is None


def test_stale_lease_is_reclaimed_by_another_worker(tmp_path: Path) -> None:
    db_path = _db(tmp_path)
    enqueue(db_path, "op-1", domain="ado_actuation", correlation_id="intent-1", payload_json="{}")
    lease_next(db_path, "ado_actuation", owner="worker-1", ttl_seconds=0)

    reclaimed = lease_next(db_path, "ado_actuation", owner="worker-2")
    assert reclaimed is not None
    assert reclaimed.lease_owner == "worker-2"
    assert reclaimed.lease_fencing_token == 2


_TRANSITION_PREDECESSORS = {
    "mark_dispatched": {"leased"},
    "mark_succeeded": {"dispatched"},
    "mark_audited": {"succeeded"},
    "mark_completed": {"audited"},
    "mark_failed_retryable": {"leased"},
    "mark_failed_terminal": {"leased", "dispatched"},
    "mark_uncertain_remote_state": {"dispatched"},
    "mark_compensation_required": {"succeeded", "audited"},
    "mark_dead_letter": {"leased", "failed_retryable"},
}


@pytest.mark.parametrize("prior", [
    "pending", "leased", "dispatched", "succeeded", "audited", "failed_retryable", "unknown",
])
@pytest.mark.parametrize("transition", list(_TRANSITION_PREDECESSORS))
def test_actuation_transition_predecessor_matrix_preserves_refused_rows(tmp_path, prior, transition) -> None:
    from src.core.ledger import durable_outbox_store as store
    from src.core.workspace_lease import ACTUATION_DISPATCH_DOMAIN

    db = _db(tmp_path)
    store.enqueue(db, "matrix", domain=ACTUATION_DISPATCH_DOMAIN, correlation_id="intent", payload_json='{"keep":true}')
    leased = store.lease_next(db, ACTUATION_DISPATCH_DOMAIN, owner="worker")
    assert leased is not None
    with open_program_db_with_retry(db, durability="strict") as connection:
        connection.execute(
            "UPDATE outbox SET status = ?, remote_request_hash = 'request', "
            "remote_response_hash = 'response', failure_reason = 'keep', "
            "next_attempt_at = ? WHERE outbox_id = 'matrix'",
            (prior, "2099-01-01T00:00:00Z"),
        )
    before = store.load_entry(db, "matrix")
    kwargs = {}
    if transition in {
        "mark_failed_retryable", "mark_failed_terminal", "mark_uncertain_remote_state",
        "mark_compensation_required", "mark_dead_letter",
    }:
        kwargs["reason"] = "new"
    if transition == "mark_failed_retryable":
        kwargs["next_attempt_at"] = datetime.now(timezone.utc)

    with pytest.raises(LeaseNoLongerCurrent):
        getattr(store, transition)(db, "matrix", owner="other", fencing_token=leased.lease_fencing_token, **kwargs)
    assert store.load_entry(db, "matrix") == before
    if transition == "mark_failed_retryable" and prior == "leased":
        with pytest.raises(OutboxError, match="automatic retry"):
            getattr(store, transition)(db, "matrix", owner="worker", fencing_token=leased.lease_fencing_token, **kwargs)
        assert store.load_entry(db, "matrix") == before
    elif prior in _TRANSITION_PREDECESSORS[transition]:
        result = getattr(store, transition)(
            db, "matrix", owner="worker", fencing_token=leased.lease_fencing_token, **kwargs,
        )
        assert result.status == transition.removeprefix("mark_")
        assert result.payload_json == before.payload_json
        assert result.attempt_count == before.attempt_count
        assert result.lease_expires_at == before.lease_expires_at
    else:
        with pytest.raises(OutboxError, match="transition"):
            getattr(store, transition)(
                db, "matrix", owner="worker", fencing_token=leased.lease_fencing_token, **kwargs,
            )
        assert store.load_entry(db, "matrix") == before


@pytest.mark.parametrize("transition", ["mark_dispatched", "mark_succeeded", "mark_audited", "mark_failed_retryable"])
def test_nonterminal_transition_cannot_repeat_itself(tmp_path, transition) -> None:
    from src.core.ledger import durable_outbox_store as store

    db = _db(tmp_path)
    store.enqueue(db, "repeat", domain="generic", correlation_id="intent", payload_json="{}")
    leased = store.lease_next(db, "generic", owner="worker")
    assert leased is not None
    if transition in {"mark_succeeded", "mark_audited"}:
        store.mark_dispatched(db, "repeat", owner="worker", fencing_token=leased.lease_fencing_token)
    if transition == "mark_audited":
        store.mark_succeeded(db, "repeat", owner="worker", fencing_token=leased.lease_fencing_token)
    kwargs = {"reason": "retry", "next_attempt_at": datetime.now(timezone.utc)} if transition == "mark_failed_retryable" else {}
    first = getattr(store, transition)(db, "repeat", owner="worker", fencing_token=leased.lease_fencing_token, **kwargs)
    with pytest.raises(OutboxError, match="transition"):
        getattr(store, transition)(db, "repeat", owner="worker", fencing_token=leased.lease_fencing_token, **kwargs)
    assert store.load_entry(db, "repeat") == first


def test_local_delivery_retains_leased_completion(tmp_path) -> None:
    db = _db(tmp_path)
    enqueue(db, "local", domain="registry-program", correlation_id="transaction", payload_json="{}")
    leased = lease_next(db, "registry-program", owner="worker")
    assert leased is not None
    completed = mark_completed(db, "local", owner="worker", fencing_token=leased.lease_fencing_token)
    assert completed.status == "completed"
    assert lease_next(db, "registry-program", owner="worker") is None


def test_happy_path_lifecycle(tmp_path: Path) -> None:
    db_path = _db(tmp_path)
    enqueue(db_path, "op-1", domain="ado_actuation", correlation_id="intent-1", payload_json="{}")
    leased = lease_next(db_path, "ado_actuation", owner="worker-1")
    assert leased is not None

    dispatched = mark_dispatched(db_path, "op-1", owner="worker-1", fencing_token=leased.lease_fencing_token, remote_request_hash="sha256:req")
    assert dispatched.status == "dispatched"

    succeeded = mark_succeeded(db_path, "op-1", owner="worker-1", fencing_token=leased.lease_fencing_token, remote_response_hash="sha256:resp")
    assert succeeded.status == "succeeded"

    audited = mark_audited(db_path, "op-1", owner="worker-1", fencing_token=leased.lease_fencing_token)
    assert audited.status == "audited"

    completed = mark_completed(db_path, "op-1", owner="worker-1", fencing_token=leased.lease_fencing_token)
    assert completed.status == "completed"
    assert completed.remote_request_hash == "sha256:req"
    assert completed.remote_response_hash == "sha256:resp"


def test_transition_with_stale_fencing_token_raises(tmp_path: Path) -> None:
    db_path = _db(tmp_path)
    enqueue(db_path, "op-1", domain="ado_actuation", correlation_id="intent-1", payload_json="{}")
    leased = lease_next(db_path, "ado_actuation", owner="worker-1", ttl_seconds=0)
    assert leased is not None
    # Another worker reclaims the stale lease, bumping the fencing token.
    lease_next(db_path, "ado_actuation", owner="worker-2")

    with pytest.raises(LeaseNoLongerCurrent):
        mark_dispatched(db_path, "op-1", owner="worker-1", fencing_token=leased.lease_fencing_token)


@pytest.mark.parametrize("status", [
    "uncertain_remote_state", "failed_terminal", "compensation_required",
    "dead_letter", "manually_resolved", "completed",
])
@pytest.mark.parametrize("transition", [
    "mark_dispatched", "mark_succeeded", "mark_audited", "mark_completed",
    "mark_failed_retryable", "mark_failed_terminal", "mark_uncertain_remote_state",
    "mark_compensation_required", "mark_dead_letter",
])
def test_automatic_transition_cannot_overwrite_terminal(
    tmp_path: Path, status: str, transition: str,
) -> None:
    from src.core.ledger import durable_outbox_store as store

    db_path = _db(tmp_path)
    enqueue(db_path, "op-1", domain="ado_actuation", correlation_id="intent-1", payload_json='{"title":"keep"}')
    leased = lease_next(db_path, "ado_actuation", owner="worker-1")
    assert leased is not None
    with open_program_db_with_retry(db_path, durability="strict") as connection:
        connection.execute(
            "UPDATE outbox SET status = ?, remote_request_hash = 'request', "
            "remote_response_hash = 'response', failure_reason = 'retained' WHERE outbox_id = 'op-1'",
            (status,),
        )
    before = load_entry(db_path, "op-1")
    kwargs = {"reason": "overwrite"} if transition in {
        "mark_failed_retryable", "mark_failed_terminal", "mark_uncertain_remote_state",
        "mark_compensation_required", "mark_dead_letter",
    } else {}
    if transition == "mark_failed_retryable":
        kwargs["next_attempt_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)

    with pytest.raises(LeaseNoLongerCurrent):
        getattr(store, transition)(
            db_path, "op-1", owner="superseded", fencing_token=leased.lease_fencing_token, **kwargs,
        )
    with pytest.raises(OutboxError, match="terminal"):
        getattr(store, transition)(
            db_path, "op-1", owner="worker-1", fencing_token=leased.lease_fencing_token, **kwargs,
        )

    assert load_entry(db_path, "op-1") == before
    assert lease_next(db_path, "ado_actuation", owner="worker-2") is None


def test_failed_retryable_is_re_leasable_once_due(tmp_path: Path) -> None:
    db_path = _db(tmp_path)
    enqueue(db_path, "op-1", domain="ado_actuation", correlation_id="intent-1", payload_json="{}")
    leased = lease_next(db_path, "ado_actuation", owner="worker-1")
    assert leased is not None

    past_due = datetime.now(timezone.utc) - timedelta(seconds=1)
    failed = mark_failed_retryable(db_path, "op-1", owner="worker-1", fencing_token=leased.lease_fencing_token, reason="timeout", next_attempt_at=past_due)
    assert failed.status == "failed_retryable"

    retried = lease_next(db_path, "ado_actuation", owner="worker-2")
    assert retried is not None
    assert retried.attempt_count == 2


def test_failed_retryable_not_yet_due_is_not_leased(tmp_path: Path) -> None:
    db_path = _db(tmp_path)
    enqueue(db_path, "op-1", domain="ado_actuation", correlation_id="intent-1", payload_json="{}")
    leased = lease_next(db_path, "ado_actuation", owner="worker-1")
    assert leased is not None

    future = datetime.now(timezone.utc) + timedelta(hours=1)
    mark_failed_retryable(db_path, "op-1", owner="worker-1", fencing_token=leased.lease_fencing_token, reason="timeout", next_attempt_at=future)

    assert lease_next(db_path, "ado_actuation", owner="worker-2") is None


def test_dead_letter_then_manually_resolved(tmp_path: Path) -> None:
    db_path = _db(tmp_path)
    enqueue(db_path, "op-1", domain="ado_actuation", correlation_id="intent-1", payload_json="{}")
    leased = lease_next(db_path, "ado_actuation", owner="worker-1")
    assert leased is not None

    dead = mark_dead_letter(db_path, "op-1", owner="worker-1", fencing_token=leased.lease_fencing_token, reason="max attempts exceeded")
    assert dead.status == "dead_letter"

    resolved = mark_manually_resolved(db_path, "op-1", resolved_by="operator@example.com", reason="verified no duplicate created; closing")
    assert resolved.status == "manually_resolved"
    assert resolved.failure_reason == "verified no duplicate created; closing"


def test_manually_resolved_rejected_from_non_terminal_status(tmp_path: Path) -> None:
    db_path = _db(tmp_path)
    enqueue(db_path, "op-1", domain="ado_actuation", correlation_id="intent-1", payload_json="{}")
    with pytest.raises(OutboxError):
        mark_manually_resolved(db_path, "op-1", resolved_by="operator@example.com", reason="nope")


def test_uncertain_remote_state_requires_manual_resolution(tmp_path: Path) -> None:
    db_path = _db(tmp_path)
    enqueue(db_path, "op-1", domain="ado_actuation", correlation_id="intent-1", payload_json="{}")
    leased = lease_next(db_path, "ado_actuation", owner="worker-1")
    assert leased is not None
    dispatched = mark_dispatched(db_path, "op-1", owner="worker-1", fencing_token=leased.lease_fencing_token)
    uncertain = mark_uncertain_remote_state(db_path, "op-1", owner="worker-1", fencing_token=dispatched.lease_fencing_token, reason="timeout after send; remote outcome unknown")
    assert uncertain.status == "uncertain_remote_state"

    resolved = mark_manually_resolved(db_path, "op-1", resolved_by="operator@example.com", reason="reconciled: item was created remotely")
    assert resolved.status == "manually_resolved"


def test_load_entry_missing_returns_none(tmp_path: Path) -> None:
    db_path = _db(tmp_path)
    assert load_entry(db_path, "does-not-exist") is None


def test_list_by_status(tmp_path: Path) -> None:
    db_path = _db(tmp_path)
    enqueue(db_path, "op-1", domain="ado_actuation", correlation_id="intent-1", payload_json="{}")
    enqueue(db_path, "op-2", domain="ado_actuation", correlation_id="intent-2", payload_json="{}")
    enqueue(db_path, "op-3", domain="teams_actuation", correlation_id="intent-3", payload_json="{}")

    ado_pending = list_by_status(db_path, "ado_actuation", "pending")
    assert {e.outbox_id for e in ado_pending} == {"op-1", "op-2"}

    teams_pending = list_by_status(db_path, "teams_actuation", "pending")
    assert {e.outbox_id for e in teams_pending} == {"op-3"}


def test_domains_are_independently_leased(tmp_path: Path) -> None:
    db_path = _db(tmp_path)
    enqueue(db_path, "op-1", domain="ado_actuation", correlation_id="intent-1", payload_json="{}")
    enqueue(db_path, "op-2", domain="teams_actuation", correlation_id="intent-2", payload_json="{}")

    ado_leased = lease_next(db_path, "ado_actuation", owner="worker-1")
    teams_leased = lease_next(db_path, "teams_actuation", owner="worker-1")
    assert ado_leased is not None and ado_leased.outbox_id == "op-1"
    assert teams_leased is not None and teams_leased.outbox_id == "op-2"


# ---------------------------------------------------------------------------
# RELO-W0.13b: "migration-with-outstanding-intents" for this table.
#
# The outbox schema is CREATE-TABLE-IF-NOT-EXISTS / additive-only — there is
# no ALTER-based schema migration mechanism today. The only thing every
# caller already does on every connect (open_program_db* re-runs the schema
# SQL) is therefore the closest thing to a "migration" this table has, and
# it must never disturb an outstanding (leased/dispatched) intent. If a real
# ALTER-based migration is ever introduced, this locked assumption — and the
# ratified `relo-w013b-single-host-durability-profile` budget it backs —
# must be revisited.
# ---------------------------------------------------------------------------


def test_schema_is_additive_only_no_alter_statements() -> None:
    assert "ALTER" not in _SCHEMA_SQL.upper()
    assert "CREATE TABLE IF NOT EXISTS" in _SCHEMA_SQL.upper()


def test_reestablishing_schema_does_not_disturb_an_outstanding_intent(tmp_path: Path) -> None:
    db_path = _db(tmp_path)
    enqueue(db_path, "op-1", domain="ado_actuation", correlation_id="intent-1", payload_json="{}")
    leased = lease_next(db_path, "ado_actuation", owner="worker-1")
    assert leased is not None and leased.status == "leased"

    # Re-run schema setup against the same file the way every real caller
    # does on every connect (open_program_db_with_retry -> open_program_db
    # -> the module's _ensure_schema). This is the only "migration" this
    # table has today.
    with open_program_db_with_retry(db_path) as connection:
        connection.executescript(_SCHEMA_SQL)
        connection.commit()

    reloaded = load_entry(db_path, "op-1")
    assert reloaded is not None
    assert reloaded.status == leased.status
    assert reloaded.lease_owner == leased.lease_owner
    assert reloaded.lease_fencing_token == leased.lease_fencing_token
    assert reloaded.attempt_count == leased.attempt_count
