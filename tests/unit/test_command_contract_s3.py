from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

import pytest
from typer.testing import CliRunner

import cli
from cli import app
from src.core.models import Revision, RiskLevel, WorkItem
from src.core.models_v2 import ActionItem, ActionSourceType, ActionStatus
from src.core.action_tracker import append_action
from tests.support.report_test_setup import disable_kusto_in_report_copy, stage_v2_report_workspace
from tests.support.synthetic_report_source import EDITION_NAME, build_synthetic_report_source


_REPO_ROOT = Path(__file__).resolve().parents[2]


def _snapshot_hashes(root: Path) -> dict[str, str]:
    if not root.exists():
        return {}
    entries: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        # Opening a WAL SQLite DB creates transient -shm / empty -wal sidecars.
        if path.name.endswith("-shm") or (path.name.endswith("-wal") and path.stat().st_size == 0):
            continue
        entries[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return entries


def _snapshot_hashes_including_sidecars(root: Path) -> dict[str, str]:
    if not root.exists():
        return {}
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _stage_workspace(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    from src.core.program_fact_store import ProgramFactStore

    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    db_root = workspace / "vertex-db"
    db_root.mkdir(parents=True, exist_ok=True)
    ProgramFactStore("acme", db_root=db_root).initialize()
    return workspace, programs_root, reports_root, db_root


@pytest.mark.parametrize("option", ["--metric-bindings", "--operator-gates"])
def test_metric_binding_doctor_intent_uses_live_store_without_db_maintenance(option: str) -> None:
    class _Ctx:
        invoked_subcommand = "doctor"

    argv = ["doctor", option]
    assert cli._should_snapshot_readonly_invocation(_Ctx(), argv) is False
    assert cli._should_skip_scheduled_db_maintenance(_Ctx(), argv) is True


def _run_cli_with_socket_guard(
    workspace: Path,
    args: list[str],
    *,
    block_network: bool = True,
) -> subprocess.CompletedProcess[str]:
    script = (
        "import os, socket, sys\n"
        "from typer.testing import CliRunner\n"
        "import cli\n"
        "if sys.argv[1] == '1':\n"
        "    def _deny(*_a, **_kw):\n"
        "        raise AssertionError('Unexpected network/socket call in offline command')\n"
        "    socket.create_connection = _deny\n"
        "    socket.socket.connect = _deny\n"
        "    socket.getaddrinfo = _deny\n"
        "result = CliRunner().invoke(cli.app, sys.argv[2:])\n"
        "sys.stdout.write(result.stdout or '')\n"
        "sys.stderr.write(result.stderr or '')\n"
        "if result.exception and not isinstance(result.exception, SystemExit):\n"
        "    raise result.exception\n"
        "raise SystemExit(result.exit_code)\n"
    )
    env = os.environ.copy()
    env["VERTEX_PROGRAMS_ROOT"] = str(workspace / "programs")
    env["VERTEX_DB_PATH"] = str(workspace / "vertex-db")
    env["PYTHONPATH"] = str(_REPO_ROOT)
    env["PYTHONUTF8"] = "1"
    return subprocess.run(
        [sys.executable, "-c", script, "1" if block_network else "0", *args],
        cwd=_REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_plain_doctor_is_offline_and_write_free_by_default(tmp_path: Path) -> None:
    workspace, _programs_root, _reports_root, _db_root = _stage_workspace(tmp_path)
    from src.core._db import open_program_db
    from src.core.analytics_store import _ensure_schema as ensure_analytics_schema
    from src.core.ledger.program_views import _ensure_schema as ensure_projection_schema

    analytics_db = workspace / "programs" / "acme" / "runtime" / "vertex_analytics.sqlite3"
    with open_program_db(analytics_db) as connection:
        ensure_analytics_schema(connection)
    projection_db = workspace / "programs" / "acme" / "ledger" / "projections" / "current.sqlite3"
    with open_program_db(projection_db) as connection:
        ensure_projection_schema(connection)
    for database_path in (analytics_db, projection_db):
        for suffix in ("-wal", "-shm", "-journal"):
            Path(f"{database_path}{suffix}").unlink(missing_ok=True)
    before = _snapshot_hashes_including_sidecars(workspace)

    proc = _run_cli_with_socket_guard(
        workspace,
        ["doctor", "--edition", EDITION_NAME, "--format", "json"],
        block_network=True,
    )

    assert "Unexpected network/socket call" not in proc.stderr + proc.stdout
    assert proc.returncode in {0, 1}, proc.stdout + proc.stderr
    assert _snapshot_hashes_including_sidecars(workspace) == before


def test_doctor_live_flag_is_accepted_and_write_free(tmp_path: Path) -> None:
    workspace, _programs_root, _reports_root, _db_root = _stage_workspace(tmp_path)
    before = _snapshot_hashes(workspace)

    proc = _run_cli_with_socket_guard(
        workspace,
        ["doctor", "--edition", EDITION_NAME, "--live", "--format", "json"],
        block_network=True,
    )

    assert "No such option: --live" not in proc.stderr + proc.stdout
    assert _snapshot_hashes(workspace) == before


def test_plain_doctor_rollup_reflects_failing_sub_check(tmp_path: Path) -> None:
    workspace, programs_root, _reports_root, _db_root = _stage_workspace(tmp_path)
    # Plant a failing action-owner hygiene issue so `doctor --actions` fails.
    from datetime import datetime, timezone

    now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    append_action(
        "acme",
        ActionItem(
            id="act-unknown-owner",
            program_id="acme",
            text="Action missing valid owner",
            owner_alias="unknown",
            due_date=now.date(),
            status=ActionStatus.OPEN,
            source_signal_id="sig-1",
            source_type=ActionSourceType.MEETING_TRANSCRIPT,
            linked_work_item_ids=(),
            linked_claim_id=None,
            linked_risk_id=None,
            workstream_id=None,
            created_at=now,
            resolved_at=None,
            resolution_note=None,
        ),
        programs_root=programs_root,
    )

    actions_proc = _run_cli_with_socket_guard(
        workspace,
        ["doctor", "--edition", EDITION_NAME, "--actions", "--format", "json"],
        block_network=True,
    )
    assert actions_proc.returncode == 1, actions_proc.stdout + actions_proc.stderr

    plain_proc = _run_cli_with_socket_guard(
        workspace,
        ["doctor", "--edition", EDITION_NAME, "--format", "json"],
        block_network=True,
    )
    assert plain_proc.returncode == 1, plain_proc.stdout + plain_proc.stderr
    payload = json.loads(plain_proc.stdout)
    assert payload.get("overall_status", payload.get("status")) != "HEALTHY"


def test_doctor_context_writes_context_gaps_only_with_record_flag(tmp_path: Path) -> None:
    workspace, programs_root, _reports_root, _db_root = _stage_workspace(tmp_path)
    # Seed workstream_registry.yaml missing deep_context fields so context_checks detects gaps.
    (programs_root / "acme" / "workstream_registry.yaml").write_text(
        "workstreams:\n  - id: deployment_readiness\n    name: Deployment Readiness\n",
        encoding="utf-8",
    )
    gaps_path = programs_root / "acme" / "_feedback" / "context_gaps.jsonl"
    if gaps_path.exists():
        gaps_path.unlink()
    before_programs = _snapshot_hashes(programs_root)

    dry_proc = _run_cli_with_socket_guard(
        workspace,
        ["doctor", "--edition", EDITION_NAME, "--context", "--format", "json"],
        block_network=True,
    )
    assert dry_proc.returncode in {0, 2, 3}, dry_proc.stdout + dry_proc.stderr
    assert not gaps_path.exists(), "doctor --context without --record must not write context_gaps.jsonl"
    assert _snapshot_hashes(programs_root) == before_programs

    rec_proc = _run_cli_with_socket_guard(
        workspace,
        ["doctor", "--edition", EDITION_NAME, "--context", "--record", "--format", "json"],
        block_network=True,
    )
    assert rec_proc.returncode in {0, 2, 3}, rec_proc.stdout + rec_proc.stderr
    assert gaps_path.is_file() and gaps_path.read_text(encoding="utf-8").strip()


def test_config_validate_and_readiness_show_are_offline_and_write_free(tmp_path: Path) -> None:
    workspace, _programs_root, _reports_root, _db_root = _stage_workspace(tmp_path)
    before = _snapshot_hashes(workspace)

    cfg_proc = _run_cli_with_socket_guard(
        workspace,
        ["config", "validate", "--edition", EDITION_NAME, "--format", "json"],
        block_network=True,
    )
    assert "Unexpected network/socket call" not in cfg_proc.stderr + cfg_proc.stdout
    assert cfg_proc.returncode in {0, 1}, cfg_proc.stdout + cfg_proc.stderr
    assert _snapshot_hashes(workspace) == before

    readiness_proc = _run_cli_with_socket_guard(
        workspace,
        ["readiness", "show", "--program", "acme"],
        block_network=True,
    )
    assert "Unexpected network/socket call" not in readiness_proc.stderr + readiness_proc.stdout
    assert _snapshot_hashes(workspace) == before


def test_freshness_writes_only_two_artifacts_in_resolved_issue_output_dir(
    tmp_path: Path,
) -> None:
    workspace, _programs_root, _reports_root, _db_root = _stage_workspace(tmp_path)
    from src.core._db import open_program_db

    auxiliary_db = workspace / "programs" / "acme" / "ledger" / "acme-index.sqlite3"
    with open_program_db(auxiliary_db) as connection:
        connection.execute("CREATE TABLE marker (value TEXT)")
    before = _snapshot_hashes(workspace)

    script = (
        "import os\n"
        "from pathlib import Path\n"
        "from datetime import datetime, timezone\n"
        "from typer.testing import CliRunner\n"
        "import cli\n"
        "from src.commands import freshness as freshness_mod\n"
        "from src.core._db import open_program_db\n"
        "from src.core.models import Revision, RiskLevel, WorkItem\n"
        "from src.core.workspace_lease import cooperative_capture_fence\n"
        "now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)\n"
        "fake_item = WorkItem(\n"
        "    id=101, type='Feature', title='Synthetic Feature', state='Active',\n"
        "    assigned_to='Owner One', assigned_to_email='owner1@example.test',\n"
        "    area_path='ExampleProject\\\\Acme\\\\Deployment', iteration_path='ExampleProject\\\\Sprint 1',\n"
        "    target_date=now.date(), risk_level=RiskLevel.MEDIUM, tags=['acme'],\n"
        "    custom_fields={'changed_date': now.isoformat()},\n"
        "    revisions=[Revision(work_item_id=101, rev_number=1, changed_by='Owner One', changed_by_email='owner1@example.test', changed_date=now, fields_changed={'State': ('Proposed', 'Active')})],\n"
        "    comments=[], fetched_at=now,\n"
        ")\n"
        "freshness_mod._load_live_freshness_items = lambda *_a, **_kw: ((fake_item,), 1)\n"
        "original_preflight = cli._preflight_freshness_workspace\n"
        "def preflight_with_read_side_effects():\n"
        "    original_preflight()\n"
        "    programs_root = Path(os.environ['VERTEX_PROGRAMS_ROOT'])\n"
        "    with cooperative_capture_fence(programs_root.parent / 'knowledge'):\n"
        "        with open_program_db(programs_root / 'acme' / 'ledger' / 'acme-index.sqlite3') as connection:\n"
        "            connection.execute(\"INSERT INTO marker (value) VALUES ('read-side-effect')\")\n"
        "cli._preflight_freshness_workspace = preflight_with_read_side_effects\n"
        "result = CliRunner().invoke(cli.app, ['freshness', '--edition', 'acme_weekly'])\n"
        "if result.exception and not isinstance(result.exception, SystemExit):\n"
        "    raise result.exception\n"
        "raise SystemExit(result.exit_code)\n"
    )
    env = os.environ.copy()
    env["VERTEX_PROGRAMS_ROOT"] = str(workspace / "programs")
    env["VERTEX_DB_PATH"] = str(workspace / "vertex-db")
    env["PYTHONPATH"] = str(_REPO_ROOT)
    env["PYTHONUTF8"] = "1"
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=_REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode in {0, 2, 3}, proc.stdout + proc.stderr

    after = _snapshot_hashes(workspace)
    changed_or_created = sorted(
        path for path in (before.keys() | after.keys()) if before.get(path) != after.get(path)
    )
    allowed = {
        f"programs/acme/publications/{EDITION_NAME}/issue_001/issue_001.freshness.md",
        f"programs/acme/publications/{EDITION_NAME}/issue_001/issue_001.freshness.html",
    }
    assert set(changed_or_created).issubset(allowed) and set(changed_or_created) == allowed, changed_or_created
