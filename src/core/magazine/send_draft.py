from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from pathlib import Path, PurePosixPath

from src.core.eml_writer import build_eml_bytes, write_eml_atomic


@dataclass(frozen=True, slots=True)
class SendDraft:
    path: Path
    recipient: str
    digest: str


def send_draft_relative_path(issue: int) -> str:
    return f"send/issue_{issue:03d}.eml"


def resolve_send_draft_path(
    issue_root: Path,
    draft_ref: str,
    *,
    issue: int,
) -> Path:
    if (
        not draft_ref
        or "\\" in draft_ref
        or ":" in draft_ref
        or draft_ref.startswith("/")
        or PurePosixPath(draft_ref).parts
        != (PurePosixPath(send_draft_relative_path(issue)).parts)
    ):
        raise ValueError(
            f"SEND NOT READY: draft path must be the stable "
            f"{send_draft_relative_path(issue)} path"
        )
    root = issue_root.resolve()
    candidate = (root / Path(*PurePosixPath(draft_ref).parts)).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError(
            f"SEND NOT READY: draft path must remain under the issue root "
            f"as {send_draft_relative_path(issue)}"
        )
    return candidate


def write_send_draft(
    issue_root: Path,
    release_root: Path,
    *,
    edition_title: str,
    issue: int,
    recipient: str,
    generated_at: datetime,
) -> SendDraft:
    issue_root = issue_root.resolve()
    path = resolve_send_draft_path(
        issue_root,
        send_draft_relative_path(issue),
        issue=issue,
    )
    if not recipient or recipient != recipient.strip():
        raise ValueError("Release audience distribution_list is invalid.")
    if generated_at.tzinfo is None:
        raise ValueError("Send draft time must include a timezone.")
    preview_path = release_root / "preview.html"
    try:
        html_body = preview_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ValueError(
            "Archived release preview is missing or unreadable."
        ) from exc
    subject = f"{edition_title} issue {issue:03d}"
    eml_bytes = build_eml_bytes(
        to=(recipient,),
        cc=(),
        bcc=(),
        subject=subject,
        html_body=html_body,
        text_body=f"{edition_title} issue {issue:03d}",
        from_display_name=None,
        from_email=None,
        generated_at=generated_at.astimezone(timezone.utc),
        mark_as_draft=True,
    )
    write_eml_atomic(path, eml_bytes=eml_bytes)
    draft = SendDraft(
        path=path,
        recipient=recipient,
        digest=sha256(eml_bytes).hexdigest(),
    )
    verify_send_draft(draft)
    return draft


def verify_send_draft(draft: SendDraft) -> None:
    try:
        eml_bytes = draft.path.read_bytes()
    except OSError as exc:
        raise ValueError("Send draft is missing or unreadable.") from exc
    if sha256(eml_bytes).hexdigest() != draft.digest:
        raise ValueError("Send draft changed after its recipient confirmation.")
    message = BytesParser(policy=policy.default).parsebytes(eml_bytes)
    to_values = message.get_all("To", [])
    if len(to_values) != 1 or str(to_values[0]) != draft.recipient:
        raise ValueError("Send draft To header does not match the release audience.")
    if message.get_all("Cc", []) or message.get_all("Bcc", []):
        raise ValueError("Send draft Cc and Bcc headers must be empty.")
    if str(message.get("X-Unsent", "")) != "1":
        raise ValueError("Send draft is not marked unsent.")


__all__ = [
    "SendDraft",
    "resolve_send_draft_path",
    "send_draft_relative_path",
    "verify_send_draft",
    "write_send_draft",
]
