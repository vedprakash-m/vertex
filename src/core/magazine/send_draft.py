from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from html import escape
from pathlib import Path

from src.core.eml_writer import build_eml_bytes, write_eml_atomic


@dataclass(frozen=True, slots=True)
class SendDraft:
    path: Path
    recipient: str
    digest: str


def write_send_draft(
    issue_root: Path,
    release_root: Path,
    *,
    edition_title: str,
    issue: int,
    recipient: str,
    generated_at: datetime,
) -> SendDraft:
    if not recipient or recipient != recipient.strip():
        raise ValueError("Release audience distribution_list is invalid.")
    if generated_at.tzinfo is None:
        raise ValueError("Send draft time must include a timezone.")
    preview_path = release_root / "preview.html"
    issue_preview_path = issue_root / "render" / "preview.html"
    html_body = (
        preview_path.read_text(encoding="utf-8")
        if preview_path.is_file()
        else (
            issue_preview_path.read_text(encoding="utf-8")
            if issue_preview_path.is_file()
            else (
                "<html><body><p>"
                f"{escape(edition_title)} issue {issue:03d}"
                "</p></body></html>\n"
            )
        )
    )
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
    path = issue_root / "send" / f"issue_{issue:03d}.eml"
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


__all__ = ["SendDraft", "verify_send_draft", "write_send_draft"]
