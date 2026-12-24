from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
import hashlib
import os
from pathlib import Path
import random
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import time
from typing import Callable, Iterator, Literal, ParamSpec, TypeVar

from src.core.fs_utils import _is_network_filesystem_path


_P = ParamSpec("_P")
_R = TypeVar("_R")
_database_snapshot_root: ContextVar[Path | None] = ContextVar(
    "vertex_database_snapshot_root",
    default=None,
)
_database_snapshot_paths: ContextVar[dict[Path, Path] | None] = ContextVar(
    "vertex_database_snapshot_paths",
    default=None,
)


def _copy_database(source: Path, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.exists():
        shutil.copy2(source, target)
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = Path(f"{source}{suffix}")
            if sidecar.exists():
                shutil.copy2(sidecar, Path(f"{target}{suffix}"))
    return target


def _database_snapshot_copy_path(path: Path) -> Path | None:
    root = _database_snapshot_root.get()
    if root is None:
        return None
    if str(path) == ":memory:":
        return path
    source = path.expanduser().resolve()
    if source.is_relative_to(root):
        return path
    paths = _database_snapshot_paths.get()
    assert paths is not None
    target = paths.get(source)
    if target is None:
        digest = hashlib.sha256(os.fsencode(os.path.normcase(str(source)))).hexdigest()[:16]
        target = root / "databases" / digest / source.name
        _copy_database(source, target)
        paths[source] = target
    return target


def database_read_snapshot_lock_path(resource: Path) -> Path:
    root = _database_snapshot_root.get()
    resolved = resource.expanduser().resolve()
    if root is None:
        return resolved.with_name(resolved.name + ".capture.lock")
    digest = hashlib.sha256(os.fsencode(os.path.normcase(str(resolved)))).hexdigest()[:16]
    return root / "locks" / f"{digest}.capture.lock"


def database_read_snapshot_active() -> bool:
    return _database_snapshot_root.get() is not None


@contextmanager
def database_read_snapshot() -> Iterator[None]:
    if database_read_snapshot_active():
        yield
        return
    configured = os.environ.get("VERTEX_DB_PATH")
    runtime = os.environ.get("LOCALAPPDATA" if os.name == "nt" else "XDG_RUNTIME_DIR")
    scratch = Path(runtime) if runtime and Path(runtime).is_dir() else Path(os.path.expanduser("~"))
    if not scratch.is_absolute() or not scratch.is_dir():
        scratch = Path.cwd()
    with TemporaryDirectory(dir=scratch, prefix="vertex-db-read-") as root:
        root_path = Path(root)
        target: Path | None = None
        if configured:
            source = Path(configured).expanduser().resolve()
            if source.suffix.lower() == ".sqlite3":
                target = _copy_database(
                    source,
                    root_path / "configured" / source.parent.name / source.name,
                )
            else:
                target = root_path / "configured" / "vertex-db"
                if source.exists():
                    shutil.copytree(source, target, ignore=shutil.ignore_patterns("*.lock"))
                else:
                    target.mkdir(parents=True, exist_ok=True)
        root_token = _database_snapshot_root.set(root_path)
        paths_token = _database_snapshot_paths.set({})
        if target is not None:
            os.environ["VERTEX_DB_PATH"] = str(target)
        try:
            yield
        finally:
            if configured is None:
                os.environ.pop("VERTEX_DB_PATH", None)
            else:
                os.environ["VERTEX_DB_PATH"] = configured
            _database_snapshot_paths.reset(paths_token)
            _database_snapshot_root.reset(root_token)


def database_read_snapshot_path(path: Path) -> Path:
    snapshot_path = _database_snapshot_copy_path(path)
    return path if snapshot_path is None else snapshot_path


def database_read_snapshot_only(
    function: Callable[_P, _R],
) -> Callable[_P, _R]:
    @wraps(function)
    def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        with database_read_snapshot():
            return function(*args, **kwargs)

    return wrapper


def ensure_table_columns(
    connection: sqlite3.Connection,
    table_name: str,
    columns: dict[str, str],
) -> None:
    existing_columns = {
        str(row["name"])
        for row in connection.execute(f"PRAGMA table_info({table_name})").fetchall()
    }
    for column_name, definition in columns.items():
        if column_name in existing_columns:
            continue
        connection.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}")


@dataclass(slots=True)
class SQLiteUnitOfWork:
    connection: sqlite3.Connection
    read_only: bool = False

    def __enter__(self) -> sqlite3.Connection:
        return self.connection

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if exc_type is not None:
                self.connection.rollback()
            elif not self.read_only:
                self.connection.commit()
        finally:
            self.connection.close()


def open_program_db(
    path: Path,
    *,
    read_only: bool = False,
    immutable: bool = False,
    durability: Literal["balanced", "strict"] = "balanced",
    busy_timeout_ms: int = 5000,
) -> SQLiteUnitOfWork:
    snapshot_path = _database_snapshot_copy_path(path)
    if snapshot_path is not None:
        path = snapshot_path
    if not read_only:
        path.parent.mkdir(parents=True, exist_ok=True)
    if read_only:
        query = "mode=ro&immutable=1" if immutable else "mode=ro"
        connection_target = f"{path.absolute().as_uri()}?{query}"
    else:
        connection_target = str(path)
    connection = sqlite3.connect(connection_target, uri=read_only)
    setup_complete = False
    try:
        connection.row_factory = sqlite3.Row
        if snapshot_path is not None:
            connection.execute("PRAGMA temp_store = MEMORY")
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute(f"PRAGMA busy_timeout = {busy_timeout_ms}")
        if not read_only:
            is_network_path = _is_network_filesystem_path(path)
            journal_mode = "DELETE" if is_network_path else "WAL"
            synchronous = "FULL" if is_network_path or durability == "strict" else "NORMAL"
            connection.execute(f"PRAGMA journal_mode = {journal_mode}")
            connection.execute(f"PRAGMA synchronous = {synchronous}")
        unit_of_work = SQLiteUnitOfWork(connection=connection, read_only=read_only)
        setup_complete = True
        return unit_of_work
    finally:
        if not setup_complete:
            connection.close()


def open_program_db_with_retry(
    path: Path,
    *,
    read_only: bool = False,
    durability: Literal["balanced", "strict"] = "balanced",
    busy_timeout_ms: int = 5000,
    max_attempts: int = 8,
    base_delay_s: float = 0.02,
) -> SQLiteUnitOfWork:
    """Like ``open_program_db()``, but retries the connect+PRAGMA setup on
    ``sqlite3.OperationalError: database is locked``/``database is busy``.

    ``PRAGMA busy_timeout`` (set inside ``open_program_db``) only covers lock
    contention on statements issued *after* it takes effect. Converting a
    brand-new database file to WAL mode (the very next statement) needs a
    brief exclusive lock, and multiple connections racing to open the SAME
    not-yet-existing file for the first time (arch-fix.md's workspace-lease
    "multiple hosts boot simultaneously against a shared, empty lease file"
    scenario — reproduced by ``tests/unit/test_workspace_lease.py``'s
    concurrent-acquisition test) can hit "database is locked" on that one
    statement even with a generous busy_timeout. Bounded, jittered
    exponential backoff; re-raises any non-lock/busy ``OperationalError``
    immediately, and the last error after ``max_attempts`` is exhausted.
    """
    last_error: sqlite3.OperationalError | None = None
    for attempt in range(max_attempts):
        try:
            return open_program_db(
                path,
                read_only=read_only,
                durability=durability,
                busy_timeout_ms=busy_timeout_ms,
            )
        except sqlite3.OperationalError as error:
            message = str(error).lower()
            if "locked" not in message and "busy" not in message:
                raise
            last_error = error
            time.sleep(base_delay_s * (2**attempt) + random.uniform(0, base_delay_s))
    assert last_error is not None
    raise last_error
