from __future__ import annotations

from datetime import datetime, timezone
from email import message_from_bytes
from types import SimpleNamespace

from src.commands.report_email import _build_preview_eml_bytes
from src.core.config_loader import EditorialRules, VerbositySettings


def _bundle() -> object:
    return SimpleNamespace(
        editorial_rules=EditorialRules(
            schema_version="1.0",
            stale_warn_days=14,
            stale_block_days=30,
            banned_phrases=(),
            banned_openings=(),
            verbosity=VerbositySettings(None, None, None, None, None),
        ),
        config=SimpleNamespace(
            author=SimpleNamespace(email="owner@example.test", display_name="Owner"),
            edition=SimpleNamespace(name="Weekly"),
        )
    )


def test_blocked_draft_has_no_recipients_and_visible_gate_reason() -> None:
    blocked = message_from_bytes(
        _build_preview_eml_bytes(
            _bundle(), issue_number=1, as_of=datetime.now(timezone.utc), html_body="<p>body</p>",
            markdown_body="body", suggested_subject="Status", generated_at=datetime.now(timezone.utc),
            blocking_gate_ids=("QG-01",),
        )
    )
    clean = message_from_bytes(
        _build_preview_eml_bytes(
            _bundle(), issue_number=1, as_of=datetime.now(timezone.utc), html_body="<p>body</p>",
            markdown_body="body", suggested_subject="Status", generated_at=datetime.now(timezone.utc),
        )
    )
    assert blocked["Subject"].startswith("[BLOCKED DRAFT]")
    assert blocked["To"] is None and blocked["Cc"] is None
    assert "QG-01" in blocked.get_payload(0).get_payload(decode=True).decode()
    assert clean["Subject"] == "Status"
    assert clean["To"] == "owner@example.test"
    assert clean["Cc"] is None


def test_blocked_draft_deduplicates_post_validation_preview_notice() -> None:
    rendered_notice = (
        '<p style="margin:0"><strong>[BLOCKED DRAFT]</strong> '
        "Publication is prohibited until quality gates pass: QG-01.</p>"
    )
    message = message_from_bytes(
        _build_preview_eml_bytes(
            _bundle(),
            issue_number=1,
            as_of=datetime.now(timezone.utc),
            html_body=f"{rendered_notice}<p>body</p>",
            markdown_body=(
                "# Weekly\n\n"
                "> [BLOCKED DRAFT] Publication is prohibited until quality gates pass: QG-01.\n\n"
                "body"
            ),
            suggested_subject="Status",
            generated_at=datetime.now(timezone.utc),
            blocking_gate_ids=("QG-01",),
        )
    )
    text_body = message.get_payload(0).get_payload(decode=True).decode()
    html_body = message.get_payload(1).get_payload(decode=True).decode()

    assert text_body.startswith("BLOCKED DRAFT — publication is prohibited")
    assert text_body.count("[BLOCKED DRAFT]") == 0
    assert html_body.count("[BLOCKED DRAFT]") == 0
