from __future__ import annotations

from datetime import date
from pathlib import Path


def plan_new_command(
    program: str,
    edition: str,
    issue: int,
    issue_date: date,
    publication: str = "vertex",
    intake: str = "none",
) -> None:
    """Create a magazine issue plan from the configured edition sections."""


def plan_place_command(
    program: str,
    edition: str,
    issue: int,
    item: str,
    section: str,
    position: int | None = None,
) -> None:
    """Place or move an editorial item in an issue plan."""


def plan_drop_command(
    program: str,
    edition: str,
    issue: int,
    item: str,
    reason: str,
) -> None:
    """Remove an item placement and record the operator's reason."""


def item_new_command(
    program: str,
    edition: str,
    kind: str,
    item_id: str,
    from_intake: str | None = None,
) -> None:
    """Create a valid item scaffold for the selected editorial kind."""


def item_edit_command(
    program: str,
    edition: str,
    item: str,
    file: Path,
    expect_revision: int,
) -> None:
    """Apply an item edit only when the expected revision is current."""


def lint_command(program: str, edition: str, issue: int) -> None:
    """Print authoring findings for the issue without failing on findings."""


def qa_command(
    program: str,
    edition: str,
    issue: int,
    result: str,
    code: str,
    note: str,
) -> None:
    """Run the pre-publish QA slice for one issue."""


def render_command(
    program: str,
    edition: str,
    issue: int,
    check: bool = False,
) -> None:
    """Write the preview, optionally evaluating release gates without output writes."""


def packets_command(
    program: str,
    edition: str,
    issue: int,
    reminders: bool = False,
) -> None:
    """Issue current owner packet drafts or only unanswered reminders."""


def replies_add_command(
    program: str,
    edition: str,
    issue: int,
    code: str,
    verdict: str,
    sender: str,
    received: str,
    excerpt_file: Path,
    message_id: str | None = None,
) -> None:
    """Append one owner reply row with its required confirmed excerpt."""


def approve_command(
    program: str,
    edition: str,
    issue: int,
    stage: str | None = None,
    abandon_save: bool = False,
    reason: str | None = None,
) -> None:
    """Run a TTY-only save, release, or abandon-save approval flow."""
