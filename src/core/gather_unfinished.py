"""Durable unfinished-gather fence and its command-side reader."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from functools import wraps
import inspect
import json
import os
from pathlib import Path
from time import sleep
from typing import Any, Callable, Iterator
from uuid import uuid4

import portalocker

from src.core.exceptions import ConfigError
from src.core.workspace_paths import PROGRAMS_ROOT


@dataclass(frozen=True, slots=True)
class GatherMark:
    program_id: str
    run_id: str | None = None
    start: str | None = None
    step: str | None = None
    state: str = "complete"
    facts_only: dict[str, str] | None = None
    latest: str | None = None


_fence: ContextVar[Callable[[str], None] | None] = ContextVar("gather_marker_fence", default=None)
_internal: ContextVar[tuple[str, Path] | None] = ContextVar("gather_internal_service", default=None)


def gather_mark_path(program_id: str, programs_root: Path) -> Path:
    return programs_root / program_id / "runtime" / "gather_unfinished.json"


def _latest(program_id: str, root: Path) -> str | None:
    path = root / program_id / "runtime" / "gather_runs" / "latest.json"
    try:
        return path.read_text(encoding="utf-8") if path.exists() else None
    except (OSError, UnicodeError) as error:
        raise ConfigError(f"Gather latest run pointer for {program_id} is unreadable; run the gather again until it completes; until then do not draft.") from error


def _read(path: Path, program_id: str) -> GatherMark:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return GatherMark(program_id)
    except (OSError, UnicodeError) as error:
        raise ConfigError(f"Gather marker for {program_id} is unreadable; run the gather again until it completes; until then do not draft.") from error
    try:
        row = json.loads(raw)
        if not isinstance(row, dict) or row.get("program") != program_id:
            raise ValueError("invalid program")
        state = row.get("state")
        run_id, start, step = row.get("run_id"), row.get("start"), row.get("step")
        if state not in {"unfinished", "complete"} or (run_id is not None and not isinstance(run_id, str)):
            raise ValueError("invalid state")
        if run_id is not None and (not isinstance(start, str) or not isinstance(step, str)):
            raise ValueError("invalid run")
        if run_id is not None:
            assert isinstance(start, str)
            datetime.fromisoformat(start.replace("Z", "+00:00"))
        facts = row.get("facts_only")
        if facts is not None:
            if not isinstance(facts, dict) or facts.get("state") not in {"unfinished", "complete"} or not all(isinstance(facts.get(key), str) for key in ("run_id", "start", "step")):
                raise ValueError("invalid facts-only state")
            datetime.fromisoformat(facts["start"].replace("Z", "+00:00"))
        return GatherMark(program_id, run_id, start, step, state, facts)
    except (ValueError, TypeError, AttributeError, RecursionError) as error:
        raise ConfigError(f"Gather marker for {program_id} is unreadable; run the gather again until it completes; until then do not draft.") from error


def require_finished_gather(program_id: str, programs_root: Path, *, since: GatherMark | None = None) -> GatherMark:
    mark = _read(gather_mark_path(program_id, programs_root), program_id)
    latest = _latest(program_id, programs_root)
    result = GatherMark(program_id, mark.run_id, mark.start, mark.step, mark.state, mark.facts_only, latest)
    if mark.state == "unfinished" or (mark.facts_only is not None and mark.facts_only["state"] == "unfinished"):
        facts = mark.facts_only if mark.state != "unfinished" and mark.facts_only is not None else None
        run, start, step = (facts["run_id"], facts["start"], facts["step"]) if facts else (mark.run_id, mark.start, mark.step)
        raise ConfigError(f"Unfinished gather for {program_id}: run {run}, started {start}, step {step}; run the gather again until it completes; until then do not draft.")
    if since is not None and since != result:
        raise ConfigError(f"Gather changed for {program_id} during this command; run the gather again until it completes; until then do not draft.")
    return result


def _write(path: Path, mark: GatherMark) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{uuid4().hex}")
    try:
        with temp.open("w", encoding="utf-8") as handle:
            json.dump({"program": mark.program_id, "run_id": mark.run_id, "start": mark.start, "step": mark.step, "state": mark.state, "facts_only": mark.facts_only}, handle, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        for attempt in range(5):
            try:
                os.replace(temp, path)
                break
            except PermissionError as error:
                if getattr(error, "winerror", None) not in {5, 32} or attempt == 4:
                    raise
                sleep(0.025)
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def _locked(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a", encoding="utf-8") as handle:
        portalocker.lock(handle, portalocker.LOCK_EX)
        try:
            yield
        finally:
            portalocker.unlock(handle)


def _replace(program_id: str, root: Path, run_id: str, step: str, *, start: datetime | None = None, facts_only: bool, state: str, lease_owner: str | None = None, fencing_token: int | None = None) -> None:
    path = gather_mark_path(program_id, root)
    try:
        with _locked(path):
            if state == "complete":
                from src.core.gather_run_manifest import GATHER_MUTATION_DOMAIN
                from src.core.workspace_lease import is_lease_expired, read_lease_state
                current = read_lease_state(program_id, mutation_domain=GATHER_MUTATION_DOMAIN, programs_root=root)
                if lease_owner is None or fencing_token is None:
                    raise ConfigError(f"Gather lease ownership required for {program_id}; cannot clear marker {run_id}.")
                if current is None or is_lease_expired(current) or current.owner != lease_owner or current.fencing_token != fencing_token:
                    raise ConfigError(f"Gather lease lost for {program_id}; cannot clear marker {run_id}.")
            try:
                mark = _read(path, program_id)
            except ConfigError:
                if start is None or facts_only:
                    raise
                mark = GatherMark(program_id)
            if facts_only:
                if start is None and (mark.facts_only is None or mark.facts_only["run_id"] != run_id):
                    raise ConfigError(f"Gather marker run {run_id} does not match facts-only run {mark.facts_only and mark.facts_only['run_id']}.")
                facts_state = {"run_id": run_id, "start": start.isoformat() if start else (mark.facts_only or {})["start"], "step": step, "state": state}
                _write(path, GatherMark(program_id, mark.run_id, mark.start, mark.step, mark.state, facts_state))
            else:
                if start is None and mark.run_id != run_id:
                    raise ConfigError(f"Gather marker run {run_id} does not match current run {mark.run_id}.")
                facts = None if state == "complete" and mark.facts_only is not None and mark.facts_only["state"] == "unfinished" else mark.facts_only
                _write(path, GatherMark(program_id, run_id, start.isoformat() if start else mark.start, step, state, facts))
    except OSError as error:
        raise ConfigError(f"Cannot write gather marker for {program_id}: {error}") from error


def begin_gather_mark(program_id: str, programs_root: Path, run_id: str, started_at: datetime, *, facts_only: bool = False) -> None:
    _replace(program_id, programs_root, run_id, "start", start=started_at, facts_only=facts_only, state="unfinished")


def step_gather_mark(program_id: str, programs_root: Path, run_id: str, step: str, *, facts_only: bool = False) -> None:
    _replace(program_id, programs_root, run_id, step, facts_only=facts_only, state="unfinished")


def clear_gather_mark(program_id: str, programs_root: Path, run_id: str, *, facts_only: bool = False, lease_owner: str | None = None, fencing_token: int | None = None) -> None:
    _replace(program_id, programs_root, run_id, "complete", facts_only=facts_only, state="complete", lease_owner=lease_owner, fencing_token=fencing_token)


@contextmanager
def gather_marker_fence(program_id: str, programs_root: Path, run_id: str, *, facts_only: bool = False, lease: Callable[[], object] | None = None) -> Iterator[Callable[[str], None]]:
    def fence(step: str) -> None:
        if lease is not None:
            lease()
        step_gather_mark(program_id, programs_root, run_id, step, facts_only=facts_only)
    token = _fence.set(fence)
    try:
        yield fence
    finally:
        _fence.reset(token)


def fence_gather_write(step: str) -> None:
    fence = _fence.get()
    if fence is not None:
        fence(step)


def fenced_call(step: str, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    fence_gather_write(step)
    return fn(*args, **kwargs)


@contextmanager
def internal_gather_service(program_id: str, programs_root: Path) -> Iterator[None]:
    if _fence.get() is None:
        raise ConfigError(f"No active gather fence for {program_id}.")
    token = _internal.set((program_id, programs_root))
    try:
        yield
    finally:
        _internal.reset(token)


def is_internal_gather_service(program_id: str, programs_root: Path) -> bool:
    return _internal.get() == (program_id, programs_root)


def run_facts_only(program_id: str, programs_root: Path, now: datetime, compute: Callable[..., None]) -> None:
    from src.core.gather_run_manifest import GATHER_MUTATION_DOMAIN
    from src.core.ledger.ulid import new_ulid
    from src.core.workspace_lease import acquire_lease, release_lease, renew_lease
    lease = acquire_lease(program_id, f"vertex_gather:{uuid4().hex[:12]}", mutation_domain=GATHER_MUTATION_DOMAIN, programs_root=programs_root)
    run_id = f"gather-{new_ulid(now)}"
    try:
        begin_gather_mark(program_id, programs_root, run_id, now, facts_only=True)
        with gather_marker_fence(program_id, programs_root, run_id, facts_only=True, lease=lambda: renew_lease(lease, programs_root=programs_root)):
            fence_gather_write("facts_only")
            compute(program_id, programs_root, now)
            fence_gather_write("clear")
            clear_gather_mark(program_id, programs_root, run_id, facts_only=True, lease_owner=lease.owner, fencing_token=lease.fencing_token)
    finally:
        release_lease(lease, programs_root=programs_root)


def guard_edition(edition: str, programs_root: Path, *, editions_root: Path | None = None, since: GatherMark | None = None, required: bool = False) -> GatherMark | None:
    from src.core.edition_resolver import resolve_edition_paths
    paths = resolve_edition_paths(edition, editions_root=editions_root or programs_root.parent / "editions", programs_root=programs_root)
    if paths is None and required:
        import typer
        raise typer.BadParameter(f"Unknown edition '{edition}'.")
    return require_finished_gather(paths.program_id, programs_root, since=since) if paths is not None else None


def warn_finished_gather(program_id: str, programs_root: Path = PROGRAMS_ROOT) -> str | None:
    try:
        require_finished_gather(program_id, programs_root)
    except ConfigError as error:
        return str(error)
    return None


def warn_edition(edition: str, programs_root: Path) -> str | None:
    from src.core.edition_resolver import resolve_edition_paths
    try:
        paths = resolve_edition_paths(edition, editions_root=programs_root.parent / "editions", programs_root=programs_root)
    except ConfigError:
        return None
    return warn_finished_gather(paths.program_id, programs_root) if paths is not None else None


def guarded_gather_entry(*, program: str | None = None, edition: str | None = None, root: Callable[[], Path] | None = None, cli: bool = False) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    if not (program or edition):
        raise TypeError("A gather guard requires an explicit program or edition argument.")
    def decorate(fn: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(fn)
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            values = inspect.signature(fn).bind_partial(*args, **kwargs).arguments
            selected = values.get("programs_root")
            if not isinstance(selected, Path):
                reports = values.get("reports_root")
                selected = reports.parent / "programs" if isinstance(reports, Path) else (root() if root is not None else PROGRAMS_ROOT)
            program_id = values.get(program) if program else None
            if not isinstance(program_id, str) or not program_id.strip():
                edition_id = values.get(edition) if edition else None
                if not isinstance(edition_id, str) or not edition_id.strip():
                    raise ConfigError("Cannot resolve a program for the gather guard.")
                try:
                    mark = guard_edition(edition_id, selected, required=True)
                except ConfigError as error:
                    if not cli:
                        raise
                    import typer
                    typer.echo(str(error), err=True)
                    raise typer.Exit(code=2) from error
                assert mark is not None
                program_id = mark.program_id
            else:
                try:
                    mark = require_finished_gather(program_id, selected)
                except ConfigError as error:
                    if not cli:
                        raise
                    import typer
                    typer.echo(str(error), err=True)
                    raise typer.Exit(code=2) from error
            prior = _entry.get()
            if prior is not None and prior[0] == program_id and prior[1] == selected:
                mark = require_finished_gather(program_id, selected, since=prior[2])
            token = _entry.set((program_id, selected, mark))
            try:
                return fn(*args, **kwargs)
            finally:
                _entry.reset(token)
        return wrapped
    return decorate


_entry: ContextVar[tuple[str, Path, GatherMark] | None] = ContextVar("gather_guard_entry", default=None)


def check_gather_before_write() -> None:
    entry = _entry.get()
    if entry is not None:
        require_finished_gather(entry[0], entry[1], since=entry[2])
