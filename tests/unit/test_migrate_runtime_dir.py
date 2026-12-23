"""Tests for ``scripts/migrate_runtime_dir.py`` (specs/declutter.md §6 Phase 1-C).

The migration script is exercised through its ``main()`` entrypoint against a
temporary ``programs_root``. These tests cover the read-only ``--verify`` path,
the dry-run vs ``--execute`` distinction, the root manifest round-trip
(SHA-256 + mtime + first/last_migrated_at), SQLite WAL sidecar co-movement
(R-2), rollback guards (R-13: age + mtime/hash), legacy cleanup (R-15), and
idempotency. No live program data is touched.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import scripts.migrate_runtime_dir as mrd  # noqa: E402
from src.core.channel_registry_store import ChannelRegistryStore  # noqa: E402
from src.core.program_paths import RUNTIME_ARTIFACTS, get_runtime_dir  # noqa: E402

MANIFEST = mrd.MANIFEST_FILENAME


def _run(argv: list[str], programs_root: Path, capsys) -> tuple[int, str]:
    rc = mrd.main([*argv, "--programs-root", str(programs_root)])
    captured = capsys.readouterr()
    return rc, captured.out + captured.err


def _seed_program(programs_root: Path, pid: str = "demo") -> Path:
    program_dir = programs_root / pid
    program_dir.mkdir(parents=True, exist_ok=True)
    (program_dir / "program.yaml").write_text("schema_version: '3.0'\n", encoding="utf-8")
    return program_dir


def _seed_wal_db(db_path: Path) -> None:
    """Create a WAL-mode SQLite db with a checkpointable page in the -wal file."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    conn.execute("INSERT INTO t(v) VALUES('row')")
    conn.commit()
    # Leave the connection open briefly so a -wal sidecar may exist; closing
    # normally may checkpoint it away. We do NOT explicitly checkpoint here —
    # the script is responsible for checkpointing before moving.
    conn.close()


def _seed_channel_db(
    db_path: Path,
    *,
    intent: tuple[object, ...] | None = None,
) -> None:
    ChannelRegistryStore(db_path, "demo")
    if intent is None:
        return
    connection = sqlite3.connect(db_path)
    try:
        connection.execute(
            """
            INSERT INTO source_intents(
                intent_id, program_id, workstream_id, ref_kind, display_name,
                normalized_name, status, created_at, updated_at, updated_by,
                decision_version
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            intent,
        )
        connection.commit()
    finally:
        connection.close()


def _row_sha256(row: tuple[object, ...]) -> str:
    return hashlib.sha256(
        json.dumps(list(row), separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _write_disposition_packet(
    directory: Path,
    legacy: Path,
    canonical: Path,
    *,
    rows: list[dict],
    summary: dict[str, int] | None = None,
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    dispositions = directory / "reconciliation-dispositions.json"
    dispositions.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "program_id": "demo",
                "captured_at_utc": "2026-12-12T02:53:51.645396+00:00",
                "decision": "RECOMMEND_OBSOLETE_ALL_NON_EXACT_LEGACY_ROWS",
                "requires_owner_approval": True,
                "summary": summary
                or {
                    "legacy_rows": len(rows) + 1,
                    "exact_preserved": 1,
                    "non_exact_dispositions": len(rows),
                    "rows_to_insert_via_store_api": sum(
                        row["kind"] == "preserve" for row in rows
                    ),
                    "rows_marked_obsolete": sum(
                        row["kind"] == "obsolete" for row in rows
                    ),
                },
                "rows": rows,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    (directory / "capture-manifest.json").write_text(
        json.dumps(
            {
                "captured_at_utc": "2026-12-12T02:53:51.645396+00:00",
                "files": {
                    "legacy_channel_registry.sqlite3": {
                        "sha256": mrd._sha256_file(legacy),
                    },
                    "canonical_channel_registry.sqlite3": {
                        "sha256": mrd._sha256_file(canonical),
                    },
                },
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return dispositions


def test_verify_reports_legacy_at_root_and_is_readonly(tmp_path, capsys) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    (program_dir / "gather_state.json").write_text("{}", encoding="utf-8")

    rc, out = _run(["--verify"], programs_root, capsys)

    assert rc == 0
    assert "legacy-at-root" in out
    assert "gather_state.json" in out
    # verify moved nothing.
    assert (program_dir / "gather_state.json").exists()
    assert not (program_dir / "runtime").exists()


def test_dry_run_shows_moves_without_writing(tmp_path, capsys) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    (program_dir / "gather_state.json").write_text("{}", encoding="utf-8")

    rc, out = _run(["--program", "demo"], programs_root, capsys)

    assert rc == 0
    assert "DRY-RUN" in out
    assert "would create" in out
    # dry-run moved nothing.
    assert (program_dir / "gather_state.json").exists()
    assert not (program_dir / "runtime").exists()
    assert not (program_dir / MANIFEST).exists()


def test_dry_run_refuses_non_sqlite_overwrites_like_execute(tmp_path, capsys) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    legacy = program_dir / "gather_state.json"
    canonical = get_runtime_dir("demo", programs_root=programs_root) / legacy.name
    canonical.parent.mkdir(parents=True)
    legacy.write_text('{"legacy":true}', encoding="utf-8")
    canonical.write_text('{"canonical":true}', encoding="utf-8")

    for flags in ([], ["--execute"]):
        rc, output = _run(["--program", "demo", *flags], programs_root, capsys)
        assert rc == 1
        assert "ABORT runtime/gather_state.json already exists (refusing overwrite)" in output
        assert "would create" not in output
        assert legacy.read_text(encoding="utf-8") == '{"legacy":true}'
        assert canonical.read_text(encoding="utf-8") == '{"canonical":true}'
    assert not (program_dir / MANIFEST).exists()


def test_bare_rollback_is_read_only_but_explicit_execute_moves(tmp_path, capsys) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    legacy = program_dir / "gather_state.json"
    legacy.write_text('{"original":true}', encoding="utf-8")
    assert _run(["--program", "demo", "--execute"], programs_root, capsys)[0] == 0
    canonical = get_runtime_dir("demo", programs_root=programs_root) / legacy.name
    manifest = program_dir / MANIFEST
    before = manifest.read_bytes()

    for flags in ([], ["--dry-run"], ["--dry-run", "--execute"]):
        rc, output = _run(["--rollback", "--program", "demo", *flags], programs_root, capsys)
        assert rc == 0
        assert "dry-run" in output
        assert canonical.exists()
        assert not legacy.exists()
        assert manifest.read_bytes() == before

    rc, output = _run(["--rollback", "--program", "demo", "--execute"], programs_root, capsys)
    assert rc == 0
    assert "rolled back" in output
    assert legacy.exists()
    assert not canonical.exists()


def test_execute_moves_files_and_writes_root_manifest(tmp_path, capsys) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    (program_dir / "gather_state.json").write_text('{"k":1}', encoding="utf-8")
    (program_dir / "run_telemetry.jsonl").write_text('{"x":1}\n', encoding="utf-8")

    rc, out = _run(["--program", "demo", "--execute"], programs_root, capsys)

    assert rc == 0
    assert "EXECUTE" in out
    runtime_dir = get_runtime_dir("demo", programs_root=programs_root)
    assert (runtime_dir / "gather_state.json").exists()
    assert (runtime_dir / "run_telemetry.jsonl").exists()
    assert not (program_dir / "gather_state.json").exists()
    # Manifest at ROOT (survives a runtime/ purge) — R-11.
    manifest_path = program_dir / MANIFEST
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["schema_version"] == mrd.MANIFEST_SCHEMA_VERSION
    assert manifest["program_id"] == "demo"
    assert "first_migrated_at" in manifest and "last_migrated_at" in manifest
    assert "gather_state" in manifest["files"]
    rec = manifest["files"]["gather_state"]
    assert rec["legacy_before_move"]["sha256"] == rec["canonical_after_move"]["sha256"]


def test_execute_moves_sqlite_with_sidecars(tmp_path, capsys) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    db_path = program_dir / "channel_registry.sqlite3"
    _seed_wal_db(db_path)

    rc, out = _run(["--program", "demo", "--execute"], programs_root, capsys)

    assert rc == 0, out
    runtime_dir = get_runtime_dir("demo", programs_root=programs_root)
    assert (runtime_dir / "channel_registry.sqlite3").exists()
    # Whatever sidecars existed at root must NOT remain at root after move.
    assert not (program_dir / "channel_registry.sqlite3-wal").exists()
    # The moved DB must still be openable and contain the row (no WAL data loss).
    conn = sqlite3.connect(str(runtime_dir / "channel_registry.sqlite3"))
    rows = conn.execute("SELECT v FROM t").fetchall()
    conn.close()
    assert rows == [("row",)]


def test_channel_registry_dry_run_accepts_approved_obsolete_conflict(
    tmp_path,
    capsys,
) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    legacy = program_dir / "channel_registry.sqlite3"
    canonical = get_runtime_dir("demo", programs_root=programs_root) / legacy.name
    legacy_row = (
        "intent-1", "demo", "workstream-1", "email_thread", "Old intent",
        "old intent", "superseded", "2026-01-01T00:00:00+00:00",
        "2026-01-02T00:00:00+00:00", "migration", 1,
    )
    canonical_row = (
        "intent-1", "demo", "workstream-1", "email_thread", "Current intent",
        "current intent", "active", "2026-02-01T00:00:00+00:00",
        "2026-02-02T00:00:00+00:00", "operator", 2,
    )
    _seed_channel_db(legacy, intent=legacy_row)
    _seed_channel_db(canonical, intent=canonical_row)
    dispositions = _write_disposition_packet(
        tmp_path / "packet",
        legacy,
        canonical,
        rows=[
            {
                "table": "source_intents",
                "primary_key": {"intent_id": "intent-1"},
                "kind": "obsolete",
                "reason": "CANONICAL_NEWER",
                "evidence": {},
                "legacy_row_sha256": _row_sha256(legacy_row),
                "canonical_row_sha256": _row_sha256(canonical_row),
            }
        ],
    )
    canonical_before = canonical.read_bytes()

    rc, out = _run(
        ["--program", "demo", "--registry-dispositions", str(dispositions)],
        programs_root,
        capsys,
    )

    assert rc == 0, out
    assert "obsolete=1" in out
    assert "preserve=0" in out
    assert canonical.read_bytes() == canonical_before
    assert not (program_dir / MANIFEST).exists()


def test_channel_registry_preserve_runs_through_owner_store(
    tmp_path,
    capsys,
) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    legacy = program_dir / "channel_registry.sqlite3"
    canonical = get_runtime_dir("demo", programs_root=programs_root) / legacy.name
    legacy_row = (
        "intent-1", "demo", "workstream-1", "email_thread", "Keep intent",
        "keep intent", "active", "2026-01-01T00:00:00+00:00",
        "2026-01-02T00:00:00+00:00", "operator", 0,
    )
    _seed_channel_db(legacy, intent=legacy_row)
    _seed_channel_db(canonical)
    dispositions = _write_disposition_packet(
        tmp_path / "packet",
        legacy,
        canonical,
        rows=[
            {
                "table": "source_intents",
                "primary_key": {"intent_id": "intent-1"},
                "kind": "preserve",
                "reason": "REQUIRED_CURRENT_INTENT",
                "evidence": {},
                "legacy_row_sha256": _row_sha256(legacy_row),
                "canonical_row_sha256": None,
            }
        ],
    )

    rc, dry_run = _run(
        ["--program", "demo", "--registry-dispositions", str(dispositions)],
        programs_root,
        capsys,
    )
    assert rc == 0, dry_run
    connection = sqlite3.connect(canonical)
    try:
        assert connection.execute(
            "SELECT COUNT(*) FROM source_intents"
        ).fetchone() == (0,)
    finally:
        connection.close()

    rc, out = _run(
        [
            "--program", "demo", "--registry-dispositions", str(dispositions),
            "--execute",
        ],
        programs_root,
        capsys,
    )

    assert rc == 0, out
    connection = sqlite3.connect(canonical)
    try:
        preserved = connection.execute(
            "SELECT * FROM source_intents WHERE intent_id='intent-1'"
        ).fetchone()
    finally:
        connection.close()
    assert preserved == legacy_row
    manifest = json.loads((program_dir / MANIFEST).read_text(encoding="utf-8"))
    record = manifest["files"]["channel_registry"]["registry_dispositions"]
    assert record["sha256"] == mrd._sha256_file(dispositions)
    assert record["preserve"] == 1
    assert legacy.exists()

    rc, rollback = _run(
        ["--rollback", "--program", "demo", "--execute", "--force"],
        programs_root,
        capsys,
    )
    assert rc == 0, rollback
    connection = sqlite3.connect(canonical)
    try:
        assert connection.execute(
            "SELECT COUNT(*) FROM source_intents"
        ).fetchone() == (0,)
    finally:
        connection.close()


def test_channel_registry_preserves_discovery_rows_in_dependency_order(
    tmp_path,
    capsys,
) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    legacy = program_dir / "channel_registry.sqlite3"
    canonical = get_runtime_dir("demo", programs_root=programs_root) / legacy.name
    intent = (
        "intent-1", "demo", "workstream-1", "email_thread", "Keep intent",
        "keep intent", "active", "2026-01-01T00:00:00+00:00",
        "2026-01-02T00:00:00+00:00", "operator", 0,
    )
    candidate = (
        "candidate-1", "demo", "email", "default", "thread-1", "email_thread",
        "Keep candidate", 0.9, "workiq", "pending", "{}",
        "2026-01-01T00:00:00+00:00", "2026-01-02T00:00:00+00:00",
        None, None, None, None, 0,
    )
    match = ("candidate-1", "intent-1", 0.95)
    attempt = (
        "attempt-1", "demo", "intent-1", "workstream-1", "email", "default",
        "email_thread", "workiq", "query", "config", None, "candidates_found",
        None, 1, 10, "2026-01-02T00:00:00+00:00", None,
    )
    _seed_channel_db(legacy, intent=intent)
    _seed_channel_db(canonical)
    connection = sqlite3.connect(legacy)
    try:
        connection.execute(
            "INSERT INTO source_candidates VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            candidate,
        )
        connection.execute(
            "INSERT INTO candidate_intent_matches VALUES (?, ?, ?)",
            match,
        )
        connection.execute(
            "INSERT INTO discovery_attempts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            attempt,
        )
        connection.commit()
    finally:
        connection.close()
    rows = [
        {
            "table": table,
            "primary_key": primary_key,
            "kind": "preserve",
            "reason": "REQUIRED_DISCOVERY_ROW",
            "evidence": (
                {"pii_prescrubbed": True}
                if table == "source_candidates"
                else {}
            ),
            "legacy_row_sha256": _row_sha256(row),
            "canonical_row_sha256": None,
        }
        for table, primary_key, row in (
            (
                "candidate_intent_matches",
                {"candidate_id": "candidate-1", "intent_id": "intent-1"},
                match,
            ),
            ("discovery_attempts", {"attempt_id": "attempt-1"}, attempt),
            ("source_candidates", {"candidate_id": "candidate-1"}, candidate),
            ("source_intents", {"intent_id": "intent-1"}, intent),
        )
    ]
    dispositions = _write_disposition_packet(
        tmp_path / "packet",
        legacy,
        canonical,
        rows=rows,
    )

    rc, out = _run(
        [
            "--program", "demo", "--registry-dispositions", str(dispositions),
            "--execute",
        ],
        programs_root,
        capsys,
    )

    assert rc == 0, out
    connection = sqlite3.connect(canonical)
    try:
        assert connection.execute(
            "SELECT * FROM candidate_intent_matches"
        ).fetchone() == match
        assert connection.execute(
            "SELECT * FROM discovery_attempts"
        ).fetchone() == attempt
        assert connection.execute(
            "SELECT * FROM source_candidates"
        ).fetchone() == candidate
        assert connection.execute(
            "SELECT * FROM source_intents"
        ).fetchone() == intent
    finally:
        connection.close()


def test_channel_registry_cleanup_reuses_manifest_after_canonical_write(
    tmp_path,
    capsys,
) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    legacy = program_dir / "channel_registry.sqlite3"
    canonical = get_runtime_dir("demo", programs_root=programs_root) / legacy.name
    legacy_row = (
        "intent-1", "demo", "workstream-1", "email_thread", "Old intent",
        "old intent", "superseded", "2026-01-01T00:00:00+00:00",
        "2026-01-02T00:00:00+00:00", "migration", 1,
    )
    canonical_row = (
        "intent-1", "demo", "workstream-1", "email_thread", "Current intent",
        "current intent", "active", "2026-02-01T00:00:00+00:00",
        "2026-02-02T00:00:00+00:00", "operator", 2,
    )
    _seed_channel_db(legacy, intent=legacy_row)
    _seed_channel_db(canonical, intent=canonical_row)
    dispositions = _write_disposition_packet(
        tmp_path / "packet",
        legacy,
        canonical,
        rows=[
            {
                "table": "source_intents",
                "primary_key": {"intent_id": "intent-1"},
                "kind": "obsolete",
                "reason": "CANONICAL_NEWER",
                "evidence": {},
                "legacy_row_sha256": _row_sha256(legacy_row),
                "canonical_row_sha256": _row_sha256(canonical_row),
            }
        ],
    )
    rc, migration = _run(
        [
            "--program", "demo", "--registry-dispositions", str(dispositions),
            "--execute",
        ],
        programs_root,
        capsys,
    )
    assert rc == 0, migration
    connection = sqlite3.connect(canonical)
    try:
        connection.execute(
            "UPDATE source_intents SET updated_at = ? WHERE intent_id = ?",
            ("2026-03-01T00:00:00+00:00", "intent-1"),
        )
        connection.commit()
    finally:
        connection.close()

    rc, cleanup = _run(
        ["--cleanup-legacy", "--program", "demo", "--execute"],
        programs_root,
        capsys,
    )

    assert rc == 0, cleanup
    assert not legacy.exists()
    manifest = json.loads((program_dir / MANIFEST).read_text(encoding="utf-8"))
    recorded = manifest["files"]["channel_registry"]
    assert recorded["registry_dispositions_cleanup"]["sha256"] == mrd._sha256_file(
        dispositions
    )


def test_channel_registry_cleanup_refuses_changed_preserved_row(
    tmp_path,
    capsys,
) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    legacy = program_dir / "channel_registry.sqlite3"
    canonical = get_runtime_dir("demo", programs_root=programs_root) / legacy.name
    legacy_row = (
        "intent-1", "demo", "workstream-1", "email_thread", "Keep intent",
        "keep intent", "active", "2026-01-01T00:00:00+00:00",
        "2026-01-02T00:00:00+00:00", "operator", 0,
    )
    _seed_channel_db(legacy, intent=legacy_row)
    _seed_channel_db(canonical)
    dispositions = _write_disposition_packet(
        tmp_path / "packet",
        legacy,
        canonical,
        rows=[
            {
                "table": "source_intents",
                "primary_key": {"intent_id": "intent-1"},
                "kind": "preserve",
                "reason": "REQUIRED_CURRENT_INTENT",
                "evidence": {},
                "legacy_row_sha256": _row_sha256(legacy_row),
                "canonical_row_sha256": None,
            }
        ],
    )
    rc, migration = _run(
        [
            "--program", "demo", "--registry-dispositions", str(dispositions),
            "--execute",
        ],
        programs_root,
        capsys,
    )
    assert rc == 0, migration
    connection = sqlite3.connect(canonical)
    try:
        connection.execute(
            "UPDATE source_intents SET updated_at = ? WHERE intent_id = ?",
            ("2026-03-01T00:00:00+00:00", "intent-1"),
        )
        connection.commit()
    finally:
        connection.close()

    rc, cleanup = _run(
        ["--cleanup-legacy", "--program", "demo", "--execute"],
        programs_root,
        capsys,
    )

    assert rc == 1
    assert "preserved canonical row changed" in cleanup
    assert legacy.exists()


@pytest.mark.parametrize(
    "mutation",
    ["missing", "stale_file", "changed_row", "changed_canonical_row"],
)
def test_channel_registry_dispositions_fail_closed(
    tmp_path,
    capsys,
    mutation: str,
) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    legacy = program_dir / "channel_registry.sqlite3"
    canonical = get_runtime_dir("demo", programs_root=programs_root) / legacy.name
    legacy_row = (
        "intent-1", "demo", "workstream-1", "email_thread", "Old intent",
        "old intent", "superseded", "2026-01-01T00:00:00+00:00",
        "2026-01-02T00:00:00+00:00", "migration", 1,
    )
    canonical_row = (
        "intent-1", "demo", "workstream-1", "email_thread", "Current intent",
        "current intent", "active", "2026-02-01T00:00:00+00:00",
        "2026-02-02T00:00:00+00:00", "operator", 2,
    )
    _seed_channel_db(legacy, intent=legacy_row)
    _seed_channel_db(canonical, intent=canonical_row)
    rows = [
        {
            "table": "source_intents",
            "primary_key": {"intent_id": "intent-1"},
            "kind": "obsolete",
            "reason": "CANONICAL_NEWER",
            "evidence": {},
            "legacy_row_sha256": _row_sha256(legacy_row),
            "canonical_row_sha256": _row_sha256(canonical_row),
        }
    ]
    if mutation == "missing":
        rows = []
    dispositions = _write_disposition_packet(
        tmp_path / "packet",
        legacy,
        canonical,
        rows=rows,
        summary={
            "legacy_rows": 2,
            "exact_preserved": 1,
            "non_exact_dispositions": len(rows),
            "rows_to_insert_via_store_api": 0,
            "rows_marked_obsolete": len(rows),
        },
    )
    if mutation == "stale_file":
        (tmp_path / "packet" / "capture-manifest.json").unlink()
        (tmp_path / "packet" / "capture-manifest.json").write_text(
            json.dumps(
                {
                    "files": {
                        "legacy_channel_registry.sqlite3": {"sha256": "0" * 64},
                        "canonical_channel_registry.sqlite3": {
                            "sha256": mrd._sha256_file(canonical)
                        },
                    }
                }
            ),
            encoding="utf-8",
        )
    elif mutation == "changed_row":
        payload = json.loads(dispositions.read_text(encoding="utf-8"))
        payload["rows"][0]["legacy_row_sha256"] = "0" * 64
        dispositions.write_text(json.dumps(payload), encoding="utf-8")
    elif mutation == "changed_canonical_row":
        payload = json.loads(dispositions.read_text(encoding="utf-8"))
        payload["rows"][0]["canonical_row_sha256"] = "0" * 64
        dispositions.write_text(json.dumps(payload), encoding="utf-8")

    rc, out = _run(
        ["--program", "demo", "--registry-dispositions", str(dispositions)],
        programs_root,
        capsys,
    )

    assert rc == 1
    assert "ABORT" in out
    assert legacy.exists()
    assert not (program_dir / MANIFEST).exists()


@pytest.mark.parametrize(
    "mutation",
    [
        "schema",
        "program",
        "captured_missing",
        "captured_invalid",
        "decision",
        "approval",
        "rows",
        "entry",
        "primary_key",
        "duplicate",
        "kind",
        "reason",
        "legacy_hash",
        "canonical_hash",
        "evidence",
        "summary",
        "summary_type",
        "preserve_conflict",
        "unexpected",
        "exact_unexpected",
    ],
)
def test_channel_registry_disposition_schema_fails_closed(
    tmp_path,
    mutation: str,
) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    legacy = program_dir / "channel_registry.sqlite3"
    canonical = get_runtime_dir("demo", programs_root=programs_root) / legacy.name
    legacy_row = (
        "intent-1", "demo", "workstream-1", "email_thread", "Old intent",
        "old intent", "superseded", "2026-01-01T00:00:00+00:00",
        "2026-01-02T00:00:00+00:00", "migration", 1,
    )
    canonical_row = (
        "intent-1", "demo", "workstream-1", "email_thread", "Current intent",
        "current intent", "active", "2026-02-01T00:00:00+00:00",
        "2026-02-02T00:00:00+00:00", "operator", 2,
    )
    _seed_channel_db(legacy, intent=legacy_row)
    _seed_channel_db(canonical, intent=canonical_row)
    dispositions = _write_disposition_packet(
        tmp_path / "packet",
        legacy,
        canonical,
        rows=[
            {
                "table": "source_intents",
                "primary_key": {"intent_id": "intent-1"},
                "kind": "obsolete",
                "reason": "CANONICAL_NEWER",
                "evidence": {},
                "legacy_row_sha256": _row_sha256(legacy_row),
                "canonical_row_sha256": _row_sha256(canonical_row),
            }
        ],
    )
    payload = json.loads(dispositions.read_text(encoding="utf-8"))
    if mutation == "schema":
        payload["schema_version"] = "9.0"
    elif mutation == "program":
        payload["program_id"] = "other"
    elif mutation == "captured_missing":
        payload.pop("captured_at_utc")
    elif mutation == "captured_invalid":
        payload["captured_at_utc"] = "not-a-date"
    elif mutation == "decision":
        payload["decision"] = ""
    elif mutation == "approval":
        payload["requires_owner_approval"] = "yes"
    elif mutation == "rows":
        payload["rows"] = {}
    elif mutation == "entry":
        payload["rows"] = [1]
    elif mutation == "primary_key":
        payload["rows"][0]["primary_key"] = {}
    elif mutation == "duplicate":
        payload["rows"].append(dict(payload["rows"][0]))
    elif mutation == "kind":
        payload["rows"][0]["kind"] = "unknown"
    elif mutation == "reason":
        payload["rows"][0]["reason"] = ""
    elif mutation == "legacy_hash":
        payload["rows"][0]["legacy_row_sha256"] = "invalid"
    elif mutation == "canonical_hash":
        payload["rows"][0]["canonical_row_sha256"] = "invalid"
    elif mutation == "evidence":
        payload["rows"][0]["evidence"] = []
    elif mutation == "summary":
        payload["summary"]["rows_marked_obsolete"] = 0
    elif mutation == "summary_type":
        payload["summary"] = []
    elif mutation == "preserve_conflict":
        payload["rows"][0]["kind"] = "preserve"
    elif mutation == "unexpected":
        payload["rows"].append(
            {
                **payload["rows"][0],
                "table": "not_a_table",
                "primary_key": {"id": 1},
                "legacy_row_sha256": "0" * 64,
            }
        )
    elif mutation == "exact_unexpected":
        payload["rows"].append(
            {
                "table": "schema_meta",
                "primary_key": {"key": "schema_version"},
                "kind": "obsolete",
                "reason": "INVALID_EXACT",
                "evidence": {},
                "legacy_row_sha256": _row_sha256(("schema_version", "2")),
                "canonical_row_sha256": _row_sha256(("schema_version", "2")),
            }
        )
    dispositions.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(RuntimeError):
        mrd._registry_reconciliation_report(
            legacy,
            canonical,
            dispositions,
            "demo",
        )


@pytest.mark.parametrize("mutation", ["missing", "files", "hash"])
def test_channel_registry_capture_schema_fails_closed(
    tmp_path,
    mutation: str,
) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    legacy = program_dir / "channel_registry.sqlite3"
    canonical = get_runtime_dir("demo", programs_root=programs_root) / legacy.name
    legacy_row = (
        "intent-1", "demo", "workstream-1", "email_thread", "Old intent",
        "old intent", "superseded", "2026-01-01T00:00:00+00:00",
        "2026-01-02T00:00:00+00:00", "migration", 1,
    )
    canonical_row = (
        "intent-1", "demo", "workstream-1", "email_thread", "Current intent",
        "current intent", "active", "2026-02-01T00:00:00+00:00",
        "2026-02-02T00:00:00+00:00", "operator", 2,
    )
    _seed_channel_db(legacy, intent=legacy_row)
    _seed_channel_db(canonical, intent=canonical_row)
    dispositions = _write_disposition_packet(
        tmp_path / "packet",
        legacy,
        canonical,
        rows=[
            {
                "table": "source_intents",
                "primary_key": {"intent_id": "intent-1"},
                "kind": "obsolete",
                "reason": "CANONICAL_NEWER",
                "evidence": {},
                "legacy_row_sha256": _row_sha256(legacy_row),
                "canonical_row_sha256": _row_sha256(canonical_row),
            }
        ],
    )
    capture = dispositions.parent / "capture-manifest.json"
    if mutation == "missing":
        capture.unlink()
    else:
        payload = json.loads(capture.read_text(encoding="utf-8"))
        if mutation == "files":
            payload["files"] = []
        else:
            payload["files"]["legacy_channel_registry.sqlite3"]["sha256"] = "bad"
        capture.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(RuntimeError):
        mrd._registry_reconciliation_report(
            legacy,
            canonical,
            dispositions,
            "demo",
        )


@pytest.mark.parametrize("mutation", ["missing", "malformed", "not_object"])
def test_registry_json_reader_fails_closed(tmp_path, mutation: str) -> None:
    path = tmp_path / "payload.json"
    if mutation == "malformed":
        path.write_text("{", encoding="utf-8")
    elif mutation == "not_object":
        path.write_text("[]", encoding="utf-8")

    with pytest.raises(RuntimeError):
        mrd._read_json_file(path, "test manifest")


@pytest.mark.parametrize("mutation", ["missing_table", "missing_column", "no_key"])
def test_channel_registry_reconciliation_rejects_schema_drift(
    tmp_path,
    mutation: str,
) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    legacy = program_dir / "channel_registry.sqlite3"
    canonical = get_runtime_dir("demo", programs_root=programs_root) / legacy.name
    legacy_row = (
        "intent-1", "demo", "workstream-1", "email_thread", "Old intent",
        "old intent", "superseded", "2026-01-01T00:00:00+00:00",
        "2026-01-02T00:00:00+00:00", "migration", 1,
    )
    canonical_row = (
        "intent-1", "demo", "workstream-1", "email_thread", "Current intent",
        "current intent", "active", "2026-02-01T00:00:00+00:00",
        "2026-02-02T00:00:00+00:00", "operator", 2,
    )
    _seed_channel_db(legacy, intent=legacy_row)
    _seed_channel_db(canonical, intent=canonical_row)
    dispositions = _write_disposition_packet(
        tmp_path / "packet",
        legacy,
        canonical,
        rows=[
            {
                "table": "source_intents",
                "primary_key": {"intent_id": "intent-1"},
                "kind": "obsolete",
                "reason": "CANONICAL_NEWER",
                "evidence": {},
                "legacy_row_sha256": _row_sha256(legacy_row),
                "canonical_row_sha256": _row_sha256(canonical_row),
            }
        ],
    )
    connection = sqlite3.connect(canonical)
    try:
        if mutation == "missing_table":
            connection.execute("DROP TABLE source_intents")
        elif mutation == "missing_column":
            connection.execute("DROP TABLE source_intents")
            connection.execute(
                "CREATE TABLE source_intents(intent_id TEXT PRIMARY KEY, other TEXT)"
            )
        else:
            connection.execute("CREATE TABLE extra_registry(id TEXT, value TEXT)")
        connection.commit()
    finally:
        connection.close()
    if mutation == "no_key":
        connection = sqlite3.connect(legacy)
        try:
            connection.execute(
                "CREATE TABLE extra_registry(id TEXT, value TEXT)"
            )
            connection.execute("INSERT INTO extra_registry VALUES ('1', 'x')")
            connection.commit()
        finally:
            connection.close()

    with pytest.raises(RuntimeError):
        mrd._registry_reconciliation_report(
            legacy,
            canonical,
            dispositions,
            "demo",
            validate_file_hashes=False,
        )


@pytest.mark.parametrize(
    ("operation", "item"),
    [
        ("apply", {"table": "source_intents", "values": "bad"}),
        (
            "candidate",
            {
                "table": "source_candidates",
                "values": {},
                "evidence": {},
            },
        ),
        (
            "unsupported",
            {
                "table": "registrations",
                "values": {},
                "evidence": {},
            },
        ),
        ("verify", {"table": "source_intents", "primary_key": "bad", "values": {}}),
        (
            "verify_missing",
            {
                "table": "source_intents",
                "primary_key": {"intent_id": "missing"},
                "values": {"intent_id": "missing"},
            },
        ),
    ],
)
def test_preserved_registry_row_helpers_fail_closed(
    tmp_path,
    operation: str,
    item: dict,
) -> None:
    canonical = tmp_path / "channel_registry.sqlite3"
    _seed_channel_db(canonical)

    with pytest.raises(RuntimeError):
        if operation.startswith("verify"):
            mrd._verify_preserved_registry_rows(canonical, [item])
        else:
            mrd._apply_preserved_registry_rows(canonical, "demo", [item])


def test_channel_registry_dispositions_require_canonical_database(
    tmp_path,
    capsys,
) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    legacy = program_dir / "channel_registry.sqlite3"
    _seed_channel_db(legacy)
    missing_canonical = get_runtime_dir(
        "demo", programs_root=programs_root
    ) / "channel_registry.sqlite3"
    dispositions = tmp_path / "packet" / "reconciliation-dispositions.json"

    rc, out = _run(
        ["--program", "demo", "--registry-dispositions", str(dispositions)],
        programs_root,
        capsys,
    )

    assert rc == 1
    assert "require an existing canonical" in out
    assert not missing_canonical.exists()


def test_migration_is_idempotent(tmp_path, capsys) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    (program_dir / "gather_state.json").write_text("{}", encoding="utf-8")

    _run(["--program", "demo", "--execute"], programs_root, capsys)
    # Second run: nothing left at root; no error, no duplicate manifest entries.
    rc, out = _run(["--program", "demo", "--execute"], programs_root, capsys)
    assert rc == 0
    assert "nothing to do" in out
    manifest = json.loads((program_dir / MANIFEST).read_text(encoding="utf-8"))
    # first_migrated_at preserved across the no-op re-run.
    assert "first_migrated_at" in manifest


def test_rollback_refuses_when_canonical_changed(tmp_path, capsys) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    (program_dir / "gather_state.json").write_text("{}", encoding="utf-8")

    _run(["--program", "demo", "--execute"], programs_root, capsys)
    # Simulate a live canonical write after migration (R-13 guard).
    runtime_dir = get_runtime_dir("demo", programs_root=programs_root)
    (runtime_dir / "gather_state.json").write_text('{"k":"changed"}', encoding="utf-8")

    rc, out = _run(["--rollback", "--program", "demo", "--execute"], programs_root, capsys)
    assert rc == 1
    assert "ABORT" in out
    assert "changed since migration" in out
    # canonical file untouched by the refused rollback.
    assert (runtime_dir / "gather_state.json").read_text(encoding="utf-8") == '{"k":"changed"}'


def test_rollback_reverses_when_canonical_unchanged(tmp_path, capsys) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    (program_dir / "gather_state.json").write_text('{"orig":1}', encoding="utf-8")

    _run(["--program", "demo", "--execute"], programs_root, capsys)
    rc, out = _run(["--rollback", "--program", "demo", "--execute"], programs_root, capsys)
    assert rc == 0
    assert "rolled back" in out
    # File back at root; runtime/ copy gone.
    assert (program_dir / "gather_state.json").exists()
    runtime_dir = get_runtime_dir("demo", programs_root=programs_root)
    assert not (runtime_dir / "gather_state.json").exists()


def test_rollback_refuses_without_manifest(tmp_path, capsys) -> None:
    programs_root = tmp_path / "programs"
    _seed_program(programs_root)

    rc, out = _run(["--rollback", "--program", "demo", "--execute"], programs_root, capsys)
    assert rc == 1
    assert "no manifest" in out


def _write_runtime_manifest(
    program_dir: Path, pid: str, files: dict[str, dict], first_migrated_at: str
) -> None:
    """Hand-write a root runtime manifest (simulating a prior migration run)."""
    manifest = {
        "schema_version": mrd.MANIFEST_SCHEMA_VERSION,
        "migration_id": f"runtime-dir-{first_migrated_at}",
        "program_id": pid,
        "first_migrated_at": first_migrated_at,
        "last_migrated_at": first_migrated_at,
        "files": files,
    }
    (program_dir / MANIFEST).write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def test_cleanup_legacy_deletes_only_matching_legacy(tmp_path, capsys) -> None:
    """R-15: cleanup deletes a root leftover whose hash+mtime still match the
    manifest record (a genuine untouched stale duplicate), but skips one that
    changed since migration (a straggler writer — deleting would lose data)."""
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    runtime_dir = get_runtime_dir("demo", programs_root=programs_root)
    runtime_dir.mkdir(parents=True)

    # Stale duplicate at root: untouched original content + canonical exists.
    stale_path = program_dir / "gather_state.json"
    stale_path.write_text('{"orig":1}', encoding="utf-8")
    (runtime_dir / "gather_state.json").write_text('{"orig":1}', encoding="utf-8")
    stale_record = mrd._file_record(stale_path)

    # Changed-at-root duplicate: same name, different content → hash mismatch.
    changed_path = program_dir / "run_telemetry.jsonl"
    changed_path.write_text('{"mutated":1}\n', encoding="utf-8")
    (runtime_dir / "run_telemetry.jsonl").write_text('{"orig":1}\n', encoding="utf-8")
    # Record the ORIGINAL (pre-change) telemetry state in the manifest.
    changed_orig_record = {"size": 13, "mtime": 0, "sha256": "deadbeef" * 8}

    _write_runtime_manifest(
        program_dir,
        "demo",
        {
            "gather_state": {
                "legacy_rel": str(stale_path.relative_to(programs_root)),
                "canonical_rel": "demo/runtime/gather_state.json",
                "legacy_before_move": stale_record,
                "canonical_after_move": mrd._file_record(runtime_dir / "gather_state.json"),
            },
            "run_telemetry": {
                "legacy_rel": str(changed_path.relative_to(programs_root)),
                "canonical_rel": "demo/runtime/run_telemetry.jsonl",
                "legacy_before_move": changed_orig_record,
                "canonical_after_move": mrd._file_record(runtime_dir / "run_telemetry.jsonl"),
            },
        },
        "2026-01-01T00:00:00+00:00",
    )

    rc, out = _run(["--cleanup-legacy", "--program", "demo", "--execute"], programs_root, capsys)
    assert rc == 0
    assert "deleted stale legacy gather_state.json" in out
    assert not stale_path.exists()  # matching stale duplicate deleted
    assert changed_path.exists()  # changed-at-root file preserved (not stale)


def test_cleanup_legacy_skips_when_canonical_missing(tmp_path, capsys) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    (program_dir / "gather_state.json").write_text("{}", encoding="utf-8")
    _run(["--program", "demo", "--execute"], programs_root, capsys)
    # Re-create the stale legacy duplicate.
    (program_dir / "gather_state.json").write_text("{}", encoding="utf-8")
    # Delete the canonical — cleanup must refuse to orphan data.
    runtime_dir = get_runtime_dir("demo", programs_root=programs_root)
    (runtime_dir / "gather_state.json").unlink()

    rc, out = _run(["--cleanup-legacy", "--program", "demo", "--execute"], programs_root, capsys)
    assert rc == 0
    assert "canonical missing" in out
    assert (program_dir / "gather_state.json").exists()


def _seed_analytics_db(path: Path, rows: tuple[tuple[int, str, str], ...]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    try:
        connection.execute(
            "CREATE TABLE confirmed_actions("
            "action_id INTEGER PRIMARY KEY, owner TEXT NOT NULL, updated_at TEXT NOT NULL)"
        )
        connection.executemany(
            "INSERT INTO confirmed_actions(action_id, owner, updated_at) VALUES (?, ?, ?)",
            rows,
        )
        connection.commit()
    finally:
        connection.close()


def test_cleanup_legacy_defaults_to_dry_run_for_analytics(tmp_path, capsys) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    legacy = program_dir / "vertex_analytics.sqlite3"
    canonical = get_runtime_dir("demo", programs_root=programs_root) / legacy.name
    _seed_analytics_db(legacy, ((1, "legacy", "2026-01-01"),))
    _seed_analytics_db(canonical, ((2, "canonical", "2026-01-02"),))
    legacy_record = mrd._file_record(legacy)
    canonical_record = mrd._file_record(canonical)
    _write_runtime_manifest(
        program_dir,
        "demo",
        {
            "vertex_analytics": {
                "legacy_rel": str(legacy.relative_to(programs_root)),
                "canonical_rel": str(canonical.relative_to(programs_root)),
                "legacy_before_move": legacy_record,
                "canonical_after_move": canonical_record,
            }
        },
        "2026-01-01T00:00:00+00:00",
    )
    before = canonical.read_bytes()

    rc, out = _run(["--cleanup-legacy", "--program", "demo"], programs_root, capsys)

    assert rc == 0
    assert "(dry-run)" in out
    assert legacy.exists()
    assert canonical.read_bytes() == before


def test_cleanup_analytics_merges_superset_is_idempotent_and_rolls_back(
    tmp_path,
    capsys,
) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    legacy = program_dir / "vertex_analytics.sqlite3"
    canonical = get_runtime_dir("demo", programs_root=programs_root) / legacy.name
    _seed_analytics_db(
        legacy,
        (
            (1, "legacy-only", "2026-01-01"),
            (2, "legacy-newer", "2026-01-03"),
        ),
    )
    _seed_analytics_db(
        canonical,
        (
            (2, "canonical-older", "2026-01-02"),
            (3, "canonical-only", "2026-01-03"),
        ),
    )
    legacy_record = mrd._file_record(legacy)
    canonical_before = mrd._file_record(canonical)
    _write_runtime_manifest(
        program_dir,
        "demo",
        {
            "vertex_analytics": {
                "legacy_rel": str(legacy.relative_to(programs_root)),
                "canonical_rel": str(canonical.relative_to(programs_root)),
                "legacy_before_move": legacy_record,
                "canonical_after_move": canonical_before,
            }
        },
        "2026-01-01T00:00:00+00:00",
    )

    rc, out = _run(
        ["--cleanup-legacy", "--program", "demo", "--execute"],
        programs_root,
        capsys,
    )
    assert rc == 0, out
    assert not legacy.exists()
    connection = sqlite3.connect(canonical)
    try:
        rows = connection.execute(
            "SELECT action_id, owner, updated_at FROM confirmed_actions ORDER BY action_id"
        ).fetchall()
    finally:
        connection.close()
    assert rows == [
        (1, "legacy-only", "2026-01-01"),
        (2, "legacy-newer", "2026-01-03"),
        (3, "canonical-only", "2026-01-03"),
    ]
    manifest = json.loads((program_dir / MANIFEST).read_text(encoding="utf-8"))
    merge = manifest["files"]["vertex_analytics"]["analytics_merge"]
    assert merge["tables"]["confirmed_actions"]["inserted"] == 1
    assert merge["tables"]["confirmed_actions"]["updated"] == 1
    merged_hash = mrd._sha256_file(canonical)

    rc, second = _run(
        ["--cleanup-legacy", "--program", "demo", "--execute"],
        programs_root,
        capsys,
    )
    assert rc == 0
    assert "nothing to do" in second
    assert mrd._sha256_file(canonical) == merged_hash

    rc, rollback = _run(
        ["--rollback", "--program", "demo", "--execute", "--force"],
        programs_root,
        capsys,
    )
    assert rc == 0, rollback
    assert legacy.exists()
    assert canonical.exists()
    connection = sqlite3.connect(legacy)
    try:
        restored = connection.execute(
            "SELECT action_id, owner, updated_at FROM confirmed_actions ORDER BY action_id"
        ).fetchall()
    finally:
        connection.close()
    assert restored == [
        (1, "legacy-only", "2026-01-01"),
        (2, "legacy-newer", "2026-01-03"),
    ]
    connection = sqlite3.connect(canonical)
    try:
        restored_canonical = connection.execute(
            "SELECT action_id, owner, updated_at FROM confirmed_actions ORDER BY action_id"
        ).fetchall()
    finally:
        connection.close()
    assert restored_canonical == [
        (2, "canonical-older", "2026-01-02"),
        (3, "canonical-only", "2026-01-03"),
    ]


def test_cleanup_analytics_restarts_after_post_merge_unlink_failure(
    tmp_path,
    capsys,
    monkeypatch,
) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    legacy = program_dir / "vertex_analytics.sqlite3"
    canonical = get_runtime_dir("demo", programs_root=programs_root) / legacy.name
    _seed_analytics_db(legacy, ((1, "legacy-only", "2026-01-01"),))
    _seed_analytics_db(canonical, ((2, "canonical-only", "2026-01-02"),))
    _write_runtime_manifest(
        program_dir,
        "demo",
        {
            "vertex_analytics": {
                "legacy_rel": str(legacy.relative_to(programs_root)),
                "canonical_rel": str(canonical.relative_to(programs_root)),
                "legacy_before_move": mrd._file_record(legacy),
                "canonical_after_move": mrd._file_record(canonical),
            }
        },
        "2026-01-01T00:00:00+00:00",
    )
    original_unlink = Path.unlink

    def fail_legacy_unlink(path: Path, *args, **kwargs):
        if path == legacy:
            raise OSError("synthetic interruption")
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_legacy_unlink)
    with pytest.raises(OSError, match="synthetic interruption"):
        _run(
            ["--cleanup-legacy", "--program", "demo", "--execute"],
            programs_root,
            capsys,
        )
    monkeypatch.setattr(Path, "unlink", original_unlink)
    manifest = json.loads((program_dir / MANIFEST).read_text(encoding="utf-8"))
    assert "cleanup" in manifest["files"]["vertex_analytics"]
    assert legacy.exists()

    rc, out = _run(
        ["--cleanup-legacy", "--program", "demo", "--execute"],
        programs_root,
        capsys,
    )

    assert rc == 0, out
    assert not legacy.exists()
    with sqlite3.connect(canonical) as connection:
        assert connection.execute(
            "SELECT action_id FROM confirmed_actions ORDER BY action_id"
        ).fetchall() == [(1,), (2,)]


def test_cleanup_sqlite_requires_content_superset_in_dry_run_and_execute(
    tmp_path,
    capsys,
) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    legacy = program_dir / "channel_registry.sqlite3"
    canonical = get_runtime_dir("demo", programs_root=programs_root) / legacy.name
    _seed_analytics_db(legacy, ((1, "legacy-only", "2026-01-01"),))
    _seed_analytics_db(canonical, ((2, "canonical-only", "2026-01-02"),))
    _write_runtime_manifest(
        program_dir,
        "demo",
        {
            "channel_registry": {
                "legacy_rel": str(legacy.relative_to(programs_root)),
                "canonical_rel": str(canonical.relative_to(programs_root)),
                "legacy_before_move": mrd._file_record(legacy),
                "canonical_after_move": mrd._file_record(canonical),
            }
        },
        "2026-01-01T00:00:00+00:00",
    )

    rc, out = _run(["--cleanup-legacy", "--program", "demo"], programs_root, capsys)
    assert rc == 1
    assert "missing" in out
    assert legacy.exists()

    rc, out = _run(
        ["--cleanup-legacy", "--program", "demo", "--execute"],
        programs_root,
        capsys,
    )
    assert rc == 1
    assert "ABORT SQLite superset" in out
    assert legacy.exists()


def test_migrate_existing_analytics_merges_without_overwrite(
    tmp_path,
    capsys,
) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    legacy = program_dir / "vertex_analytics.sqlite3"
    canonical = get_runtime_dir("demo", programs_root=programs_root) / legacy.name
    _seed_analytics_db(legacy, ((1, "legacy-only", "2026-01-01"),))
    _seed_analytics_db(canonical, ((2, "canonical-only", "2026-01-02"),))

    rc, out = _run(["--program", "demo", "--execute"], programs_root, capsys)

    assert rc == 0, out
    assert legacy.exists()
    with sqlite3.connect(canonical) as connection:
        assert connection.execute(
            "SELECT action_id FROM confirmed_actions ORDER BY action_id"
        ).fetchall() == [(1,), (2,)]
    manifest = json.loads((program_dir / MANIFEST).read_text(encoding="utf-8"))
    assert "analytics_merge" in manifest["files"]["vertex_analytics"]


def test_analytics_rollback_removes_post_merge_wal_sidecars(
    tmp_path,
    capsys,
) -> None:
    programs_root = tmp_path / "programs"
    program_dir = _seed_program(programs_root)
    legacy = program_dir / "vertex_analytics.sqlite3"
    canonical = get_runtime_dir("demo", programs_root=programs_root) / legacy.name
    _seed_analytics_db(legacy, ((1, "legacy-only", "2026-01-01"),))
    _seed_analytics_db(canonical, ((2, "canonical-only", "2026-01-02"),))
    _write_runtime_manifest(
        program_dir,
        "demo",
        {
            "vertex_analytics": {
                "legacy_rel": str(legacy.relative_to(programs_root)),
                "canonical_rel": str(canonical.relative_to(programs_root)),
                "legacy_before_move": mrd._file_record(legacy),
                "canonical_after_move": mrd._file_record(canonical),
            }
        },
        "2026-01-01T00:00:00+00:00",
    )
    _run(["--cleanup-legacy", "--program", "demo", "--execute"], programs_root, capsys)
    wal = canonical.with_name(canonical.name + "-wal")
    shm = canonical.with_name(canonical.name + "-shm")
    wal.write_bytes(b"post-merge-wal")
    shm.write_bytes(b"post-merge-shm")

    rc, out = _run(
        ["--rollback", "--program", "demo", "--execute", "--force"],
        programs_root,
        capsys,
    )

    assert rc == 0, out
    assert legacy.exists()
    assert canonical.exists()
    assert not wal.exists()
    assert not shm.exists()
    assert not legacy.with_name(legacy.name + "-wal").exists()
    assert not legacy.with_name(legacy.name + "-shm").exists()


def test_platform_proof_log_is_not_a_runtime_file(tmp_path) -> None:
    """platform_proof_log.yaml is T-4 (root), NOT in RUNTIME_FILES (declutter.md §6 1-C)."""
    filenames = {a.filename for a in RUNTIME_ARTIFACTS}
    assert "platform_proof_log.yaml" not in filenames
    # All 7 Phase-1-C RUNTIME_FILES are present in the registry.
    expected = {
        "gather_state.json", "run_telemetry.jsonl", "dedup_drop_log.jsonl",
        "m365_registry.yaml", "channel_registry.sqlite3",
        "vertex_analytics.sqlite3", "readiness_snapshot.yaml",
    }
    assert expected <= filenames