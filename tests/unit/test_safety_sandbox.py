from __future__ import annotations

from dataclasses import replace
import sys
from pathlib import Path

from scripts.safety_sandbox import SandboxCopySpec, run_sandbox

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _synthetic_source(tmp_path: Path) -> SandboxCopySpec:
    source_root = tmp_path / "source"
    program_home = source_root / "programs" / "acme"
    edition_dir = program_home / "editions"
    edition_dir.mkdir(parents=True)
    (edition_dir / "acme_weekly.yaml").write_text(
        "schema_version: '2.0'\nid: acme_weekly\nprogram_id: acme\n",
        encoding="utf-8",
    )
    (program_home / "program.yaml").write_text("id: acme\n", encoding="utf-8")
    fact_db = source_root / "vertex-db" / "acme" / "vertex.sqlite3"
    fact_db.parent.mkdir(parents=True)
    fact_db.write_bytes(b"database")
    Path(f"{fact_db}-wal").write_bytes(b"wal")
    Path(f"{fact_db}-shm").write_bytes(b"shm")
    knowledge_root = source_root / "knowledge"
    knowledge_root.mkdir()
    (knowledge_root / "teams.yaml").write_text("teams: []\n", encoding="utf-8")
    return SandboxCopySpec(
        run_root=tmp_path / "run-root",
        repo_root=_REPO_ROOT,
        program_id="acme",
        program_home=program_home,
        fact_db=fact_db,
        knowledge_root=knowledge_root,
        edition_id="acme_weekly",
        issue_number=1,
    )


def test_sandbox_reports_protected_write_and_allows_issue_output(tmp_path: Path) -> None:
    spec = _synthetic_source(tmp_path)
    script = """
import os
from pathlib import Path

programs = Path(os.environ["VERTEX_PROGRAMS_ROOT"])
database = Path(os.environ["VERTEX_DB_PATH"])
assert programs.is_dir()
assert database.read_bytes() == b"database"
(programs / "acme" / "program.yaml").write_text("mutated", encoding="utf-8")
output = programs / "acme" / "publications" / "acme_weekly"
issue_output = output / "issue_001"
issue_output.mkdir(parents=True, exist_ok=True)
(issue_output / "draft.html").write_text("draft", encoding="utf-8")
(output / "issue_001.html").write_text("sibling", encoding="utf-8")
stray_report = programs.parent / "reports" / "acme_weekly" / "stray.yaml"
stray_report.parent.mkdir(parents=True, exist_ok=True)
stray_report.write_text("stray", encoding="utf-8")
"""

    result = run_sandbox(
        spec,
        command=(sys.executable, "-c", script),
        allow_write_patterns=("**",),
    )

    assert result.command_started
    assert result.returncode == 0
    assert [change.path for change in result.protected_changes] == [
        "programs/acme/program.yaml",
        "programs/acme/publications/acme_weekly/issue_001.html",
        "reports/acme_weekly/stray.yaml",
    ]
    assert not result.path_escapes
    assert "id: acme" in (spec.program_home / "program.yaml").read_text(encoding="utf-8")
    run_db = result.layout.fact_db
    assert run_db.read_bytes() == b"database"
    assert Path(f"{run_db}-wal").read_bytes() == b"wal"
    assert Path(f"{run_db}-shm").read_bytes() == b"shm"
    assert (result.layout.knowledge_root / "teams.yaml").exists()


def test_sandbox_reports_path_escape_before_starting_command(tmp_path: Path) -> None:
    spec = _synthetic_source(tmp_path)
    marker = tmp_path / "command-ran"
    escaped = tmp_path / "outside-run-root" / "state.json"

    result = run_sandbox(
        spec,
        command=(sys.executable, "-c", f"from pathlib import Path; Path({str(marker)!r}).touch()"),
        resolved_paths=(escaped,),
    )

    assert not result.command_started
    assert result.returncode == 2
    assert [str(path) for path in result.path_escapes] == [str(escaped.resolve())]
    assert not marker.exists()
    assert not result.protected_changes


def test_sandbox_sets_child_environment_before_python_import(tmp_path: Path) -> None:
    spec = _synthetic_source(tmp_path)
    script = """
import os
from pathlib import Path
assert os.environ["PYTHONUTF8"] == "1"
from src.core.edition_resolver import resolve_edition_paths
paths = resolve_edition_paths("acme_weekly")
assert paths is not None
expected = Path(os.environ["VERTEX_PROGRAMS_ROOT"])
assert paths.program_dir == expected / "acme"
"""
    repository = Path(__file__).resolve().parents[2]

    result = run_sandbox(
        spec,
        command=(sys.executable, "-c", script),
        cwd=repository,
    )

    assert result.command_started
    assert result.returncode == 0
    assert not result.path_escapes
    assert not result.protected_changes


def test_sandbox_rejects_program_id_traversal_before_copying(tmp_path: Path) -> None:
    spec = replace(_synthetic_source(tmp_path), program_id="../../LEAK")
    marker = tmp_path / "command-ran"

    result = run_sandbox(
        spec,
        command=(sys.executable, "-c", f"from pathlib import Path; Path({str(marker)!r}).touch()"),
    )

    assert not result.command_started
    assert result.path_escapes
    assert not marker.exists()
    assert not (tmp_path / "LEAK").exists()
    assert not spec.run_root.exists()


def test_sandbox_detects_mutation_of_named_source_state(tmp_path: Path) -> None:
    spec = _synthetic_source(tmp_path)
    source_people = spec.knowledge_root / "people_directory.yaml"
    source_people.write_text("people: []\n", encoding="utf-8")
    result = run_sandbox(
        spec,
        command=(
            sys.executable,
            "-c",
            "from pathlib import Path; import sys; Path(sys.argv[1]).write_text('changed', encoding='utf-8')",
            str(source_people),
        ),
    )

    assert result.command_started
    assert result.returncode == 0
    assert not result.ok
    assert [change.path for change in result.protected_changes] == [
        "source:knowledge/people_directory.yaml"
    ]


def test_sandbox_resolves_paths_in_candidate_process(
    tmp_path: Path, monkeypatch,
) -> None:
    from src.core import edition_resolver

    spec = _synthetic_source(tmp_path)

    def _parent_decoy(*_args, **_kwargs):
        raise AssertionError("Parent resolver must not validate the child candidate.")

    monkeypatch.setattr(edition_resolver, "resolve_edition_paths", _parent_decoy)
    result = run_sandbox(
        spec,
        command=(sys.executable, "-c", "assert True"),
        cwd=Path(__file__).resolve().parents[2],
    )

    assert result.command_started
    assert result.returncode == 0
    assert result.ok
