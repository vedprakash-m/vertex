from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys

import pytest

from tests.support.confirm_test_flow import cli_choice, confirm_test_flow  # noqa: F401
import yaml

from src.commands.report import generate_report_draft
from src.core.narrative_store import get_narratives_dir
from src.core.overrides_store import get_overrides_path
from src.core.program_fact_store import ProgramFactStore
from tests.support.report_test_setup import disable_kusto_in_report_copy, stage_v2_report_workspace
from tests.support.synthetic_report_source import EDITION_NAME, build_synthetic_report_source
from tests.unit.test_commands_confirm import _confirmable_items, _seed_high_risk_signal_coverage


_REPO_ROOT = Path(__file__).resolve().parents[2]


def _stage_qg8_sandbox_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[Path, Path, Path, Path]:
    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    archive_root = workspace / "archive"
    db_root = workspace / "vertex-db"
    ProgramFactStore("acme", db_root=db_root).initialize()
    monkeypatch.setenv("VERTEX_DB_PATH", str(db_root))

    as_of = datetime(2026, 5, 5, 18, 0, tzinfo=timezone.utc)
    _seed_high_risk_signal_coverage(programs_root, captured_at=as_of)

    generate_report_draft(
        edition_name=EDITION_NAME,
        issue_number=1,
        dry_run=False,
        as_of=as_of,
        reports_root=reports_root,
        archive_root=archive_root,
        programs_root=programs_root,
        work_item_loader=lambda _bundle, ts: (_confirmable_items(ts), 0),
        open_browser=False,
    )

    overrides_path = get_overrides_path(
        EDITION_NAME, reports_root, issue_number=1, programs_root=programs_root,
    )
    overrides_payload = yaml.safe_load(overrides_path.read_text(encoding="utf-8"))
    overrides_payload["decision_strip_ack"] = {
        "no_leadership_ask": True,
        "reason": "Synthetic test ack for QG-8 isolation check.",
    }
    first_planted = False
    for scorecard in overrides_payload["scorecards"].values():
        for dimension in scorecard.values():
            if not first_planted:
                dimension["risk"] = "unknown"
                first_planted = True
            else:
                dimension["risk"] = "low"
    assert first_planted, "Expected at least one scorecard dimension to plant QG-8 unknown risk"
    overrides_path.write_text(yaml.safe_dump(overrides_payload, sort_keys=False, allow_unicode=True), encoding="utf-8")

    narratives_dir = get_narratives_dir(
        EDITION_NAME, 1, reports_root, programs_root=programs_root,
    )
    for narrative_path in list(narratives_dir.glob("ws_*.md")) + list(narratives_dir.glob("chapter_*.md")):
        narrative_path.write_text(
            "Execution is tracking to plan this week. No new leadership decision is required today.",
            encoding="utf-8",
        )
    (narratives_dir / "exec_summary.md").write_text(
        "The release remains conditional. Deployment parity and service performance remain the next leadership decisions.",
        encoding="utf-8",
    )

    knowledge_root = workspace / "knowledge"
    knowledge_root.mkdir(parents=True, exist_ok=True)
    return workspace, programs_root / "acme", db_root / "acme" / "vertex.sqlite3", knowledge_root


@pytest.mark.parametrize("subcommand", ["publish-gate", "confirm"])
@pytest.mark.parametrize("use_force", [False, True])
def test_qg8_planted_unknown_blocks_real_path_in_s0_sandbox(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    subcommand: str,
    use_force: bool,
) -> None:
    from scripts.safety_sandbox import SandboxCopySpec, run_sandbox

    _workspace, program_home, fact_db, knowledge_root = _stage_qg8_sandbox_source(tmp_path, monkeypatch)
    run_root = tmp_path / f"sandbox-{subcommand}-{use_force}"
    spec = SandboxCopySpec(
        run_root=run_root,
        repo_root=_REPO_ROOT,
        program_id="acme",
        program_home=program_home,
        fact_db=fact_db,
        knowledge_root=knowledge_root,
        edition_id=EDITION_NAME,
        issue_number=1,
    )

    cli_args = [subcommand, "--edition", EDITION_NAME, "--issue", "1"]
    if use_force:
        cli_args.append("--force")
    if subcommand == "confirm":
        cli_args = cli_choice(cli_args, EDITION_NAME, 1, _workspace / "reports", _workspace / "archive", program_home.parent)

    child_code = (
        "import json, sys\n"
        "from typer.testing import CliRunner\n"
        "import cli\n"
        "result = CliRunner().invoke(cli.app, json.loads(sys.argv[1]))\n"
        "sys.stdout.write(result.stdout or '')\n"
        "sys.stderr.write(result.stderr or '')\n"
        "raise SystemExit(result.exit_code)\n"
    )
    result = run_sandbox(
        spec,
        command=[sys.executable, "-c", child_code, __import__("json").dumps(cli_args)],
        cwd=_REPO_ROOT,
    )

    assert result.command_started is True
    assert not result.path_escapes
    assert result.returncode != 0, result.stdout + result.stderr
    combined = result.stdout + "\n" + result.stderr
    assert "Missing risk levels" in combined or "QG-8" in combined, combined
    assert not result.protected_changes, f"Blocked {subcommand} wrote protected state: {result.protected_changes}"
    assert not (run_root / "programs" / "acme" / "archive" / EDITION_NAME / "issue_001").exists()
    assert not (run_root / "programs" / "acme" / "archive" / EDITION_NAME / "index.json").exists()
