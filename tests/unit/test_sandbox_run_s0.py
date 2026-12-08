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
        repo_root=_REPO_ROOT,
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
            "--repo-root", str(_REPO_ROOT),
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


@pytest.mark.parametrize(
    "bad_id_kind,bad_value",
    [
        ("program", "../../LEAK"),
        ("program", "..\\..\\LEAK"),
        ("program", "nested/segment"),
        ("program", "nested\\segment"),
        ("program", ".."),
        ("program", "."),
        ("edition", "../../LEAK"),
        ("edition", "..\\..\\LEAK"),
        ("edition", "nested/edition"),
        ("edition", "nested\\edition"),
    ],
)
def test_sandbox_rejects_traversal_and_separator_ids_before_any_copy(
    tmp_path: Path,
    bad_id_kind: str,
    bad_value: str,
) -> None:
    from scripts.safety_sandbox import SandboxCopySpec, run_sandbox
    from src.core.exceptions import ConfigError

    source_root, program_home, fact_db, knowledge_root = _create_synthetic_source(tmp_path)
    run_root = tmp_path / "sandbox-run"
    leak_dir = tmp_path / "LEAK"
    marker = tmp_path / "traversal-child-ran.txt"
    spec = SandboxCopySpec(
        run_root=run_root,
        repo_root=_REPO_ROOT,
        program_id=bad_value if bad_id_kind == "program" else "acme",
        program_home=program_home,
        fact_db=fact_db,
        knowledge_root=knowledge_root,
        edition_id=bad_value if bad_id_kind == "edition" else "acme_weekly",
        issue_number=1,
    )

    child_code = "import sys; from pathlib import Path; Path(sys.argv[1]).write_text('ran', encoding='utf-8')"
    try:
        result = run_sandbox(spec, command=[sys.executable, "-c", child_code, str(marker)])
    except (ValueError, ConfigError):
        result = None

    if result is not None:
        assert result.ok is False
        assert result.command_started is False
    assert not marker.exists(), "Rejected identifier must never start child command"
    assert not leak_dir.exists(), "Traversal id must not create directories outside run_root"
    assert not run_root.exists(), "Invalid identifier must fail before creating run_root"


@pytest.mark.parametrize("bad_id_kind", ["program", "edition"])
def test_sandbox_rejects_absolute_drive_qualified_ids_before_any_copy(
    tmp_path: Path,
    bad_id_kind: str,
) -> None:
    from scripts.safety_sandbox import SandboxCopySpec, run_sandbox
    from src.core.exceptions import ConfigError

    source_root, program_home, fact_db, knowledge_root = _create_synthetic_source(tmp_path)
    run_root = tmp_path / "sandbox-run"
    abs_target = tmp_path / f"abs-{bad_id_kind}-escape"
    marker = tmp_path / "abs-child-ran.txt"
    spec = SandboxCopySpec(
        run_root=run_root,
        repo_root=_REPO_ROOT,
        program_id=str(abs_target) if bad_id_kind == "program" else "acme",
        program_home=program_home,
        fact_db=fact_db,
        knowledge_root=knowledge_root,
        edition_id=str(abs_target) if bad_id_kind == "edition" else "acme_weekly",
        issue_number=1,
    )

    child_code = "import sys; from pathlib import Path; Path(sys.argv[1]).write_text('ran', encoding='utf-8')"
    try:
        result = run_sandbox(spec, command=[sys.executable, "-c", child_code, str(marker)])
    except (ValueError, ConfigError):
        result = None

    if result is not None:
        assert result.ok is False
        assert result.command_started is False
    assert not marker.exists(), "Rejected absolute id must never start child command"
    assert not abs_target.exists(), "Absolute id must not create target outside run_root"
    assert not run_root.exists(), "Absolute id must fail before creating run_root"


@pytest.mark.parametrize(
    "source_kind",
    ["knowledge", "program_home", "fact_db"],
)
def test_sandbox_detects_child_mutation_of_named_original_sources(
    tmp_path: Path,
    source_kind: str,
) -> None:
    from scripts.safety_sandbox import run_sandbox

    run_root = tmp_path / "sandbox-run"
    spec = _make_spec(tmp_path, run_root=run_root)
    if source_kind == "knowledge":
        target = spec.knowledge_root / "people_directory.yaml"
    elif source_kind == "program_home":
        target = spec.program_home / "program.yaml"
    else:
        target = spec.fact_db

    child_code = (
        "import sys\n"
        "from pathlib import Path\n"
        "Path(sys.argv[1]).write_text('tampered-original', encoding='utf-8')\n"
    )
    result = run_sandbox(
        spec,
        command=[sys.executable, "-c", child_code, str(target)],
    )

    assert result.ok is False
    assert result.command_started is True
    assert result.protected_changes
    assert any(
        target.name in str(change.path).replace("\\", "/")
        for change in result.protected_changes
    ), result.protected_changes


def test_sandbox_candidate_root_binds_preflight_and_child_and_blocks_mismatch(tmp_path: Path) -> None:
    from scripts.safety_sandbox import SandboxCopySpec, run_sandbox

    source_root, program_home, fact_db, knowledge_root = _create_synthetic_source(tmp_path)
    run_root = tmp_path / "sandbox-run"
    spec = SandboxCopySpec(
        run_root=run_root,
        repo_root=_REPO_ROOT,
        program_id="acme",
        program_home=program_home,
        fact_db=fact_db,
        knowledge_root=knowledge_root,
        edition_id="acme_weekly",
        issue_number=1,
    )

    # Ordinary path with decoupled cwd still resolves edition_resolver from spec.repo_root.
    decoupled_cwd = tmp_path / "decoupled-cwd"
    decoupled_cwd.mkdir()
    child_check = (
        "from pathlib import Path\n"
        "from src.core import edition_resolver\n"
        f"assert Path(edition_resolver.__file__).resolve().is_relative_to(Path(r'{_REPO_ROOT.resolve()}'))\n"
    )
    clean_result = run_sandbox(
        spec,
        command=[sys.executable, "-c", child_check],
        cwd=decoupled_cwd,
    )
    assert clean_result.ok is True
    assert clean_result.command_started is True

    # Mismatched candidate code root via PYTHONPATH must fail before starting the child.
    alt_repo = tmp_path / "alt-repo"
    (alt_repo / "src" / "core").mkdir(parents=True)
    (alt_repo / "src" / "__init__.py").write_text("", encoding="utf-8")
    (alt_repo / "src" / "core" / "__init__.py").write_text("", encoding="utf-8")
    (alt_repo / "src" / "core" / "edition_resolver.py").write_text(
        "def resolve_edition_paths(*_a, **_kw):\n    return None\n",
        encoding="utf-8",
    )
    marker = tmp_path / "mismatched-child-ran.txt"
    mismatch_run_root = tmp_path / "sandbox-run-mismatch"
    mismatch_spec = SandboxCopySpec(
        run_root=mismatch_run_root,
        repo_root=_REPO_ROOT,
        program_id="acme",
        program_home=program_home,
        fact_db=fact_db,
        knowledge_root=knowledge_root,
        edition_id="acme_weekly",
        issue_number=1,
    )
    mismatch_code = "import sys; from pathlib import Path; Path(sys.argv[1]).write_text('ran', encoding='utf-8')"
    try:
        mismatch_result = run_sandbox(
            mismatch_spec,
            command=[sys.executable, "-c", mismatch_code, str(marker)],
            environment={"PYTHONPATH": str(alt_repo)},
        )
    except ValueError:
        mismatch_result = None

    if mismatch_result is not None:
        assert mismatch_result.ok is False
        assert mismatch_result.command_started is False
    assert not marker.exists(), "Candidate code-root mismatch must fail before starting child"


@pytest.mark.parametrize("invalid_kind", ["nonexistent", "empty_dir"])
def test_sandbox_rejects_explicit_invalid_repo_root_even_with_valid_cwd(
    tmp_path: Path,
    invalid_kind: str,
) -> None:
    from scripts.safety_sandbox import SandboxCopySpec, run_sandbox

    _source_root, program_home, fact_db, knowledge_root = _create_synthetic_source(tmp_path)
    invalid_repo_root = tmp_path / f"invalid-repo-{invalid_kind}"
    if invalid_kind == "empty_dir":
        invalid_repo_root.mkdir()
    run_root = tmp_path / "sandbox-run-invalid-repo"
    marker = tmp_path / "invalid-repo-child-ran.txt"
    child_code = "import sys; from pathlib import Path; Path(sys.argv[1]).write_text('ran', encoding='utf-8')"

    spec = SandboxCopySpec(
        run_root=run_root,
        repo_root=invalid_repo_root,
        program_id="acme",
        program_home=program_home,
        fact_db=fact_db,
        knowledge_root=knowledge_root,
        edition_id="acme_weekly",
        issue_number=1,
    )
    result = run_sandbox(
        spec,
        command=[sys.executable, "-c", child_code, str(marker)],
        cwd=_REPO_ROOT,
    )

    assert result.returncode == 2
    assert result.command_started is False
    assert result.ok is False
    assert not marker.exists(), "Explicit invalid repo_root must not start child even with valid cwd"
    assert not run_root.exists(), "Explicit invalid repo_root must fail before probe/copy"

    env = os.environ.copy()
    env["PYTHONPATH"] = str(_REPO_ROOT)
    proc = subprocess.run(
        [
            sys.executable,
            str(_SANDBOX_SCRIPT),
            "--run-root", str(run_root),
            "--repo-root", str(invalid_repo_root),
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
            str(marker),
        ],
        cwd=_REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 2
    assert not marker.exists(), "CLI with explicit invalid repo_root must not start child even with valid cwd"
    assert not run_root.exists(), "CLI with explicit invalid repo_root must fail before probe/copy"

