from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.core.exceptions import QueryError
from src.core.retry import retry_with_backoff
from src.m365.agency_bridge import AgencyBridge
from src.m365.workiq_ask_support import (
    _is_native_workiq_identity,
    _normalize_discovery_identity,
    build_calendar_search_question,
    coerce_workiq_json_payload,
    extract_source_url_contexts,
    prose_text_from_payload,
)

# CLDR Windows-to-IANA territory 001 mappings; unknown names are never guessed.
_WINDOWS_ZONES = {
    "UTC": "UTC",
    "GMT Standard Time": "Europe/London",
    "W. Europe Standard Time": "Europe/Berlin",
    "Romance Standard Time": "Europe/Paris",
    "Central Europe Standard Time": "Europe/Budapest",
    "Pacific Standard Time": "America/Los_Angeles",
    "Mountain Standard Time": "America/Denver",
    "Central Standard Time": "America/Chicago",
    "Eastern Standard Time": "America/New_York",
    "US Mountain Standard Time": "America/Phoenix",
    "US Eastern Standard Time": "America/Indiana/Indianapolis",
    "Canada Central Standard Time": "America/Regina",
    "Alaskan Standard Time": "America/Anchorage",
    "Hawaiian Standard Time": "Pacific/Honolulu",
    "India Standard Time": "Asia/Kolkata",
    "Tokyo Standard Time": "Asia/Tokyo",
    "China Standard Time": "Asia/Shanghai",
    "Korea Standard Time": "Asia/Seoul",
    "Singapore Standard Time": "Asia/Singapore",
    "Arabian Standard Time": "Asia/Dubai",
    "South Africa Standard Time": "Africa/Johannesburg",
    "E. Europe Standard Time": "Europe/Chisinau",
    "FLE Standard Time": "Europe/Kyiv",
    "Pacific SA Standard Time": "America/Santiago",
    "E. South America Standard Time": "America/Sao_Paulo",
    "AUS Central Standard Time": "Australia/Darwin",
    "AUS Eastern Standard Time": "Australia/Sydney",
    "New Zealand Standard Time": "Pacific/Auckland",
}
_WINDOWS_ZONES_CASEFOLD = {name.casefold(): zone for name, zone in _WINDOWS_ZONES.items()}


@dataclass(frozen=True, slots=True)
class CalendarEventRecord:
    source_id: str | None
    subject: str | None
    organizer: str | None
    start_at: str | None
    end_at: str | None
    location: str | None
    web_url: str | None
    attendees: tuple[str, ...] = ()
    meeting_id: str | None = None
    series_master_id: str | None = None
    occurrence_id: str | None = None
    is_recurring: bool = False


@dataclass(frozen=True, slots=True)
class CalendarEventPage:
    records: tuple[CalendarEventRecord, ...]
    next_cursor: str | None
    source: str
    discarded_count: int = 0
    discard_reasons: tuple[tuple[str, int], ...] = ()


class GraphCalendarClient:
    """Thin calendar-search facade over Agency Bridge M365 access."""

    def __init__(
        self,
        bridge: AgencyBridge,
        *,
        max_attempts: int = 3,
        sleep_func: Callable[[float], None] | None = None,
    ) -> None:
        self._bridge = bridge
        self._max_attempts = max_attempts
        self._sleep_func = sleep_func

    def search_events(
        self,
        *,
        query: str,
        limit: int = 25,
        cursor: str | None = None,
        timeout_seconds: int | None = None,
        allow_cli_fallback: bool = True,
    ) -> CalendarEventPage:
        args: dict[str, Any] = {"query": query, "limit": limit}
        if cursor is not None:
            args["cursor"] = cursor
        payload = self._search_calendar_payload(
            args, timeout_seconds=timeout_seconds, allow_cli_fallback=allow_cli_fallback
        )
        return self._build_page(payload)

    def _search_calendar_payload(
        self,
        args: dict[str, Any],
        *,
        timeout_seconds: int | None = None,
        allow_cli_fallback: bool = True,
    ) -> dict[str, Any] | None:
        ask_workiq = getattr(self._bridge, "ask_workiq", None)
        if callable(ask_workiq):
            def _ask() -> dict[str, Any] | None:
                question = build_calendar_search_question(
                    query=str(args.get("query") or ""),
                    limit=int(args.get("limit") or 25),
                    cursor=_as_optional_str(args.get("cursor")),
                )
                try:
                    return ask_workiq(
                        question,
                        timeout_seconds=timeout_seconds,
                        allow_cli_fallback=allow_cli_fallback,
                    )
                except TypeError:
                    return ask_workiq(question)

            payload = self._retry(
                _ask
            )
            payload = coerce_workiq_json_payload(payload, root_key="events")
            if payload is not None:
                return payload
        terminal_provider_failure = getattr(
            self._bridge,
            "workiq_provider_failure_terminal",
            None,
        )
        if callable(terminal_provider_failure) and terminal_provider_failure():
            return None
        for tool_name in self._preferred_calendar_tools():
            payload = self._retry(
                lambda tool_name=tool_name: self._bridge.invoke_mcp_tool(  # type: ignore[misc]
                    "workiq",
                    tool_name,
                    args,
                    timeout_seconds=timeout_seconds,
                )
            )
            if payload is not None:
                return payload
        return None

    def _preferred_calendar_tools(self) -> tuple[str, ...]:
        return ("get_meetings",)

    def _retry(self, callable_fn: Callable[[], dict[str, Any] | None]) -> dict[str, Any] | None:
        kwargs: dict[str, Any] = {
            "max_attempts": self._max_attempts,
            "retry_on": (ConnectionError, QueryError),
        }
        if self._sleep_func is not None:
            kwargs["sleep_func"] = self._sleep_func
        return retry_with_backoff(callable_fn, **kwargs)

    def _build_page(self, payload: dict[str, Any] | None) -> CalendarEventPage:
        if payload is None:
            return CalendarEventPage(records=(), next_cursor=None, source="workiq")

        raw_records = payload.get("events") or payload.get("items") or payload.get("results") or payload.get("meetings") or ()
        records: list[CalendarEventRecord] = []
        discarded_count = 0
        discard_reasons: dict[str, int] = {}
        for raw_record in raw_records:
            if not isinstance(raw_record, dict):
                discarded_count += 1
                discard_reasons["no_usable_record"] = discard_reasons.get("no_usable_record", 0) + 1
                continue
            start_at = calendar_event_time(raw_record, "start")
            lookup_identity = _calendar_event_id(raw_record) or _as_optional_str(
                raw_record.get("meetingId") or _nested_optional_str(raw_record, "onlineMeeting", "id") or raw_record.get("occurrenceId")
            )
            if start_at is None and _has_calendar_time(raw_record, "start") and lookup_identity is None:
                discarded_count += 1
                discard_reasons["no_time"] = discard_reasons.get("no_time", 0) + 1
                continue
            organizer = raw_record.get("organizer")
            if isinstance(organizer, dict):
                organizer = organizer.get("emailAddress", {}).get("address") or organizer.get("address") or organizer.get("name")
            location = raw_record.get("location")
            if isinstance(location, dict):
                location = location.get("displayName") or location.get("name")
            attendees = _attendee_values(raw_record.get("attendees") or raw_record.get("participants"))
            records.append(
                CalendarEventRecord(
                    source_id=_calendar_event_id(raw_record),
                    subject=_as_optional_str(raw_record.get("subject") or raw_record.get("title")),
                    organizer=_as_optional_str(organizer),
                    start_at=start_at,
                    end_at=calendar_event_time(raw_record, "end"),
                    location=_as_optional_str(location),
                    web_url=_as_optional_str(
                        raw_record.get("joinWebUrl")
                        or raw_record.get("webUrl")
                        or raw_record.get("url")
                        or raw_record.get("link")
                        or _nested_optional_str(raw_record, "onlineMeeting", "joinUrl")
                    ),
                    attendees=attendees,
                    meeting_id=_as_optional_str(raw_record.get("meetingId") or _nested_optional_str(raw_record, "onlineMeeting", "id")),
                    series_master_id=_as_optional_str(raw_record.get("seriesMasterId")),
                    occurrence_id=_as_optional_str(raw_record.get("occurrenceId")),
                    is_recurring=_is_recurring_event(raw_record),
                )
            )

        if not records and not raw_records:
            records.extend(_records_from_prose(payload))

        next_cursor = _as_optional_str(payload.get("next_cursor") or payload.get("nextPageToken") or payload.get("cursor"))
        return CalendarEventPage(records=tuple(records), next_cursor=next_cursor, source="workiq",
                                 discarded_count=discarded_count, discard_reasons=tuple(discard_reasons.items()))


def _records_from_prose(payload: dict[str, Any]) -> list[CalendarEventRecord]:
    """Synthesize calendar records from links embedded in a prose ask_work_iq answer.

    When WorkIQ answers in prose instead of JSON, the durable meeting link still carries a
    recoverable identifier. The surrounding prose line becomes the record subject so the
    discovery matcher can score it against the source display name and topics.
    """

    records: list[CalendarEventRecord] = []
    for url, context in extract_source_url_contexts(prose_text_from_payload(payload)):
        records.append(
            CalendarEventRecord(
                source_id=None,
                subject=_as_optional_str(context),
                organizer=None,
                start_at=None,
                end_at=None,
                location=None,
                web_url=url,
            )
        )
    return records


def _calendar_event_id(record: dict[str, Any]) -> str | None:
    for key in ("eventId", "id"):
        value = record.get(key)
        if not isinstance(value, str) or not value.strip():
            continue
        value = value.strip()
        if value.casefold().startswith(("http://", "https://")):
            continue
        normalized = _normalize_discovery_identity(value)
        if normalized is not None and _is_native_workiq_identity(normalized):
            return value
    return None


def _has_calendar_time(record: dict[str, Any], field: str) -> bool:
    value = record.get(field)
    if isinstance(value, dict):
        value = value.get("dateTime") or value.get("value")
    return value not in (None, "") or record.get(f"{field}DateTime") not in (None, "")


def calendar_event_time(record: dict[str, Any], field: str = "start") -> str | None:
    value = record.get(field)
    zone = None
    if isinstance(value, dict):
        zone = _as_optional_str(value.get("timeZone"))
        value = value.get("dateTime") or value.get("value")
    if value in (None, ""):
        value = record.get(f"{field}DateTime")
    zone = zone or _as_optional_str(record.get(f"{field}TimeZone"))
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None and parsed.utcoffset() is not None:
        return value
    if zone is None or ("T" not in value and " " not in value):
        return None
    try:
        resolved = ZoneInfo(_WINDOWS_ZONES_CASEFOLD.get(zone.casefold(), zone))
        candidates: dict[int, datetime] = {}
        for fold in (0, 1):
            candidate = parsed.replace(tzinfo=resolved, fold=fold)
            roundtrip = candidate.astimezone(timezone.utc).astimezone(resolved).replace(tzinfo=None)
            if roundtrip == parsed:
                offset = candidate.utcoffset()
                if offset is not None:
                    candidates[int(offset.total_seconds())] = candidate
        if len(candidates) == 1:
            return next(iter(candidates.values())).isoformat()
        return None
    except (ValueError, ZoneInfoNotFoundError):
        return None


def _attendee_values(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    attendees: list[str] = []
    for item in value:
        attendee = _attendee_value(item)
        if attendee is None:
            continue
        attendees.append(attendee)
    return tuple(attendees)


def _attendee_value(value: Any) -> str | None:
    if isinstance(value, dict):
        email_address = value.get("emailAddress")
        if isinstance(email_address, dict):
            return _as_optional_str(email_address.get("address") or email_address.get("name"))
        organizer = value.get("organizer")
        if isinstance(organizer, dict):
            return _as_optional_str(organizer.get("emailAddress", {}).get("address") or organizer.get("name"))
        user = value.get("user")
        if isinstance(user, dict):
            return _as_optional_str(user.get("email") or user.get("mail") or user.get("displayName"))
        return _as_optional_str(value.get("address") or value.get("name") or value.get("email"))
    return _as_optional_str(value)


def _is_recurring_event(raw_record: dict[str, Any]) -> bool:
    event_type = _as_optional_str(raw_record.get("type"))
    return (
        raw_record.get("recurrence") is not None
        or raw_record.get("seriesMasterId") not in (None, "")
        or event_type in {"seriesMaster", "occurrence", "exception"}
    )


def _as_optional_str(value: Any) -> str | None:
    if value in (None, ""):
        return None
    return str(value)


def _nested_optional_str(value: Any, *keys: str) -> str | None:
    current = value
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return _as_optional_str(current)
