from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from src.m365.autonomous_registry_discovery import discover_calendar_registry_artifacts, discover_thread_registry_artifacts
from src.m365.workiq_direct import DirectFetchError, FetchPage


def _arguments(bridge):
    return {
        "query": "casey", "limit": 5, "as_of": datetime(2026, 12, 24, tzinfo=timezone.utc),
        "tracked_ids": set(), "workstreams": (), "topic_router": None,
        "recent_confirmed_signals": {}, "recent_rejected_signals": {},
        "recent_reassign_corrections": {}, "bridge_client": bridge,
    }


def test_unavailable_direct_sources_return_not_read_without_provider_calls() -> None:
    class Session:
        available = False

        def fetch(self, *args, **kwargs):
            pytest.fail("unavailable session must not fetch")

    bridge = SimpleNamespace(direct_session=Session())
    args = _arguments(bridge)
    assert discover_thread_registry_artifacts(source_hint="email", mail_client=None, teams_reader=None, **args) == ((), "not_read")
    assert discover_calendar_registry_artifacts(calendar_client=None, **args) == ((), "not_read")


def test_direct_mail_keeps_windowed_candidates_and_records_counts() -> None:
    class Session:
        available = True

        def fetch(self, *args, **kwargs):
            return FetchPage([{"id": "native", "receivedDateTime": "2026-12-24T09:00:00Z"},
                              {"id": "outside", "receivedDateTime": "2026-12-22T09:00:00Z"}])

    counts = {}
    bridge = SimpleNamespace(direct_session=Session())
    result, error = discover_thread_registry_artifacts(
        source_hint="email", mail_client=None, teams_reader=None, direct_terms=("casey",),
        record_counts=counts, lookback_days=1, **_arguments(bridge),
    )
    assert result == ()
    assert error is None
    assert counts["received"] == 2
    assert counts["reason:no_identity"] == 1
    assert counts["reason:outside_window"] == 1


def test_direct_calendar_provider_error_is_returned_without_fallback() -> None:
    class Session:
        available = True

        def fetch(self, *args, **kwargs):
            raise DirectFetchError("provider_error")

    bridge = SimpleNamespace(direct_session=Session())
    assert discover_calendar_registry_artifacts(calendar_client=None, **_arguments(bridge)) == ((), "provider_error")
