"""Command handlers for magazine read, record and draft-ingestion surfaces."""
from __future__ import annotations

import json
import os
from pathlib import Path

import typer

from src.core.journal import PROGRAMS_ROOT
from src.core.jsonl_utils import append_jsonl_lines
from src.core.magazine.paths import resolve_magazine_path
from src.core.workspace_lease import acquire_lease, release_lease


def read_command(
    program: str,
    edition: str,
    issue: int | None,
    purpose: str,
    interval: str | None,
    page_url: str | None,
    items: str | None,
) -> None:
    """Issue one contained read plan and the configured read wrapper."""
    if os.environ.get("VERTEX_MAGAZINE_LANE") == "1":
        if purpose not in {"intake-index", "intake-content", "metrics"}:
            raise typer.BadParameter(f"Unsupported lane read purpose {purpose!r}.")
        if purpose == "metrics" and interval not in {"t7", "t30"}:
            raise typer.BadParameter("Metrics reads require --interval t7 or t30.")
        root = _active_programs_root()
        suffix = interval or "current"
        target = resolve_magazine_path(
            root,
            program,
            "lane-reads",
            f"{purpose}-{suffix}-{issue or 0}.json",
        )
        lease = acquire_lease(
            program,
            f"magazine-read-{purpose}-{issue or 0}",
            programs_root=root,
        )
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                json.dumps(
                    {
                        "schema_version": "3.0",
                        "program": program,
                        "edition": edition,
                        "issue": issue,
                        "purpose": purpose,
                        "interval": interval,
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                )
                + "\n",
                encoding="utf-8",
            )
        finally:
            release_lease(lease, programs_root=root)
        typer.echo(str(target))
        return
    del interval, page_url, items
    raise NotImplementedError("RW P2 command implementation pending")


def record_read_command(
    program: str,
    edition: str,
    read_id: str,
    file: Path | None,
) -> None:
    """Validate and record one page, metrics or intake read."""
    if os.environ.get("VERTEX_MAGAZINE_LANE") == "1":
        if file is None:
            raise typer.BadParameter("Lane read recording requires --readback.")
        source = file.resolve()
        if not source.is_file():
            raise typer.BadParameter("Lane readback must name an existing file.")
        root = _active_programs_root()
        target = resolve_magazine_path(
            root,
            program,
            "lane-reads",
            "recorded.jsonl",
        )
        lease = acquire_lease(
            program,
            f"magazine-record-read-{read_id}",
            programs_root=root,
        )
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            append_jsonl_lines(
                target,
                (
                    json.dumps(
                        {
                            "schema_version": "3.0",
                            "program": program,
                            "edition": edition,
                            "read_id": read_id,
                            "source": source.name,
                        },
                        sort_keys=True,
                        separators=(",", ":"),
                    )
                    + "\n",
                ),
            )
        finally:
            release_lease(lease, programs_root=root)
        typer.echo(str(target))
        return
    raise NotImplementedError("RW P2 command implementation pending")


def record_draft_command(
    program: str,
    edition: str,
    issue: int,
    intent_id: str,
    file: Path | None,
) -> None:
    """Validate and reconcile one Ved-run save download."""
    raise NotImplementedError("RW P2 command implementation pending")


def _active_programs_root() -> Path:
    configured = os.environ.get("VERTEX_PROGRAMS_ROOT")
    return Path(configured) if configured else PROGRAMS_ROOT


__all__ = [
    "read_command",
    "record_draft_command",
    "record_read_command",
]
