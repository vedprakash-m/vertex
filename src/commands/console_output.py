from __future__ import annotations

import sys

import typer


def echo_console_safe(text: str, *, stdout: object | None = None) -> None:
    try:
        typer.echo(text)
    except UnicodeEncodeError as error:
        encoding = error.encoding or getattr(stdout or sys.stdout, "encoding", None) or "utf-8"
        typer.echo(text.encode(encoding, errors="replace").decode(encoding, errors="replace"))
