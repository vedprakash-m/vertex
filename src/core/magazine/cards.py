from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class VedCard:
    what: str
    steps: tuple[str, ...]
    expect: str
    then: str
    failures: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not 1 <= len(self.steps) <= 4:
            raise ValueError("A Ved card must contain one to four steps.")
        if not 1 <= len(self.failures) <= 3:
            raise ValueError("A Ved card must contain one to three failures.")


def _issued_file(path: str | None, *, required: bool = False) -> str | None:
    if path is None:
        if required:
            raise ValueError("An issued file is required.")
        return None
    value = path.strip()
    if not value or value.startswith(("template", "templates")):
        raise ValueError("The card must name the issued file.")
    return value


def render_card(card: VedCard) -> str:
    steps = "  ".join(
        f"{index}. {step}" for index, step in enumerate(card.steps, start=1)
    )
    lines = [
        f"VED ACTION  {card.what}",
        f"DO:     {steps}",
        f"EXPECT: {card.expect}",
        f'THEN:   tell the agent "{card.then}"',
    ]
    lines.append("IF IT FAILS:")
    lines.extend(
        f"  - {symptom}: {fix}" for symptom, fix in card.failures
    )
    return "\n".join(lines)


def run_save_script_card(*, issued_file: str, page_url: str) -> VedCard:
    path = _issued_file(issued_file, required=True)
    return VedCard(
        "Run save script",
        (
            f"Open {page_url}.",
            "Open DevTools Console.",
            f"Paste the contents of {path}; press Enter.",
        ),
        "The console prints VERTEX RESULT: OK and names the saved download.",
        "save result",
        (
            ("Paste blocked", "type allow pasting, press Enter, then paste again"),
            ("Wrong page", f"open {page_url} and rerun"),
            ("VERTEX RESULT: FAILED", "tell the agent the complete line"),
        ),
    )


def run_intake_status_script_card(
    *,
    issued_file: str,
    page_url: str,
) -> VedCard:
    path = _issued_file(issued_file, required=True)
    return VedCard(
        "Run intake status script",
        (
            f"Open {page_url}.",
            "Open DevTools Console.",
            f"Paste the contents of {path}; press Enter.",
        ),
        "The console prints VERTEX RESULT: OK and a status download is present.",
        "intake status result",
        (
            ("Paste blocked", "type allow pasting, press Enter, then paste again"),
            ("Wrong page", f"open {page_url} and rerun"),
            ("Download blocked", "allow downloads for the site"),
        ),
    )


def view_draft_card(*, page_url: str) -> VedCard:
    return VedCard(
        "View draft",
        (
            f"Open {page_url}.",
            "Confirm the draft appears on desktop.",
            "Press F12, then Ctrl+Shift+M, and choose 390.",
        ),
        "The expected draft is visible at desktop and 390 px.",
        "draft viewed",
        (
            ("Draft not visible", f"confirm you are signed in, then open {page_url}"),
            ("Phone width missing", "choose 390 px in responsive mode"),
        ),
    )


def publish_card(*, page_url: str) -> VedCard:
    return VedCard(
        "Publish",
        (f"Open {page_url}.", "Publish the page in SharePoint."),
        "The page is published and the normal SharePoint publish confirmation is visible.",
        "published",
        (
            (
                "Publish missing",
                "if the page is checked out, discard check-out and tell the agent re-pin",
            ),
        ),
    )


def send_card(*, distribution_list: str) -> VedCard:
    return VedCard(
        "Send",
        (
            "Run the send command and open the draft EML it names.",
            f"Confirm To is {distribution_list} and Cc and Bcc are empty.",
            "Send the draft manually.",
        ),
        f"The unsent draft is sent from Outlook to {distribution_list}.",
        "sent",
        (
            ("Draft missing", "rerun send and report the error"),
            ("Wrong envelope", "cancel and type failed"),
        ),
    )


def copy_page_card(*, source_url: str) -> VedCard:
    return VedCard(
        "Copy page",
        (
            f"Open {source_url}.",
            "Choose New, Copy of this page, and copy from the previous issue.",
        ),
        "A new issue-page draft opens.",
        "page copied",
        (
            (
                "Copy option missing",
                "choose New, Copy of this page, from the previous issue",
            ),
        ),
    )


def grant_browser_access_card(*, site_url: str) -> VedCard:
    return VedCard(
        "Grant browser access",
        ("Allow the configured site in the approval popup.",),
        f"Browser access is allowed for {site_url}.",
        "browser access allowed",
        (("Approval popup", f"allow {site_url}"),),
    )


def reader_visible_recovery_card(
    *,
    correction: bool,
    issued_file: str | None = None,
    page_url: str,
) -> VedCard:
    action = (
        "Restore the previous version from Version history."
        if correction
        else "Delete the page."
    )
    return VedCard(
        "Recover reader-visible draft",
        (f"Open {page_url}.", action),
        "The reader-visible draft has been rolled back.",
        "recovery complete; re-pin",
        (("Recovery unavailable", "tell the agent the exact UI state"),),
    )


__all__ = [
    "VedCard",
    "copy_page_card",
    "grant_browser_access_card",
    "publish_card",
    "reader_visible_recovery_card",
    "render_card",
    "run_intake_status_script_card",
    "run_save_script_card",
    "send_card",
    "view_draft_card",
]
