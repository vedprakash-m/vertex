from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.core.backup import (
    RECOVERY_CHECKPOINT_MANIFEST_NAME,
    create_recovery_checkpoint,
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
    with sqlite3.connect(program_root / "runtime" / "channel_registry.sqlite3") as connection:
        connection.execute("PRAGMA user_version=4")
        connection.execute("CREATE TABLE channels(name TEXT)")
        connection.execute("INSERT INTO channels VALUES ('weekly')")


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
    with sqlite3.connect(fact_db) as connection:
        connection.execute("PRAGMA user_version=7")
        connection.execute("CREATE TABLE facts(id INTEGER PRIMARY KEY)")
        connection.execute("INSERT INTO facts VALUES (1)")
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

    with sqlite3.connect(fact_db) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("CREATE TABLE live_wal(value TEXT)")
        connection.execute("INSERT INTO live_wal VALUES ('committed')")
        connection.commit()

        create_recovery_checkpoint(destination, source_root=source_root)

    with sqlite3.connect(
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
