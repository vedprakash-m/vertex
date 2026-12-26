"""Direct WorkIQ plan routing and bounded candidate filtering."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from typing import Any

from src.commands.gather_workiq_helpers import WorkIQQueryPlan, direct_workiq_terms, workiq_message_identity, workiq_timestamp
from src.core.models_v2 import Workstream
from src.m365.workiq_direct import DirectFetchError, FetchRequest, fetch_pages, instances_path, mail_path, page_limit as derive_page_limit
from src.m365.workiq_retriever import WorkIQRunBudget
from src.m365.graph_calendar_client import GraphCalendarClient
from src.m365.graph_mail_client import GraphMailClient
from src.m365.teams_reader import TeamsReader
from src.m365.transcript_reader import TranscriptReader
from src.core.m365_identifiers import normalize_thread_id, safe_workiq_provider_error


@dataclass(frozen=True, slots=True)
class DirectPlanResult:
    payload: dict[str, Any]
    received: int
    discarded: dict[str, int]
    pages: int
    reason: str | None = None


def legacy_plan_payload(plan: WorkIQQueryPlan, bridge: Any, timeout: float, limit: int,
                        budget: WorkIQRunBudget, reasons: dict[str, int], *,
                        calendar_factory: Any = GraphCalendarClient, mail_factory: Any = GraphMailClient,
                        transcript_factory: Any = TranscriptReader) -> tuple[Any, int | None, int, str | None]:
    from src.commands.gather import _mail_record_payload, _teams_record_payload
    from src.commands.gather_workiq_helpers import workiq_record_count
    args = plan.tool_args or {}
    query = plan.question or str(args.get("query") or "")
    limit = int(args.get("limit", limit))
    if plan.query_name.startswith("meeting_series:") or plan.mcp_tool == "calendar_gather":
        page = calendar_factory(bridge).search_events(query=query, limit=limit, timeout_seconds=timeout)
        for reason, count in getattr(page, "discard_reasons", ()):
            reasons[reason] = reasons.get(reason, 0) + count
        received: int | None = len(page.records) + getattr(page, "discarded_count", 0)
        if getattr(page, "discarded_count", 0) and not getattr(page, "discard_reasons", ()):
            reasons["no_time"] = reasons.get("no_time", 0) + page.discarded_count
        raw = workiq_record_count(getattr(bridge, "last_workiq_payload", None))
        if raw is not None and (raw > 1 or not page.records):
            received = raw
        getter = getattr(bridge, "last_mcp_error", None)
        error = getter() if not page.records and callable(getter) else None
        if error:
            budget.note_provider_error(error)
            if not getattr(page, "discarded_count", 0):
                received = None
        reader = transcript_factory(bridge) if plan.include_transcripts else None
        allowed = {normalize_thread_id(value) for value in plan.allowed_thread_ids if normalize_thread_id(value)}
        meetings = []
        no_transcript = 0
        for record in page.records:
            meeting_id = normalize_thread_id(record.meeting_id or record.source_id or record.web_url)
            series_id = normalize_thread_id(record.series_master_id)
            if allowed and meeting_id not in allowed and series_id not in allowed:
                reasons["scope_mismatch"] = reasons.get("scope_mismatch", 0) + 1
                continue
            identity = record.meeting_id or record.source_id
            transcript = reader.get_transcript(meeting_id=identity) if reader and identity else None
            if transcript is None and plan.include_transcripts and identity and record.source_id and record.start_at:
                no_transcript += 1
            if transcript is None and reader and identity:
                getter = getattr(bridge, "last_mcp_error", None)
                transcript_error = getter() if callable(getter) else None
                if transcript_error and any(word in transcript_error.casefold() for word in ("timed out", "timeout", "deadline", "budget exhausted")):
                    budget.mark_incomplete(f"transcript:{identity}", "cut_off")
                    budget.mark_incomplete(plan.query_name, "cut_off")
                error = error or transcript_error
            if transcript is None and plan.include_transcripts and not record.source_id and record.start_at:
                reasons["no_identity"] = reasons.get("no_identity", 0) + 1
                continue
            meetings.append({"eventId": record.source_id, "meetingId": transcript.meeting_id if transcript and transcript.meeting_id else record.meeting_id,
                "transcriptId": (transcript.transcript_id or transcript.meeting_id or record.meeting_id) if transcript else None,
                "seriesMasterId": record.series_master_id, "occurrenceId": record.occurrence_id,
                "subject": transcript.title if transcript and transcript.title else record.subject,
                "summary": transcript.content if transcript and transcript.content else None,
                "webUrl": transcript.web_url if transcript and transcript.web_url else record.web_url,
                "startDateTime": transcript.captured_at if transcript and transcript.captured_at else record.start_at,
                "endDateTime": record.end_at})
        return {"meetings": meetings}, received, no_transcript, error
    if plan.mcp_tool == "search_emails":
        records = mail_factory(bridge).search_emails(query=query, limit=limit, timeout_seconds=timeout).records
        payload = {"emails": [_mail_record_payload(record) for record in records]}
    elif plan.mcp_tool == "teams_chat":
        records = TeamsReader(bridge).search_messages(channel=str(args.get("channel") or "all"), query=query,
            since=args.get("since"), limit=limit, timeout_seconds=int(timeout)).records
        payload = {"messages": [_teams_record_payload(record) for record in records]}
    else:
        return bridge.invoke_mcp_tool("workiq", plan.mcp_tool, args, timeout_seconds=timeout), None, 0, None
    observed = workiq_record_count(getattr(bridge, "last_workiq_payload", None))
    if observed is None and not bridge.last_mcp_error():
        observed = len(records)
    error = bridge.last_mcp_error() if not records else None
    if error:
        budget.note_provider_error(error)
    error = safe_workiq_provider_error(error, sensitive=query)
    return payload, observed, 0, error


def _window(as_of: datetime, lookback: int) -> tuple[str, str]:
    day = as_of.astimezone(timezone.utc).date()
    start = datetime.combine(day - timedelta(days=lookback), time.min, timezone.utc)
    end = datetime.combine(day + timedelta(days=1), time.min, timezone.utc)
    return start.isoformat().replace("+00:00", "Z"), end.isoformat().replace("+00:00", "Z")


def _subject(record: dict[str, Any], term: str) -> bool:
    subject = record.get("subject")
    return isinstance(subject, str) and term.casefold() in subject.casefold()


def fetch_direct_plan(*, session: Any, plan: WorkIQQueryPlan, as_of: datetime,
                      workstreams: tuple[Workstream, ...], budget: WorkIQRunBudget,
                      lookback: int = 7, page_limit: int | None = None) -> DirectPlanResult:
    if not session.available:
        return DirectPlanResult({}, 0, {}, 0, "never_started" if getattr(session, "start_failure", False) else "not_read")
    window = _window(as_of, lookback)
    if plan.structured_window_start is not None and plan.structured_window_end is not None:
        window = (datetime.combine(plan.structured_window_start, time.min, timezone.utc).isoformat().replace("+00:00", "Z"),
                  datetime.combine(plan.structured_window_end + timedelta(days=1), time.min, timezone.utc).isoformat().replace("+00:00", "Z"))
    lane = plan.query_name.split(":", 1)[0]
    workstream = next((item for item in workstreams if item.id == plan.workstream_id), None)
    paths: list[tuple[str, FetchRequest]] = []
    reasons: dict[str, int] = {}
    if lane == "meeting_series":
        try:
            paths = [("", instances_path(plan.native_id or "", *window, min(10, (plan.tool_args or {}).get("limit", 10))))]
        except DirectFetchError as error:
            return DirectPlanResult({"meetings": []}, 0, {}, 0, error.reason)
    else:
        terms = direct_workiq_terms(plan, workstream)
        received_since = datetime.fromisoformat(window[0].replace("Z", "+00:00")).date() - timedelta(days=1)
        for term in terms:
            try:
                paths.append((term, mail_path(term, received_since)))
            except DirectFetchError as error:
                reasons[error.reason] = reasons.get(error.reason, 0) + 1
    records: list[dict[str, Any]] = []
    payload = {"meetings" if lane == "meeting_series" else "emails": records}
    start, end = (datetime.fromisoformat(bound.replace("Z", "+00:00")) for bound in window)
    received = pages = 0
    seen: set[str] = set()
    limit = page_limit if page_limit is not None else derive_page_limit(
        ((plan.tool_args or {}).get("limit") or plan.structured_result_limit) if lane == "meeting_series" else None)
    try:
        for term, page in fetch_pages(session, paths, budget=budget, page_limit=limit):
            pages += 1
            received += len(page.records)
            for record in page.records:
                reason = record.get("_direct_discard")
                if reason:
                    reasons[reason] = reasons.get(reason, 0) + 1
                    continue
                identity, kind = workiq_message_identity(record)
                if identity is None or kind != "native_message" or not isinstance(record.get("id"), str):
                    reasons["no_identity"] = reasons.get("no_identity", 0) + 1
                    continue
                timestamp = workiq_timestamp(record)
                if timestamp is None:
                    reasons["no_time"] = reasons.get("no_time", 0) + 1
                    continue
                if lane != "meeting_series" and not start <= timestamp < end:
                    reasons["outside_window"] = reasons.get("outside_window", 0) + 1
                    continue
                if lane == "subject_filter" and not _subject(record, term):
                    reasons["subject_mismatch"] = reasons.get("subject_mismatch", 0) + 1
                    continue
                if identity in seen:
                    reasons["duplicate"] = reasons.get("duplicate", 0) + 1
                    continue
                seen.add(identity)
                records.append(record)
    except DirectFetchError as error:
        reason = ("never_started" if getattr(session, "start_failure", False) else "death_mid_run" if getattr(session, "death", False) else "not_read") if not session.available or getattr(session, "death", False) else error.reason
        return DirectPlanResult(payload, received, reasons, pages, reason)
    return DirectPlanResult(payload, received, reasons, pages,
                            "invalid_term" if "invalid_term" in reasons else "not_read" if not paths else None)
