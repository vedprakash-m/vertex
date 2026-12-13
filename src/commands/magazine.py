from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import sys
from typing import Literal
from uuid import uuid4

import typer

from src.core.journal import PROGRAMS_ROOT
from src.core.magazine.feedback import (
    FeedbackDisposition,
    FeedbackRecord,
    append_feedback,
    load_feedback,
    render_feedback,
)
from src.core.magazine.store import load_edition
from src.core.workspace_lease import acquire_lease, release_lease
from src.core.yaml_utils import load_yaml_mapping

from src.commands import (
    magazine_authoring,
    magazine_intake,
    magazine_lifecycle,
    magazine_reads,
)
from src.core.magazine import intake, lifecycle, reads, trend
from src.core.magazine import status as magazine_status


app = typer.Typer(help="Create and verify SharePoint newsletter issues.")
item_app = typer.Typer(help="Create or revise an editorial item.")
feedback_app = typer.Typer(help="Record and list newsletter feedback.")
plan_app = typer.Typer(help="Create and revise magazine issue plans.")
intake_app = typer.Typer(help="Import and vet bounded newsletter intake.")
replies_app = typer.Typer(help="Record owner replies and excerpts.")
app.add_typer(item_app, name="item")
app.add_typer(feedback_app, name="feedback")
app.add_typer(plan_app, name="plan")
app.add_typer(intake_app, name="intake")
app.add_typer(replies_app, name="replies")
_MAGAZINE_LANE_MODULES = (
    magazine_authoring,
    magazine_intake,
    magazine_lifecycle,
    magazine_reads,
    intake,
    lifecycle,
    magazine_status,
    reads,
    trend,
)


def _process_is_tty() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def _resolve_program_root(program_id: str) -> Path:
    from src.core.magazine.paths import resolve_program_root

    return resolve_program_root(PROGRAMS_ROOT, program_id)


def _resolve_magazine_program(
    edition_id: str,
    *,
    programs_root: Path = PROGRAMS_ROOT,
) -> str:
    matches = [
        path.parents[3].name
        for path in programs_root.glob(
            f"*/magazine/editions/{edition_id}/edition.yaml"
        )
        if path.is_file()
    ]
    if len(matches) != 1:
        detail = "missing" if not matches else "ambiguous"
        raise ValueError(
            f"Newsletter edition {edition_id!r} has {detail} program binding."
        )
    return matches[0]


@item_app.command("new")
def item_new_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    input_file: Path = typer.Option(
        ..., "--file", exists=True, file_okay=True, dir_okay=False, readable=True
    ),
) -> None:
    payload = load_yaml_mapping(input_file)
    magazine_authoring.item_new_command(
        program,
        edition,
        str(payload["kind"]),
        str(payload["id"]),
        from_intake=(
            str(payload["from_intake"])
            if payload.get("from_intake") is not None
            else None
        ),
    )


@item_app.command("edit")
def item_edit_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    item_id: str = typer.Option(..., "--item", help="Existing item id."),
    input_file: Path = typer.Option(
        ..., "--file", exists=True, file_okay=True, dir_okay=False, readable=True
    ),
) -> None:
    payload = load_yaml_mapping(input_file)
    try:
        expected_revision = int(payload["revision"])
    except (KeyError, TypeError, ValueError) as error:
        raise typer.BadParameter(
            "--file must contain an integer revision."
        ) from error
    magazine_authoring.item_edit_command(
        program,
        edition,
        item_id,
        input_file,
        expected_revision,
    )


@feedback_app.command("record")
def feedback_record_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    feedback_date: str = typer.Option(..., "--date", help="Feedback date (YYYY-MM-DD)."),
    source: str = typer.Option(..., "--from", help="Feedback source or person label."),
    request: str = typer.Option(..., "--request", help="What they asked."),
    disposition: str = typer.Option(..., "--disposition", help="Validated disposition."),
    note: str = typer.Option(..., "--note", help="Disposition note; required for Declined."),
) -> None:
    program = program.strip()
    edition = edition.strip()
    program_root = _resolve_program_root(program)
    load_edition(program_root, edition)
    try:
        parsed_date = date.fromisoformat(feedback_date)
    except ValueError as error:
        raise typer.BadParameter("--date must be YYYY-MM-DD.") from error
    try:
        parsed_disposition = FeedbackDisposition(disposition)
    except ValueError:
        enum_name = disposition.strip().upper().replace(" ", "_").replace("-", "_")
        try:
            parsed_disposition = FeedbackDisposition[enum_name]
        except KeyError as error:
            choices = ", ".join(item.value for item in FeedbackDisposition)
            raise typer.BadParameter(
                f"--disposition must be one of: {choices}."
            ) from error
    try:
        record = FeedbackRecord(
            feedback_date=parsed_date,
            source=source.strip(),
            request=request.strip(),
            disposition=parsed_disposition,
            note=note.strip(),
        )
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    feedback_path = (
        program_root
        / "magazine"
        / "editions"
        / edition
        / "feedback.md"
    )
    lease = acquire_lease(
        program,
        f"magazine-feedback-{uuid4()}",
        programs_root=PROGRAMS_ROOT,
    )
    try:
        added = append_feedback(feedback_path, record)
    finally:
        release_lease(lease, programs_root=PROGRAMS_ROOT)
    typer.echo(
        "recorded" if added else "duplicate"
    )


@feedback_app.command("list")
def feedback_list_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
) -> None:
    program = program.strip()
    edition = edition.strip()
    program_root = _resolve_program_root(program)
    load_edition(program_root, edition)
    feedback_path = (
        program_root
        / "magazine"
        / "editions"
        / edition
        / "feedback.md"
    )
    typer.echo(render_feedback(load_feedback(feedback_path)), nl=False)


@app.command("packets")
def packets_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    issue: int = typer.Option(..., "--issue", min=1),
) -> None:
    magazine_authoring.packets_command(program, edition, issue)


@app.command("attest")
def attest_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
) -> None:
    magazine_lifecycle.attest_command(program.strip(), edition.strip())


@app.command("lint")
def lint_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    issue: int = typer.Option(..., "--issue", min=1),
) -> None:
    magazine_authoring.lint_command(program, edition, issue)


@app.command("status")
def status_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    issue: int | None = typer.Option(None, "--issue", min=1),
    intake: bool = typer.Option(
        False,
        "--intake",
        help="Inspect the edition intake position.",
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Emit the lifecycle next action as JSON.",
    ),
) -> None:
    magazine_lifecycle.status_command(
        program=program.strip(),
        edition=edition.strip(),
        issue=issue,
        intake=intake,
        json_output=json_output,
        programs_root=PROGRAMS_ROOT,
    )


@plan_app.command("new")
def plan_new_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    issue: int = typer.Option(..., "--issue", min=1),
    issue_date: str = typer.Option(
        ..., "--issue-date", help="Target publication date."
    ),
    publication: str = typer.Option("vertex", "--publication"),
    intake: str = typer.Option("none", "--intake"),
) -> None:
    magazine_authoring.plan_new_command(
        program,
        edition,
        issue,
        date.fromisoformat(issue_date),
        publication,
        intake,
    )


@plan_app.command("place")
def plan_place_command(
    program: str = typer.Option(..., "--program"),
    edition: str = typer.Option(..., "--edition"),
    issue: int = typer.Option(..., "--issue", min=1),
    item: str = typer.Option(..., "--item"),
    section: str = typer.Option(..., "--section"),
    position: int | None = typer.Option(None, "--position", min=0),
) -> None:
    magazine_authoring.plan_place_command(
        program,
        edition,
        issue,
        item,
        section,
        position,
    )


@plan_app.command("drop")
def plan_drop_command(
    program: str = typer.Option(..., "--program"),
    edition: str = typer.Option(..., "--edition"),
    issue: int = typer.Option(..., "--issue", min=1),
    item: str = typer.Option(..., "--item"),
    reason: str = typer.Option(..., "--reason"),
) -> None:
    magazine_authoring.plan_drop_command(
        program,
        edition,
        issue,
        item,
        reason,
    )


@intake_app.command("import")
def intake_import_command(
    program: str = typer.Option(..., "--program"),
    edition: str = typer.Option(..., "--edition"),
    read_id: str | None = typer.Option(None, "--read-id"),
    status_result: bool = typer.Option(False, "--status-result"),
    intent_id: str | None = typer.Option(None, "--intent-id"),
    file: Path | None = typer.Option(
        None, "--file", exists=True, file_okay=True, dir_okay=False, readable=True
    ),
) -> None:
    magazine_intake.intake_import(
        program,
        edition,
        read_id=read_id,
        status_result=status_result,
        intent_id=intent_id,
        file=file,
    )


@intake_app.command("vet")
def intake_vet_command(
    program: str = typer.Option(..., "--program"),
    edition: str = typer.Option(..., "--edition"),
    propose: bool = typer.Option(False, "--propose"),
) -> None:
    magazine_intake.intake_vet(program, edition, propose=propose)


@replies_app.command("add")
def replies_add_command(
    program: str = typer.Option(..., "--program"),
    edition: str = typer.Option(..., "--edition"),
    issue: int = typer.Option(..., "--issue", min=1),
    code: str = typer.Option(..., "--code"),
    verdict: str = typer.Option(..., "--verdict"),
    sender: str = typer.Option(..., "--sender"),
    received: str = typer.Option(..., "--received"),
    excerpt_file: Path = typer.Option(
        ..., "--excerpt-file", exists=True, file_okay=True, dir_okay=False, readable=True
    ),
    message_id: str | None = typer.Option(None, "--message-id"),
) -> None:
    magazine_authoring.replies_add_command(
        program,
        edition,
        issue,
        code,
        verdict,
        sender,
        received,
        excerpt_file,
        message_id,
    )


@app.command("read")
def read_command(
    program: str = typer.Option(..., "--program"),
    edition: str = typer.Option(..., "--edition"),
    issue: int | None = typer.Option(None, "--issue", min=1),
    purpose: str = typer.Option(..., "--purpose"),
    page_url: str | None = typer.Option(None, "--page-url"),
    items: str | None = typer.Option(None, "--items"),
) -> None:
    magazine_reads.read_command(
        program,
        edition,
        issue,
        purpose,
        page_url,
        items,
    )


@app.command("metrics")
def metrics_command(
    program: str = typer.Option(..., "--program"),
    edition: str = typer.Option(..., "--edition"),
    issue: int = typer.Option(..., "--issue", min=1),
    file: Path | None = typer.Option(
        None, "--file", exists=True, file_okay=True, dir_okay=False, readable=True
    ),
) -> None:
    magazine_intake.metrics_command(program, edition, issue, file)


@app.command("trend")
def trend_command(
    program: str = typer.Option(..., "--program"),
    edition: str = typer.Option(..., "--edition"),
    issue: int = typer.Option(..., "--issue", min=1),
) -> None:
    magazine_intake.trend_command(program, edition, issue)


@app.command("qa")
def qa_command(
    program: str = typer.Option(..., "--program"),
    edition: str = typer.Option(..., "--edition"),
    issue: int = typer.Option(..., "--issue", min=1),
    result: str = typer.Option(..., "--result"),
    code: str = typer.Option(..., "--code"),
    note: str = typer.Option(..., "--note"),
) -> None:
    magazine_authoring.qa_command(
        program,
        edition,
        issue,
        result,
        code,
        note,
    )


@app.command("approve")
def approve_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    issue: int = typer.Option(..., "--issue", min=1),
    stage: Literal["save", "release"] | None = typer.Option(
        None, "--stage", help="Approval stage."
    ),
    abandon_save: bool = typer.Option(
        False,
        "--abandon-save",
        help="Close the current open save intent as abandoned.",
    ),
    reason: str | None = typer.Option(
        None,
        "--reason",
        help="Reason for --abandon-save.",
    ),
) -> None:
    result = magazine_lifecycle.approve_command(
        program.strip(),
        edition.strip(),
        issue,
        stage,
        abandon_save,
        reason=reason,
        programs_root=PROGRAMS_ROOT,
        is_tty=_process_is_tty,
        prompt=typer.prompt,
    )
    typer.echo(json.dumps(dict(result), default=str, sort_keys=True))


@app.command("send")
def send_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    issue: int = typer.Option(..., "--issue", min=1),
) -> None:
    result = magazine_lifecycle.send_command(
        program.strip(),
        edition.strip(),
        issue,
        programs_root=PROGRAMS_ROOT,
        is_tty=_process_is_tty,
        prompt=typer.prompt,
    )
    typer.echo(json.dumps(dict(result), default=str, sort_keys=True))


@app.command("render")
def render_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    issue: int = typer.Option(..., "--issue", min=1),
    check: bool = typer.Option(False, "--check", help="Evaluate without writing."),
    preview: bool = typer.Option(
        False,
        "--preview",
        help="Write a styled preview without issuing scripts or intents.",
    ),
) -> None:
    if check and preview:
        raise typer.BadParameter("--check and --preview are mutually exclusive.")
    magazine_authoring.render_command(program, edition, issue, check)


@app.command("record")
def record_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    read_id: str | None = typer.Option(None, "--read"),
    intent_id: str | None = typer.Option(None, "--intent"),
    file: Path | None = typer.Option(
        None, "--file", exists=True, file_okay=True, dir_okay=False, readable=True
    ),
    pin: bool = typer.Option(False, "--pin"),
    draft: bool = typer.Option(False, "--draft"),
    check: bool = typer.Option(False, "--check"),
    publish: bool = typer.Option(False, "--publish"),
    metrics: bool = typer.Option(False, "--metrics"),
    issue: int | None = typer.Option(None, "--issue", min=1),
    item_id: str | None = typer.Option(None, "--item-id"),
    file_name: str | None = typer.Option(None, "--file-name"),
    readback: Path | None = typer.Option(
        None, "--readback", exists=True, file_okay=True, dir_okay=False, readable=True
    ),
) -> None:
    if read_id is not None:
        if intent_id is not None or draft or pin or check or publish or metrics:
            raise typer.BadParameter("--read is mutually exclusive with draft modes.")
        magazine_reads.record_read_command(program, edition, read_id, file)
        return
    if draft and intent_id is not None:
        if issue is None:
            raise typer.BadParameter("--issue is required with --draft.")
        if pin or check or publish or metrics:
            raise typer.BadParameter("--draft must be the only record mode.")
        magazine_reads.record_draft_command(
            program,
            edition,
            issue,
            intent_id,
            file,
        )
        return
    if metrics:
        if issue is None:
            raise typer.BadParameter("--issue is required.")
        magazine_intake.metrics_command(program, edition, issue, readback)
        return
    if draft:
        if issue is None:
            raise typer.BadParameter("--issue is required.")
        magazine_reads.record_draft_command(
            program,
            edition,
            issue,
            "P0.5",
            readback,
        )
        return
    magazine_reads.record_read_command(
        program,
        edition,
        "P0.5",
        readback,
    )


@app.command("confirm")
def confirm_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
) -> None:
    magazine_lifecycle.confirm_command(program.strip(), edition.strip(), 0)


@app.command("withdraw")
def withdraw_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    issue: int = typer.Option(..., "--issue", min=1),
    arev: int = typer.Option(..., "--arev", min=1),
    reason: str = typer.Option(..., "--reason", help="Privacy withdrawal reason."),
) -> None:
    result = magazine_lifecycle.withdraw_command(
        program.strip(),
        edition.strip(),
        issue,
        arev,
        reason.strip(),
        programs_root=PROGRAMS_ROOT,
        is_tty=_process_is_tty,
        prompt=typer.prompt,
    )
    typer.echo(json.dumps(dict(result), default=str, sort_keys=True))
