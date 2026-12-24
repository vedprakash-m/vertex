from __future__ import annotations

import gc
import hashlib
import json
import os
import sqlite3
import stat
import warnings
import zipfile
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

import pytest

from scripts import checkpoint_repository
from src.core.backup import (
    BACKUP_MANIFEST_NAME,
    RECOVERY_CHECKPOINT_MANIFEST_NAME,
    create_recovery_checkpoint,
    restore_recovery_checkpoint,
    restore_repository_backup,
    verify_repository_backup,
)
from src.core.exceptions import StateError
from src.core.gather_run_manifest import (
    GATHER_MUTATION_DOMAIN,
    GatherRunManifest,
    GatherRunStatus,
    RequiredScopeStatus,
    commit_staging_run,
    create_staging_manifest,
)
from src.core.workspace_lease import (
    acquire_lease,
    read_lease_state,
    release_lease,
)


@contextmanager
def _connection(path: Path) -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(path)) as connection, connection:
        yield connection


def _write_program(programs_root: Path) -> None:
    program_root = programs_root / "acme"
    (program_root / "journal").mkdir(parents=True)
    (program_root / "ledger" / "events").mkdir(parents=True)
    (program_root / "archive" / "weekly" / "snapshots").mkdir(parents=True)
    (program_root / "runtime").mkdir(parents=True)
    (program_root / "program.yaml").write_text("id: acme\n", encoding="utf-8")
    (program_root / "journal" / "actions.jsonl").write_text(
        '{"sequence":1}\n{"sequence":2}\n',
        encoding="utf-8",
    )
    (program_root / "ledger" / "events" / "2026-12.jsonl").write_text(
        '{"event_id":"evt-1"}\n{"event_id":"evt-2"}\n',
        encoding="utf-8",
    )
    (program_root / "archive" / "weekly" / "snapshots" / "issue_001.snapshot.json").write_text(
        '{"issue_number":1}\n',
        encoding="utf-8",
    )
    with closing(sqlite3.connect(program_root / "runtime" / "channel_registry.sqlite3")) as connection:
        connection.execute("PRAGMA user_version=4")
        connection.execute("CREATE TABLE channels(name TEXT)")
        connection.execute("INSERT INTO channels VALUES ('weekly')")
        connection.commit()


def _seed_latest_run(programs_root: Path) -> GatherRunManifest:
    started_at = datetime(2026, 12, 8, 0, 0, tzinfo=timezone.utc)
    running = GatherRunManifest(
        run_id="gather-testcheckpoint",
        status=GatherRunStatus.RUNNING,
        program_id="acme",
        actor_identity_type="interactive",
        lease_owner="synthetic",
        lease_fencing_token=1,
        started_at=started_at,
        scope_as_of=started_at,
        required_scope_status=RequiredScopeStatus.FULL,
    )
    create_staging_manifest(running, programs_root=programs_root)
    return commit_staging_run(
        running,
        finished_at=started_at,
        programs_root=programs_root,
    )


def _seed_source(source_root: Path) -> tuple[Path, GatherRunManifest]:
    programs_root = source_root / "programs"
    _write_program(programs_root)
    latest_run = _seed_latest_run(programs_root)
    fact_db = source_root / "vertex-db" / "acme" / "vertex.sqlite3"
    fact_db.parent.mkdir(parents=True)
    with _connection(fact_db) as connection:
        connection.execute("PRAGMA user_version=7")
        connection.execute("CREATE TABLE facts(id INTEGER PRIMARY KEY)")
        connection.execute("INSERT INTO facts VALUES (1)")
    connection.close()
    (source_root / "knowledge").mkdir()
    (source_root / "knowledge" / "shared.yaml").write_text("facts: []\n", encoding="utf-8")
    (source_root / "reports").mkdir()
    (source_root / "reports" / "weekly.html").write_text("<html></html>\n", encoding="utf-8")
    return programs_root, latest_run


def test_recovery_checkpoint_records_watermarks_and_spot_checks_restore(tmp_path: Path) -> None:
    source_root = tmp_path / "source"
    programs_root, latest_run = _seed_source(source_root)
    destination = tmp_path / "checkpoint"

    result = create_recovery_checkpoint(destination, source_root=source_root)

    assert result.program_ids == ("acme",)
    assert result.file_count > 0
    assert result.database_count == 2
    manifest = json.loads(
        (destination / RECOVERY_CHECKPOINT_MANIFEST_NAME).read_text(encoding="utf-8")
    )
    assert manifest["schema_version"] == "1.0"
    assert manifest["recovery_invariants"] == {
        "backup_integrity": "passed",
        "database_integrity": "passed",
        "restore_hashes": "passed",
        "source_unchanged": "passed",
        "watermark_round_trip": "passed",
    }
    assert manifest["excluded_ephemeral_paths"] == [
        "programs/acme/ledger/workspace_lease.sqlite3"
    ]
    assert manifest["exclusion_reasons"] == {
        "programs/acme/ledger/workspace_lease.sqlite3": (
            "Ephemeral gather mutex state; recreate it after isolated restore."
        )
    }
    program = manifest["program_watermarks"][0]
    assert program["program_id"] == "acme"
    assert program["last_run_id"] == latest_run.run_id
    assert program["confirmed_snapshot_count"] == 1
    ledger_line = (
        source_root / "programs" / "acme" / "ledger" / "events" / "2026-12.jsonl"
    ).read_bytes().splitlines(keepends=True)[-1]
    assert program["ledger_tail"]["last_line_sha256"] == (
        "sha256:" + hashlib.sha256(ledger_line).hexdigest()
    )
    journal = next(
        tail
        for tail in program["journal_tails"]
        if tail["relative_path"] == "programs/acme/journal/actions.jsonl"
    )
    journal_line = (
        source_root / "programs" / "acme" / "journal" / "actions.jsonl"
    ).read_bytes().splitlines(keepends=True)[-1]
    assert journal["last_line_sha256"] == "sha256:" + hashlib.sha256(journal_line).hexdigest()
    assert {
        (database["relative_path"], database["user_version"])
        for database in manifest["databases"]
    } == {
        ("programs/acme/runtime/channel_registry.sqlite3", 4),
        ("vertex-db/acme/vertex.sqlite3", 7),
    }
    assert not (
        destination / "programs" / "acme" / "ledger" / "workspace_lease.sqlite3"
    ).exists()
    assert (
        read_lease_state(
            "acme",
            mutation_domain=GATHER_MUTATION_DOMAIN,
            programs_root=programs_root,
        )
        is None
    )


def test_recovery_checkpoint_captures_committed_wal_state_with_online_backup(
    tmp_path: Path,
) -> None:
    source_root = tmp_path / "source"
    _seed_source(source_root)
    destination = tmp_path / "checkpoint"
    fact_db = source_root / "vertex-db" / "acme" / "vertex.sqlite3"

    with _connection(fact_db) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("CREATE TABLE live_wal(value TEXT)")
        connection.execute("INSERT INTO live_wal VALUES ('committed')")
        connection.commit()

        create_recovery_checkpoint(destination, source_root=source_root)

    with _connection(
        destination / "vertex-db" / "acme" / "vertex.sqlite3"
    ) as restored:
        assert restored.execute("SELECT value FROM live_wal").fetchone()[0] == "committed"


def test_recovery_checkpoint_refuses_active_run_mutex(tmp_path: Path) -> None:
    source_root = tmp_path / "source"
    programs_root, _latest_run = _seed_source(source_root)
    destination = tmp_path / "checkpoint"
    held = acquire_lease(
        "acme",
        "active-gather",
        mutation_domain=GATHER_MUTATION_DOMAIN,
        programs_root=programs_root,
    )
    try:
        with pytest.raises(StateError, match="run mutex"):
            create_recovery_checkpoint(destination, source_root=source_root)
    finally:
        release_lease(held, programs_root=programs_root)
    assert not destination.exists()


def test_recovery_checkpoint_refuses_destination_inside_source(tmp_path: Path) -> None:
    source_root = tmp_path / "source"
    _seed_source(source_root)

    with pytest.raises(StateError, match="outside the source root"):
        create_recovery_checkpoint(source_root / "checkpoint", source_root=source_root)

    assert not (source_root / "checkpoint").exists()


def test_recovery_checkpoint_preserves_preexisting_empty_destination_on_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import src.core.backup as backup

    source_root = tmp_path / "source"
    _seed_source(source_root)
    destination = tmp_path / "checkpoint"
    destination.mkdir()

    def fail_capture(*args, **kwargs):
        raise StateError("synthetic capture failure")

    monkeypatch.setattr(backup, "create_repository_backup", fail_capture)

    with pytest.raises(StateError, match="synthetic capture failure"):
        create_recovery_checkpoint(destination, source_root=source_root)

    assert destination.exists()
    assert not any(destination.iterdir())


def _change(source: Path, value: str) -> None:
    root = source / "programs" / "acme"
    (root / "journal" / "actions.jsonl").write_text(
        f'{{"sequence":{value}}}\n', encoding="utf-8",
    )
    (source / "knowledge" / "shared.yaml").write_text(f"value: {value}\n", encoding="utf-8")
    with _connection(source / "vertex-db" / "acme" / "vertex.sqlite3") as connection:
        connection.execute("INSERT INTO facts VALUES (?)", (int(value),))
    with _connection(root / "runtime" / "channel_registry.sqlite3") as connection:
        connection.execute("INSERT INTO channels VALUES (?)", (value,))


def _manifest(path: Path) -> dict:
    return json.loads((path / RECOVERY_CHECKPOINT_MANIFEST_NAME).read_text(encoding="utf-8"))


def _backup(path: Path) -> dict:
    return json.loads((path / BACKUP_MANIFEST_NAME).read_text(encoding="utf-8"))


def _tree(path: Path) -> dict[str, str]:
    return {
        entry.relative_to(path).as_posix(): hashlib.sha256(entry.read_bytes()).hexdigest()
        for entry in path.rglob("*")
        if entry.is_file() and entry.name not in ("workspace_lease.sqlite3", "workspace_lease.sqlite3-wal",
                                                   "workspace_lease.sqlite3-shm")
    }


def _assert_restored(root: Path, value: str) -> None:
    assert (root / "knowledge" / "shared.yaml").read_text(encoding="utf-8") == f"value: {value}\n"
    assert (root / "programs" / "acme" / "journal" / "actions.jsonl").read_text(
        encoding="utf-8",
    ) == f'{{"sequence":{value}}}\n'
    with _connection(root / "vertex-db" / "acme" / "vertex.sqlite3") as connection:
        assert connection.execute("SELECT id FROM facts ORDER BY id").fetchall() == [
            (1,), *((n,) for n in range(2, int(value) + 1))
        ]
    with _connection(root / "programs" / "acme" / "runtime" / "channel_registry.sqlite3") as connection:
        assert connection.execute("SELECT name FROM channels ORDER BY rowid").fetchall() == [
            ("weekly",), *((str(n),) for n in range(2, int(value) + 1))
        ]


def test_two_incrementals_restore_exact_chain_and_deletions(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _seed_source(source)
    (source / "knowledge" / "delete.md").write_text("old", encoding="utf-8")
    optional_db = source / "programs" / "acme" / "runtime" / "optional.sqlite3"
    with _connection(optional_db) as connection:
        connection.execute("CREATE TABLE optional(id INTEGER PRIMARY KEY, value TEXT)")
        connection.execute("INSERT INTO optional VALUES (1, 'unchanged')")
    connection.close()
    base = tmp_path / "base"
    first = tmp_path / "first"
    second = tmp_path / "second"
    initial = create_recovery_checkpoint(base, source_root=source)
    _change(source, "2")
    (source / "knowledge" / "delete.md").unlink()
    (source / "reports" / "new.txt").write_text("new", encoding="utf-8")
    committed = datetime.fromisoformat("2026-12-08T00:00:00+00:00")
    before = _tree(source)
    delta1 = create_recovery_checkpoint(
        first, source_root=source, parent_checkpoints=(base,), change_committed_at=committed,
    )
    assert _tree(source) == before
    assert delta1.file_count < initial.file_count
    assert delta1.recovery_point_lag_seconds is not None
    assert delta1.recovery_point_lag_seconds > 0
    assert "programs/acme/runtime/optional.sqlite3" not in _backup(first)["stored_files"]
    assert _backup(first)["deleted_files"] == ["knowledge/delete.md"]
    assert not (first / "knowledge" / "delete.md").exists()
    assert not (first / "programs" / "acme" / "program.yaml").exists()
    assert verify_repository_backup(first).is_valid
    _change(source, "3")
    (source / "reports" / "new.txt").unlink()
    optional_db.unlink()
    (source / "knowledge" / "third.md").write_text("third", encoding="utf-8")
    before = _tree(source)
    delta2 = create_recovery_checkpoint(
        second, source_root=source, parent_checkpoints=(base, first),
    )
    assert _tree(source) == before
    assert delta2.recovery_point_lag_seconds is None
    assert _manifest(second)["sequence"] == 2
    assert _manifest(second)["parent"] == {"checkpoint_sha256": delta1.checkpoint_sha256, "sequence": 1}
    assert _manifest(first)["parent"] == {"checkpoint_sha256": initial.checkpoint_sha256, "sequence": 0}
    assert _backup(second)["deleted_files"] == ["programs/acme/runtime/optional.sqlite3", "reports/new.txt"]
    assert not (second / "reports" / "new.txt").exists()
    assert _backup(second)["stored_files"] == sorted(_backup(second)["stored_files"])
    assert set(_backup(second)["stored_files"]) == {
        "knowledge/shared.yaml", "knowledge/third.md", "programs/acme/journal/actions.jsonl",
        "programs/acme/runtime/channel_registry.sqlite3", "vertex-db/acme/vertex.sqlite3",
    }
    restored = tmp_path / "restored"
    result = restore_recovery_checkpoint(restored, checkpoints=(base, first, second))
    assert result.restore_duration_seconds >= 0
    assert result.file_count == delta2.effective_file_count
    assert result.checkpoint_sha256 == delta2.checkpoint_sha256
    _assert_restored(restored, "3")
    assert not (restored / "knowledge" / "delete.md").exists()
    assert not (restored / "reports" / "new.txt").exists()
    assert not (restored / "programs" / "acme" / "runtime" / "optional.sqlite3").exists()
    assert (restored / "knowledge" / "third.md").read_text(encoding="utf-8") == "third"
    assert (restored / "programs" / "acme" / "program.yaml").read_bytes() == (
        source / "programs" / "acme" / "program.yaml"
    ).read_bytes()
    first_restore = tmp_path / "first-restored"
    restore_recovery_checkpoint(first_restore, checkpoints=(base, first))
    _assert_restored(first_restore, "2")
    assert (first_restore / "reports" / "new.txt").read_text(encoding="utf-8") == "new"
    assert not (first_restore / "knowledge" / "delete.md").exists()
    with _connection(first_restore / "programs" / "acme" / "runtime" / "optional.sqlite3") as connection:
        assert connection.execute("SELECT id, value FROM optional").fetchall() == [(1, "unchanged")]
    connection.close()
    with pytest.raises(StateError, match="incremental"):
        restore_repository_backup(second, tmp_path / "standalone")


@pytest.mark.parametrize("fault", ["missing", "removed", "altered", "altered_manifest", "reordered", "duplicate"])
def test_broken_chain_refused_before_restore(tmp_path: Path, fault: str) -> None:
    source = tmp_path / "source"
    _seed_source(source)
    base, first, second = (tmp_path / name for name in ("base", "first", "second"))
    create_recovery_checkpoint(base, source_root=source)
    _change(source, "2")
    create_recovery_checkpoint(first, source_root=source, parent_checkpoints=(base,))
    _change(source, "3")
    create_recovery_checkpoint(second, source_root=source, parent_checkpoints=(base, first))
    chain = (base, first, second)
    if fault == "missing":
        chain = (base, second)
    elif fault == "removed":
        (first / "knowledge" / "shared.yaml").unlink()
    elif fault == "altered":
        (first / "knowledge" / "shared.yaml").write_text("changed", encoding="utf-8")
    elif fault == "altered_manifest":
        manifest = _backup(first)
        manifest["extra"] = "altered"
        (first / BACKUP_MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    elif fault == "reordered":
        chain = (first, base, second)
    elif fault == "duplicate":
        chain = (base, first, first, second)
    target = tmp_path / "restored"
    with pytest.raises(StateError):
        restore_recovery_checkpoint(target, checkpoints=chain)
    assert not target.exists() or not any(target.iterdir())


def test_interrupted_incremental_keeps_previous_chain_and_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    base, first, second = (tmp_path / name for name in ("base", "first", "second"))
    create_recovery_checkpoint(base, source_root=source)
    _change(source, "2")
    create_recovery_checkpoint(first, source_root=source, parent_checkpoints=(base,))
    _change(source, "3")
    before = _tree(source)
    base_before, first_before = _tree(base), _tree(first)
    second.mkdir()
    original = backup._write_atomic_json

    def interrupted(path: Path, payload: dict) -> None:
        if path.name == RECOVERY_CHECKPOINT_MANIFEST_NAME:
            raise StateError("synthetic interrupted incremental")
        original(path, payload)

    monkeypatch.setattr(backup, "_write_atomic_json", interrupted)
    with pytest.raises(StateError, match="interrupted incremental"):
        create_recovery_checkpoint(second, source_root=source, parent_checkpoints=(base, first))
    assert not any(second.iterdir())
    assert _tree(source) == before
    assert _tree(base) == base_before
    assert _tree(first) == first_before
    restored = tmp_path / "restored"
    restore_recovery_checkpoint(restored, checkpoints=(base, first))
    _assert_restored(restored, "2")


def test_incremental_online_backup_includes_committed_wal_and_refuses_future_change(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _seed_source(source)
    base, first = tmp_path / "base", tmp_path / "first"
    create_recovery_checkpoint(base, source_root=source)
    fact_db = source / "vertex-db" / "acme" / "vertex.sqlite3"
    with _connection(fact_db) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("INSERT INTO facts VALUES (2)")
        connection.commit()
        with pytest.raises(StateError, match="future"):
            create_recovery_checkpoint(
                first, source_root=source, parent_checkpoints=(base,),
                change_committed_at=datetime.fromisoformat("2999-01-01T00:00:00+00:00"),
            )
        assert not first.exists() or not any(first.iterdir())
        create_recovery_checkpoint(first, source_root=source, parent_checkpoints=(base,))
        with _connection(first / "vertex-db" / "acme" / "vertex.sqlite3") as copied:
            assert copied.execute("SELECT id FROM facts ORDER BY id").fetchall() == [(1,), (2,)]
        assert connection.execute("SELECT id FROM facts ORDER BY id").fetchall() == [(1,), (2,)]


def test_checkpoint_script_exposes_chain_and_recovery_lag(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = tmp_path / "source"
    _seed_source(source)
    base, first, restored = (tmp_path / name for name in ("base", "first", "restored"))
    assert checkpoint_repository.main(["--to", str(base), "--source-root", str(source)]) == 0
    full = json.loads(capsys.readouterr().out)
    assert full["checkpoint_sha256"].startswith("sha256:")
    _change(source, "2")
    assert checkpoint_repository.main([
        "--to", str(first), "--source-root", str(source), "--parent", str(base),
        "--change-committed-at", "2026-12-08T00:00:00Z",
    ]) == 0
    incremental = json.loads(capsys.readouterr().out)
    assert incremental["recovery_point_lag_seconds"] > 0
    assert incremental["file_count"] < incremental["effective_file_count"]
    assert checkpoint_repository.main([
        "--to", str(restored), "--restore", "--checkpoint", str(base), "--checkpoint", str(first),
    ]) == 0
    assert json.loads(capsys.readouterr().out)["checkpoint_sha256"] == incremental["checkpoint_sha256"]
    _assert_restored(restored, "2")


@pytest.mark.parametrize(("target", "field", "value"), [
    ("recovery", "backup_manifest", "elsewhere.json"),
    ("recovery", "kind", "invalid"),
    ("recovery", "sequence", 1),
    ("recovery", "parent", {"checkpoint_sha256": "sha256:wrong", "sequence": 0}),
    ("recovery", "program_watermarks", None),
    ("recovery", "capture_scope", "invalid"),
    ("recovery", "recovery_invariants", {}),
    ("backup", "stored_files", "invalid"),
    ("backup", "stored_files", ["../escape"]),
    ("backup", "stored_files", ["knowledge/shared.yaml", "knowledge/shared.yaml"]),
    ("backup", "stored_files", ["knowledge/shared.yaml", "knowledge/absent.yaml"]),
    ("backup", "deleted_files", None),
])
def test_invalid_checkpoint_metadata_is_refused(tmp_path: Path, target: str, field: str, value: object) -> None:
    source = tmp_path / "source"
    _seed_source(source)
    base, first = tmp_path / "base", tmp_path / "first"
    create_recovery_checkpoint(base, source_root=source)
    _change(source, "2")
    create_recovery_checkpoint(first, source_root=source, parent_checkpoints=(base,))
    root = base if field in ("parent", "sequence") or field == "stored_files" and value == "invalid" else first
    if field == "stored_files" and value == "invalid":
        root = first
    if field == "parent" and root == base:
        field = "parent"
    if field == "sequence" and root == base:
        value = 1
    if field == "deleted_files" and value is None:
        root = first
    path = root / (RECOVERY_CHECKPOINT_MANIFEST_NAME if target == "recovery" else BACKUP_MANIFEST_NAME)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload[field] = value
    path.write_text(json.dumps(payload), encoding="utf-8")
    if target == "backup":
        recovery = _manifest(root)
        recovery["backup_manifest_sha256"] = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
        (root / RECOVERY_CHECKPOINT_MANIFEST_NAME).write_text(json.dumps(recovery), encoding="utf-8")
    with pytest.raises(StateError):
        restore_recovery_checkpoint(tmp_path / "restored", checkpoints=(root,))


def test_restore_refuses_overlap_and_failed_final_integrity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    base = tmp_path / "base"
    create_recovery_checkpoint(base, source_root=source)
    with pytest.raises(StateError, match="requires a full"):
        restore_recovery_checkpoint(tmp_path / "empty", checkpoints=())
    with pytest.raises(StateError, match="overlaps its checkpoint"):
        restore_recovery_checkpoint(base, checkpoints=(base,))
    with pytest.raises(StateError, match="overlaps its source"):
        restore_recovery_checkpoint(source, checkpoints=(base,))
    with pytest.raises(StateError, match="overlaps its parent"):
        create_recovery_checkpoint(base / "nested", source_root=source, parent_checkpoints=(base,))
    with pytest.raises(StateError, match="timezone"):
        create_recovery_checkpoint(tmp_path / "naive", source_root=source, change_committed_at=datetime(2026, 1, 1))
    with pytest.raises(StateError, match="not a directory"):
        create_recovery_checkpoint(tmp_path / "missing", source_root=tmp_path / "absent")
    original = backup._hash_file

    def corrupt(path: Path) -> str:
        if path.parent.name == "knowledge" and path.parent.parent.name == "restore":
            return "sha256:bad"
        return original(path)

    monkeypatch.setattr(backup, "_hash_file", corrupt)
    restored = tmp_path / "restored"
    restored.mkdir()
    with pytest.raises(StateError, match="checksum mismatch"):
        restore_recovery_checkpoint(restored, checkpoints=(base,))
    assert not any(restored.iterdir())


def test_restore_refuses_watermark_and_database_invariant_failures(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    base = tmp_path / "base"
    create_recovery_checkpoint(base, source_root=source)
    with monkeypatch.context() as patch:
        patch.setattr(backup, "_recovery_program_watermarks", lambda *args: [])
        with pytest.raises(StateError, match="watermarks"):
            restore_recovery_checkpoint(tmp_path / "watermarks", checkpoints=(base,))
    with monkeypatch.context() as patch:
        patch.setattr(backup, "_recovery_database_records", lambda *args: [])
        with pytest.raises(StateError, match="databases"):
            restore_recovery_checkpoint(tmp_path / "databases", checkpoints=(base,))


def test_checkpoint_script_refuses_invalid_modes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = tmp_path / "target"
    assert checkpoint_repository.main(["--to", str(target), "--restore", "--parent", str(target)]) == 2
    assert "only --to" in capsys.readouterr().err
    assert checkpoint_repository.main(["--to", str(target), "--checkpoint", str(target)]) == 2
    assert "only available" in capsys.readouterr().err
    assert checkpoint_repository.main(["--to", str(target), "--source-root", str(tmp_path / "absent")]) == 2
    assert "not a directory" in capsys.readouterr().err


@pytest.mark.parametrize("fault", ["full_delta", "missing_delta", "delta_inventory", "scope", "full_file"])
def test_inconsistent_checkpoint_chain_is_refused(tmp_path: Path, fault: str) -> None:
    source = tmp_path / "source"
    _seed_source(source)
    base, first = tmp_path / "base", tmp_path / "first"
    create_recovery_checkpoint(base, source_root=source)
    _change(source, "2")
    create_recovery_checkpoint(first, source_root=source, parent_checkpoints=(base,))
    root = base if fault in ("full_delta", "full_file") else first
    if fault == "full_file":
        (base / "knowledge" / "shared.yaml").write_text("tampered", encoding="utf-8")
    else:
        payload = _backup(root)
        if fault == "full_delta":
            payload["stored_files"] = []
        elif fault == "missing_delta":
            del payload["stored_files"]
        elif fault == "delta_inventory":
            payload["stored_files"].remove("knowledge/shared.yaml")
        elif fault == "scope":
            payload["declared_scope"]["fact_reality_stores"][0]["source_state"] = "absent_unassessed"
            payload["files"] = [entry for entry in payload["files"] if entry["relative_path"] != "vertex-db/acme/vertex.sqlite3"]
            payload["stored_files"].remove("vertex-db/acme/vertex.sqlite3")
        backup_path = root / BACKUP_MANIFEST_NAME
        backup_path.write_text(json.dumps(payload), encoding="utf-8")
        recovery = _manifest(root)
        recovery["backup_manifest_sha256"] = "sha256:" + hashlib.sha256(backup_path.read_bytes()).hexdigest()
        (root / RECOVERY_CHECKPOINT_MANIFEST_NAME).write_text(json.dumps(recovery), encoding="utf-8")
    with pytest.raises(StateError):
        restore_recovery_checkpoint(tmp_path / "restored", checkpoints=(base, first))


@pytest.mark.parametrize("incremental", [False, True])
@pytest.mark.parametrize("persistent", [False, True])
def test_wal_commit_between_copies_retries_or_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, incremental: bool, persistent: bool,
) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    db = source / "vertex-db" / "acme" / "vertex.sqlite3"
    connection = sqlite3.connect(db)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA wal_autocheckpoint=0")
    connection.commit()
    base = tmp_path / "base"
    if incremental:
        create_recovery_checkpoint(base, source_root=source)
    target = tmp_path / "target"
    original = backup._copy_checkpoint_file
    copies = 0

    def copy(src: Path, dst: Path) -> None:
        nonlocal copies
        original(src, dst)
        if src == source / "programs" / "acme" / "runtime" / "channel_registry.sqlite3":
            copies += 1
            if copies == 1 or persistent:
                connection.execute("INSERT INTO facts VALUES (?)", (copies + 1,))
                connection.commit()

    monkeypatch.setattr(backup, "_copy_checkpoint_file", copy)
    try:
        if persistent:
            with pytest.raises(StateError, match="generation changed|changed during capture"):
                create_recovery_checkpoint(target, source_root=source, parent_checkpoints=(base,) if incremental else ())
            assert not target.exists()
            assert 2 <= copies <= 3
        else:
            create_recovery_checkpoint(target, source_root=source, parent_checkpoints=(base,) if incremental else ())
            assert copies == 2
            restored = tmp_path / "restored"
            restore_recovery_checkpoint(restored, checkpoints=(base, target) if incremental else (target,))
            with _connection(restored / "vertex-db" / "acme" / "vertex.sqlite3") as result:
                assert result.execute("SELECT id FROM facts ORDER BY id").fetchall() == [(1,), (2,)]
    finally:
        connection.close()


@pytest.mark.parametrize("field", ["stored_files", "deleted_files", "files"])
@pytest.mark.parametrize("path", ["knowledge/../escape", "knowledge/Case.yaml", "knowledge/name.", "knowledge/name ", "knowledge/CON", "knowledge/name:stream", "knowledge/ABCDEF~1.YAM", "knowledge/link/escape"])
def test_chain_paths_refuse_windows_aliases_and_reparse_before_restore(
    tmp_path: Path, field: str, path: str,
) -> None:
    source = tmp_path / "source"
    _seed_source(source)
    base, first = tmp_path / "base", tmp_path / "first"
    create_recovery_checkpoint(base, source_root=source)
    _change(source, "2")
    create_recovery_checkpoint(first, source_root=source, parent_checkpoints=(base,))
    root = first
    payload = _backup(root)
    if field == "files":
        payload[field].append({"relative_path": path, "sha256": "sha256:" + "0" * 64, "size_bytes": 0})
    else:
        payload[field] = sorted([*payload[field], path])
    backup_path = root / BACKUP_MANIFEST_NAME
    backup_path.write_text(json.dumps(payload), encoding="utf-8")
    recovery = _manifest(root)
    recovery["backup_manifest_sha256"] = "sha256:" + hashlib.sha256(backup_path.read_bytes()).hexdigest()
    (root / RECOVERY_CHECKPOINT_MANIFEST_NAME).write_text(json.dumps(recovery), encoding="utf-8")
    if path == "knowledge/Case.yaml":
        (root / "knowledge" / "case.yaml").write_text("other", encoding="utf-8")
    if path == "knowledge/link/escape":
        (root / "knowledge" / "link").mkdir()
        if os.name == "nt":
            # Simulate a reparse point without requiring administrator privileges.
            import ctypes
            if ctypes.windll.kernel32.SetFileAttributesW(str(root / "knowledge" / "link"), 0x400) == 0:
                pytest.skip("cannot plant reparse attribute")
    target = tmp_path / "restored"
    with pytest.raises(StateError):
        restore_recovery_checkpoint(target, checkpoints=(base, first))
    assert not target.exists() or not any(target.iterdir())


@pytest.mark.parametrize("schema", ["1.0", "2.0", None])
def test_chain_refuses_old_or_unknown_backup_schema(tmp_path: Path, schema: str | None) -> None:
    source = tmp_path / "source"
    _seed_source(source)
    base = tmp_path / "base"
    create_recovery_checkpoint(base, source_root=source)
    payload = _backup(base)
    if schema is None:
        payload.pop("schema_version")
    else:
        payload["schema_version"] = schema
    (base / BACKUP_MANIFEST_NAME).write_text(json.dumps(payload), encoding="utf-8")
    if schema is None:
        # Unversioned backup is legacy and must not enter a chain either.
        payload["schema_version"] = "1.0"
        (base / BACKUP_MANIFEST_NAME).write_text(json.dumps(payload), encoding="utf-8")
    recovery = _manifest(base)
    recovery["backup_manifest_sha256"] = "sha256:" + hashlib.sha256((base / BACKUP_MANIFEST_NAME).read_bytes()).hexdigest()
    (base / RECOVERY_CHECKPOINT_MANIFEST_NAME).write_text(json.dumps(recovery), encoding="utf-8")
    with pytest.raises(StateError):
        restore_recovery_checkpoint(tmp_path / "restored", checkpoints=(base,))


def test_current_recovery_requires_hash_but_documented_legacy_full_works(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _seed_source(source)
    base = tmp_path / "base"
    create_recovery_checkpoint(base, source_root=source)
    recovery = _manifest(base)
    del recovery["backup_manifest_sha256"]
    (base / RECOVERY_CHECKPOINT_MANIFEST_NAME).write_text(json.dumps(recovery), encoding="utf-8")
    with pytest.raises(StateError, match="backup manifest hash"):
        restore_recovery_checkpoint(tmp_path / "refused", checkpoints=(base,))
    for key in ("kind", "sequence", "parent", "capture_started_at", "change_committed_at", "recovery_point_lag_seconds"):
        recovery.pop(key, None)
    assert set(recovery) == {
        "schema_version", "created_at", "source_root", "backup_manifest", "capture_scope",
        "excluded_ephemeral_paths", "exclusion_reasons", "program_watermarks", "databases", "recovery_invariants",
    }
    (base / RECOVERY_CHECKPOINT_MANIFEST_NAME).write_text(json.dumps(recovery), encoding="utf-8")
    restored = tmp_path / "legacy"
    restore_recovery_checkpoint(restored, checkpoints=(base,))
    assert (restored / "programs" / "acme" / "program.yaml").exists()


def test_parent_source_identity_checked_before_destination_creation(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _seed_source(source)
    base = tmp_path / "base"
    create_recovery_checkpoint(base, source_root=source)
    other = tmp_path / "other"
    _seed_source(other)
    with pytest.raises(StateError, match="source.*differ|source identity"):
        create_recovery_checkpoint(tmp_path / "target", source_root=other, parent_checkpoints=(base,))
    assert not (tmp_path / "target").exists()


@pytest.mark.parametrize("failure", [StateError, KeyboardInterrupt])
@pytest.mark.parametrize("restore", [False, True])
def test_publication_stages_sibling_and_handles_interruption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: type[BaseException], restore: bool,
) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    base = tmp_path / "base"
    create_recovery_checkpoint(base, source_root=source)
    target = tmp_path / "target"
    original = backup._write_atomic_json
    if restore:
        original_copy = backup.shutil.copy2

        def copy(src: Path, dst: Path) -> object:
            assert not target.exists() and dst.parent.is_relative_to(tmp_path)
            if src.name == "shared.yaml":
                raise failure("synthetic interruption")
            return original_copy(src, dst)

        monkeypatch.setattr(backup.shutil, "copy2", copy)
        with pytest.raises(failure, match="synthetic interruption"):
            restore_recovery_checkpoint(target, checkpoints=(base,))
    else:
        def write(path: Path, payload: dict) -> None:
            if path.name == RECOVERY_CHECKPOINT_MANIFEST_NAME:
                assert not target.exists()
                assert path.parent.parent.parent == target.parent
                assert path.parent != target
                raise failure("synthetic interruption")
            original(path, payload)

        monkeypatch.setattr(backup, "_write_atomic_json", write)
        with pytest.raises(failure, match="synthetic interruption"):
            create_recovery_checkpoint(target, source_root=source)
    assert not target.exists()
    assert not list(tmp_path.glob(".vertex-*"))


def test_initialize_missing_fact_database_in_next_incremental(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _seed_source(source)
    db = source / "vertex-db" / "acme" / "vertex.sqlite3"
    db.unlink()
    base, first = tmp_path / "base", tmp_path / "first"
    create_recovery_checkpoint(base, source_root=source)
    with _connection(db) as connection:
        connection.execute("CREATE TABLE facts(id INTEGER PRIMARY KEY)")
        connection.execute("INSERT INTO facts VALUES (5)")
    connection.close()
    create_recovery_checkpoint(first, source_root=source, parent_checkpoints=(base,))
    restored = tmp_path / "restored"
    restore_recovery_checkpoint(restored, checkpoints=(base, first))
    with _connection(restored / "vertex-db" / "acme" / "vertex.sqlite3") as connection:
        assert connection.execute("SELECT id FROM facts").fetchall() == [(5,)]


def test_restore_keeps_staging_writable_until_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    base = tmp_path / "base"
    create_recovery_checkpoint(base, source_root=source)
    readonly = base / "knowledge" / "shared.yaml"
    readonly.chmod(stat.S_IREAD)
    original = backup.shutil.copy2
    copied = []

    def copy(src: Path, dst: Path) -> object:
        result = original(src, dst)
        if src == readonly:
            copied.append(dst)
        if src.name == "program.yaml" and copied:
            assert copied[0].stat().st_mode & stat.S_IWRITE
        return result

    monkeypatch.setattr(backup.shutil, "copy2", copy)
    try:
        restored = tmp_path / "restored"
        restore_recovery_checkpoint(restored, checkpoints=(base,))
        assert copied
        assert (restored / "knowledge" / "shared.yaml").stat().st_mode & stat.S_IWRITE == 0
    finally:
        readonly.chmod(stat.S_IREAD | stat.S_IWRITE)


def test_main_synthetic_full_backup_format_restores_unchanged(tmp_path: Path) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    base = tmp_path / "base"
    backup.create_repository_backup(base, source_root=source)
    manifest = _backup(base)
    assert manifest["schema_version"] == "1.1"
    assert set(manifest) == {"schema_version", "created_at", "source_root", "included_roots", "declared_scope", "files"}
    assert not {"stored_files", "deleted_files"} & set(manifest)
    restored = tmp_path / "restored"
    backup.restore_repository_backup(base, restored)
    assert (restored / "knowledge" / "shared.yaml").read_bytes() == (source / "knowledge" / "shared.yaml").read_bytes()


def test_recovery_guard_errors_and_path_conflicts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    base = tmp_path / "base"
    create_recovery_checkpoint(base, source_root=source)
    for key, value in (("schema_version", "2.0"), ("backup_manifest_sha256", None)):
        recovery = _manifest(base)
        if value is None:
            del recovery[key]
        else:
            recovery[key] = value
        (base / RECOVERY_CHECKPOINT_MANIFEST_NAME).write_text(json.dumps(recovery), encoding="utf-8")
        with pytest.raises(StateError):
            restore_recovery_checkpoint(tmp_path / "bad", checkpoints=(base,))
    assert backup._stable_recovery_scope(None) is None
    assert backup._stable_recovery_scope({}) == {}
    with pytest.raises(StateError, match="collide by case"):
        backup._validate_recovery_paths(tmp_path, frozenset({"A", "a"}), physical=False)
    with pytest.raises(StateError, match="conflicts with a file"):
        backup._validate_recovery_paths(tmp_path, frozenset({"A", "A/b"}), physical=False)
    (tmp_path / "file").write_text("file", encoding="utf-8")
    with pytest.raises(StateError, match="ancestor is not a directory"):
        backup._validate_recovery_paths(tmp_path, frozenset({"file/child"}), physical=True)
    calls = []
    backup._writable_remove(lambda path: calls.append(path), str(tmp_path / "file"), None)
    assert calls == [str(tmp_path / "file")]
    monkeypatch.setattr(backup, "_RECOVERY_ATTEMPTS", 0)
    with pytest.raises(StateError, match="attempts exhausted"):
        create_recovery_checkpoint(tmp_path / "empty", source_root=source)


def test_recovery_path_validation_lists_each_directory_once_per_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core import backup

    folder = tmp_path / "many"
    folder.mkdir()
    paths = frozenset(f"many/{index:04}.txt" for index in range(3000))
    for relative in paths:
        (tmp_path / relative).touch()
    original = Path.iterdir
    original_lstat = Path.lstat
    listings: dict[Path, int] = {}
    metadata: dict[Path, int] = {}

    def iterdir(path: Path) -> Iterator[Path]:
        listings[path] = listings.get(path, 0) + 1
        return original(path)

    def lstat(path: Path) -> os.stat_result:
        metadata[path] = metadata.get(path, 0) + 1
        return original_lstat(path)

    monkeypatch.setattr(Path, "iterdir", iterdir)
    monkeypatch.setattr(Path, "lstat", lstat)
    backup._validate_recovery_paths(tmp_path, paths, physical=True)
    assert listings == {tmp_path: 1, folder: 1}
    assert metadata[tmp_path] == metadata[folder] == 1
    listings.clear()
    metadata.clear()
    backup._validate_recovery_paths(tmp_path, paths, physical=True)
    assert listings == {tmp_path: 1, folder: 1}
    assert metadata[tmp_path] == metadata[folder] == 1
    (folder / "0000.txt").rename(folder / "0000.TXT")
    with pytest.raises(StateError, match="case alias"):
        backup._validate_recovery_paths(tmp_path, paths, physical=True)
    metadata.clear()
    backup._validate_recovery_paths(tmp_path, frozenset({"many/missing/first", "many/missing/second"}), physical=True)
    assert metadata[folder / "missing"] == 1


def test_archive_materialized_parent_is_validated_once_per_operation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    parent = tmp_path / "parent.zip"
    create_recovery_checkpoint(parent, source_root=source, archive=True)
    original = backup._read_recovery_checkpoint
    calls: dict[str, int] = {}

    def read(path: Path) -> backup._RecoveryCheckpoint:
        calls[path.name] = calls.get(path.name, 0) + 1
        return original(path)

    monkeypatch.setattr(backup, "_read_recovery_checkpoint", read)
    _change(source, "2")
    incremental = tmp_path / "incremental.zip"
    create_recovery_checkpoint(incremental, source_root=source, parent_checkpoints=(parent,), archive=True)
    assert calls["0"] == 1
    assert calls["checkpoint"] == 1
    calls.clear()
    restore_recovery_checkpoint(tmp_path / "restored", checkpoints=(parent, incremental))
    assert calls == {"0": 1, "1": 1}


def test_external_folder_parent_remains_revalidated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    parent = tmp_path / "parent"
    create_recovery_checkpoint(parent, source_root=source)
    original = backup._read_recovery_checkpoint
    calls = 0

    def read(path: Path) -> backup._RecoveryCheckpoint:
        nonlocal calls
        if path == parent:
            calls += 1
        return original(path)

    monkeypatch.setattr(backup, "_read_recovery_checkpoint", read)
    _change(source, "2")
    create_recovery_checkpoint(tmp_path / "incremental", source_root=source, parent_checkpoints=(parent,))
    assert calls == 3


def test_recovery_database_observer_errors_and_source_inventory_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    db = source / "vertex-db" / "acme" / "vertex.sqlite3"

    class InvalidConnection:
        def execute(self, sql: str) -> InvalidConnection:
            return self

        def fetchone(self) -> None:
            return None

    with pytest.raises(StateError, match="generation is unreadable"):
        backup._DatabaseObservation(db, InvalidConnection()).value()
    with monkeypatch.context() as patch, pytest.raises(StateError, match="observation failed"):
        patch.setattr(backup.sqlite3, "connect", lambda *args, **kwargs: (_ for _ in ()).throw(sqlite3.Error("synthetic")))
        with backup._observe_recovery_databases(source, backup._capture_scope(source), frozenset()):
            pass
    original = backup._capture_file_inventory
    calls = 0

    def changed(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls % 2 == 0:
            return {}
        return original(*args, **kwargs)

    monkeypatch.setattr(backup, "_capture_file_inventory", changed)
    with pytest.raises(StateError, match="generation changed"):
        create_recovery_checkpoint(tmp_path / "target", source_root=source)


def test_incremental_missing_hash_and_restore_cleanup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    base, first = tmp_path / "base", tmp_path / "first"
    create_recovery_checkpoint(base, source_root=source)
    _change(source, "2")
    create_recovery_checkpoint(first, source_root=source, parent_checkpoints=(base,))
    recovery = _manifest(first)
    del recovery["backup_manifest_sha256"]
    (first / RECOVERY_CHECKPOINT_MANIFEST_NAME).write_text(json.dumps(recovery), encoding="utf-8")
    with pytest.raises(StateError, match="backup manifest hash"):
        restore_recovery_checkpoint(tmp_path / "refused", checkpoints=(base, first))
    original = backup._recovery_program_watermarks

    def failure(root: Path, *args):
        if root.name == "restore":
            (root / "temporary.txt").write_text("temporary", encoding="utf-8")
            raise StateError("synthetic cleanup")
        return original(root, *args)

    monkeypatch.setattr(backup, "_recovery_program_watermarks", failure)
    with pytest.raises(StateError, match="synthetic cleanup"):
        restore_recovery_checkpoint(tmp_path / "restored", checkpoints=(base,))


@pytest.mark.parametrize("incremental", [False, True])
def test_database_created_between_inventory_scans_retries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, incremental: bool) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    base = tmp_path / "base"
    if incremental:
        create_recovery_checkpoint(base, source_root=source)
    target = tmp_path / "target"
    original = backup._capture_source_files
    original_observe = backup._DatabaseObservation.value
    scans = 0
    observed = False

    def inventory(*args, **kwargs):
        nonlocal scans
        scans += 1
        result = original(*args, **kwargs)
        if scans == 1:
            new = source / "knowledge" / "late.sqlite3"
            with _connection(new) as connection:
                connection.execute("CREATE TABLE late(value TEXT)")
            connection.close()
        return result

    def observe(self):
        nonlocal observed
        if self.path.name == "late.sqlite3":
            observed = True
        return original_observe(self)

    monkeypatch.setattr(backup, "_capture_source_files", inventory)
    monkeypatch.setattr(backup._DatabaseObservation, "value", observe)
    create_recovery_checkpoint(target, source_root=source, parent_checkpoints=(base,) if incremental else ())
    assert observed
    assert (target / "knowledge" / "late.sqlite3").exists()
    assert "knowledge/late.sqlite3" in {entry["relative_path"] for entry in _backup(target)["files"]}


@pytest.mark.parametrize("operation", ["observer", "backup"])
def test_database_busy_errors_name_database_and_do_not_leak(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    database = source / "vertex-db" / "acme" / "vertex.sqlite3"
    if operation == "observer":
        original = backup._DatabaseObservation.value

        def busy(self):
            if self.path == database:
                raise sqlite3.OperationalError("database is locked")
            return original(self)

        monkeypatch.setattr(backup._DatabaseObservation, "value", busy)
    else:
        original_copy = backup._copy_checkpoint_file

        def copy(src, dst):
            if src == database:
                raise sqlite3.OperationalError("database is locked")
            return original_copy(src, dst)

        monkeypatch.setattr(backup, "_copy_checkpoint_file", copy)
    target = tmp_path / "target"
    with pytest.raises(StateError) as raised:
        create_recovery_checkpoint(target, source_root=source)
    assert str(database) in str(raised.value)
    assert "locked" in str(raised.value)
    assert not target.exists()


def test_online_backup_uses_progress_callback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core import checkpoint_store

    source = tmp_path / "source"
    _seed_source(source)
    database = source / "vertex-db" / "acme" / "vertex.sqlite3"
    destination = tmp_path / "copy.sqlite3"
    original = sqlite3.connect
    callbacks = []

    class Connection:
        def __init__(self, connection):
            self.connection = connection

        def backup(self, target, **kwargs):
            assert kwargs["progress"]
            callbacks.append(kwargs["sleep"])
            kwargs["progress"](sqlite3.SQLITE_BUSY, 1, 2)
            raise sqlite3.OperationalError("database is locked")

        def close(self):
            self.connection.close()

    def connect(path, *args, **kwargs):
        return Connection(original(path, *args, **kwargs))

    monkeypatch.setattr(checkpoint_store.sqlite3, "connect", connect)
    with pytest.raises(StateError, match="locked"):
        checkpoint_store._copy_sqlite(database, destination)
    assert callbacks == [0.05]


@pytest.mark.parametrize("outcome", ["done", "lock_timeout"])
def test_online_backup_only_bounds_consecutive_lock_waits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outcome: str) -> None:
    from types import SimpleNamespace

    from src.core import checkpoint_store

    source = tmp_path / "source"
    _seed_source(source)
    database = source / "vertex-db" / "acme" / "vertex.sqlite3"
    original = checkpoint_store.sqlite3.connect
    now = [0.0]

    class Connection:
        def __init__(self, connection):
            self.connection = connection

        def backup(self, target, **kwargs):
            progress = kwargs["progress"]
            progress(sqlite3.SQLITE_BUSY, 2, 3)
            now[0] = 1
            progress(sqlite3.SQLITE_OK, 2, 3)
            now[0] = 100
            progress(sqlite3.SQLITE_BUSY, 2, 3)
            now[0] = 101
            progress(sqlite3.SQLITE_LOCKED, 2, 3)
            if outcome == "done":
                now[0] = 200
                progress(sqlite3.SQLITE_DONE, 0, 3)
            else:
                now[0] = 102
                progress(sqlite3.SQLITE_BUSY, 2, 3)
            self.connection.backup(target.connection)

        def close(self):
            self.connection.close()

    def connect(path, *args, **kwargs):
        return Connection(original(path, *args, **kwargs))

    monkeypatch.setattr(checkpoint_store.sqlite3, "connect", connect)
    monkeypatch.setattr(checkpoint_store, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(checkpoint_store, "_SQLITE_BUSY_TIMEOUT_SECONDS", 2.0)
    if outcome == "done":
        checkpoint_store._copy_sqlite(database, tmp_path / "copy.sqlite3")
        assert (tmp_path / "copy.sqlite3").exists()
    else:
        with pytest.raises(StateError, match="locked"):
            checkpoint_store._copy_sqlite(database, tmp_path / "copy.sqlite3")


@pytest.mark.parametrize("incremental", [False, True])
def test_canonical_database_initialized_after_copy_retries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, incremental: bool) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    database = source / "vertex-db" / "acme" / "vertex.sqlite3"
    database.unlink()
    base = tmp_path / "base"
    if incremental:
        create_recovery_checkpoint(base, source_root=source)
    target = tmp_path / "target"
    original = backup._capture_file_inventory
    calls = 0

    def inventory(*args, **kwargs):
        nonlocal calls
        calls += 1
        result = original(*args, **kwargs)
        if calls == 2:
            with _connection(database) as connection:
                connection.execute("CREATE TABLE facts(id INTEGER PRIMARY KEY)")
                connection.execute("INSERT INTO facts VALUES (9)")
            connection.close()
        return result

    monkeypatch.setattr(backup, "_capture_file_inventory", inventory)
    create_recovery_checkpoint(target, source_root=source, parent_checkpoints=(base,) if incremental else ())
    assert calls == 4
    assert _backup(target)["declared_scope"]["fact_reality_stores"][0]["source_state"] == "present"
    restored = tmp_path / "restored"
    restore_recovery_checkpoint(restored, checkpoints=(base, target) if incremental else (target,))
    with _connection(restored / "vertex-db" / "acme" / "vertex.sqlite3") as connection:
        assert connection.execute("SELECT id FROM facts").fetchall() == [(9,)]


def test_program_membership_change_after_copy_is_a_scope_generation_change(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    target = tmp_path / "target"
    original = backup._capture_file_inventory
    calls = 0

    def inventory(*args, **kwargs):
        nonlocal calls
        calls += 1
        result = original(*args, **kwargs)
        if calls == 2:
            other = source / "programs" / "other"
            other.mkdir()
            (other / "program.yaml").write_text("id: other\n", encoding="utf-8")
        return result

    monkeypatch.setattr(backup, "_capture_file_inventory", inventory)
    monkeypatch.setattr(backup, "_RECOVERY_ATTEMPTS", 1)
    with pytest.raises(StateError, match="generation changed") as raised:
        create_recovery_checkpoint(target, source_root=source)
    assert "declared scope" in str(raised.value.__cause__)
    assert not target.exists()


@pytest.mark.parametrize("incremental", [False, True])
def test_journal_append_after_generation_checks_keeps_checked_watermark(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, incremental: bool) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    base = tmp_path / "base"
    if incremental:
        create_recovery_checkpoint(base, source_root=source)
        _change(source, "2")
    target = tmp_path / "target"
    journal = source / "programs" / "acme" / "journal" / "actions.jsonl"
    before = journal.read_bytes()
    original = backup.verify_repository_backup
    changed = False

    def verify(root):
        nonlocal changed
        if not changed and root.name == "checkpoint":
            changed = True
            with journal.open("a", encoding="utf-8") as handle:
                handle.write('{"sequence":99}\n')
        return original(root)

    monkeypatch.setattr(backup, "verify_repository_backup", verify)
    create_recovery_checkpoint(target, source_root=source, parent_checkpoints=(base,) if incremental else ())
    assert changed and journal.read_bytes() != before
    manifest = _manifest(target)
    watermark = next(item for item in manifest["program_watermarks"][0]["journal_tails"]
                      if item["relative_path"].endswith("actions.jsonl"))
    assert watermark["last_line_sha256"] == "sha256:" + hashlib.sha256(before.splitlines(keepends=True)[-1]).hexdigest()
    restored = tmp_path / "restored"
    restore_recovery_checkpoint(restored, checkpoints=(base, target) if incremental else (target,))
    assert (restored / "programs" / "acme" / "journal" / "actions.jsonl").read_bytes() == before


@pytest.mark.parametrize("restore", [False, True])
def test_empty_destination_stays_through_capture_and_is_recreated_after_rename_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, restore: bool,
) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    base = tmp_path / "base"
    create_recovery_checkpoint(base, source_root=source)
    target = tmp_path / "target"
    target.mkdir()
    def rename(src, dst):
        assert dst == target and not target.exists()
        raise OSError("synthetic rename failure")

    if restore:
        original_copy = backup.shutil.copy2

        def copy(src, dst):
            assert target.exists() and not any(target.iterdir())
            return original_copy(src, dst)

        monkeypatch.setattr(backup.shutil, "copy2", copy)
    else:
        original_write = backup._write_atomic_json

        def write(path, payload):
            if path.name == RECOVERY_CHECKPOINT_MANIFEST_NAME:
                assert target.exists() and not any(target.iterdir())
            return original_write(path, payload)

        monkeypatch.setattr(backup, "_write_atomic_json", write)
    monkeypatch.setattr(backup.os, "rename", rename)
    with pytest.raises(OSError, match="synthetic rename failure"):
        if restore:
            restore_recovery_checkpoint(target, checkpoints=(base,))
        else:
            create_recovery_checkpoint(target, source_root=source)
    assert target.is_dir() and not any(target.iterdir())


def test_file_folder_and_case_only_transitions_across_chain(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _seed_source(source)
    base, first, second, third = (tmp_path / name for name in ("base", "first", "second", "third"))
    node = source / "knowledge" / "node"
    node.write_text("file", encoding="utf-8")
    create_recovery_checkpoint(base, source_root=source)
    node.unlink()
    node.mkdir()
    (node / "child").write_text("child", encoding="utf-8")
    create_recovery_checkpoint(first, source_root=source, parent_checkpoints=(base,))
    (node / "child").unlink()
    node.rmdir()
    node.write_text("again", encoding="utf-8")
    old = source / "knowledge" / "Case.yaml"
    old.write_text("case", encoding="utf-8")
    create_recovery_checkpoint(second, source_root=source, parent_checkpoints=(base, first))
    old.rename(old.with_name("case.yaml"))
    create_recovery_checkpoint(third, source_root=source, parent_checkpoints=(base, first, second))
    for checkpoints, expected in (((base, first), "child"), ((base, first, second), "again"), ((base, first, second, third), "again")):
        restored = tmp_path / f"restore-{len(checkpoints)}"
        restore_recovery_checkpoint(restored, checkpoints=checkpoints)
        target = restored / "knowledge" / "node"
        assert target.is_file() if expected == "again" else target.is_dir()
        if expected == "child":
            assert (target / "child").read_text(encoding="utf-8") == expected
        else:
            assert target.read_text(encoding="utf-8") == expected
    assert (tmp_path / "restore-4" / "knowledge" / "case.yaml").read_text(encoding="utf-8") == "case"
    assert "case.yaml" in {entry.name for entry in (tmp_path / "restore-4" / "knowledge").iterdir()}
    assert "Case.yaml" not in {entry.name for entry in (tmp_path / "restore-4" / "knowledge").iterdir()}


@pytest.mark.parametrize("tag", [0x9000001A, 0x9000001B, 0x9000601A])
@pytest.mark.parametrize("restore", [False, True])
def test_synced_reparse_ancestors_are_allowed_but_links_are_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tag: int, restore: bool,
) -> None:
    from types import SimpleNamespace

    source = tmp_path / "source"
    _seed_source(source)
    base = tmp_path / "base"
    create_recovery_checkpoint(base, source_root=source)
    synced = tmp_path / "synced"
    synced.mkdir()
    original = Path.lstat

    def lstat(path):
        result = original(path)
        if path == synced:
            return SimpleNamespace(st_mode=result.st_mode, st_file_attributes=0x400, st_reparse_tag=tag)
        return result

    monkeypatch.setattr(Path, "lstat", lstat)
    target = synced / "target"
    if restore:
        restore_recovery_checkpoint(target, checkpoints=(base,))
    else:
        create_recovery_checkpoint(target, source_root=source)
    assert target.exists()


@pytest.mark.parametrize("tag", [0xA0000003, 0xA000000C, 0xA0000005])
def test_noncloud_reparse_ancestors_are_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tag: int) -> None:
    from types import SimpleNamespace

    source = tmp_path / "source"
    _seed_source(source)
    synced = tmp_path / "synced"
    synced.mkdir()
    original = Path.lstat

    def lstat(path):
        result = original(path)
        if path == synced:
            return SimpleNamespace(st_mode=result.st_mode, st_file_attributes=0x400, st_reparse_tag=tag)
        return result

    monkeypatch.setattr(Path, "lstat", lstat)
    with pytest.raises(StateError, match="reparse"):
        create_recovery_checkpoint(synced / "target", source_root=source)


def test_checkpoint_cli_reports_busy_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    database = source / "vertex-db" / "acme" / "vertex.sqlite3"
    original = backup._copy_checkpoint_file

    def copy(src, dst):
        if src == database:
            raise sqlite3.OperationalError("database is locked")
        return original(src, dst)

    monkeypatch.setattr(backup, "_copy_checkpoint_file", copy)
    assert checkpoint_repository.main(["--to", str(tmp_path / "target"), "--source-root", str(source)]) == 2
    output = capsys.readouterr()
    assert not output.out
    assert str(database) in output.err and "locked" in output.err
    assert "Traceback" not in output.err


@pytest.mark.parametrize("restore", [False, True])
@pytest.mark.parametrize("winerror", [5, 32, 33])
def test_publish_retries_transient_windows_handles(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, restore: bool, winerror: int) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    base = tmp_path / "base"
    create_recovery_checkpoint(base, source_root=source)
    target = tmp_path / "target"
    original = backup.os.rename
    sleeps = []

    def rename(src, dst):
        if dst == target and len(sleeps) < 2:
            raise PermissionError(winerror, "temporary sharing violation")
        return original(src, dst)

    def sleep(seconds):
        sleeps.append(seconds)
        if target.exists():
            assert target.is_dir() and not any(target.iterdir())

    monkeypatch.setattr(backup.os, "rename", rename)
    monkeypatch.setattr(backup, "_recovery_publish_sleep", sleep)
    target.mkdir()
    if restore:
        restore_recovery_checkpoint(target, checkpoints=(base,))
    else:
        create_recovery_checkpoint(target, source_root=source)
    assert target.exists() and sleeps[:2] == [0.1, 0.2]
    assert not list(tmp_path.glob(".vertex-*"))


@pytest.mark.parametrize("restore", [False, True])
@pytest.mark.parametrize("preexisting", [False, True])
def test_publish_timeout_keeps_verified_staging(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, restore: bool, preexisting: bool) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    base = tmp_path / "base"
    create_recovery_checkpoint(base, source_root=source)
    target = tmp_path / "target"
    if preexisting:
        target.mkdir()
    now = [0.0]
    original = backup.os.rename

    def rename(src, dst):
        if dst == target:
            error = OSError("temporary sharing violation")
            error.winerror = 5
            raise error
        return original(src, dst)

    def sleep(seconds):
        now[0] += seconds
        if preexisting:
            assert target.is_dir() and not any(target.iterdir())

    monkeypatch.setattr(backup, "_recovery_publish_clock", lambda: now[0])
    monkeypatch.setattr(backup, "_recovery_publish_sleep", sleep)
    monkeypatch.setattr(backup.os, "rename", rename)
    with pytest.raises(StateError, match="staging") as raised:
        if restore:
            restore_recovery_checkpoint(target, checkpoints=(base,))
        else:
            create_recovery_checkpoint(target, source_root=source)
    assert now[0] >= 60
    assert not target.exists() if not preexisting else target.is_dir() and not any(target.iterdir())
    stage = next(tmp_path.glob(".vertex-*/checkpoint" if not restore else ".vertex-*/restore"))
    assert str(stage) in str(raised.value)
    assert "temporary sharing violation" in str(raised.value)
    assert "winerror=5" in str(raised.value)
    assert (stage / BACKUP_MANIFEST_NAME).exists() if not restore else (stage / "knowledge" / "shared.yaml").exists()


def test_publish_nontransient_error_fails_at_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    target = tmp_path / "target"
    original = backup.os.rename
    attempts = []

    def rename(src, dst):
        if dst == target:
            attempts.append(dst)
            raise OSError(2, "synthetic nontransient failure")
        return original(src, dst)

    monkeypatch.setattr(backup.os, "rename", rename)
    with pytest.raises(OSError, match="nontransient"):
        create_recovery_checkpoint(target, source_root=source)
    assert attempts == [target]
    assert not list(tmp_path.glob(".vertex-*"))


def test_capture_and_restore_close_sqlite_handles(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _seed_source(source)
    base, restored = tmp_path / "base", tmp_path / "restored"
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)
        create_recovery_checkpoint(base, source_root=source)
        restore_recovery_checkpoint(restored, checkpoints=(base,))
        gc.collect()
    assert not [warning for warning in caught if issubclass(warning.category, ResourceWarning)]


def test_recovery_observer_uses_shared_read_only_opener_without_creating_wal_sidecars(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    database = source / "vertex-db" / "acme" / "vertex.sqlite3"
    with _connection(database) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
    wal = Path(f"{database}-wal")
    shm = Path(f"{database}-shm")
    assert not wal.exists() and not shm.exists()
    original = backup.open_program_db
    calls = []

    def opened(path, **kwargs):
        calls.append((path, kwargs))
        return original(path, **kwargs)

    monkeypatch.setattr(backup, "open_program_db", opened)
    with backup._observe_recovery_databases(source, backup._capture_scope(source), frozenset()) as observations:
        assert not wal.exists() and not shm.exists()
        assert all(kwargs["read_only"] for _, kwargs in calls)
        assert not observations.changed()
        assert any(path == database and kwargs["immutable"] for path, kwargs in calls)
        assert any(database == observation.path and observation.connection.execute("PRAGMA data_version").fetchone()[0] > 0
                   for observation in observations.databases)
    assert not wal.exists() and not shm.exists()


def test_recovery_observer_detects_wal_created_after_immutable_open(tmp_path: Path) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    database = source / "vertex-db" / "acme" / "vertex.sqlite3"
    with _connection(database) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
    with backup._observe_recovery_databases(source, backup._capture_scope(source), frozenset()) as observations:
        assert not observations.changed()
        with _connection(database) as writer:
            writer.execute("INSERT INTO facts VALUES (8)")
            writer.commit()
            assert observations.changed()


def test_cleanup_failure_does_not_replace_original(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core import backup

    original = backup.shutil.rmtree
    calls = []

    def cleanup(path, *args, **kwargs):
        calls.append(kwargs.get("onerror"))
        if "readonly" in str(path):
            original(path, *args, **kwargs)
            raise PermissionError("synthetic cleanup failure")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(backup.shutil, "rmtree", cleanup)
    with pytest.raises(StateError, match="original failure") as raised:
        with backup._recovery_staging(".vertex-readonly-", tmp_path):
            raise StateError("original failure")
    assert calls == [backup._writable_remove]
    assert isinstance(raised.value.__cause__, PermissionError)


def test_checkpoint_cli_prints_last_windows_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    target = tmp_path / "target"
    original = backup.os.rename
    now = [0.0]

    def rename(src, dst):
        if dst == target:
            error = OSError("synthetic last OS error")
            error.winerror = 33
            raise error
        return original(src, dst)

    def sleep(seconds):
        now[0] += seconds

    monkeypatch.setattr(backup.os, "rename", rename)
    monkeypatch.setattr(backup, "_recovery_publish_clock", lambda: now[0])
    monkeypatch.setattr(backup, "_recovery_publish_sleep", sleep)
    assert checkpoint_repository.main(["--to", str(target), "--source-root", str(source)]) == 2
    output = capsys.readouterr()
    assert "synthetic last OS error" in output.err
    assert "winerror=33" in output.err
    assert "Traceback" not in output.err


def _archive_sidecar(path: Path) -> Path:
    return path.with_name(path.name + ".sha256")


def _rewrite_archive(path: Path, replace: str, data: bytes) -> None:
    temporary = path.with_suffix(".tmp")
    with zipfile.ZipFile(path) as source, zipfile.ZipFile(temporary, "w") as target:
        for member in source.infolist():
            target.writestr(member, data if member.filename == replace else source.read(member))
    temporary.replace(path)


def test_archive_round_trip_office_bytes_and_sidecar(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = tmp_path / "source"
    _seed_source(source)
    office = {"report.docx": b"PK\x03\x04\x00\xffsynthetic-doc", "slides.pptx": b"PK\x03\x04\x00\xfeslides",
              "paper.pdf": b"%PDF-1.7\x00\xffsynthetic"}
    for name, data in office.items():
        (source / "knowledge" / name).write_bytes(data)
    archive = tmp_path / "archives" / "full.zip"
    assert checkpoint_repository.main(["--archive", "--to", str(archive), "--source-root", str(source)]) == 0
    output = json.loads(capsys.readouterr().out)
    sidecar = json.loads(_archive_sidecar(archive).read_text(encoding="utf-8"))
    assert sidecar["schema_version"] == "1.0"
    assert sidecar["size_bytes"] == archive.stat().st_size
    assert sidecar["sha256"] == "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest()
    assert output["sidecar_path"] == str(_archive_sidecar(archive))
    with zipfile.ZipFile(archive) as zipped:
        assert zipped.testzip() is None
        assert "backup_manifest.json" in zipped.namelist()
        assert all(member.extract_version >= 45 for member in zipped.infolist())
        for name, data in office.items():
            assert zipped.read("knowledge/" + name) == data
    restored = tmp_path / "restored"
    assert checkpoint_repository.main(["--restore", "--archive", "--to", str(restored), "--checkpoint", str(archive)]) == 0
    for name, data in office.items():
        assert (restored / "knowledge" / name).read_bytes() == data


def test_archive_chain_of_full_and_two_incrementals_and_folder_parents(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _seed_source(source)
    base, first, second = (tmp_path / f"{name}.zip" for name in ("base", "first", "second"))
    full = create_recovery_checkpoint(base, source_root=source, archive=True)
    _change(source, "2")
    delta = create_recovery_checkpoint(first, source_root=source, parent_checkpoints=(base,), archive=True)
    _change(source, "3")
    (source / "knowledge" / "shared.yaml").unlink()
    last = create_recovery_checkpoint(second, source_root=source, parent_checkpoints=(base, first), archive=True)
    assert delta.file_count < delta.effective_file_count
    assert last.checkpoint_sha256 != full.checkpoint_sha256
    restored = tmp_path / "restored"
    assert restore_recovery_checkpoint(restored, checkpoints=(base, first, second)).checkpoint_sha256 == last.checkpoint_sha256
    assert not (restored / "knowledge" / "shared.yaml").exists()
    assert (restored / "programs" / "acme" / "journal" / "actions.jsonl").read_text().splitlines()[-1] == '{"sequence":3}'
    folder = tmp_path / "folder"
    assert create_recovery_checkpoint(folder, source_root=source, parent_checkpoints=(base, first, second)).file_count == 0
    assert restore_recovery_checkpoint(tmp_path / "mixed", checkpoints=(base, first, second, folder)).file_count == last.effective_file_count


@pytest.mark.parametrize("damage", ["zip", "sidecar", "missing-sidecar", "member", "unsafe", "duplicate", "symlink", "extra"])
def test_archive_altered_or_unsafe_is_refused(tmp_path: Path, damage: str) -> None:
    source = tmp_path / "source"
    _seed_source(source)
    archive = tmp_path / "full.zip"
    create_recovery_checkpoint(archive, source_root=source, archive=True)
    sidecar = _archive_sidecar(archive)
    if damage == "zip":
        archive.write_bytes(archive.read_bytes() + b"corrupt")
    elif damage == "sidecar":
        metadata = json.loads(sidecar.read_text())
        metadata["size_bytes"] += 1
        sidecar.write_text(json.dumps(metadata))
    elif damage == "missing-sidecar":
        sidecar.unlink()
    elif damage == "member":
        _rewrite_archive(archive, "knowledge/shared.yaml", b"altered")
        metadata = json.loads(sidecar.read_text())
        metadata.update(size_bytes=archive.stat().st_size, sha256="sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest())
        sidecar.write_text(json.dumps(metadata))
    else:
        with (zipfile.ZipFile(archive, "a") as zipped,
              pytest.warns(UserWarning) if damage == "duplicate" else warnings.catch_warnings()):
            if damage == "symlink":
                info = zipfile.ZipInfo("knowledge/link")
                info.create_system = 3
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                zipped.writestr(info, b"../escape")
            else:
                name = {"duplicate": "knowledge/shared.yaml", "unsafe": "../escape", "extra": "knowledge/extra"}[damage]
                zipped.writestr(name, b"unsafe")
        metadata = json.loads(sidecar.read_text())
        metadata.update(size_bytes=archive.stat().st_size, sha256="sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest())
        sidecar.write_text(json.dumps(metadata))
    target = tmp_path / "restored"
    with pytest.raises(StateError):
        restore_recovery_checkpoint(target, checkpoints=(archive,))
    assert not target.exists()
    assert not (tmp_path / "escape").exists()


def test_archive_interrupted_publish_leaves_no_valid_pair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    archive = tmp_path / "archive.zip"
    sidecar = _archive_sidecar(archive)
    original = backup.os.rename if os.name == "nt" else backup.os.link

    def interrupted(src, dst):
        if dst == sidecar:
            raise KeyboardInterrupt
        return original(src, dst)

    monkeypatch.setattr(backup.os, "rename" if os.name == "nt" else "link", interrupted)
    with pytest.raises(KeyboardInterrupt):
        create_recovery_checkpoint(archive, source_root=source, archive=True)
    assert not archive.exists() and not sidecar.exists()
    assert not list(tmp_path.glob(".vertex-*"))


def test_archive_reordered_parent_and_existing_destination_refused(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _seed_source(source)
    base, first = tmp_path / "base.zip", tmp_path / "first.zip"
    create_recovery_checkpoint(base, source_root=source, archive=True)
    _change(source, "2")
    create_recovery_checkpoint(first, source_root=source, parent_checkpoints=(base,), archive=True)
    target = tmp_path / "second.zip"
    with pytest.raises(StateError, match="full checkpoint"):
        create_recovery_checkpoint(target, source_root=source, parent_checkpoints=(first, base), archive=True)
    with pytest.raises(StateError, match="full checkpoint"):
        restore_recovery_checkpoint(tmp_path / "restored", checkpoints=(first, base))
    assert not target.exists() and not _archive_sidecar(target).exists()
    before = base.read_bytes(), _archive_sidecar(base).read_bytes()
    with pytest.raises(StateError, match="new"):
        create_recovery_checkpoint(base, source_root=source, archive=True)
    assert (base.read_bytes(), _archive_sidecar(base).read_bytes()) == before


def _resign_archive(archive: Path) -> None:
    _archive_sidecar(archive).write_text(json.dumps({
        "schema_version": "1.0", "size_bytes": archive.stat().st_size,
        "sha256": "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest(),
    }))


@pytest.mark.parametrize("damage", ["missing", "nonobject", "schema", "stored", "binding", "badzip"])
def test_archive_manifest_and_container_failures_are_explicit(tmp_path: Path, damage: str) -> None:
    source = tmp_path / "source"
    _seed_source(source)
    archive = tmp_path / "full.zip"
    create_recovery_checkpoint(archive, source_root=source, archive=True)
    with zipfile.ZipFile(archive) as zipped:
        entries = {member.filename: zipped.read(member) for member in zipped.infolist()}
    if damage == "missing":
        del entries[BACKUP_MANIFEST_NAME]
    elif damage == "nonobject":
        entries[RECOVERY_CHECKPOINT_MANIFEST_NAME] = b"[]"
    elif damage == "schema":
        recovery = json.loads(entries[RECOVERY_CHECKPOINT_MANIFEST_NAME])
        recovery["schema_version"] = "9.0"
        entries[RECOVERY_CHECKPOINT_MANIFEST_NAME] = json.dumps(recovery).encode()
    elif damage == "stored":
        backup = json.loads(entries[BACKUP_MANIFEST_NAME])
        backup.update(stored_files=["knowledge/missing"], deleted_files=[])
        entries[BACKUP_MANIFEST_NAME] = json.dumps(backup).encode()
        entries["knowledge/missing"] = b"extra"
    elif damage == "binding":
        recovery = json.loads(entries[RECOVERY_CHECKPOINT_MANIFEST_NAME])
        recovery["backup_manifest_sha256"] = "sha256:wrong"
        entries[RECOVERY_CHECKPOINT_MANIFEST_NAME] = json.dumps(recovery).encode()
    if damage != "badzip":
        with zipfile.ZipFile(archive, "w") as zipped:
            for name, data in entries.items():
                zipped.writestr(name, data)
    else:
        archive.write_bytes(b"not a zip")
    _resign_archive(archive)
    with pytest.raises(StateError):
        restore_recovery_checkpoint(tmp_path / "restored", checkpoints=(archive,))
    assert not (tmp_path / "restored").exists()


def test_archive_safe_directory_members_and_verified_staging(tmp_path: Path) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    archive = tmp_path / "full.zip"
    create_recovery_checkpoint(archive, source_root=source, archive=True)
    with zipfile.ZipFile(archive, "a") as zipped:
        info = zipfile.ZipInfo("knowledge/")
        info.create_system = 3
        info.external_attr = (stat.S_IFDIR | 0o755) << 16
        zipped.writestr(info, b"")
    _resign_archive(archive)
    restore_recovery_checkpoint(tmp_path / "restored", checkpoints=(archive,))
    folder = tmp_path / "folder"
    create_recovery_checkpoint(folder, source_root=source)
    (folder / "knowledge" / "shared.yaml").write_bytes(b"different")
    with zipfile.ZipFile(archive) as zipped, pytest.raises(StateError, match="differs"):
        backup._verify_archive_payload(zipped, expected=folder)
    with zipfile.ZipFile(archive) as zipped, pytest.raises(StateError, match="unsafe member"):
        zipped.infolist()[0].flag_bits |= 1
        backup._archive_members(zipped)
    with pytest.raises(StateError, match="not a file"):
        backup._check_archive_sidecar(tmp_path / "missing.zip")
    with pytest.raises(StateError, match="outside"):
        create_recovery_checkpoint(source / "nested.zip", source_root=source, archive=True)


def test_archive_creation_and_rollback_errors_are_explicit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    archive = tmp_path / "full.zip"
    original_rename = backup.os.rename if os.name == "nt" else backup.os.link

    def rename(src, dst):
        if dst == _archive_sidecar(archive):
            raise StateError("synthetic sidecar failure")
        return original_rename(src, dst)

    original_unlink = Path.unlink

    def unlink(path, *args, **kwargs):
        if path == archive:
            raise OSError("synthetic cleanup failure")
        return original_unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(backup.os, "rename" if os.name == "nt" else "link", rename)
        patch.setattr(Path, "unlink", unlink)
        with pytest.raises(StateError, match="sidecar failure") as caught:
            create_recovery_checkpoint(archive, source_root=source, archive=True)
        assert "cleanup failure" in str(caught.value.__cause__)
    assert archive.exists()
    archive.unlink()
    with monkeypatch.context() as patch:
        patch.setattr(backup, "_verify_archive_payload", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("synthetic verification failure")))
        with pytest.raises(StateError, match="creation failed"):
            create_recovery_checkpoint(archive, source_root=source, archive=True)
    assert not archive.exists() and not _archive_sidecar(archive).exists()


@pytest.mark.parametrize("competing", ["archive", "sidecar"])
def test_archive_publication_never_deletes_another_writers_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, competing: str,
) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    archive = tmp_path / "full.zip"
    sidecar = _archive_sidecar(archive)
    target = archive if competing == "archive" else sidecar
    original = backup.os.rename if os.name == "nt" else backup.os.link

    def race(src, dst):
        if dst == target:
            dst.write_bytes(b"another writer's file")
        return original(src, dst)

    monkeypatch.setattr(backup.os, "rename" if os.name == "nt" else "link", race)
    with pytest.raises(StateError, match="creation failed"):
        create_recovery_checkpoint(archive, source_root=source, archive=True)
    assert target.read_bytes() == b"another writer's file"
    if competing == "archive":
        assert not sidecar.exists()
    else:
        assert not archive.exists()


def test_archive_posix_publication_is_no_replace_and_never_falls_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core import backup

    stage = tmp_path / "stage"
    target = tmp_path / "target"
    stage.write_bytes(b"ours")
    target.write_bytes(b"theirs")
    with pytest.raises(FileExistsError):
        backup._publish_recovery_archive_file(stage, target, windows=False)
    assert stage.read_bytes() == b"ours" and target.read_bytes() == b"theirs"
    target.unlink()
    backup._publish_recovery_archive_file(stage, target, windows=False)
    assert not stage.exists() and target.read_bytes() == b"ours"
    stage.write_bytes(b"ours")
    target.unlink()
    original = backup.os.link

    def unsupported(src, dst):
        raise OSError("synthetic hard-link unsupported")

    def forbidden(*args, **kwargs):
        pytest.fail("replacing rename must not be used on POSIX")

    monkeypatch.setattr(backup.os, "link", unsupported)
    monkeypatch.setattr(backup.os, "rename", forbidden)
    with pytest.raises(StateError, match="hard.link"):
        backup._publish_recovery_archive_file(stage, target, windows=False)
    assert stage.read_bytes() == b"ours" and not target.exists()
    monkeypatch.setattr(backup.os, "link", original)


def test_archive_posix_interruption_between_link_and_unlink_rolls_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core import backup

    source = tmp_path / "source"
    _seed_source(source)
    archive = tmp_path / "full.zip"
    sidecar = _archive_sidecar(archive)
    original_publish = backup._publish_recovery_archive_file
    original_unlink = Path.unlink
    interrupted_once = False

    def posix(stage, target):
        return original_publish(stage, target, windows=False)

    def interrupted(path, *args, **kwargs):
        nonlocal interrupted_once
        if path.name == "archive.zip.sha256" and not interrupted_once:
            interrupted_once = True
            raise KeyboardInterrupt
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(backup, "_publish_recovery_archive_file", posix)
    monkeypatch.setattr(Path, "unlink", interrupted)
    with pytest.raises(KeyboardInterrupt):
        create_recovery_checkpoint(archive, source_root=source, archive=True)
    assert not archive.exists() and not sidecar.exists()
