from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.commands import notify, report_email, review_full
from src.core.ban_list_validator import assert_bundle_rendered_artifacts_clean
from src.core.config_loader import EditorialRules, VerbositySettings
from src.core.exceptions import ConfigError
from src.core.models import NotifyPreview


def _editorial_rules() -> EditorialRules:
    return EditorialRules(
        schema_version="1.0",
        stale_warn_days=14,
        stale_block_days=30,
        banned_phrases=(),
        banned_openings=(),
        verbosity=VerbositySettings(None, None, None, None, None),
    )


def _bundle() -> SimpleNamespace:
    return SimpleNamespace(
        editorial_rules=_editorial_rules(),
        program=SimpleNamespace(id="synthetic"),
        config=SimpleNamespace(
            author=SimpleNamespace(email="author@example.com", display_name="Author"),
            edition=SimpleNamespace(name="Synthetic"),
            distribution=SimpleNamespace(to=()),
            m365=SimpleNamespace(artifact_base_url=""),
        ),
    )


def _preview(subject: str) -> NotifyPreview:
    return NotifyPreview(
        to=("owner@example.com",),
        cc=(),
        subject=subject,
        html_body=f"<p>{subject}</p>",
        md_body=subject,
        attachments=(),
    )


def test_missing_bundle_still_enforces_builtin_ban_list() -> None:
    with pytest.raises(ConfigError, match="due to"):
        assert_bundle_rendered_artifacts_clean(
            {"notify_subject": "Blocked due to a planted term."},
            None,
        )


def test_missing_bundle_rejects_clean_artifacts_fail_closed() -> None:
    with pytest.raises(ConfigError, match="editorial rules are unavailable"):
        assert_bundle_rendered_artifacts_clean(
            {"notify_subject": "Clean update"},
            None,
        )


def test_notify_send_preflights_all_previews_before_sending() -> None:
    sender = Mock()

    with pytest.raises(ConfigError, match="due to"):
        notify.send_notify_previews(
            (_preview("Clean update"), _preview("Blocked due to a planted term.")),
            sender=sender,
            bundle=_bundle(),
        )

    sender.assert_not_called()


def test_notify_eml_write_preflights_all_previews_before_writing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    writer = Mock()
    monkeypatch.setattr(notify, "load_bundle", Mock(return_value=_bundle()))
    monkeypatch.setattr(notify, "write_eml", writer)
    monkeypatch.setattr(notify, "get_program_output_dir", lambda *_args, **_kwargs: tmp_path)

    with pytest.raises(ConfigError, match="due to"):
        notify.write_notify_preview_emls(
            edition_name="synthetic_weekly",
            issue_number=1,
            previews=(_preview("Clean update"), _preview("Blocked due to a planted term.")),
            programs_root=tmp_path,
            generated_at=datetime.now(timezone.utc),
        )

    writer.assert_not_called()


def test_review_card_batch_preflights_all_payloads_before_side_effects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    renderer = Mock()
    renderer.render_section_review.side_effect = (
        {"type": "AdaptiveCard", "body": [{"text": "Clean"}]},
        {"type": "AdaptiveCard", "body": [{"text": "Blocked due to a planted term."}]},
    )
    writer = Mock()
    sender = Mock()
    monkeypatch.setattr(review_full, "AdaptiveCardRenderer", lambda: renderer)
    monkeypatch.setattr(review_full, "_write_output_json", writer)
    monkeypatch.setattr(review_full, "get_program_output_dir", lambda *_args, **_kwargs: tmp_path)

    with pytest.raises(ConfigError, match="due to"):
        review_full._write_section_review_adaptive_cards(
            bundle=_bundle(),
            edition_name="synthetic_weekly",
            issue_number=1,
            sections=(SimpleNamespace(section_id="one"), SimpleNamespace(section_id="two")),
            programs_root=tmp_path,
            reviewer_html_path=tmp_path / "review.html",
            sender=sender,
        )

    writer.assert_not_called()
    sender.assert_not_called()


def test_review_full_blocks_banned_reviewer_html_before_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context = SimpleNamespace(
        issue_number=1,
        bundle=_bundle(),
        reviewer_context=SimpleNamespace(sections=()),
    )
    writer = Mock()
    monkeypatch.setattr(review_full, "prepare_review_full_context", Mock(return_value=context))
    monkeypatch.setattr(
        review_full,
        "ReviewerRenderer",
        lambda *_args, **_kwargs: SimpleNamespace(render=lambda _context: "<p>Blocked due to a planted term.</p>"),
    )
    monkeypatch.setattr(review_full, "get_program_output_dir", lambda *_args, **_kwargs: tmp_path)
    monkeypatch.setattr(review_full, "_write_output_text", writer)

    with pytest.raises(ConfigError, match="due to"):
        review_full.generate_review_full(edition_name="synthetic_weekly")

    writer.assert_not_called()


def test_report_email_build_and_send_reject_banned_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dispatch = Mock()
    monkeypatch.setattr(report_email, "dispatch_email_via_outbox", dispatch)
    artifacts = SimpleNamespace(title="Synthetic", html_body="<p>Blocked due to a planted term.</p>")

    with pytest.raises(ConfigError, match="due to"):
        report_email._build_draft_email_message(_bundle(), artifacts)
    with pytest.raises(ConfigError, match="due to"):
        report_email._send_draft_email(
            report_email.GraphMailMessage(
                to=("author@example.com",),
                cc=(),
                subject="Blocked due to a planted term.",
                html_body="<p>Blocked due to a planted term.</p>",
            )
        )

    dispatch.assert_not_called()
