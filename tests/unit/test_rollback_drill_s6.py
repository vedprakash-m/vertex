from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from cli import app
from src.commands.rollback import _run_rollback_drill
from src.core.checkpoint_store import create_checkpoint_snapshot
from tests.support.report_test_setup import disable_kusto_in_report_copy, stage_v2_report_workspace
from tests.support.synthetic_report_source import EDITION_NAME, build_synthetic_report_source


def test_rollback_drill_uses_dot_rollback_sandbox_and_cleans_up(tmp_path: Path) -> None:
    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    checkpoint_dir = create_checkpoint_snapshot(
        "acme",
        issue_number=1,
        programs_root=programs_root,
    )

    status, sandbox_dir, warning = _run_rollback_drill(
        program_id="acme",
        checkpoint_path=checkpoint_dir,
        programs_root=programs_root,
    )

    assert status == "passed", warning
    assert sandbox_dir.parent.name == ".rollback_sandbox"
    assert sandbox_dir.parent.parent == programs_root.parent
    assert sandbox_dir.name.startswith("acme_")
    assert not sandbox_dir.exists()


def test_rollback_drill_cli_reports_dot_rollback_sandbox_path(tmp_path: Path) -> None:
    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    create_checkpoint_snapshot(
        "acme",
        issue_number=1,
        programs_root=programs_root,
    )

    result = CliRunner().invoke(
        app,
        ["rollback", "--edition", EDITION_NAME, "--drill", "--programs-root", str(programs_root)],
    )

    assert result.exit_code == 0, result.output
    assert ".rollback_sandbox" in result.output.replace("\\", "/")
