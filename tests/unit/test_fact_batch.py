from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from uuid import UUID

import pytest

from src.core.operation_trace import load_operation_trace
from src.core.plane1_changelog import shadow_write_plane1_snapshot
from src.core.program_fact_store import (
    FactPrecedence, ProgramFactInput, ProgramFactSnapshot, ProgramFactStore,
    persist_program_fact_snapshot,
)


NOW = datetime(2026, 12, 24, tzinfo=timezone.utc)


def _fact(key: str, value: str = "one", **kwargs: object) -> ProgramFactInput:
    return ProgramFactInput("action.item", (f"ACTION:{key}",), {"value": value}, **kwargs)


def _rows(store: ProgramFactStore) -> list[tuple]:
    with sqlite3.connect(store.db_path) as connection:
        return connection.execute(
            "SELECT natural_key, fact_id, payload_json, recorded_at, superseded_at, "
            "proposed_against_revision_id, gather_run_id, domain_event_id FROM "
            "program_fact_revisions ORDER BY rowid"
        ).fetchall()


def _normalized_rows(store: ProgramFactStore) -> list[dict]:
    with sqlite3.connect(store.db_path) as connection:
        connection.row_factory = sqlite3.Row
        rows = [dict(row) for row in connection.execute(
            "SELECT * FROM program_fact_revisions ORDER BY rowid"
        )]
    ids = {row["revision_id"]: index for index, row in enumerate(rows)}
    for row in rows:
        row["revision_id"] = ids[row["revision_id"]]
        if row["proposed_against_revision_id"] is not None:
            row["proposed_against_revision_id"] = ids[row["proposed_against_revision_id"]]
    return rows


def _equality(tmp_path: Path) -> None:
    single = ProgramFactStore("acme", db_root=tmp_path / "single")
    batch = ProgramFactStore("acme", db_root=tmp_path / "batch")
    a = _fact("a", domain_event_id="event-a", gather_run_id="run-old")
    b = _fact("b", natural_key="explicit-key")
    facts = [
        a, replace(a, payload={"value": "event-noop"}),
        b, _fact("b", "one", natural_key="explicit-key"),
        _fact("natural"), _fact("natural", "two"),
        replace(_fact("natural", "three"), precedence=FactPrecedence.RAW_TELEMETRY),
        _fact("natural", "four"),
        _fact("depends", "first"),
        _fact("depends", "second"),
        _fact("restamp", gather_run_id="run-new"),
        _fact("restamp", gather_run_id="run-new"),
    ]
    for store in (single, batch):
        store.append_fact(_fact("restamp"), recorded_at=NOW)
    one = [single.append_fact(fact, recorded_at=NOW,
                              committed_gather_run_ids=frozenset({"run-new"}))
           for fact in facts]
    many = batch.append_facts(facts, recorded_at=NOW,
                              committed_gather_run_ids=frozenset({"run-new"}))
    assert [item.action for item in many] == [item.action for item in one]
    assert [item.revision.natural_key for item in many] == [item.revision.natural_key for item in one]
    assert [item.revision.payload for item in many] == [item.revision.payload for item in one]
    assert [item.revision.gather_run_id for item in many] == [item.revision.gather_run_id for item in one]
    assert [item.revision.recorded_at for item in many] == [NOW] * len(facts)
    assert [item.action for item in many] == [
        "created", "noop", "created", "noop", "created", "superseded",
        "proposed_revision", "superseded", "created", "superseded", "superseded", "noop",
    ]
    left = _rows(single)
    right = _rows(batch)
    assert _normalized_rows(single) == _normalized_rows(batch)
    assert [(row[0], row[1], row[2], row[3], row[4] is not None, row[6], row[7]) for row in left] == [
        (row[0], row[1], row[2], row[3], row[4] is not None, row[6], row[7]) for row in right]
    for store, results in ((single, one), (batch, many)):
        proposed = next(item.revision for item in results if item.action == "proposed_revision")
        assert proposed.proposed_against_revision_id == next(
            item.revision.revision_id for item in results if item.revision.payload == {"value": "two"}
        )
        assert any(row[5] == proposed.proposed_against_revision_id for row in _rows(store))
        assert len(store.list_proposed_revisions()) == 1


def test_batch_equals_single_revisions_and_actions(tmp_path: Path) -> None:
    _equality(tmp_path)


def test_batch_failure_rolls_back_middle_fact(tmp_path: Path) -> None:
    store = ProgramFactStore("acme", db_root=tmp_path)
    store.append_fact(_fact("prior"), recorded_at=NOW)
    before = _rows(store)
    with pytest.raises(TypeError):
        store.append_facts((_fact("first"), _fact("bad", {"invalid": object()}), _fact("last")),
                           recorded_at=NOW)
    assert _rows(store) == before


@pytest.mark.parametrize("delta", (-1, 0, 1))
def test_current_human_revision_wins_regardless_of_gather_timestamp(
    tmp_path: Path, delta: int, monkeypatch,
) -> None:
    import src.core.program_fact_store as module
    source = ProgramFactStore("acme", db_root=tmp_path / "source")
    fact = source.append_fact(_fact("human"), recorded_at=NOW).revision
    dest = ProgramFactStore("acme", db_root=tmp_path / "destination")
    ids = iter((UUID(int=2), UUID(int=1)))
    monkeypatch.setattr(module, "uuid4", lambda: next(ids))
    dest.append_fact(_fact("human"), recorded_at=NOW - timedelta(days=2))
    human = dest.append_fact(replace(
        _fact("human", "human"), created_by="operator.human_evidence",
        projection_history=({"disposition": "historical_unvalidated"},),
    ), recorded_at=NOW + timedelta(days=delta)).revision
    result = persist_program_fact_snapshot(
        ProgramFactSnapshot("acme", NOW, (fact,)), db_root=tmp_path / "destination",
        recorded_at=NOW, batch=True,
    )
    assert result == ()
    assert dest.snapshot(as_of=NOW + timedelta(days=2)).facts[0].revision_id == human.revision_id


@pytest.mark.parametrize("protect_human", (False, True))
def test_batch_same_timestamp_predecessor_matches_legacy_lookup(
    tmp_path: Path, monkeypatch, protect_human: bool,
) -> None:
    import src.core.program_fact_store as module

    store = ProgramFactStore("acme", db_root=tmp_path)
    incoming = _fact("one", "latest")
    ids = iter((UUID(int=2), UUID(int=1), UUID(int=3)))
    monkeypatch.setattr(module, "uuid4", lambda: next(ids))
    first = store.append_fact(_fact("one", "first"), recorded_at=NOW).revision
    latest = store.append_fact(replace(
        incoming, created_by="operator.human_evidence",
        projection_history=({"disposition": "historical_cancelled"},),
    ) if protect_human else incoming, recorded_at=NOW).revision
    with closing(sqlite3.connect(store.db_path)) as connection, connection:
        connection.execute(
            "UPDATE program_fact_revisions SET superseded_at = NULL WHERE revision_id = ?",
            (first.revision_id,),
        )
        legacy_row = connection.execute(
            """SELECT revision_id, created_by, projection_history_json
               FROM program_fact_revisions
               WHERE program_id = ? AND natural_key = ? AND review_state = ?
                 AND superseded_at IS NULL
               ORDER BY recorded_at DESC LIMIT 1""",
            ("acme", latest.natural_key, "accepted"),
        ).fetchone()
    assert legacy_row[0] == latest.revision_id

    result = store.append_facts((incoming,), recorded_at=NOW, exclude_human_history=protect_human)
    if protect_human:
        assert legacy_row[1] == "operator.human_evidence"
        assert json.loads(legacy_row[2]) == [{"disposition": "historical_cancelled"}]
        assert result == ()
    else:
        assert [(item.action, item.revision.revision_id) for item in result] == [("noop", legacy_row[0])]


def test_batch_predecessors_use_natural_key_index(tmp_path: Path, monkeypatch) -> None:
    store = ProgramFactStore("acme", db_root=tmp_path)
    store.append_fact(_fact("one"), recorded_at=NOW)
    statements = []
    original = store._batch_connection

    @contextmanager
    def traced_connection(**kwargs):
        with original(**kwargs) as connection:
            connection.set_trace_callback(statements.append)
            yield connection

    monkeypatch.setattr(store, "_batch_connection", traced_connection)
    writes = store.append_facts(
        (_fact("one", "changed"),), recorded_at=NOW, exclude_human_history=True,
    )
    assert writes[0].action == "superseded"
    human, = [sql for sql in statements if "SELECT current.natural_key" in sql]
    active, = [sql for sql in statements if sql.lstrip().startswith("SELECT") and "AND natural_key =" in sql]
    assert "SELECT *" not in human
    assert "payload_json" not in human and "entity_refs_json" not in human
    with sqlite3.connect(store.db_path) as connection:
        for query, count in ((human, 2), (active, 1)):
            plan = connection.execute("EXPLAIN QUERY PLAN " + query).fetchall()
            assert sum("SEARCH" in row[-1] and "idx_program_fact_current" in row[-1]
                       and "natural_key=?" in row[-1] for row in plan) == count


def test_parts_release_real_capture_fence_and_recheck_human(tmp_path: Path, monkeypatch) -> None:
    import src.core.program_fact_store as module
    monkeypatch.setattr(module, "_FACT_BATCH_SIZE", 2)
    store = ProgramFactStore("acme", db_root=tmp_path)
    store.initialize()
    store.append_fact(_fact("human"), recorded_at=NOW)
    first_committed = threading.Event()
    human_written = threading.Event()
    failures = []
    result = []
    original = store._batch_connection
    initialized = []
    initialize = store._initialize_schema
    def initialize_once(connection):
        initialized.append(threading.current_thread())
        initialize(connection)
    monkeypatch.setattr(store, "_initialize_schema", initialize_once)
    calls = 0

    def connection(**kwargs):
        nonlocal calls
        from contextlib import contextmanager
        @contextmanager
        def managed():
            nonlocal calls
            calls += 1
            call = calls
            with original(**kwargs) as value:
                yield value
            if call == 1:
                first_committed.set()
                assert human_written.wait(5)
        return managed()

    monkeypatch.setattr(store, "_batch_connection", connection)

    def human_writer() -> None:
        try:
            assert first_committed.wait(5)
            store.append_fact(replace(
                _fact("human", "human"), created_by="operator.human_evidence",
                projection_history=({"disposition": "historical_cancelled"},),
            ), recorded_at=NOW + timedelta(days=1))
            human_written.set()
        except Exception as error:
            failures.append(error)
            human_written.set()

    writer = threading.Thread(target=human_writer)
    writer.start()
    result.extend(store.append_facts(
        (_fact("one"), _fact("two"), _fact("human", "gather")),
        recorded_at=NOW, exclude_human_history=True,
    ))
    writer.join(5)
    assert not failures and not writer.is_alive()
    assert calls == 2 and initialized.count(threading.current_thread()) == 1
    assert [item.revision.entity_refs for item in result] == [("ACTION:one",), ("ACTION:two",)]
    assert not any(row[2] == json.dumps({"value": "gather"}, sort_keys=True) for row in _rows(store))


def test_batch_snapshot_human_exclusion_and_trace(tmp_path: Path) -> None:
    source = ProgramFactStore("acme", db_root=tmp_path / "source")
    for key in ("human", "keep"):
        source.append_fact(_fact(key), recorded_at=NOW)
    snapshot = source.snapshot(as_of=NOW)
    dest = ProgramFactStore("acme", db_root=tmp_path / "destination")
    dest.append_fact(replace(_fact("human"), created_by="operator.human_evidence",
                             projection_history=({"disposition": "historical_cancelled"},)),
                     recorded_at=NOW)
    result = persist_program_fact_snapshot(snapshot, db_root=tmp_path / "destination",
                                           recorded_at=NOW + timedelta(seconds=1), batch=True)
    assert [item.revision.entity_refs for item in result] == [("ACTION:keep",)]
    assert len(dest.snapshot(as_of=NOW + timedelta(seconds=2)).facts) == 2
    shadow_write_plane1_snapshot(
        "acme", {"risk/r": {"status": "open", "owner_alias": "casey"}},
        recorded_at=NOW, db_root=tmp_path / "plane", programs_root=tmp_path / "programs",
        correlation_id="corr",
    )
    trace = load_operation_trace("acme", "corr", programs_root=tmp_path / "programs")
    assert trace is not None and len(trace.fact_refs) == 1
    assert trace.fact_refs[0] == f"plane1_snapshot:acme:2@{NOW.isoformat()}"


def test_batch_releases_capture_fence_while_waiting_for_human_writer(
    tmp_path: Path, monkeypatch,
) -> None:
    import src.core.program_fact_store as module
    store = ProgramFactStore("acme", db_root=tmp_path)
    store.initialize()
    revision = store.append_fact(_fact("source"), recorded_at=NOW).revision
    started = threading.Event()
    finished = threading.Event()
    fence_released = threading.Event()
    result = []
    original = module.cooperative_capture_fence

    @contextmanager
    def capture(*resources):
        try:
            with original(*resources):
                yield
        finally:
            fence_released.set()

    monkeypatch.setattr(module, "cooperative_capture_fence", capture)
    def writer() -> None:
        started.set()
        result.extend(persist_program_fact_snapshot(
            ProgramFactSnapshot("acme", NOW, (revision,)),
            db_root=tmp_path, recorded_at=NOW + timedelta(seconds=1), batch=True,
        ))
        finished.set()
    with sqlite3.connect(store.db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        thread = threading.Thread(target=writer)
        thread.start()
        assert started.wait(2)
        released_while_locked = fence_released.wait(1)
        assert not finished.is_set()
        # This write is the human winner; batching must see it after acquiring the lock.
        connection.execute(
            "UPDATE program_fact_revisions SET projection_history_json = ?, created_by = ? "
            "WHERE revision_id = ?",
            ('[{"disposition":"historical_unvalidated"}]', "operator.human_evidence", revision.revision_id),
        )
        connection.commit()
    thread.join(5)
    assert not thread.is_alive() and finished.is_set()
    assert released_while_locked
    assert result == []


def test_batch_commit_waits_for_delete_journal_reader(tmp_path: Path, monkeypatch) -> None:
    from src.core import _db

    store = ProgramFactStore("acme", db_root=tmp_path)
    monkeypatch.setattr(_db, "_is_network_filesystem_path", lambda _: True)
    store.initialize()
    committing = threading.Event()
    original = store._batch_connection

    def trace(sql: str) -> None:
        if sql == "COMMIT":
            committing.set()

    @contextmanager
    def traced_connection(**kwargs):
        with original(**kwargs) as connection:
            connection.set_trace_callback(trace)
            yield connection

    monkeypatch.setattr(store, "_batch_connection", traced_connection)
    with ThreadPoolExecutor(max_workers=1) as executor:
        with closing(sqlite3.connect(store.db_path)) as reader, reader:
            assert reader.execute("PRAGMA journal_mode").fetchone() == ("delete",)
            reader.execute("BEGIN")
            assert reader.execute("SELECT COUNT(*) FROM program_fact_revisions").fetchone() == (0,)
            future = executor.submit(store.append_facts, (_fact("one"),), recorded_at=NOW)
            assert committing.wait(5)
            with pytest.raises(TimeoutError):
                future.result(timeout=0.2)
        assert future.result(timeout=5)[0].action == "created"
    assert len(_rows(store)) == 1


def test_two_batch_writers_lose_nothing(tmp_path: Path) -> None:
    store = ProgramFactStore("acme", db_root=tmp_path)
    store.initialize()
    barrier = threading.Barrier(2)
    failures = []
    def writer(key: str) -> None:
        try:
            barrier.wait(5)
            store.append_facts((_fact(key), _fact(key, "changed")), recorded_at=NOW)
        except Exception as error:
            failures.append(error)
    threads = [threading.Thread(target=writer, args=(key,)) for key in ("one", "two")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert not failures and not any(thread.is_alive() for thread in threads)
    assert len(_rows(store)) == 4
    assert {row.payload["value"] for row in store.snapshot(as_of=NOW).facts} == {"changed"}


def test_failed_part_keeps_prior_parts_and_rerun_is_idempotent(tmp_path: Path, monkeypatch) -> None:
    import src.core.program_fact_store as module
    monkeypatch.setattr(module, "_FACT_BATCH_SIZE", 2)
    store = ProgramFactStore("acme", db_root=tmp_path)
    facts = (_fact("one"), _fact("two"), _fact("three"), _fact("bad", {"invalid": object()}))
    with pytest.raises(TypeError):
        store.append_facts(facts, recorded_at=NOW)
    assert {row[0] for row in _rows(store)} == {
        store._input_natural_key(_fact("one")),
        store._input_natural_key(_fact("two")),
    }
    rerun = store.append_facts((*facts[:3], _fact("bad")), recorded_at=NOW)
    assert [item.action for item in rerun] == ["noop", "noop", "created", "created"]


def test_batch_killed_before_commit_reruns_cleanly(tmp_path: Path) -> None:
    store = ProgramFactStore("acme", db_root=tmp_path)
    store.initialize()
    script = """
from datetime import datetime, timezone
from pathlib import Path
import os, sys
from src.core.program_fact_store import ProgramFactStore, ProgramFactInput
store=ProgramFactStore('acme', db_root=Path(sys.argv[1]))
original=store._insert_revision
def interrupted(*args, **kwargs):
    result=original(*args, **kwargs)
    os._exit(19)
store._insert_revision=interrupted
store.append_facts((ProgramFactInput('action.item', ('ACTION:a',), {'value':'one'}, domain_event_id='lineage'),),
                   recorded_at=datetime(2026,12,24,tzinfo=timezone.utc))
"""
    result = subprocess.run([sys.executable, "-c", script, str(tmp_path)], env=os.environ.copy(),
                            capture_output=True, text=True, check=False)
    assert result.returncode == 19, result.stderr
    assert _rows(store) == []
    fact = _fact("a", domain_event_id="lineage")
    assert store.append_facts((fact,), recorded_at=NOW)[0].action == "created"
    assert store.append_facts((fact,), recorded_at=NOW)[0].action == "noop"


@pytest.mark.perf
def test_large_batch_write_lock_before_and_after_parts(tmp_path: Path, monkeypatch) -> None:
    import src.core.program_fact_store as module
    part_size = module._FACT_BATCH_SIZE
    monkeypatch.setattr(module, "_FACT_BATCH_SIZE", 23_000)
    before = ProgramFactStore("acme", db_root=tmp_path / "before")
    after = ProgramFactStore("acme", db_root=tmp_path / "after")
    before.initialize()
    after.initialize()
    seed = tuple(_fact(str(i), "stable") for i in range(15000))
    before.append_facts(seed, recorded_at=NOW)
    with sqlite3.connect(before.db_path) as source, sqlite3.connect(after.db_path) as destination:
        source.backup(destination)
    inputs = tuple(
        _fact(str(i), "changed" if i < 750 else "stable") for i in range(15000)
    ) + tuple(
        _fact(str(i), "new") for i in range(15000, 23000)
    )
    assert len(inputs) == 23000

    original = module.cooperative_capture_fence
    durations: list[float] = []

    @contextmanager
    def capture(*resources):
        with original(*resources):
            start = time.perf_counter()
            yield
        durations.append(time.perf_counter() - start)

    monkeypatch.setattr(module, "cooperative_capture_fence", capture)

    def measure(store: ProgramFactStore) -> list[float]:
        durations.clear()
        result = store.append_facts(inputs, recorded_at=NOW, exclude_human_history=True)
        assert len(result) == len(inputs)
        return durations.copy()

    unsplit = measure(before)
    monkeypatch.setattr(module, "_FACT_BATCH_SIZE", part_size)
    split = measure(after)
    print(f"Fence unsplit={max(unsplit):.3f}s; "
          f"split max={max(split):.3f}s total={sum(split):.3f}s ({len(split)} parts)")
    assert len(unsplit) == 1
    assert 1 < len(split) == (len(inputs) + part_size - 1) // part_size
    assert max(split) < 1.0
