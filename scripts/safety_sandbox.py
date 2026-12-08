#!/usr/bin/env python3
"""Copy Vertex state and detect unsafe writes made by a child command.

This is a synthetic copy-and-compare harness, not an OS sandbox. It neither
prevents writes nor isolates network/process access, and SQLite inputs must be
quiescent or produced by a backup-capable caller.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Sequence


@dataclass(frozen=True, slots=True)
class SandboxCopySpec:
    run_root: Path
    repo_root: Path
    program_id: str
    program_home: Path
    fact_db: Path
    knowledge_root: Path
    edition_id: str
    issue_number: int


@dataclass(frozen=True, slots=True)
class SandboxLayout:
    run_root: Path
    programs_root: Path
    program_home: Path
    fact_db: Path
    knowledge_root: Path


@dataclass(frozen=True, slots=True)
class InventoryEntry:
    kind: str
    sha256: str
    size: int


@dataclass(frozen=True, slots=True)
class ProtectedChange:
    path: str
    kind: str
    before_sha256: str | None
    after_sha256: str | None


@dataclass(frozen=True, slots=True)
class SandboxRunResult:
    layout: SandboxLayout
    command_started: bool
    returncode: int
    path_escapes: tuple[Path, ...]
    protected_changes: tuple[ProtectedChange, ...]
    stdout: str = ""
    stderr: str = ""

    @property
    def ok(self) -> bool:
        return (
            self.command_started
            and self.returncode == 0
            and not self.path_escapes
            and not self.protected_changes
        )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _require_external_run_root(spec: SandboxCopySpec) -> None:
    run_root = spec.run_root.resolve()
    sources = (
        spec.repo_root.resolve(),
        spec.program_home.resolve(),
        spec.fact_db.resolve(),
        spec.knowledge_root.resolve(),
    )
    if any(run_root.is_relative_to(source) for source in sources):
        raise ValueError("Sandbox run root must be outside the repository and copied state roots.")
    if run_root.exists() and any(run_root.iterdir()):
        raise ValueError("Sandbox run root must not exist or must be empty.")


def _sandbox_layout(spec: SandboxCopySpec) -> SandboxLayout:
    run_root = spec.run_root.resolve()
    programs_root = run_root / "programs"
    return SandboxLayout(
        run_root=run_root,
        programs_root=programs_root,
        program_home=programs_root / spec.program_id,
        fact_db=run_root / "vertex-db" / spec.program_id / "vertex.sqlite3",
        knowledge_root=run_root / "knowledge",
    )


def _invalid_copy_destinations(spec: SandboxCopySpec) -> tuple[Path, ...]:
    from src.core.workspace_paths import is_bare_identifier

    layout = _sandbox_layout(spec)
    invalid: list[Path] = []
    if not is_bare_identifier(spec.program_id):
        invalid.append(layout.program_home.resolve())
    if not is_bare_identifier(spec.edition_id):
        invalid.append(
            (layout.program_home / "editions" / f"{spec.edition_id}.yaml").resolve()
        )
    invalid.extend(_path_escapes(layout.run_root, (
        layout.programs_root,
        layout.program_home,
        layout.fact_db,
        layout.knowledge_root,
    )))
    return tuple(dict.fromkeys(invalid))


def prepare_sandbox(spec: SandboxCopySpec) -> SandboxLayout:
    invalid = _invalid_copy_destinations(spec)
    if invalid:
        raise ValueError("Sandbox copy destinations must be safe single-root paths.")
    _require_external_run_root(spec)
    if spec.issue_number < 1:
        raise ValueError("Issue number must be a positive integer.")
    program_home = spec.program_home.resolve()
    fact_db = spec.fact_db.resolve()
    knowledge_root = spec.knowledge_root.resolve()
    if not program_home.is_dir():
        raise ValueError("Program home must be an existing directory.")
    if not fact_db.is_file():
        raise ValueError("Fact database must be an existing file.")
    if not knowledge_root.is_dir():
        raise ValueError("Knowledge root must be an existing directory.")

    layout = _sandbox_layout(spec)
    run_root = layout.run_root
    copied_program_home = layout.program_home
    copied_fact_db = layout.fact_db
    copied_knowledge_root = layout.knowledge_root

    run_root.mkdir(parents=True, exist_ok=True)
    copied_fact_db.parent.mkdir(parents=True)
    shutil.copytree(program_home, copied_program_home)
    shutil.copytree(knowledge_root, copied_knowledge_root)
    shutil.copy2(fact_db, copied_fact_db)
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = Path(f"{fact_db}{suffix}")
        if sidecar.is_file():
            shutil.copy2(sidecar, Path(f"{copied_fact_db}{suffix}"))
    return SandboxLayout(
        run_root=run_root,
        programs_root=layout.programs_root,
        program_home=copied_program_home,
        fact_db=copied_fact_db,
        knowledge_root=copied_knowledge_root,
    )


def inventory_files(root: Path) -> dict[str, InventoryEntry]:
    inventory: dict[str, InventoryEntry] = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            target = os.readlink(path).encode("utf-8", errors="surrogateescape")
            inventory[path.relative_to(root).as_posix()] = InventoryEntry(
                kind="symlink",
                sha256=hashlib.sha256(target).hexdigest(),
                size=len(target),
            )
        elif path.is_file():
            inventory[path.relative_to(root).as_posix()] = InventoryEntry(
                kind="file",
                sha256=_sha256(path),
                size=path.stat().st_size,
            )
    return inventory


def _source_inventory(spec: SandboxCopySpec) -> dict[str, InventoryEntry]:
    inventory: dict[str, InventoryEntry] = {}
    for prefix, root in (
        ("program", spec.program_home.resolve()),
        ("knowledge", spec.knowledge_root.resolve()),
    ):
        inventory.update(
            {
                f"source:{prefix}/{path}": entry
                for path, entry in inventory_files(root).items()
            }
        )
    for suffix in ("", "-wal", "-shm", "-journal"):
        path = Path(f"{spec.fact_db.resolve()}{suffix}")
        if not path.is_file():
            continue
        inventory[f"source:fact-db/{path.name}"] = InventoryEntry(
            kind="file",
            sha256=_sha256(path),
            size=path.stat().st_size,
        )
    return inventory


def _candidate_root(spec: SandboxCopySpec, cwd: Path | None) -> Path:
    explicit = spec.repo_root.resolve()
    inherited = (cwd or Path.cwd()).resolve()
    root = explicit if (explicit / "src" / "core" / "edition_resolver.py").is_file() else inherited
    if not (root / "src" / "core" / "edition_resolver.py").is_file():
        raise ValueError("A Vertex code root is required for candidate path resolution.")
    return root


def _probe_paths(
    *,
    candidate_root: Path,
    environment: dict[str, str],
    edition_id: str,
    issue_number: int,
    expected_program_id: str,
    shared_knowledge_root: Path,
    run_root: Path,
) -> tuple[tuple[Path, ...], tuple[str, ...], subprocess.CompletedProcess[str]]:
    probe = r"""
import json
import os
from pathlib import Path
from src.core.edition_resolver import resolve_edition_paths
from src.core.reality_store import get_program_reality_db_path

edition_id, program_id, issue_number = os.environ["VERTEX_SANDBOX_EDITION"], os.environ["VERTEX_SANDBOX_PROGRAM"], int(os.environ["VERTEX_SANDBOX_ISSUE"])
programs_root = Path(os.environ["VERTEX_PROGRAMS_ROOT"])
resolved = resolve_edition_paths(edition_id, programs_root=programs_root)
if resolved is None:
    raise RuntimeError("Edition is unavailable in the selected candidate workspace.")
if resolved.program_id != program_id:
    raise RuntimeError("Resolved edition program does not match the selected program.")
issue_output = resolved.publications_dir / f"issue_{issue_number:03d}"
payload = {
    "paths": [
        str(resolved.edition_path),
        str(resolved.program_dir),
        str(resolved.knowledge_dir),
        str(Path(os.environ["VERTEX_SANDBOX_SHARED_KNOWLEDGE"])),
        str(resolved.archive_dir),
        str(resolved.publications_dir),
        str(issue_output),
        str(get_program_reality_db_path(program_id, programs_root=programs_root)),
        str(Path(os.environ["VERTEX_SANDBOX_RUN_ROOT"]) / "reports"),
    ],
    "allow": f"{issue_output.as_posix()}/**",
}
print("__VERTEX_SANDBOX_PATHS__" + json.dumps(payload, sort_keys=True))
"""
    probe_environment = dict(environment)
    probe_environment.update(
        VERTEX_SANDBOX_EDITION=edition_id,
        VERTEX_SANDBOX_PROGRAM=expected_program_id,
        VERTEX_SANDBOX_ISSUE=str(issue_number),
        VERTEX_SANDBOX_SHARED_KNOWLEDGE=str(shared_knowledge_root),
        VERTEX_SANDBOX_RUN_ROOT=str(run_root),
        PYTHONDONTWRITEBYTECODE="1",
    )
    completed = subprocess.run(
        [sys.executable, "-B", "-c", probe],
        cwd=candidate_root,
        env=probe_environment,
        capture_output=True,
        text=True,
        check=False,
    )
    marker = "__VERTEX_SANDBOX_PATHS__"
    if completed.returncode != 0 or marker not in completed.stdout:
        return (), (), completed
    payload = json.loads(completed.stdout.split(marker, 1)[1].strip().splitlines()[0])
    paths = tuple(Path(value) for value in payload["paths"])
    issue_output = Path(payload["allow"].removesuffix("/**")).resolve()
    try:
        relative_issue_output = issue_output.relative_to(run_root.resolve()).as_posix()
    except ValueError:
        return paths, (), completed
    return paths, (f"{relative_issue_output}/**",), completed


def _path_escapes(run_root: Path, paths: Sequence[Path]) -> tuple[Path, ...]:
    root = run_root.resolve()
    escaped: list[Path] = []
    for path in paths:
        resolved = path.resolve()
        if not resolved.is_relative_to(root):
            escaped.append(resolved)
    return tuple(escaped)


def _is_allowed(path: str, patterns: Sequence[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, pattern.replace("\\", "/")) for pattern in patterns)


def audit_inventory(
    before: dict[str, InventoryEntry],
    after: dict[str, InventoryEntry],
    *,
    allow_write_patterns: Sequence[str],
) -> tuple[ProtectedChange, ...]:
    changes: list[ProtectedChange] = []
    for path in sorted(before.keys() | after.keys()):
        previous = before.get(path)
        current = after.get(path)
        if previous == current or _is_allowed(path, allow_write_patterns):
            continue
        if previous is None:
            kind = "created"
        elif current is None:
            kind = "deleted"
        else:
            kind = "modified"
        changes.append(
            ProtectedChange(
                path=path,
                kind=kind,
                before_sha256=previous.sha256 if previous else None,
                after_sha256=current.sha256 if current else None,
            )
        )
    return tuple(changes)


def run_sandbox(
    spec: SandboxCopySpec,
    *,
    command: Sequence[str],
    allow_write_patterns: Sequence[str] = (),
    resolved_paths: Sequence[Path] = (),
    cwd: Path | None = None,
    environment: dict[str, str] | None = None,
) -> SandboxRunResult:
    if not command:
        raise ValueError("Sandbox command must not be empty.")

    invalid = _invalid_copy_destinations(spec)
    if invalid:
        return SandboxRunResult(
            layout=_sandbox_layout(spec),
            command_started=False,
            returncode=2,
            path_escapes=invalid,
            protected_changes=(),
        )

    try:
        candidate_root = _candidate_root(spec, cwd)
    except ValueError as error:
        return SandboxRunResult(
            layout=_sandbox_layout(spec),
            command_started=False,
            returncode=2,
            path_escapes=(),
            protected_changes=(),
            stderr=str(error),
        )

    layout = _sandbox_layout(spec)
    expected_bindings = {
        "VERTEX_PROGRAMS_ROOT": layout.programs_root.resolve(),
        "VERTEX_DB_PATH": layout.fact_db.resolve(),
    }
    escapes: tuple[Path, ...] = ()
    if environment:
        for key, expected in expected_bindings.items():
            raw = environment.get(key)
            if raw is None:
                continue
            supplied = Path(raw).resolve()
            if supplied != expected:
                escapes = (*escapes, supplied)
    if escapes:
        return SandboxRunResult(
            layout=layout,
            command_started=False,
            returncode=2,
            path_escapes=escapes,
            protected_changes=(),
        )

    child_environment = dict(os.environ)
    if environment:
        child_environment.update(environment)
    python_path = child_environment.get("PYTHONPATH")
    child_environment.update(
        PYTHONPATH=(
            str(candidate_root)
            if not python_path
            else f"{candidate_root}{os.pathsep}{python_path}"
        ),
        PYTHONUTF8="1",
        PYTHONDONTWRITEBYTECODE="1",
    )
    source_before = _source_inventory(spec)

    source_environment = dict(child_environment)
    source_environment.update(
        VERTEX_PROGRAMS_ROOT=str(spec.program_home.resolve().parent),
        VERTEX_DB_PATH=str(spec.fact_db.resolve()),
    )
    source_paths, _, source_probe = _probe_paths(
        candidate_root=candidate_root,
        environment=source_environment,
        edition_id=spec.edition_id,
        issue_number=spec.issue_number,
        expected_program_id=spec.program_id,
        shared_knowledge_root=spec.knowledge_root.resolve(),
        run_root=layout.run_root,
    )
    if source_probe.returncode != 0:
        return SandboxRunResult(
            layout=layout,
            command_started=False,
            returncode=source_probe.returncode,
            path_escapes=(),
            protected_changes=(),
            stdout=source_probe.stdout,
            stderr=source_probe.stderr,
        )
    source_program_paths = (
        source_paths[0],
        source_paths[1],
        source_paths[2],
        *source_paths[4:7],
    )
    source_escapes = _path_escapes(spec.program_home.resolve(), source_program_paths)
    if (
        source_paths[3].resolve() != spec.knowledge_root.resolve()
        or source_paths[7].resolve() != spec.fact_db.resolve()
    ):
        source_escapes = (*source_escapes, source_paths[3], source_paths[7])
    if source_escapes:
        return SandboxRunResult(
            layout=layout,
            command_started=False,
            returncode=2,
            path_escapes=source_escapes,
            protected_changes=(),
        )

    layout = prepare_sandbox(spec)
    child_environment.update(
        VERTEX_PROGRAMS_ROOT=str(layout.programs_root),
        VERTEX_DB_PATH=str(layout.fact_db),
    )
    paths, approved_patterns, sandbox_probe = _probe_paths(
        candidate_root=candidate_root,
        environment=child_environment,
        edition_id=spec.edition_id,
        issue_number=spec.issue_number,
        expected_program_id=spec.program_id,
        shared_knowledge_root=layout.knowledge_root,
        run_root=layout.run_root,
    )
    if sandbox_probe.returncode != 0:
        return SandboxRunResult(
            layout=layout,
            command_started=False,
            returncode=sandbox_probe.returncode,
            path_escapes=(),
            protected_changes=(),
            stdout=sandbox_probe.stdout,
            stderr=sandbox_probe.stderr,
        )
    escapes = _path_escapes(layout.run_root, (*paths, *resolved_paths))
    if escapes:
        return SandboxRunResult(
            layout=layout,
            command_started=False,
            returncode=2,
            path_escapes=escapes,
            protected_changes=(),
        )

    before = inventory_files(layout.run_root)
    completed = subprocess.run(
        list(command),
        cwd=candidate_root,
        env=child_environment,
        capture_output=True,
        text=True,
        check=False,
    )
    after = inventory_files(layout.run_root)
    source_after = _source_inventory(spec)
    # Retain the parameter for callers while refusing to let it widen K-1.
    del allow_write_patterns
    changes = (
        *audit_inventory(before, after, allow_write_patterns=approved_patterns),
        *audit_inventory(source_before, source_after, allow_write_patterns=()),
    )
    return SandboxRunResult(
        layout=layout,
        command_started=True,
        returncode=completed.returncode,
        path_escapes=(),
        protected_changes=changes,
        stdout=completed.stdout,
        stderr=completed.stderr,
    )


def _result_json(result: SandboxRunResult) -> str:
    return json.dumps(
        {
            "ok": result.ok,
            "command_started": result.command_started,
            "returncode": result.returncode,
            "run_root": str(result.layout.run_root),
            "programs_root": str(result.layout.programs_root),
            "fact_db": str(result.layout.fact_db),
            "knowledge_root": str(result.layout.knowledge_root),
            "path_escapes": [str(path) for path in result.path_escapes],
            "protected_changes": [asdict(change) for change in result.protected_changes],
            "stdout": result.stdout,
            "stderr": result.stderr,
        },
        indent=2,
        sort_keys=True,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", required=True, type=Path)
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--program", required=True, dest="program_id")
    parser.add_argument("--program-home", required=True, type=Path)
    parser.add_argument("--fact-db", required=True, type=Path)
    parser.add_argument("--knowledge-root", required=True, type=Path)
    parser.add_argument("--edition", required=True, dest="edition_id")
    parser.add_argument("--issue", required=True, type=int, dest="issue_number")
    parser.add_argument("--allow-write", action="append", default=[], help=argparse.SUPPRESS)
    parser.add_argument("--resolved-path", action="append", type=Path, default=[])
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = list(args.command)
    if command[:1] == ["--"]:
        command.pop(0)
    if not command:
        parser.error("a command is required after --")
    spec = SandboxCopySpec(
        run_root=args.run_root,
        repo_root=args.repo_root,
        program_id=args.program_id,
        program_home=args.program_home,
        fact_db=args.fact_db,
        knowledge_root=args.knowledge_root,
        edition_id=args.edition_id,
        issue_number=args.issue_number,
    )
    result = run_sandbox(
        spec,
        command=command,
        allow_write_patterns=args.allow_write,
        resolved_paths=args.resolved_path,
    )
    print(_result_json(result))
    if result.path_escapes:
        return 2
    if result.protected_changes or result.returncode:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
