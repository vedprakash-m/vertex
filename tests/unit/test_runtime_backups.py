from __future__ import annotations

from pathlib import Path

import pytest

from src.core.runtime_backups import copy_runtime_backup, move_runtime_backup


def test_runtime_backup_copy_mirrors_program_relative_path(tmp_path: Path) -> None:
    program_dir = tmp_path / "programs" / "demo"
    program_dir.mkdir(parents=True)
    (program_dir / "program.yaml").write_text("id: demo\n", encoding="utf-8")
    source = program_dir / "risk_register.yaml"
    source.write_text("risks: []\n", encoding="utf-8")

    backup = copy_runtime_backup(source, program_dir=program_dir)

    assert backup == program_dir / "runtime" / "backups" / "risk_register.yaml.bak"
    assert backup.read_bytes() == source.read_bytes()
    assert not source.with_suffix(source.suffix + ".bak").exists()


def test_runtime_backup_move_keeps_dated_suffix(tmp_path: Path) -> None:
    program_dir = tmp_path / "programs" / "demo"
    knowledge_dir = program_dir / "knowledge"
    knowledge_dir.mkdir(parents=True)
    (program_dir / "program.yaml").write_text("id: demo\n", encoding="utf-8")
    source = knowledge_dir / "program_context.md"
    source.write_text("old\n", encoding="utf-8")

    backup = move_runtime_backup(
        source,
        program_dir=program_dir,
        suffix=".20261208T120000Z.bak",
    )

    assert backup == (
        program_dir
        / "runtime"
        / "backups"
        / "knowledge"
        / "program_context.md.20261208T120000Z.bak"
    )
    assert backup.read_text(encoding="utf-8") == "old\n"
    assert not source.exists()


def test_runtime_backup_rejects_source_outside_program_directory(tmp_path: Path) -> None:
    program_dir = tmp_path / "programs" / "demo"
    program_dir.mkdir(parents=True)
    outside = tmp_path / "elsewhere.yaml"
    outside.write_text("x: 1\n", encoding="utf-8")

    with pytest.raises(ValueError, match="escapes its program directory"):
        copy_runtime_backup(outside, program_dir=program_dir)

    assert not (program_dir / "runtime").exists()


def test_runtime_backup_move_replaces_existing_backup_of_same_name(tmp_path: Path) -> None:
    program_dir = tmp_path / "programs" / "demo"
    program_dir.mkdir(parents=True)
    existing = program_dir / "runtime" / "backups" / "risk_register.yaml.bak"
    existing.parent.mkdir(parents=True)
    existing.write_text("stale\n", encoding="utf-8")
    source = program_dir / "risk_register.yaml"
    source.write_text("fresh\n", encoding="utf-8")

    backup = move_runtime_backup(source, program_dir=program_dir)

    assert backup == existing
    assert backup.read_text(encoding="utf-8") == "fresh\n"
    assert not source.exists()


def test_non_held_writers_do_not_build_root_bak_paths() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    allowed = {
        "src/core/runtime_backups.py",
        "src/commands/doctor_checks/storage_checks.py",
    }
    violations: list[str] = []
    for path in (repo_root / "src").rglob("*.py"):
        relative = path.relative_to(repo_root).as_posix()
        if relative in allowed:
            continue
        source = path.read_text(encoding="utf-8")
        if 'with_suffix(f"{path.suffix}.bak")' in source or (
            "with_suffix" in source and '.bak")' in source
        ):
            violations.append(relative)
    assert violations == []
