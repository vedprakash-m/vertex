from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from cli import app
import src.commands.report as report_module
from src.commands.confirm import confirm_issue
from src.commands.report import generate_report_draft
from src.core.draft_artifact_store import load_draft_state
from src.core.models import Revision, RiskLevel, WorkItem
from src.core.program_fact_store import ProgramFactInput, ProgramFactStore
from tests.support.report_test_setup import disable_kusto_in_report_copy, stage_v2_report_workspace
from tests.support.synthetic_report_source import EDITION_NAME, build_synthetic_report_source


def _sample_items(as_of: datetime) -> tuple[WorkItem, ...]:
    return (
        WorkItem(
            id=900001,
            type="Feature",
            title="Synthetic Deployment Readiness Feature",
            state="Active",
            assigned_to="Owner One",
            assigned_to_email="owner1@example.test",
            area_path="ExampleProject\\Acme\\Deployment",
            iteration_path="ExampleProject\\Sprint 1",
            target_date=date(2026, 6, 15),
            risk_level=RiskLevel.MEDIUM,
            tags=["acme"],
            custom_fields={},
            revisions=[
                Revision(
                    work_item_id=900001,
                    rev_number=1,
                    changed_by="Owner One",
                    changed_by_email="owner1@example.test",
                    changed_date=as_of,
                    fields_changed={"State": ("Proposed", "Active")},
                )
            ],
            comments=[],
            fetched_at=as_of,
        ),
    )


def _snapshot_tree(root: Path) -> dict[str, tuple[str, int]]:
    if not root.exists():
        return {}
    return {
        path.relative_to(root).as_posix(): (
            hashlib.sha256(path.read_bytes()).hexdigest(),
            path.stat().st_mtime_ns,
        )
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


@pytest.mark.parametrize("command", ("report", "confirm", "enrich", "actuate"))
def test_cli_dry_run_invocations_snapshot_startup_state(command: str) -> None:
    import cli

    ctx = SimpleNamespace(invoked_subcommand=command)
    argv = [command, "--dry-run"]

    assert cli._should_snapshot_readonly_invocation(ctx, argv)
    assert cli._should_skip_scheduled_db_maintenance(ctx, argv)


def test_context_extract_dry_run_does_not_open_database_snapshot() -> None:
    import cli

    ctx = SimpleNamespace(invoked_subcommand="context")

    assert not cli._should_snapshot_readonly_invocation(
        ctx,
        ["context", "extract", "--edition", "demo_weekly", "--issue", "1", "--dry-run"],
    )


@pytest.mark.parametrize("subcommand", ("show", "study", "vertical-evaluate", "w6"))
def test_readiness_read_only_subcommands_snapshot_startup_state(subcommand: str) -> None:
    import cli

    ctx = SimpleNamespace(invoked_subcommand="readiness")

    assert cli._should_snapshot_readonly_invocation(ctx, ["readiness", subcommand])


@pytest.mark.parametrize("subcommand", ("fetch", "write-new"))
def test_readiness_writing_subcommands_do_not_snapshot_startup_state(
    subcommand: str,
) -> None:
    import cli

    ctx = SimpleNamespace(invoked_subcommand="readiness")
    argv = ["readiness", subcommand]

    assert not cli._should_snapshot_readonly_invocation(ctx, argv)
    assert not cli._should_skip_scheduled_db_maintenance(ctx, argv)


def test_generate_report_draft_fresh_dry_run_does_not_create_protected_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    archive_root = workspace / "archive"
    db_root = workspace / "vertex-db"
    monkeypatch.setenv("VERTEX_DB_PATH", str(db_root))
    protected_paths = (
        db_root,
        programs_root / "acme" / "overrides",
        programs_root / "acme" / "narratives",
        programs_root / "acme" / "ledger",
        programs_root / "acme" / "journal",
        programs_root / "acme" / "archive",
        programs_root / "acme" / "_feedback",
        archive_root,
    )
    before = {path: _snapshot_tree(path) for path in protected_paths}
    review_status_file = (
        programs_root
        / "acme"
        / "publications"
        / EDITION_NAME
        / "review_status.yaml"
    )

    generate_report_draft(
        edition_name=EDITION_NAME,
        issue_number=1,
        dry_run=True,
        as_of=datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc),
        reports_root=reports_root,
        archive_root=archive_root,
        programs_root=programs_root,
        work_item_loader=lambda _bundle, ts: (_sample_items(ts), 0),
        open_browser=False,
        correlation_id="fresh-dry-run-s2",
    )

    assert {path: _snapshot_tree(path) for path in protected_paths} == before
    assert not review_status_file.exists()


@pytest.mark.parametrize(
    "extra_args",
    (
        ("--no-ai",),
        ("--no-ai", "--ai-review"),
        ("--stdout",),
        ("--stdout", "--verbose"),
        ("--projector-preview",),
    ),
)
def test_report_cli_dry_run_preflight_preserves_protected_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    extra_args: tuple[str, ...],
) -> None:
    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    archive_root = workspace / "archive"
    db_root = workspace / "vertex-db"
    monkeypatch.setenv("VERTEX_DB_PATH", str(db_root))
    monkeypatch.setattr(report_module, "PROGRAMS_ROOT", programs_root)
    monkeypatch.setattr(report_module, "REPORTS_ROOT", reports_root)
    monkeypatch.setattr(report_module, "ARCHIVE_ROOT", archive_root)
    monkeypatch.setattr(
        report_module,
        "_load_live_work_items",
        lambda _bundle, timestamp: (_sample_items(timestamp), 0),
    )
    monkeypatch.setattr(report_module.webbrowser, "open", lambda *_args, **_kwargs: False)
    store = ProgramFactStore("acme", db_root=db_root)
    store.initialize()
    protected_paths = (
        db_root,
        programs_root / "acme" / "ledger",
        programs_root / "acme" / "overrides",
        programs_root / "acme" / "narratives",
        programs_root / "acme" / "journal",
        programs_root / "acme" / "archive",
        archive_root,
    )
    before = {path: _snapshot_tree(path) for path in protected_paths}

    result = CliRunner().invoke(
        app,
        [
            "report",
            "--edition",
            EDITION_NAME,
            "--issue",
            "1",
            "--dry-run",
            *extra_args,
        ],
    )

    assert result.exit_code == 3, result.output + repr(result.exception)
    assert {path: _snapshot_tree(path) for path in protected_paths} == before


def test_report_and_confirm_dry_run_reuse_legacy_pin_without_touching_live_db(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    archive_root = workspace / "archive"
    db_root = workspace / "vertex-db"
    monkeypatch.setenv("VERTEX_DB_PATH", str(db_root))
    as_of = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    store = ProgramFactStore("acme", db_root=db_root)
    store.initialize()
    pin = store.pin_snapshot(
        metadata={"edition_name": EDITION_NAME, "issue_number": 1},
        created_at=as_of,
    )
    legacy_snapshot_id = "f5b3bd71-8e0a-41b7-bd70-79d4bbf6f8d7"
    with sqlite3.connect(store.db_path) as connection:
        connection.execute(
            "UPDATE program_fact_snapshot_members SET snapshot_id = ? WHERE snapshot_id = ?",
            (legacy_snapshot_id, pin.snapshot_id),
        )
        connection.execute(
            "UPDATE program_fact_snapshot_pins SET snapshot_id = ? WHERE snapshot_id = ?",
            (legacy_snapshot_id, pin.snapshot_id),
        )
    protected_paths = (
        db_root,
        programs_root / "acme" / "overrides",
        programs_root / "acme" / "narratives",
        programs_root / "acme" / "ledger",
        programs_root / "acme" / "journal",
        programs_root / "acme" / "archive",
        programs_root / "acme" / "_feedback",
        archive_root,
    )
    before = {path: _snapshot_tree(path) for path in protected_paths}

    generate_report_draft(
        edition_name=EDITION_NAME,
        issue_number=1,
        dry_run=True,
        as_of=as_of,
        reports_root=reports_root,
        archive_root=archive_root,
        programs_root=programs_root,
        work_item_loader=lambda _bundle, ts: (_sample_items(ts), 0),
        open_browser=False,
        correlation_id="seeded-dry-run-s2",
    )

    assert {path: _snapshot_tree(path) for path in protected_paths} == before
    draft_state = load_draft_state(
        EDITION_NAME,
        issue_number=1,
        programs_root=programs_root,
    )
    assert draft_state["program_fact_snapshot"]["snapshot_id"] == legacy_snapshot_id
    assert draft_state["program_fact_snapshot"]["ephemeral"] is False
    before_confirm = {path: _snapshot_tree(path) for path in protected_paths}

    confirm_issue(
        EDITION_NAME,
        issue_number=1,
        dry_run=True,
        reports_root=reports_root,
        archive_root=archive_root,
        programs_root=programs_root,
    )

    assert {path: _snapshot_tree(path) for path in protected_paths} == before_confirm
