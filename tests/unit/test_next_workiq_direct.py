import pytest

from src.m365.workiq_direct import DirectFetchError, mail_path, next_path, project_record


def test_mail_projection_keeps_safe_fields_and_drops_invalid_provider_values() -> None:
    result = project_record({
        "id": "native", "subject": "Synthetic subject",
        "receivedDateTime": "invalid", "sender": {"emailAddress": 7},
        "webLink": "https://[invalid",
    }, calendar=False)
    assert result == {"id": "native", "subject": "Synthetic subject"}


def test_calendar_projection_drops_invalid_time_and_non_https_link() -> None:
    result = project_record({
        "id": "native", "start": {"dateTime": "invalid", "timeZone": "UTC"},
        "end": {"dateTime": "2026-12-24T09:00:00Z", "timeZone": "UTC"},
        "webLink": "http://example.com/unsafe",
    }, calendar=True)
    assert result == {
        "id": "native", "occurrenceId": "native",
        "end": {"dateTime": "2026-12-24T09:00:00Z", "timeZone": "UTC"},
    }


@pytest.mark.parametrize("continuation", ["&$skip=", "&$skip=invalid", "&$skiptoken="])
def test_empty_or_non_numeric_cursor_is_refused(continuation: str) -> None:
    base = mail_path("casey", "2026-12-23")
    with pytest.raises(DirectFetchError, match="invalid_cursor"):
        next_path(base, base + continuation)
