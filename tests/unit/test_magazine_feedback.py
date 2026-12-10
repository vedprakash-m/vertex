from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from src.core.magazine.feedback import (
    FeedbackDisposition,
    FeedbackRecord,
    append_feedback,
    load_feedback,
    render_feedback,
)


def _record(*, request: str = "Please keep the summary shorter.") -> FeedbackRecord:
    return FeedbackRecord(
        feedback_date=date(2027, 1, 20),
        source="synthetic-reader",
        request=request,
        disposition=FeedbackDisposition.CONFIGURATION_CHANGE,
        note="Apply from the next issue.",
    )


def test_feedback_round_trips_markdown_without_losing_fields(tmp_path: Path) -> None:
    path = tmp_path / "feedback.md"
    record = _record(request=r"Keep | pipes and \ slashes")

    assert append_feedback(path, record) is True
    assert load_feedback(path) == (record,)
    assert record.disposition.value == "Configuration change"


def test_feedback_append_is_idempotent_and_preserves_order(tmp_path: Path) -> None:
    path = tmp_path / "feedback.md"
    first = _record(request="First synthetic request")
    second = _record(request="Second synthetic request")

    assert append_feedback(path, first)
    assert append_feedback(path, second)
    assert append_feedback(path, first) is False
    assert load_feedback(path) == (first, second)


def test_feedback_missing_file_reads_empty(tmp_path: Path) -> None:
    assert load_feedback(tmp_path / "feedback.md") == ()


@pytest.mark.parametrize(
    "text",
    [
        "not a feedback table\n",
        "| Date | From | Request | Disposition | Notes |\n"
        "|---|---|---|---|---|\n"
        "| invalid | reader | request | Declined | note |\n",
        "| Date | From | Request | Disposition | Notes |\n"
        "|---|---|---|---|---|\n"
        "| 2027-01-20 | reader | request | Unknown | note |\n",
    ],
)
def test_feedback_reader_refuses_malformed_content(
    tmp_path: Path,
    text: str,
) -> None:
    path = tmp_path / "feedback.md"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(ValueError):
        load_feedback(path)
    assert path.read_text(encoding="utf-8") == text


def test_feedback_record_rejects_missing_required_text() -> None:
    with pytest.raises(ValueError, match="source"):
        FeedbackRecord(
            feedback_date=date(2027, 1, 20),
            source=" ",
            request="Synthetic request",
            disposition=FeedbackDisposition.DECLINED,
            note="Synthetic reason",
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("feedback_date", "2027-01-20"),
        ("request", " "),
        ("disposition", "Declined"),
        ("note", 42),
    ],
)
def test_feedback_record_rejects_invalid_fields(
    field: str,
    value: object,
) -> None:
    values: dict[str, object] = {
        "feedback_date": date(2027, 1, 20),
        "source": "synthetic-reader",
        "request": "Synthetic request",
        "disposition": FeedbackDisposition.DECLINED,
        "note": "Synthetic reason",
    }
    values[field] = value
    with pytest.raises(ValueError):
        FeedbackRecord(**values)  # type: ignore[arg-type]


def test_declined_feedback_requires_a_reason() -> None:
    with pytest.raises(ValueError, match="note"):
        FeedbackRecord(
            feedback_date=date(2027, 1, 20),
            source="synthetic-reader",
            request="Synthetic request",
            disposition=FeedbackDisposition.DECLINED,
            note=" ",
        )


@pytest.mark.parametrize(
    "line",
    [
        "| 2027-01-20 | reader | request | Declined |",
        "| 2027-01-20 | reader | request | Declined | note | extra |",
        r"| 2027-01-20 | reader | request | Declined | note\|",
    ],
)
def test_feedback_reader_refuses_invalid_rows(tmp_path: Path, line: str) -> None:
    path = tmp_path / "feedback.md"
    path.write_text(
        "| Date | From | Request | Disposition | Notes |\n"
        "|---|---|---|---|---|\n"
        f"{line}\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        load_feedback(path)


def test_feedback_render_and_append_use_only_supported_dispositions() -> None:
    record = _record()
    text = render_feedback((record,))

    assert "Configuration change" in text
    assert "| Date | From | Request | Disposition | Notes |" in text
    with pytest.raises(ValueError, match="FeedbackRecord"):
        render_feedback(("not-a-record",))  # type: ignore[arg-type]
