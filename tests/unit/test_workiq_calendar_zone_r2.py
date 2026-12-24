from __future__ import annotations

import pytest
from datetime import datetime, timezone

from src.commands.gather_workiq_helpers import workiq_timestamp
from src.m365.graph_calendar_client import GraphCalendarClient
from src.m365.workiq_ask_support import build_calendar_search_question


class _Bridge:
    def __init__(self, records: list[dict[str, object]]) -> None:
        self.records = records

    def ask_workiq(self, question: str, **kwargs: object) -> dict[str, object]:
        return {"events": self.records}


def test_calendar_prompt_requires_provider_zone_and_distinct_event_identity() -> None:
    question = build_calendar_search_question(query="weekly", limit=5)
    assert '"start":{"dateTime":"","timeZone":""}' in question
    assert '"end":{"dateTime":"","timeZone":""}' in question
    assert "provider" in question.lower() and "event ID" in question
    assert "series ID" in question


def test_calendar_keeps_only_provider_resolved_times_and_event_identity() -> None:
    bridge = _Bridge([
        {"id": "event-1", "meetingId": "meeting-1", "seriesMasterId": "series-1", "occurrenceId": "occurrence-1",
         "start": {"dateTime": "2026-07-01T10:00:00", "timeZone": "Pacific Standard Time"},
         "end": {"dateTime": "2026-07-01T11:00:00", "timeZone": "Pacific Standard Time"}},
        {"eventId": "event-2", "start": {"dateTime": "2026-12-01T10:00:00", "timeZone": "Pacific Standard Time"}},
        {"id": "event-3", "start": {"dateTime": "2026-07-01T10:00:00", "timeZone": "America/New_York"}},
        {"id": "event-4", "start": {"dateTime": "2026-07-01T10:00:00", "timeZone": "not a zone"}},
        {"id": "event-5", "start": {"dateTime": "2026-07-01T10:00:00"}},
        {"id": "event-6", "startDateTime": "2026-07-01T10:00:00Z"},
        {"id": "event-7", "start": {"dateTime": "not a time", "timeZone": "UTC"}},
        {"meetingId": "meeting-only", "seriesMasterId": "series-only"},
        {"id": "event-8", "start": {"dateTime": "2026-07-01T10:00:00Z", "timeZone": "not a zone"}},
    ])
    page = GraphCalendarClient(bridge).search_events(query="weekly")  # type: ignore[arg-type]
    records = page.records
    assert [item.source_id for item in records] == ["event-1", "event-2", "event-3", "event-4", "event-5", "event-6", "event-7", None, "event-8"]
    assert page.discarded_count == 0
    assert (records[0].meeting_id, records[0].series_master_id, records[0].occurrence_id) == ("meeting-1", "series-1", "occurrence-1")
    assert records[0].start_at == "2026-07-01T10:00:00-07:00"
    assert records[0].end_at == "2026-07-01T11:00:00-07:00"
    assert records[1].start_at == "2026-12-01T10:00:00-08:00"
    assert records[2].start_at == "2026-07-01T10:00:00-04:00"
    assert records[3].start_at is None and records[4].start_at is None and records[6].start_at is None
    assert records[5].start_at == "2026-07-01T10:00:00Z"
    assert records[7].meeting_id == "meeting-only" and records[7].series_master_id == "series-only"
    assert records[8].start_at == "2026-07-01T10:00:00Z"


def test_calendar_missing_zone_is_not_inferred_from_other_fields() -> None:
    page = GraphCalendarClient(_Bridge([  # type: ignore[arg-type]
        {"id": "one", "start": {"dateTime": "2026-07-01T10:00:00"},
         "end": {"dateTime": "2026-07-01T11:00:00", "timeZone": "UTC"}},
        {"id": "two", "startDateTime": "2026-07-01T10:00:00", "timeZone": "UTC"},
    ])).search_events(query="weekly")
    assert [record.source_id for record in page.records] == ["one", "two"]
    assert [record.start_at for record in page.records] == [None, None]
    assert page.records[0].end_at == "2026-07-01T11:00:00+00:00"
    assert page.discarded_count == 0


def test_calendar_discards_unzoned_record_only_without_lookup_identity() -> None:
    page = GraphCalendarClient(_Bridge([  # type: ignore[arg-type]
        {"subject": "missing identity", "start": {"dateTime": "2026-07-01T10:00:00"}},
        {"meetingId": "meeting-only", "start": {"dateTime": "2026-07-01T10:00:00"}},
    ])).search_events(query="weekly")
    assert [record.meeting_id for record in page.records] == ["meeting-only"]
    assert page.records[0].start_at is None
    assert page.discarded_count == 1


@pytest.mark.parametrize(
    ("zone", "value"),
    [
        ("America/New_York", "2026-03-08T02:30:00"),
        ("America/New_York", "2026-11-01T01:30:00"),
        ("Pacific Standard Time", "2026-03-08T02:30:00"),
        ("Pacific Standard Time", "2026-11-01T01:30:00"),
    ],
)
def test_calendar_rejects_nonexistent_and_ambiguous_local_times(zone: str, value: str) -> None:
    page = GraphCalendarClient(_Bridge([  # type: ignore[arg-type]
        {"id": "event", "start": {"dateTime": value, "timeZone": zone}},
    ])).search_events(query="weekly")
    assert page.records[0].start_at is None


def test_calendar_keeps_unambiguous_dst_boundary_and_explicit_offsets() -> None:
    page = GraphCalendarClient(_Bridge([  # type: ignore[arg-type]
        {"id": "before", "start": {"dateTime": "2026-03-08T01:30:00", "timeZone": "America/New_York"}},
        {"id": "after", "start": {"dateTime": "2026-03-08T03:30:00", "timeZone": "America/New_York"}},
        {"id": "explicit", "start": {"dateTime": "2026-11-01T01:30:00-04:00", "timeZone": "America/New_York"}},
    ])).search_events(query="weekly")
    assert [record.start_at for record in page.records] == [
        "2026-03-08T01:30:00-05:00", "2026-03-08T03:30:00-04:00", "2026-11-01T01:30:00-04:00",
    ]


def test_calendar_url_is_not_an_event_id() -> None:
    page = GraphCalendarClient(_Bridge([  # type: ignore[arg-type]
        {"id": "https://example.test/event", "eventId": "native-event", "meetingId": "meeting"},
        {"id": "https://example.test/event", "meetingId": "meeting"},
    ])).search_events(query="weekly")
    assert [record.source_id for record in page.records] == ["native-event", None]


def test_calendar_validates_each_event_id_candidate() -> None:
    page = GraphCalendarClient(_Bridge([  # type: ignore[arg-type]
        {"eventId": "turn1search2", "id": "native-event", "startDateTime": "2026-07-01T10:00:00Z"},
        {"eventId": "semantic:preview", "id": "native-second"},
        {"eventId": "https://example.test/event", "id": "native-third"},
        {"eventId": "turn1result3", "id": "turn2search4"},
    ])).search_events(query="weekly")
    assert [record.source_id for record in page.records] == ["native-event", "native-second", "native-third", None]


@pytest.mark.parametrize("value", ["2026-03-08T02:30:00", "2026-11-01T01:30:00"])
def test_gather_nested_calendar_reuses_dst_check(value: str) -> None:
    assert workiq_timestamp({"start": {"dateTime": value, "timeZone": "America/New_York"}}) is None
    assert workiq_timestamp({"start": {"dateTime": value, "timeZone": "Pacific Standard Time"}}) is None
    assert workiq_timestamp({"start": {"dateTime": "2026-11-01T01:30:00-04:00", "timeZone": "America/New_York"}}) == datetime(2026, 11, 1, 5, 30, tzinfo=timezone.utc)
