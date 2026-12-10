from __future__ import annotations

import ast
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.commands.gather_pipeline.finalization_stage import compute_and_persist_plane1_changes
from src.core.program_fact_store import _resolve_fact_db_root
from src.core.reality_store import get_program_reality_db_path


_REPO_ROOT = Path(__file__).resolve().parents[2]


def test_single_resolve_fact_db_root_definition_in_src() -> None:
    definitions: list[str] = []
    for path in sorted((_REPO_ROOT / "src").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "_resolve_fact_db_root":
                definitions.append(f"{path.relative_to(_REPO_ROOT).as_posix()}:{node.lineno}")

    assert len(definitions) == 1, f"Expected exactly one _resolve_fact_db_root definition, found: {definitions}"


def test_resolve_fact_db_root_reads_vertex_db_path_at_call_time(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root = tmp_path / "programs"
    first_db_root = tmp_path / "db-first"
    second_db_root = tmp_path / "db-second"

    monkeypatch.setenv("VERTEX_DB_PATH", str(first_db_root))
    assert _resolve_fact_db_root(programs_root) is None
    assert (
        get_program_reality_db_path(
            "acme",
            db_root=_resolve_fact_db_root(programs_root),
            programs_root=programs_root,
        )
        == first_db_root / "acme" / "vertex.sqlite3"
    )

    monkeypatch.setenv("VERTEX_DB_PATH", str(second_db_root))
    assert _resolve_fact_db_root(programs_root) is None
    assert (
        get_program_reality_db_path(
            "acme",
            db_root=_resolve_fact_db_root(programs_root),
            programs_root=programs_root,
        )
        == second_db_root / "acme" / "vertex.sqlite3"
    )

    monkeypatch.delenv("VERTEX_DB_PATH", raising=False)
    resolved_unset = get_program_reality_db_path(
        "acme",
        db_root=_resolve_fact_db_root(programs_root),
        programs_root=programs_root,
    )
    assert resolved_unset not in {
        first_db_root / "acme" / "vertex.sqlite3",
        second_db_root / "acme" / "vertex.sqlite3",
    }


def _run_finalization_capturing_db_roots(
    *,
    program_id: str,
    programs_root: Path,
) -> tuple[Path | None, Path | None, Path | None]:
    gathered_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    sentinel_snapshot = object()
    current_snapshot = object()
    captured: dict[str, Path | None] = {}

    def _spy_load(
        _program_id: str,
        *,
        db_root: Path | None = None,
        programs_root: Path | None = None,
        **_kwargs: object,
    ) -> object:
        captured["read_db_root"] = db_root if db_root is not None else _resolve_fact_db_root(programs_root)
        return sentinel_snapshot

    def _spy_shadow(
        _program_id: str,
        _snapshot: object,
        *,
        recorded_at: datetime,
        db_root: Path | None = None,
        **_kwargs: object,
    ) -> None:
        captured["shadow_db_root"] = db_root

    def _spy_persist(
        _snapshot: object,
        *,
        recorded_at: datetime,
        db_root: Path | None = None,
        gather_run_id: str | None = None,
    ) -> None:
        captured["persist_db_root"] = db_root

    compute_and_persist_plane1_changes(
        program_id,
        programs_root,
        gathered_at,
        load_program_facts=_spy_load,
        project_milestones=lambda _snapshot: (),
        project_risk_entries=lambda _snapshot: (),
        project_decision_entries=lambda _snapshot: (),
        project_assumptions=lambda _snapshot: (),
        project_workstreams=lambda _snapshot: (),
        load_plane1_last_seen=lambda *_args, **_kwargs: {},
        compute_plane1_changes=lambda *_args, **_kwargs: (),
        append_plane1_changes=lambda *_args, **_kwargs: None,
        build_plane1_snapshot=lambda *_args, **_kwargs: current_snapshot,
        shadow_write_plane1_snapshot=_spy_shadow,
        persist_program_fact_snapshot=_spy_persist,
        write_plane1_last_seen=lambda *_args, **_kwargs: None,
        gather_run_id="gather-d1",
    )
    return captured.get("read_db_root"), captured.get("shadow_db_root"), captured.get("persist_db_root")


def test_finalization_stage_writes_where_it_reads_with_vertex_db_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root = tmp_path / "programs"
    env_db_root = tmp_path / "env-db"
    monkeypatch.setenv("VERTEX_DB_PATH", str(env_db_root))

    read_db_root, shadow_db_root, persist_db_root = _run_finalization_capturing_db_roots(
        program_id="acme",
        programs_root=programs_root,
    )

    read_path = get_program_reality_db_path("acme", db_root=read_db_root, programs_root=programs_root)
    shadow_path = get_program_reality_db_path("acme", db_root=shadow_db_root, programs_root=programs_root)
    persist_path = get_program_reality_db_path("acme", db_root=persist_db_root, programs_root=programs_root)

    assert read_path == env_db_root / "acme" / "vertex.sqlite3"
    assert shadow_path == read_path
    assert persist_path == read_path


def test_resolve_fact_db_root_without_programs_root_selects_no_external_db(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VERTEX_DB_PATH", raising=False)

    assert _resolve_fact_db_root(None) is None


def test_finalization_stage_writes_where_it_reads_without_vertex_db_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("VERTEX_DB_PATH", raising=False)
    programs_root = tmp_path / "programs"

    read_db_root, shadow_db_root, persist_db_root = _run_finalization_capturing_db_roots(
        program_id="acme",
        programs_root=programs_root,
    )

    read_path = get_program_reality_db_path("acme", db_root=read_db_root, programs_root=programs_root)
    shadow_path = get_program_reality_db_path("acme", db_root=shadow_db_root, programs_root=programs_root)
    persist_path = get_program_reality_db_path("acme", db_root=persist_db_root, programs_root=programs_root)

    assert shadow_path == read_path
    assert persist_path == read_path
