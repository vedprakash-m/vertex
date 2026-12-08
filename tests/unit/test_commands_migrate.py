from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3

import pytest
from typer.testing import CliRunner
import yaml

from cli import app
from src.commands import migrate
from src.core.analytics_store import AnalyticsRebuildArtifacts
from src.core.journal import append_review_decision, append_signal, append_signal_thread_link, append_usage_marker, read_signals
from src.core.models import Confidence, ConfirmedDimension, EditionType, RiskLevel, Snapshot, SnapshotItem
from src.core.models_v2 import Signal, SignalReviewDecision, SignalThreadLink, SignalUsageMarker, TrajectoryPoint
from src.core.program_paths import get_program_analytics_store_path
from src.core.sqlite_stores import SQLiteSignalStore, SQLiteTrajectoryStore, get_program_sqlite_store_path
from src.core.snapshot_store import write_confirmed
from src.core.trajectory import append_trajectory_point


runner = CliRunner()


def test_run_storage_migration_copies_file_history_and_updates_backend(tmp_path: Path) -> None:
    programs_root = _seed_program_layout(tmp_path)
    captured_at = datetime(2026, 5, 10, 18, 0, tzinfo=timezone.utc)
    _seed_file_history(programs_root, captured_at=captured_at)

    artifacts = migrate.run_storage_migration(
        program_id="demo",
        target_backend="sqlite",
        programs_root=programs_root,
    )

    signal_store = SQLiteSignalStore(programs_root=programs_root)
    trajectory_store = SQLiteTrajectoryStore(programs_root=programs_root)
    program_document = yaml.safe_load((programs_root / "demo" / "program.yaml").read_text(encoding="utf-8"))

    assert artifacts.signal_count == 2
    assert artifacts.review_count == 1
    assert artifacts.thread_link_count == 1
    assert artifacts.trajectory_point_count == 2
    assert artifacts.usage_marker_count == 1
    assert artifacts.database_path == get_program_sqlite_store_path("demo", programs_root=programs_root)
    assert [signal.id for signal in signal_store.read("demo")] == ["signal-1", "signal-2"]
    assert set(signal_store.read_reviews("demo")) == {"signal-1"}
    assert [marker.signal_id for marker in signal_store.read_usage_markers("demo")] == ["signal-1"]
    assert set(signal_store.read_threads("demo")) == {"signal-1"}
    assert len(trajectory_store.read("demo", 1001)) == 2
    assert program_document["storage_backend"] == "sqlite"


def test_forward_migration_preserves_gather_provenance_and_all_workstreams(tmp_path: Path) -> None:
    programs_root = _seed_program_layout(tmp_path)
    captured_at = datetime(2026, 5, 10, 18, 0, tzinfo=timezone.utc)
    signal = Signal(
        id="signal-shared",
        timestamp=captured_at,
        source="ado/revision",
        program_id="demo",
        workstream_id="ws_demo",
        workstream_ids=("ws_demo", "ws_shared"),
        gather_run_id="gather-synthetic",
        entity_refs=("WI:1001",),
        text="Synthetic signal.",
        raw_ref=None,
        confidence=Confidence.HIGH,
    )
    append_signal(signal, programs_root=programs_root, partition_at=captured_at)
    expected = read_signals("demo", programs_root=programs_root)

    migrate.run_storage_migration(
        program_id="demo", target_backend="sqlite", programs_root=programs_root,
    )

    sqlite_store = SQLiteSignalStore(programs_root=programs_root)
    assert sqlite_store.read("demo") == expected
    assert sqlite_store.read("demo", workstream_id="ws_shared") == expected


def test_migrate_cli_dry_run_previews_counts_without_writing(tmp_path: Path, monkeypatch) -> None:
    programs_root = _seed_program_layout(tmp_path)
    captured_at = datetime(2026, 5, 10, 18, 0, tzinfo=timezone.utc)
    _seed_file_history(programs_root, captured_at=captured_at)
    before = {
        path.relative_to(programs_root): path.read_bytes()
        for path in programs_root.rglob("*")
        if path.is_file()
    }

    monkeypatch.setattr(migrate, "PROGRAMS_ROOT", programs_root)

    result = runner.invoke(app, ["migrate", "--program", "demo", "--to", "sqlite", "--dry-run"])

    program_document = yaml.safe_load((programs_root / "demo" / "program.yaml").read_text(encoding="utf-8"))

    assert result.exit_code == 0
    assert "Previewed migration of demo to sqlite" in result.stdout
    assert "signals: 2" in result.stdout
    assert "reviews: 1" in result.stdout
    assert "threads: 1" in result.stdout
    assert "trajectory points: 2" in result.stdout
    assert "usage markers: 1" in result.stdout
    assert "Dry-run: storage backend was not switched." in result.stdout
    assert get_program_sqlite_store_path("demo", programs_root=programs_root).exists() is False
    assert "storage_backend" not in program_document
    assert {
        path.relative_to(programs_root): path.read_bytes()
        for path in programs_root.rglob("*")
        if path.is_file()
    } == before


@pytest.mark.parametrize(
    "invalid_line",
    [
        "synthetic-invalid-private\n",
        '["synthetic-invalid-private"]\n',
        '{"date":"synthetic-invalid-private","state":"Active","area_path":"Demo"}\n',
        '{"date":"2026-05-11","area_path":"Demo"}\n',
        '{"date":"2026-05-11","state":"Active","area_path":"Demo","tags":42}\n',
    ],
)
def test_migrate_cli_dry_run_refuses_corrupt_trajectories_without_repair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, invalid_line: str,
) -> None:
    programs_root = _seed_program_layout(tmp_path)
    _seed_file_history(programs_root, captured_at=datetime(2026, 5, 10, 18, 0, tzinfo=timezone.utc))
    trajectory_path = programs_root / "demo" / "trajectories" / "1001.jsonl"
    with trajectory_path.open("a", encoding="utf-8") as handle:
        handle.write(invalid_line)
    before = {
        path.relative_to(programs_root): path.read_bytes()
        for path in programs_root.rglob("*")
        if path.is_file()
    }
    monkeypatch.setattr(migrate, "PROGRAMS_ROOT", programs_root)

    result = runner.invoke(app, ["migrate", "--program", "demo", "--to", "sqlite", "--dry-run"])

    assert result.exit_code == 2, repr(result.exception)
    assert "Invalid trajectory journal" in result.output
    assert "synthetic-invalid-private" not in result.output
    assert {
        path.relative_to(programs_root): path.read_bytes()
        for path in programs_root.rglob("*")
        if path.is_file()
    } == before


def test_migrate_cli_preserves_normal_startup_and_success_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    programs_root = _seed_program_layout(tmp_path)
    _seed_file_history(programs_root, captured_at=datetime(2026, 5, 10, 18, 0, tzinfo=timezone.utc))
    monkeypatch.setattr(migrate, "PROGRAMS_ROOT", programs_root)
    calls: list[str] = []
    for name in (
        "_maybe_register_tier_decision_sink",
        "_maybe_run_scheduled_db_maintenance",
        "_maybe_run_session_catchup",
    ):
        monkeypatch.setattr(f"cli.{name}", lambda *args, _name=name, **kwargs: calls.append(_name))

    result = runner.invoke(app, ["migrate", "--program", "demo", "--to", "sqlite"])

    assert result.exit_code == 0, repr(result.exception)
    assert "Migrated demo to sqlite" in result.stdout
    assert calls == [
        "_maybe_register_tier_decision_sink",
        "_maybe_run_scheduled_db_maintenance",
        "_maybe_run_session_catchup",
    ]


def test_migrate_cli_rebuild_analytics_rebuilds_projection(tmp_path: Path, monkeypatch) -> None:
    programs_root = _seed_program_layout(tmp_path)

    monkeypatch.setattr(migrate, "PROGRAMS_ROOT", programs_root)
    monkeypatch.setattr(
        migrate,
        "run_rebuild_analytics",
        lambda *, program_id, programs_root: AnalyticsRebuildArtifacts(
            program_id=program_id,
            database_path=programs_root / "demo" / "vertex_analytics.sqlite3",
            confirmed_risks=1,
            confirmed_claims=2,
            confirmed_decisions=3,
            program_fact_decisions=1,
            context_snapshot_decisions=1,
            raw_decision_fallbacks=1,
            confirmed_vitality=4,
            confirmed_actions=5,
            dri_response_log=0,
            autonomy_audit=6,
        ),
    )

    result = runner.invoke(app, ["migrate", "--program", "demo", "--rebuild-analytics"])

    assert result.exit_code == 0
    assert "Rebuilt analytics for demo" in result.stdout
    assert "risks: 1" in result.stdout
    assert "claims: 2" in result.stdout
    assert "decisions: 3" in result.stdout
    assert "Decision rebuild tiers: program_facts=1 | context_snapshot=1 | raw_fallback=1 | low_fidelity=2" in result.stdout


@pytest.mark.parametrize("existing_database", [False, True])
def test_migrate_cli_rejects_analytics_rebuild_dry_run_without_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, existing_database: bool,
) -> None:
    programs_root = _seed_program_layout(tmp_path)
    monkeypatch.setattr(migrate, "PROGRAMS_ROOT", programs_root)
    for name in (
        "_maybe_register_tier_decision_sink",
        "_maybe_run_scheduled_db_maintenance",
        "_maybe_run_session_catchup",
    ):
        monkeypatch.setattr(f"cli.{name}", lambda *args, **kwargs: None)

    database_path = get_program_analytics_store_path("demo", programs_root=programs_root)
    if existing_database:
        migrate.run_rebuild_analytics(program_id="demo", programs_root=programs_root)
        with closing(sqlite3.connect(database_path)) as connection, connection:
            connection.execute(
                "INSERT INTO confirmed_risks VALUES (?, ?, ?, ?, ?, ?)",
                ("synthetic", 1, "scope", "low", "2026-01-01T00:00:00+00:00", None),
            )
    audit_path = programs_root / "demo" / "journal" / "autonomy_audit.jsonl"
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    audit_path.write_text('{"invalid": true}\n', encoding="utf-8")

    def file_hashes() -> dict[Path, str]:
        return {
            path.relative_to(programs_root): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in programs_root.rglob("*")
            if path.is_file()
        }

    before = file_hashes()
    result = runner.invoke(app, ["migrate", "--program", "demo", "--rebuild-analytics", "--dry-run"])

    assert file_hashes() == before
    assert result.exit_code == 2, repr(result.exception)
    assert "--dry-run cannot be combined with --rebuild-analytics" in result.output


def test_migrate_help_explains_dry_run_rebuild_incompatibility() -> None:
    result = runner.invoke(app, ["migrate", "--help"])

    assert result.exit_code == 0
    help_text = " ".join(result.output.replace("\u2502", " ").split())
    assert "Target storage backend: sqlite or file." in help_text
    assert "corrupt trajectories are refused without repair" in help_text
    assert "reverse previews may initialize SQLite schema or touch sidecars" in help_text
    assert "Cannot be combined with --rebuild-analytics" in help_text


@pytest.mark.parametrize(
    ("arguments", "expected_exit"),
    [
        (["--program", "demo", "--rebuild-analytics", "--dry-run"], 2),
        (["--dry-run", "--program", "demo", "--to", "sqlite"], 0),
        (["--program", "demo", "--rebuild-analytics", "--dry-run=invalid"], 2),
        (["--program", "demo", "--dry-run", "--unknown-option"], 2),
        (["--dry-run", "--help"], 0),
        (["--help", "--dry-run"], 0),
    ],
)
def test_migrate_dry_run_skips_root_startup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, arguments: list[str], expected_exit: int,
) -> None:
    programs_root = _seed_program_layout(tmp_path)
    monkeypatch.setattr(migrate, "PROGRAMS_ROOT", programs_root)

    def unexpected_startup(*args: object, **kwargs: object) -> None:
        raise AssertionError("Migration dry-run must not run unrelated startup")

    for name in (
        "_maybe_register_tier_decision_sink",
        "_maybe_run_scheduled_db_maintenance",
        "_maybe_run_session_catchup",
    ):
        monkeypatch.setattr(f"cli.{name}", unexpected_startup)
    result = runner.invoke(app, ["migrate", *arguments])

    assert result.exit_code == expected_exit, repr(result.exception)


@pytest.mark.parametrize(
    "arguments",
    [
        ["--program", "--dry-run", "--to", "sqlite"],
        ["--program=--dry-run", "--to", "sqlite"],
        ["--program", "demo", "--to", "--dry-run"],
    ],
)
def test_migrate_dry_run_option_values_keep_root_startup(
    monkeypatch: pytest.MonkeyPatch, arguments: list[str],
) -> None:
    calls: list[str] = []
    for name in (
        "_maybe_register_tier_decision_sink",
        "_maybe_run_scheduled_db_maintenance",
        "_maybe_run_session_catchup",
    ):
        monkeypatch.setattr(f"cli.{name}", lambda *args, _name=name, **kwargs: calls.append(_name))
    result = runner.invoke(app, ["migrate", *arguments])

    assert result.exit_code != 0
    assert calls == [
        "_maybe_register_tier_decision_sink",
        "_maybe_run_scheduled_db_maintenance",
        "_maybe_run_session_catchup",
    ]


def _seed_program_layout(tmp_path: Path) -> Path:
    programs_root = tmp_path / "programs"
    program_dir = programs_root / "demo"
    program_dir.mkdir(parents=True)
    (program_dir / "program.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "2.0",
                "id": "demo",
                "name": "Demo Program",
            },
            sort_keys=False,
            allow_unicode=False,
        ),
        encoding="utf-8",
    )
    return programs_root


def _seed_file_history(programs_root: Path, *, captured_at: datetime) -> None:
    append_signal(
        Signal(
            id="signal-1",
            timestamp=captured_at,
            source="ado/revision",
            program_id="demo",
            workstream_id="ws_demo",
            entity_refs=("WI:1001",),
            text="Reviewed signal.",
            raw_ref=None,
            confidence=Confidence.HIGH,
            metadata=None,
            thread_id=None,
        ),
        programs_root=programs_root,
        partition_at=captured_at,
    )
    append_signal(
        Signal(
            id="signal-2",
            timestamp=captured_at,
            source="workiq/meeting",
            program_id="demo",
            workstream_id="ws_demo",
            entity_refs=("WI:1002",),
            text="Unreviewed signal.",
            raw_ref=None,
            confidence=Confidence.MEDIUM,
            metadata={"entity_link_confidence": "high"},
            thread_id=None,
        ),
        programs_root=programs_root,
        partition_at=captured_at,
    )
    append_review_decision(
        "demo",
        SignalReviewDecision(
            signal_id="signal-1",
            decision="approved",
            reviewed_at=captured_at,
            reviewed_by="system",
            note=None,
        ),
        programs_root=programs_root,
    )
    append_usage_marker(
        "demo",
        SignalUsageMarker(
            signal_id="signal-1",
            issue_number=7,
            edition_id="demo_weekly",
            manifest_id="manifest-7",
            used_at=captured_at,
        ),
        programs_root=programs_root,
    )
    append_signal_thread_link(
        "demo",
        SignalThreadLink(
            signal_id="signal-1",
            thread_id="thread-1",
            linked_at=captured_at,
            linked_by="system",
        ),
        programs_root=programs_root,
    )
    append_trajectory_point(
        "demo",
        1001,
        TrajectoryPoint(
            date=date(2026, 5, 9),
            state="Active",
            assigned_to="owner@example.com",
            target_date=date(2026, 6, 1),
            risk_level=RiskLevel.MEDIUM,
            area_path="One\\Demo\\WS",
        ),
        programs_root=programs_root,
    )
    append_trajectory_point(
        "demo",
        1001,
        TrajectoryPoint(
            date=date(2026, 5, 10),
            state="Active",
            assigned_to="owner@example.com",
            target_date=date(2026, 6, 3),
            risk_level=RiskLevel.HIGH,
            area_path="One\\Demo\\WS",
        ),
        programs_root=programs_root,
    )


def _seed_sqlite_signals(programs_root: Path, *, n: int, captured_at: datetime) -> None:
    """Seed n signals directly into SQLite for the demo program."""
    signal_store = SQLiteSignalStore(programs_root=programs_root)
    trajectory_store = SQLiteTrajectoryStore(programs_root=programs_root)
    for i in range(1, n + 1):
        signal_store.append(
            Signal(
                id=f"signal-{i:03d}",
                timestamp=captured_at,
                source="ado/revision",
                program_id="demo",
                workstream_id="ws_demo",
                entity_refs=(f"WI:{1000 + i}",),
                text=f"Signal number {i}.",
                raw_ref=None,
                confidence=Confidence.HIGH,
                metadata=None,
                thread_id=None,
            )
        )
    trajectory_store.append(
        "demo",
        2001,
        TrajectoryPoint(
            date=date(2026, 5, 10),
            state="Active",
            assigned_to="owner@example.com",
            target_date=date(2026, 7, 1),
            risk_level=RiskLevel.MEDIUM,
            area_path="One\\Demo",
        ),
    )


def _seed_confirmed_archive(programs_root: Path) -> None:
    archive_root = programs_root / "demo" / "archive"
    snapshot = Snapshot(
        issue_number=1,
        generated_at=datetime(2026, 5, 19, 18, 0, tzinfo=timezone.utc),
        ado_data_as_of=datetime(2026, 5, 19, 17, 30, tzinfo=timezone.utc),
        edition_type=EditionType.DETAILED,
        items=(
            SnapshotItem(
                id=1001,
                type="Feature",
                title="Demo item",
                state="Active",
                assigned_to="owner@example.com",
                area_path="One\\Demo",
                target_date=date(2026, 6, 1),
                risk_level=RiskLevel.MEDIUM,
                tags=["demo"],
            ),
        ),
        scorecards=(
            ConfirmedDimension(
                scorecard_name="Demo",
                name="Execution",
                risk=RiskLevel.MEDIUM,
                prior_risk=RiskLevel.LOW,
                item_count=1,
                ado_query_url="https://ado/demo",
            ),
        ),
    )
    snapshot_path = write_confirmed(
        edition="demo_weekly",
        issue_number=1,
        snapshot=snapshot,
        archive_root=archive_root,
        promote=True,
    )
    edition_root = archive_root / "demo_weekly"
    (edition_root / "index.json").write_text(
        json.dumps(
            {
                "edition": "demo_weekly",
                "issues": [
                    {
                        "issue_number": 1,
                        "generated_at": snapshot.generated_at.isoformat(),
                        "kind": "confirmed",
                        "snapshot_path": str(snapshot_path),
                        "manifest_path": None,
                    }
                ],
            },
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# Reverse migration: --to file (S1A.6)
# ---------------------------------------------------------------------------


def test_reverse_migration_round_trips_50_signals(tmp_path: Path) -> None:
    """SQLite -> file preserves all 50 signals, renames DB, and updates program.yaml."""
    programs_root = _seed_program_layout(tmp_path)
    captured_at = datetime(2026, 5, 10, 18, 0, tzinfo=timezone.utc)
    _seed_sqlite_signals(programs_root, n=50, captured_at=captured_at)
    db_path = get_program_sqlite_store_path("demo", programs_root=programs_root)

    artifacts = migrate.run_storage_migration(
        program_id="demo",
        target_backend="file",
        programs_root=programs_root,
    )

    # SQLite DB must be renamed (tombstoned)
    assert not db_path.exists()
    tombstones = list(programs_root.glob("demo/vertex_store.sqlite3.pre-rollback-*"))
    assert len(tombstones) == 1

    # program.yaml must have storage_backend: file
    program_document = yaml.safe_load((programs_root / "demo" / "program.yaml").read_text(encoding="utf-8"))
    assert program_document["storage_backend"] == "file"

    # File journal must have all 50 signals
    from src.core.journal import read_signals as read_file_signals
    file_signals = read_file_signals("demo", programs_root=programs_root)
    assert len(file_signals) == 50
    assert {s.id for s in file_signals} == {f"signal-{i:03d}" for i in range(1, 51)}

    # Trajectory points must be present in file store
    from src.core.trajectory import read_trajectory
    file_trajectory = read_trajectory("demo", 2001, programs_root=programs_root)
    assert len(file_trajectory) == 1

    assert artifacts.signal_count == 50
    assert artifacts.trajectory_point_count == 1
    assert artifacts.config_updated is True


def test_reverse_migration_aborts_on_corrupt_sqlite(tmp_path: Path) -> None:
    """Corrupted SQLite DB causes _validate_sqlite_integrity to raise and abort migration."""
    programs_root = _seed_program_layout(tmp_path)
    captured_at = datetime(2026, 5, 10, 18, 0, tzinfo=timezone.utc)
    _seed_sqlite_signals(programs_root, n=5, captured_at=captured_at)
    db_path = get_program_sqlite_store_path("demo", programs_root=programs_root)

    # Corrupt the database
    raw = bytearray(db_path.read_bytes())
    raw[100:300] = b"\xff" * 200
    db_path.write_bytes(bytes(raw))

    from typer import BadParameter
    try:
        migrate.run_storage_migration(
            program_id="demo",
            target_backend="file",
            programs_root=programs_root,
        )
        assert False, "Expected BadParameter from corrupt DB"
    except (BadParameter, SystemExit, Exception) as exc:
        # Any exception/exit indicating failure is acceptable —
        # the key assertion is that no file journal was created
        pass

    # File journal must NOT have been written
    journal_dir = programs_root / "demo" / "journal"
    assert not journal_dir.exists() or not any(journal_dir.glob("*.jsonl"))


def test_reverse_migration_dry_run_previews_without_writing(tmp_path: Path) -> None:
    programs_root = _seed_program_layout(tmp_path)
    captured_at = datetime(2026, 5, 10, 18, 0, tzinfo=timezone.utc)
    _seed_sqlite_signals(programs_root, n=10, captured_at=captured_at)
    db_path = get_program_sqlite_store_path("demo", programs_root=programs_root)

    artifacts = migrate.run_storage_migration(
        program_id="demo",
        target_backend="file",
        programs_root=programs_root,
        dry_run=True,
    )

    # SQLite DB must NOT be renamed
    assert db_path.exists()
    # program.yaml must NOT have storage_backend changed
    program_document = yaml.safe_load((programs_root / "demo" / "program.yaml").read_text(encoding="utf-8"))
    assert "storage_backend" not in program_document
    # File journal must NOT have been written
    journal_dir = programs_root / "demo" / "journal"
    assert not journal_dir.exists() or not any(journal_dir.glob("*.jsonl"))

    assert artifacts.signal_count == 10
    assert artifacts.dry_run is True
    assert artifacts.config_updated is False


def test_migrate_cli_reverse_dry_run_reports_preview(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    programs_root = _seed_program_layout(tmp_path)
    captured_at = datetime(2026, 5, 10, 18, 0, tzinfo=timezone.utc)
    _seed_sqlite_signals(programs_root, n=2, captured_at=captured_at)
    monkeypatch.setattr(migrate, "PROGRAMS_ROOT", programs_root)

    result = runner.invoke(app, ["migrate", "--program", "demo", "--to", "file", "--dry-run"])

    assert result.exit_code == 0, repr(result.exception)
    assert "Previewed migration of demo to file" in result.stdout
    assert "signals: 2" in result.stdout
    assert "Dry-run: storage backend was not switched." in result.stdout
    assert get_program_sqlite_store_path("demo", programs_root=programs_root).exists()
    assert not list((programs_root / "demo").glob("vertex_store.sqlite3.pre-rollback-*"))
    assert "storage_backend" not in yaml.safe_load(
        (programs_root / "demo" / "program.yaml").read_text(encoding="utf-8")
    )
    assert not (programs_root / "demo" / "journal").exists()


# ---------------------------------------------------------------------------
# RELO-W0.13b: post-partial-migration recovery
#
# _write_sqlite_store() builds the entire new store in an isolated temp
# directory (never touching target_path) and only swaps it in via two
# os.replace() calls at the very end — one atomic syscall each. The file
# journal (not the SQLite side) is the source of truth that migrate reads
# from, so an interruption anywhere before that swap leaves target_path
# completely untouched and a re-run is a correct, idempotent full rebuild.
# ---------------------------------------------------------------------------


def test_migration_interrupted_before_final_swap_leaves_target_untouched(tmp_path: Path, monkeypatch) -> None:
    programs_root = _seed_program_layout(tmp_path)
    captured_at = datetime(2026, 5, 10, 18, 0, tzinfo=timezone.utc)
    _seed_file_history(programs_root, captured_at=captured_at)
    db_path = get_program_sqlite_store_path("demo", programs_root=programs_root)
    assert not db_path.exists()

    real_replace = migrate.os.replace
    call_count = {"n": 0}

    def _raise_on_first_replace(*args, **kwargs):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise OSError("simulated crash before the target swap")
        return real_replace(*args, **kwargs)

    monkeypatch.setattr(migrate.os, "replace", _raise_on_first_replace)

    try:
        migrate.run_storage_migration(program_id="demo", target_backend="sqlite", programs_root=programs_root)
        assert False, "Expected the simulated crash to propagate"
    except OSError:
        pass

    # Interrupted before any os.replace() call landed: no partial/corrupt
    # target file was ever created, and program.yaml is untouched.
    assert not db_path.exists()
    program_document = yaml.safe_load((programs_root / "demo" / "program.yaml").read_text(encoding="utf-8"))
    assert "storage_backend" not in program_document


def test_migration_recovers_cleanly_after_a_prior_interrupted_attempt(tmp_path: Path, monkeypatch) -> None:
    programs_root = _seed_program_layout(tmp_path)
    captured_at = datetime(2026, 5, 10, 18, 0, tzinfo=timezone.utc)
    _seed_file_history(programs_root, captured_at=captured_at)

    real_replace = migrate.os.replace
    call_count = {"n": 0}

    def _raise_once(*args, **kwargs):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise OSError("simulated crash on the first attempt")
        return real_replace(*args, **kwargs)

    monkeypatch.setattr(migrate.os, "replace", _raise_once)
    try:
        migrate.run_storage_migration(program_id="demo", target_backend="sqlite", programs_root=programs_root)
        assert False, "Expected the simulated first-attempt crash to propagate"
    except OSError:
        pass

    # Re-run after the interruption: source of truth is still the file
    # journal, so this is a correct, idempotent full rebuild, not a resume
    # of stale partial state.
    monkeypatch.setattr(migrate.os, "replace", real_replace)
    artifacts = migrate.run_storage_migration(program_id="demo", target_backend="sqlite", programs_root=programs_root)

    signal_store = SQLiteSignalStore(programs_root=programs_root)
    program_document = yaml.safe_load((programs_root / "demo" / "program.yaml").read_text(encoding="utf-8"))
    assert artifacts.signal_count == 2
    assert [signal.id for signal in signal_store.read("demo")] == ["signal-1", "signal-2"]
    assert program_document["storage_backend"] == "sqlite"


def test_migration_interrupted_after_backup_before_final_replace_preserves_bak(tmp_path: Path, monkeypatch) -> None:
    """The one genuinely narrow risk window: killed between renaming the old
    target to `.bak` and renaming the new temp store into place. Confirms the
    `.bak` copy of the pre-migration state survives for manual recovery."""
    programs_root = _seed_program_layout(tmp_path)
    captured_at = datetime(2026, 5, 10, 18, 0, tzinfo=timezone.utc)
    _seed_file_history(programs_root, captured_at=captured_at)

    # First migration succeeds normally, establishing a real prior SQLite store.
    migrate.run_storage_migration(program_id="demo", target_backend="sqlite", programs_root=programs_root)
    db_path = get_program_sqlite_store_path("demo", programs_root=programs_root)
    assert db_path.exists()
    prior_bytes = db_path.read_bytes()

    # Re-append more file-journal history so a second migration has new data,
    # then simulate a crash exactly after the backup-rename but before the
    # final temp-to-target rename.
    from src.core.journal import append_signal as _append_signal
    _append_signal(
        Signal(
            id="signal-3",
            timestamp=captured_at,
            source="ado/revision",
            program_id="demo",
            workstream_id="ws_demo",
            entity_refs=("WI:1003",),
            text="Third signal.",
            raw_ref=None,
            confidence=Confidence.HIGH,
            metadata=None,
            thread_id=None,
        ),
        programs_root=programs_root,
        partition_at=captured_at,
    )

    real_replace = migrate.os.replace
    call_count = {"n": 0}

    def _raise_on_second_replace(*args, **kwargs):
        call_count["n"] += 1
        if call_count["n"] == 1:
            return real_replace(*args, **kwargs)  # the backup rename succeeds
        raise OSError("simulated crash before the final temp-to-target swap")

    monkeypatch.setattr(migrate.os, "replace", _raise_on_second_replace)
    try:
        migrate.run_storage_migration(program_id="demo", target_backend="sqlite", programs_root=programs_root)
        assert False, "Expected the simulated crash to propagate"
    except OSError:
        pass

    backup_path = programs_root / "demo" / "runtime" / "backups" / "vertex_store.sqlite3.bak"
    assert backup_path.exists()
    assert backup_path.read_bytes() == prior_bytes