from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


_REPO_ROOT = Path(__file__).resolve().parents[2]
_SANDBOX_SCRIPT = _REPO_ROOT / "scripts" / "sandbox_run.py"


def _create_synthetic_source(tmp_path: Path) -> tuple[Path, Path, Path]:
    source_root = tmp_path / "source"
    programs_root = source_root / "programs"
    program_dir = programs_root / "acme"
    (program_dir / "editions").mkdir(parents=True)
    (program_dir / "overrides").mkdir(parents=True)
    (program_dir / "archive" / "acme_weekly").mkdir(parents=True)
    (program_dir / "program.yaml").write_text(
        "schema_version: '3.0'\nprogram_id: acme\nname: Acme Program\n",
        encoding="utf-8",
    )
    (program_dir / "editions" / "acme_weekly.yaml").write_text(
        "schema_version: '2.0'\nedition_id: acme_weekly\nprogram_id: acme\n",
        encoding="utf-8",
    )
    (program_dir / "overrides" / "issue_001.yaml").write_text(
        "issue_number: 1\n",
        encoding="utf-8",
    )

    db_root = source_root / "vertex-db"
    (db_root / "acme").mkdir(parents=True)
    (db_root / "acme" / "vertex.sqlite3").write_bytes(b"synthetic-db")

    knowledge_root = source_root / "knowledge"
    knowledge_root.mkdir(parents=True)
    (knowledge_root / "people_directory.yaml").write_text("people: []\n", encoding="utf-8")

    return programs_root, db_root, knowledge_root


def _link_dir(link: Path, target: Path) -> None:
    if sys.platform == "win32":
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(target)],
            check=True,
            capture_output=True,
        )
    else:
        link.symlink_to(target, target_is_directory=True)


def test_sandbox_allows_issue_output_writes_and_binds_env_before_import(tmp_path: Path) -> None:
    from scripts.sandbox_run import run_sandbox

    programs_root, db_root, knowledge_root = _create_synthetic_source(tmp_path)
    run_root = tmp_path / "sandbox-run"

    child_code = (
        "import os; from pathlib import Path; "
        "from src.core.workspace_paths import PROGRAMS_ROOT; "
        "expected_programs = Path(os.environ['VERTEX_PROGRAMS_ROOT']); "
        "assert PROGRAMS_ROOT == expected_programs; "
        "out = expected_programs / 'acme' / 'publications' / 'acme_weekly' / 'issue_001'; "
        "out.mkdir(parents=True, exist_ok=True); "
        "(out / 'issue_001.html').write_text('<html>ok</html>', encoding='utf-8')"
    )
    report = run_sandbox(
        program_id="acme",
        edition="acme_weekly",
        issue=1,
        command=[sys.executable, "-c", child_code],
        source_programs_root=programs_root,
        source_db_root=db_root,
        source_knowledge_root=knowledge_root,
        run_root=run_root,
    )

    assert report.ok is True
    assert report.exit_code == 0
    assert report.path_escapes == ()
    assert report.protected_changes == ()
    assert (run_root / "programs" / "acme" / "publications" / "acme_weekly" / "issue_001" / "issue_001.html").is_file()


@pytest.mark.parametrize(
    "relative_target",
    [
        "programs/acme/overrides/issue_001.yaml",
        "reports/acme_weekly/signal_top3_candidates.yaml",
        "vertex-db/acme/vertex.sqlite3",
        "knowledge/people_directory.yaml",
    ],
)
def test_sandbox_reports_planted_write_outside_allowlist(
    tmp_path: Path,
    relative_target: str,
) -> None:
    from scripts.sandbox_run import run_sandbox

    programs_root, db_root, knowledge_root = _create_synthetic_source(tmp_path)
    run_root = tmp_path / "sandbox-run"

    child_code = (
        "from pathlib import Path; import sys; "
        "target = Path(sys.argv[1]); "
        "target.parent.mkdir(parents=True, exist_ok=True); "
        "target.write_text('mutated', encoding='utf-8')"
    )
    planted_path = run_root / relative_target
    report = run_sandbox(
        program_id="acme",
        edition="acme_weekly",
        issue=1,
        command=[sys.executable, "-c", child_code, str(planted_path)],
        source_programs_root=programs_root,
        source_db_root=db_root,
        source_knowledge_root=knowledge_root,
        run_root=run_root,
    )

    assert report.ok is False
    assert report.exit_code != 0
    assert any(relative_target in item.replace("\\", "/") for item in report.protected_changes), report


def test_sandbox_reports_planted_path_escape_and_aborts_before_command(tmp_path: Path) -> None:
    from scripts.sandbox_run import prepare_sandbox, run_sandbox

    programs_root, db_root, knowledge_root = _create_synthetic_source(tmp_path)
    run_root = tmp_path / "sandbox-run"
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    marker = tmp_path / "command-ran.txt"

    prepare_sandbox(
        program_id="acme",
        source_programs_root=programs_root,
        source_db_root=db_root,
        source_knowledge_root=knowledge_root,
        run_root=run_root,
    )
    archive_dir = run_root / "programs" / "acme" / "archive"
    (archive_dir / "acme_weekly").rmdir()
    archive_dir.rmdir()
    _link_dir(archive_dir, outside_dir)

    child_code = "from pathlib import Path; import sys; Path(sys.argv[1]).write_text('ran', encoding='utf-8')"
    report = run_sandbox(
        program_id="acme",
        edition="acme_weekly",
        issue=1,
        command=[sys.executable, "-c", child_code, str(marker)],
        run_root=run_root,
    )

    assert report.ok is False
    assert report.exit_code != 0
    assert report.path_escapes
    assert not marker.exists(), "Sandbox must abort before executing command on path escape"


def test_sandbox_cli_json_reports_planted_protected_write(tmp_path: Path) -> None:
    programs_root, db_root, knowledge_root = _create_synthetic_source(tmp_path)
    run_root = tmp_path / "sandbox-run"
    planted = run_root / "programs" / "acme" / "overrides" / "issue_001.yaml"

    env = os.environ.copy()
    env["PYTHONPATH"] = str(_REPO_ROOT)
    result = subprocess.run(
        [
            sys.executable,
            str(_SANDBOX_SCRIPT),
            "--program", "acme",
            "--edition", "acme_weekly",
            "--issue", "1",
            "--run-root", str(run_root),
            "--source-programs-root", str(programs_root),
            "--source-db-root", str(db_root),
            "--source-knowledge-root", str(knowledge_root),
            "--json",
            "--",
            sys.executable,
            "-c",
            "from pathlib import Path; import sys; Path(sys.argv[1]).write_text('dirty', encoding='utf-8')",
            str(planted),
        ],
        cwd=_REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["protected_changes"]
