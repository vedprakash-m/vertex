from __future__ import annotations

import json

import typer

from src.core.edition_resolver import PROGRAMS_ROOT
from src.core.health_explanation import explain_health, health_surfaces

app = typer.Typer(help="Read-only program health explanations.")


@app.command("explain")
def explain_command(
    program: str = typer.Option(..., "--program"),
    format: str = typer.Option("human", "--format"),
    issue: int | None = typer.Option(None, "--issue"),
    edition: str | None = typer.Option(None, "--edition"),
    surfaces: bool = typer.Option(False, "--surfaces"),
) -> None:
    if format not in {"human", "json"}:
        raise typer.BadParameter("--format must be human or json.")
    result = explain_health(program, programs_root=PROGRAMS_ROOT, issue=issue, edition=edition)
    surface_values, differences, codes, notes = health_surfaces(program, programs_root=PROGRAMS_ROOT, issue=issue, edition=edition) if surfaces else ({}, [], [], [])
    if format == "json":
        payload = result.payload()
        if surfaces:
            payload["surfaces"] = surface_values
            payload["differences"] = differences
            payload["notes"] = notes
            payload["detail"] = {"codes": list(result.codes), "surface_codes": codes}
        typer.echo(json.dumps(payload, sort_keys=True))
        return
    typer.echo(f"Today: {result.today}; proposed: {result.proposed}")
    for reason in result.reasons:
        typer.echo(reason)
    for warning in result.warnings:
        typer.echo(f"Warning: {warning}")
    for name, value in surface_values.items():
        typer.echo(f"{name}: {value}")
    for difference in differences:
        typer.echo(difference)
    for note in notes:
        typer.echo(f"Note: {note}")
