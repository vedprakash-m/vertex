from __future__ import annotations

import os
from pathlib import Path
import shutil


def runtime_backup_path(
    source: Path,
    *,
    program_dir: Path,
    suffix: str = ".bak",
) -> Path:
    try:
        relative = source.resolve().relative_to(program_dir.resolve())
    except ValueError as error:
        raise ValueError(f"Backup source escapes its program directory: {source}") from error
    return (
        program_dir
        / "runtime"
        / "backups"
        / relative.parent
        / f"{relative.name}{suffix}"
    )


def find_program_dir(source: Path) -> Path:
    for candidate in source.resolve().parents:
        if (candidate / "program.yaml").is_file():
            return candidate
    return source.resolve().parent


def copy_runtime_backup(
    source: Path,
    *,
    program_dir: Path,
    suffix: str = ".bak",
) -> Path:
    backup = runtime_backup_path(
        source,
        program_dir=program_dir,
        suffix=suffix,
    )
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, backup)
    return backup


def move_runtime_backup(
    source: Path,
    *,
    program_dir: Path,
    suffix: str = ".bak",
) -> Path:
    backup = runtime_backup_path(
        source,
        program_dir=program_dir,
        suffix=suffix,
    )
    backup.parent.mkdir(parents=True, exist_ok=True)
    if backup.exists():
        backup.unlink()
    os.replace(source, backup)
    return backup
