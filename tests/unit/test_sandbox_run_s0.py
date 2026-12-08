from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest


_REPO_ROOT = Path(__file__).resolve().parents[2]
_SANDBOX_SCRIPT = _REPO_ROOT / "scripts" / "safety_sandbox.py"


def _create_synthetic_source(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    source_root = tmp_path / "source"
    programs_root = source_root / "programs"
    program_home = programs_root / "acme"
    (program_home / "editions").mkdir(parents=True)
    (program_home / "overrides").mkdir(parents=True)
    (program_home / "journal").mkdir(parents=True)
    (program_home / "archive" / "acme_weekly").mkdir(parents=True)
    (program_home / "program.yaml").write_text(
        "schema_version: '3.0'\nid: acme\nname: Acme Program\n",
        encoding="utf-8",
    )
    (program_home / "editions" / "acme_weekly.yaml").write_text(
        "schema_version: '2.0'\nedition_id: acme_weekly\nprogram_id: acme\n",
        encoding="utf-8",
    )
    (program_home / "overrides" / "issue_001.yaml").write_text(
        "issue_number: 1\n",
        encoding="utf-8",
    )
    (program_home / "journal" / "events.jsonl").write_text(
        '{"event":"init"}\n',
        encoding="utf-8",
    )

    fact_db = source_root / "vertex-db" / "acme" / "vertex.sqlite3"
    fact_db.parent.mkdir(parents=True)
    fact_db.write_bytes(b"synthetic-db")

    knowledge_root = source_root / "knowledge"
    knowledge_root.mkdir(parents=True)
    (knowledge_root / "people_directory.yaml").write_text("people: []\n", encoding="utf-8")

    return source_root, program_home, fact_db, knowledge_root


def _make_spec(tmp_path: Path, *, run_root: Path | None = None):
    from scripts.safety_sandbox import SandboxCopySpec

    source_root, program_home, fact_db, knowledge_root = _create_synthetic_source(tmp_path)
    return SandboxCopySpec(
        run_root=run_root or (tmp_path / "sandbox-run"),
        repo_root=source_root,
        program_id="acme",
        program_home=program_home,
        fact_db=fact_db,
        knowledge_root=knowledge_root,
        edition_id="acme_weekly",
        issue_number=1,
    )


def test_sandbox_allows_nested_issue_output_and_binds_env_before_import(tmp_path: Path) -> None:
    from scripts.safety_sandbox import run_sandbox

    run_root = tmp_path / "sandbox-run"
    spec = _make_spec(tmp_path, run_root=run_root)

    child_code = (
        "import os; from pathlib import Path; "
        "from src.core.workspace_paths import PROGRAMS_ROOT; "
        "expected_programs = Path(os.environ['VERTEX_PROGRAMS_ROOT']); "
        "assert PROGRAMS_ROOT == expected_programs; "
        "assert expected_programs.resolve().is_relative_to(Path(r'" + str(run_root.resolve()) + "')); "
        "assert Path(os.environ['VERTEX_DB_PATH']).resolve().is_relative_to(Path(r'" + str(run_root.resolve()) + "')); "
        "out = expected_programs / 'acme' / 'publications' / 'acme_weekly' / 'issue_001' / 'nested'; "
        "out.mkdir(parents=True, exist_ok=True); "
        "(out / 'report.html').write_text('<html>ok</html>', encoding='utf-8')"
    )
    result = run_sandbox(
        spec,
        command=[sys.executable, "-c", child_code],
    )

    assert result.ok is True
    assert result.command_started is True
    assert result.returncode == 0
    assert not result.path_escapes
    assert not result.protected_changes


@pytest.mark.parametrize(
    ("kind", "relative_suffix"),
    [
        ("program", "publications/acme_weekly/issue_001.sibling"),
        ("program", "publications/acme_weekly/issue_002/issue_002.html"),
        ("reports", "acme_weekly/signal_top3_candidates.yaml"),
        ("program", "overrides/issue_001.yaml"),
        ("program", "journal/events.jsonl"),
        ("db", "vertex.sqlite3"),
        ("db", "vertex.sqlite3-wal"),
        ("knowledge", "people_directory.yaml"),
    ],
)
def test_sandbox_flags_planted_writes_outside_k1_allowlist(
    tmp_path: Path,
    kind: str,
    relative_suffix: str,
) -> None:
    from scripts.safety_sandbox import run_sandbox

    run_root = tmp_path / "sandbox-run"
    spec = _make_spec(tmp_path, run_root=run_root)

    child_code = (
        "import os, sys\n"
        "from pathlib import Path\n"
        "kind, rel = sys.argv[1], sys.argv[2]\n"
        "programs_root = Path(os.environ['VERTEX_PROGRAMS_ROOT'])\n"
        "db_env = Path(os.environ['VERTEX_DB_PATH'])\n"
        "db_file = db_env if db_env.suffix.lower() == '.sqlite3' else db_env / 'acme' / 'vertex.sqlite3'\n"
        "if kind == 'program':\n"
        "    target = programs_root / 'acme' / rel\n"
        "elif kind == 'reports':\n"
        "    target = programs_root.parent / 'reports' / rel\n"
        "elif kind == 'knowledge':\n"
        "    target = programs_root.parent / 'knowledge' / rel\n"
        "elif kind == 'db':\n"
        "    target = db_file.parent / rel\n"
        "else:\n"
        "    raise AssertionError(kind)\n"
        "target.parent.mkdir(parents=True, exist_ok=True)\n"
        "target.write_text('mutated', encoding='utf-8')\n"
    )
    compile(child_code, "<planted_write_child>", "exec")
    result = run_sandbox(
        spec,
        command=[sys.executable, "-c", child_code, kind, relative_suffix],
    )

    assert result.ok is False
    assert result.command_started is True
    assert result.protected_changes
    for change in result.protected_changes:
        assert hasattr(change, "path")
        assert hasattr(change, "kind")
        assert hasattr(change, "before_sha256")
        assert hasattr(change, "after_sha256")
    assert any(
        relative_suffix in str(change.path).replace("\\", "/")
        for change in result.protected_changes
    ), result.protected_changes


@pytest.mark.parametrize("env_key", ["VERTEX_DB_PATH", "VERTEX_PROGRAMS_ROOT"])
def test_sandbox_blocks_escaped_env_config_before_child_starts(
    tmp_path: Path,
    env_key: str,
) -> None:
    from scripts.safety_sandbox import run_sandbox

    run_root = tmp_path / "sandbox-run"
    spec = _make_spec(tmp_path, run_root=run_root)
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    marker = tmp_path / "command-ran.txt"

    child_code = "from pathlib import Path; import sys; Path(sys.argv[1]).write_text('ran', encoding='utf-8')"
    result = run_sandbox(
        spec,
        command=[sys.executable, "-c", child_code, str(marker)],
        environment={env_key: str(outside_dir)},
    )

    assert result.ok is False
    assert result.command_started is False
    assert result.path_escapes
    assert not marker.exists(), "Sandbox must abort before executing command on config path escape"


def test_sandbox_blocks_explicit_resolved_path_escape_before_child_starts(tmp_path: Path) -> None:
    from scripts.safety_sandbox import run_sandbox

    run_root = tmp_path / "sandbox-run"
    spec = _make_spec(tmp_path, run_root=run_root)
    outside_output = tmp_path / "outside-output"
    outside_output.mkdir()
    marker = tmp_path / "command-ran.txt"

    child_code = "from pathlib import Path; import sys; Path(sys.argv[1]).write_text('ran', encoding='utf-8')"
    result = run_sandbox(
        spec,
        command=[sys.executable, "-c", child_code, str(marker)],
        resolved_paths=(outside_output,),
    )

    assert result.ok is False
    assert result.command_started is False
    assert result.path_escapes
    assert not marker.exists(), "Sandbox must abort before executing command on resolved path escape"


def test_sandbox_cli_reports_planted_protected_write(tmp_path: Path) -> None:
    source_root, program_home, fact_db, knowledge_root = _create_synthetic_source(tmp_path)
    run_root = tmp_path / "sandbox-run"

    env = os.environ.copy()
    env["PYTHONPATH"] = str(_REPO_ROOT)
    child_code = (
        "import os; from pathlib import Path; "
        "target = Path(os.environ['VERTEX_PROGRAMS_ROOT']) / 'acme' / 'overrides' / 'issue_001.yaml'; "
        "target.write_text('dirty', encoding='utf-8')"
    )
    proc = subprocess.run(
        [
            sys.executable,
            str(_SANDBOX_SCRIPT),
            "--run-root", str(run_root),
            "--repo-root", str(source_root),
            "--program", "acme",
            "--program-home", str(program_home),
            "--fact-db", str(fact_db),
            "--knowledge-root", str(knowledge_root),
            "--edition", "acme_weekly",
            "--issue", "1",
            "--",
            sys.executable,
            "-c",
            child_code,
        ],
        cwd=_REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert proc.returncode != 0
    combined = (proc.stdout + "\n" + proc.stderr).replace("\\", "/")
    assert "issue_001.yaml" in combined
