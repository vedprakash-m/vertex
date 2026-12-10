from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import typer

from src.commands.admin_fact_store_flip import run_fact_store_flip_preview
from src.commands.decisions import decisions_link_outcome_command
from src.core.program_fact_store import ProgramFactStore
from src.core.quality_gates.state_authority import find_stray_fact_store_databases
from tests.support.report_test_setup import disable_kusto_in_report_copy, stage_v2_report_workspace
from tests.support.synthetic_report_source import EDITION_NAME, build_synthetic_report_source


_REPO_ROOT = Path(__file__).resolve().parents[2]


def test_find_stray_fact_store_databases_and_doctor_storage_flag_programs_root_parent_stray(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    db_root = workspace / "vertex-db"
    ProgramFactStore("acme", db_root=db_root).initialize()

    stray_db = workspace / "acme" / "vertex.sqlite3"
    stray_db.parent.mkdir(parents=True, exist_ok=True)
    ProgramFactStore("acme", db_root=workspace).initialize()
    assert stray_db.is_file()

    monkeypatch.setenv("VERTEX_DB_PATH", str(db_root))
    strays = find_stray_fact_store_databases("acme", programs_root=programs_root, db_root=db_root)
    assert any(path.resolve() == stray_db.resolve() for path in strays.values()), strays

    script = (
        "from typer.testing import CliRunner\n"
        "import cli\n"
        "res = CliRunner().invoke(cli.app, ['doctor', '--edition', 'acme_weekly', '--storage', '--format', 'json'])\n"
        "print(res.stdout)\n"
        "raise SystemExit(res.exit_code)\n"
    )
    env = os.environ.copy()
    env["VERTEX_PROGRAMS_ROOT"] = str(programs_root)
    env["VERTEX_DB_PATH"] = str(db_root)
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
    assert proc.returncode in {0, 1}, proc.stdout + proc.stderr
    payload = json.loads(proc.stdout)
    location_checks = [
        check for check in payload.get("checks", []) if check.get("label") == "Fact Store Location"
    ]
    assert location_checks, payload
    assert location_checks[0]["status"] in {"warn", "fail"}
    assert "acme" in json.dumps(location_checks[0]) and str(stray_db.name) in json.dumps(location_checks[0])


def test_admin_fact_store_flip_preview_does_not_default_to_programs_root_parent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    db_root = workspace / "vertex-db"
    ProgramFactStore("acme", db_root=db_root).initialize()
    monkeypatch.setenv("VERTEX_DB_PATH", str(db_root))

    run_fact_store_flip_preview(
        program_id="acme",
        edition_name=EDITION_NAME,
        editions_root=programs_root / "acme" / "editions",
        programs_root=programs_root,
        archive_root=workspace / "archive",
        reality_db_root=None,
    )

    assert not (workspace / "acme" / "vertex.sqlite3").exists()


def test_decisions_link_outcome_does_not_default_to_programs_root_parent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    db_root = workspace / "vertex-db"
    ProgramFactStore("acme", db_root=db_root).initialize()
    monkeypatch.setenv("VERTEX_DB_PATH", str(db_root))

    with pytest.raises(typer.Exit):
        decisions_link_outcome_command(
            program="acme",
            decision_id="dec-missing",
            assumption="assump-1",
            db_root=None,
            programs_root=programs_root,
        )

    assert not (workspace / "acme" / "vertex.sqlite3").exists()


@pytest.mark.parametrize(
    "relative_target",
    [
        "vertex-db/_s8_probe/vertex.sqlite3",
        "programs/_s8_probe/marker.txt",
        "_s8_probe/vertex.sqlite3",
    ],
)
def test_repo_write_guard_fails_test_writing_to_protected_repo_roots(
    tmp_path: Path,
    relative_target: str,
) -> None:
    probe_target = _REPO_ROOT / relative_target
    probe_root = _REPO_ROOT / relative_target.split("/", 1)[0]
    if probe_target.parent.exists():
        pytest.skip(f"Probe path already exists in repo: {probe_target.parent}")

    probe_test = tmp_path / "test_probe_repo_write.py"
    probe_test.write_text(
        "from pathlib import Path\n"
        "def test_plants_repo_write() -> None:\n"
        f"    target = Path(r'{probe_target}')\n"
        "    target.parent.mkdir(parents=True, exist_ok=True)\n"
        "    target.write_text('stray', encoding='utf-8')\n",
        encoding="utf-8",
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = str(_REPO_ROOT)
    env["PYTHONUTF8"] = "1"
    existed_root_before = probe_root.exists()
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-p", "tests.conftest", str(probe_test), "-q"],
            cwd=_REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
    finally:
        if probe_target.parent.exists():
            shutil.rmtree(probe_target.parent, ignore_errors=True)
        if not existed_root_before and probe_root.exists():
            try:
                probe_root.rmdir()
            except OSError:
                pass

    assert proc.returncode != 0, "Repo write guard must fail tests writing under repo vertex-db/, programs/, or <id>/"
