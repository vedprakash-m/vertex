from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from functools import wraps
from pathlib import Path
from threading import Thread
from typing import ParamSpec, TypeVar

import typer

from src.core.exchange.refresh import (
    Outcome,
    RefreshPaths,
    begin,
    check,
    drop,
    facts,
    finish,
    quick_notice,
    repair,
    status,
)
from src.core.workspace_paths import PROGRAMS_ROOT

P = ParamSpec("P")
R = TypeVar("R")
refresh_app = typer.Typer(help="Check and complete Program Context refresh exchange requests.")


def _paths() -> RefreshPaths:
    return RefreshPaths(PROGRAMS_ROOT / ".exchange", Path.home())


def _code(outcome: Outcome) -> int:
    return {Outcome.COMPLETE: 0, Outcome.INCOMPLETE: 1, Outcome.DISABLED: 3, Outcome.UNAVAILABLE: 4}[outcome]


def _emit(report: object) -> None:
    from src.core.exchange.refresh import CheckReport, RefreshReport

    if isinstance(report, CheckReport):
        typer.echo(f"{report.outcome.value}: {report.message}")
        for draft in report.drafts:
            for finding in draft.findings:
                typer.echo(f"{draft.request_id} {draft.file_name}: {finding.message}")
        raise typer.Exit(code=_code(report.outcome))
    if isinstance(report, RefreshReport):
        typer.echo(f"{report.outcome.value}: {report.message}")
        for item in report.open_items:
            typer.echo(f"{item.request_id}: {item.reason} (attempts: {item.attempts})")
        for order in report.work_orders:
            typer.echo(f"{order.request_id} ({order.kind}) staging: {order.staging_dir}")
            typer.echo(f"Files to stage: {', '.join(order.files_to_stage) or 'none (stub)'}")
            if order.replaced_by:
                typer.echo(f"Replaced by: {order.replaced_by}")
            if order.work_map_path is not None:
                typer.echo(f"Work map: {order.work_map_path}")
            if order.since:
                typer.echo(f"Since: {order.since}" + (" (provisional default)" if order.since_default else ""))
            if order.previous_path is not None:
                typer.echo(f"Previous: {order.previous_path} (reference only, not proof or approval)")
                typer.echo("Change only what changed since the stated since date; update the header.")
            if order.fact_numbers:
                typer.echo("Facts: - [F:<program-id>-<number>] YYYY-MM-DD | <label> | <claim> | source: <link or ID>")
                typer.echo("Fact labels: confirmed, reported, inferred, unknown")
                for program, number in order.fact_numbers:
                    typer.echo(f"Next fact ID: {program}-{number}")
            for question in order.questions:
                for line in question.text.splitlines():
                    typer.echo(f"  {question.number}. {line}" if line == question.text.splitlines()[0] else f"     {line}")
        for ident in report.answered:
            typer.echo(f"Answered: {ident}")
        for ident in report.later:
            typer.echo(f"Later: {ident}")
        for problem in report.malformed:
            typer.echo(f"Malformed: {problem.name}: {problem.reason}")
        for conflict in report.conflicts:
            typer.echo(f"Conflict: {conflict}")
        raise typer.Exit(code=_code(report.outcome))


@refresh_app.command("begin")
def begin_command() -> None:
    """Start or resume a refresh and list work orders."""
    _emit(begin(_paths(), now=datetime.now(UTC)))


@refresh_app.command("check")
def check_command() -> None:
    """Check staged drafts without publishing."""
    _emit(check(_paths(), now=datetime.now(UTC)))


@refresh_app.command("finish")
def finish_command() -> None:
    """Publish and verify the frozen refresh plan."""
    _emit(finish(_paths(), now=datetime.now(UTC)))


@refresh_app.command("status")
def status_command() -> None:
    """Show open exchange requests and attempts."""
    _emit(status(_paths(), now=datetime.now(UTC)))


@refresh_app.command("repair")
def repair_command() -> None:
    """Archive a damaged receipt without resuming it."""
    _emit(repair(_paths(), now=datetime.now(UTC)))


@refresh_app.command("drop")
def drop_command(request_id: str) -> None:
    """Drop a tracked request whose guarded file is missing."""
    _emit(drop(_paths(), request_id, now=datetime.now(UTC)))


@refresh_app.command("facts")
def facts_command(
    program: str = typer.Option(..., "--program"),
    check: list[Path] = typer.Option(None, "--check", help="Draft files to check (repeat or give more paths)."),
    drafts: list[Path] = typer.Argument(None, hidden=True),
) -> None:
    """List checked facts or review citations in draft files without writing."""
    report = facts(_paths(), program, files=tuple(check or ()) + tuple(drafts or ()))
    typer.echo(f"{report.outcome.value}: {report.message}")
    if not check and not drafts:
        for record in report.facts:
            item = record.fact
            typer.echo(f"{item.id} | {item.date} | {item.label} | {item.claim} | source: {item.source}")
    for citation in report.citations:
        location = f"{citation.file}:{citation.line}: {citation.id}"
        if citation.text:
            typer.echo(f"{location}: {citation.text}")
        if citation.fact is not None:
            item = citation.fact
            typer.echo(f"{location}: {item.id} | {item.date} | {item.label} | {item.claim} | source: {item.source}")
        if citation.reason is not None:
            typer.echo(f"{location}: {citation.reason}")
    for path in report.empty_files:
        typer.echo(f"{path}: no checked citations found")
    raise typer.Exit(code=_code(report.outcome))


def notify_open_requests(*, timeout_seconds: float = 2.0) -> None:
    try:
        paths = _paths()
        today = datetime.now(UTC).date()
        data = []

        def worker() -> None:
            try:
                data.append(quick_notice(paths, today=today))
            except Exception:  # noqa: BLE001
                return

        thread = Thread(target=worker, daemon=True)
        thread.start()
        thread.join(timeout=max(0.0, timeout_seconds))
        if thread.is_alive() or not data or data[0] is None:
            return
        notice = data[0]
        if notice.open_count:
            typer.echo(f"{notice.open_count} exchange request{'s' if notice.open_count != 1 else ''} open", err=True)
        elif notice.unfinished:
            typer.echo("1 unfinished exchange refresh", err=True)
    except Exception:  # noqa: BLE001
        return


def with_open_request_notice(command: Callable[P, R]) -> Callable[P, R]:
    @wraps(command)
    def wrapped(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return command(*args, **kwargs)
        finally:
            try:
                notify_open_requests()
            except Exception:  # noqa: BLE001, S110
                pass

    return wrapped


def exchange_doctor_advisory(*, programs_root: Path, today: date) -> str | None:
    try:
        notice = quick_notice(RefreshPaths(programs_root / ".exchange", Path.home()), today=today)
        if notice is None:
            return None
        if notice.open_count and notice.oldest_days is not None and notice.oldest_days > 3:
            return f"Exchange: {notice.open_count} request(s) open; oldest {notice.oldest_days} days."
        if notice.unfinished:
            return "Exchange: an unfinished refresh remains."
        if notice.open_count:
            return f"Exchange: {notice.open_count} request(s) open."
    except OSError:
        return "Exchange: the questions folder cannot be read."
    except Exception:  # noqa: BLE001
        return None
    return None
