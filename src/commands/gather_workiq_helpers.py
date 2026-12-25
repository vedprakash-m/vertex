from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
import logging
import re
from typing import Any

from src.ai.safety.ai_trace_sanitizer import sanitize_ai_io
from src.core.m365_payload_support import optional_string as _optional_string
from src.core.signal_fragment_utils import fragment_resource_id, split_signal_fragments
from src.core.signal_ref_utils import extract_work_item_refs as _extract_work_item_refs
from src.core.models_v2 import WORKIQ_DISCOVERY_MODE_STRUCTURED, Program, Signal, WorkIQRetrievalConfig, Workstream
from src.m365.graph_calendar_client import calendar_event_time
from src.m365.workiq_ask_support import (
    DiscoveryRequest, _is_native_workiq_identity, _normalize_discovery_identity,
    build_structured_discovery_question, coerce_workiq_json_payload,
)


_WORKIQ_SIGNAL_TEXT_LIMIT = 500
_WORKIQ_QUARANTINE_ERROR_RE = re.compile(
    r"^(WorkIQ (?:query|structured discovery): )\d+"
    r"( inspected record occurrence\(s\) quarantined for (.+)\.)$"
)
logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class WorkIQQueryPlan:
    query_name: str
    question: str | None = None
    workstream_id: str | None = None
    exclude_keywords: tuple[str, ...] = ()
    mcp_tool: str | None = None
    tool_args: dict[str, Any] | None = None
    allowed_thread_ids: tuple[str, ...] = ()
    include_transcripts: bool = False
    discovery_terms: tuple[str, ...] = ()
    structured_window_start: date | None = None
    structured_window_end: date | None = None
    structured_result_limit: int | None = None
    bypass_ask_cache: bool = False
    direct_terms: tuple[str, ...] = ()
    native_id: str | None = None


def direct_workiq_lane(query_name: str) -> str | None:
    name = query_name.split(":", 1)[0]
    return name if name in {"meeting_series", "subject_filter", "feedback_search", "newsletter_search"} else None


def direct_workiq_terms(plan: WorkIQQueryPlan, workstream: Workstream | None) -> tuple[str, ...]:
    terms = plan.direct_terms or plan.discovery_terms or ((workstream.name, *workstream.aliases) if workstream else ())
    return tuple(dict.fromkeys(term for term in terms if isinstance(term, str) and term.strip()))


def dedupe_workiq_signals(signals: tuple[Signal, ...]) -> tuple[Signal, ...]:
    deduped: list[Signal] = []
    seen: dict[tuple[str, str | None, str | None], int] = {}
    for signal in signals:
        metadata = signal.metadata or {}
        raw_message_id = metadata.get("message_id") if isinstance(metadata, dict) else None
        message_id_for_key = (
            signal.id if signal.source == "system"
            else str(raw_message_id) if isinstance(raw_message_id, str) else None
        )
        if isinstance(metadata, dict) and metadata.get("quarantined") is True:
            quarantine_reason = workiq_quarantine_reason(metadata.get("error"))
            if quarantine_reason is not None:
                message_id_for_key = f"quarantine:{quarantine_reason}"
        key = (signal.source, message_id_for_key, signal.workstream_id)
        if key in seen:
            existing_index = seen[key]
            existing = deduped[existing_index]
            existing_metadata = existing.metadata or {}
            if (
                isinstance(existing_metadata, dict)
                and existing_metadata.get("quarantined") is True
                and isinstance(metadata, dict)
                and metadata.get("quarantined") is True
            ):
                existing_count = existing_metadata.get("quarantined_record_count")
                incoming_count = metadata.get("quarantined_record_count")
                if (
                    isinstance(existing_count, int)
                    and not isinstance(existing_count, bool)
                    and isinstance(incoming_count, int)
                    and not isinstance(incoming_count, bool)
                ):
                    aggregate_count = existing_count + incoming_count
                    aggregate_error = workiq_quarantine_error(
                        existing_metadata.get("error"),
                        count=aggregate_count,
                    )
                    aggregate_metadata = {
                        **existing_metadata,
                        **metadata,
                        "quarantined_record_count": aggregate_count,
                    }
                    if aggregate_error is not None:
                        aggregate_metadata["error"] = aggregate_error
                    deduped[existing_index] = replace(
                        existing,
                        text=(
                            f"workiq integration failed: {aggregate_error}"
                            if aggregate_error is not None
                            else existing.text
                        ),
                        metadata=aggregate_metadata,
                    )
            continue
        seen[key] = len(deduped)
        deduped.append(signal)
    return tuple(deduped)


def workiq_quarantine_reason(error: object) -> str | None:
    if not isinstance(error, str):
        return None
    match = _WORKIQ_QUARANTINE_ERROR_RE.fullmatch(error.strip())
    return match.group(3) if match is not None else None


def workiq_quarantine_error(error: object, *, count: int) -> str | None:
    if not isinstance(error, str):
        return None
    match = _WORKIQ_QUARANTINE_ERROR_RE.fullmatch(error.strip())
    if match is None:
        return None
    return f"{match.group(1)}{count}{match.group(2)}"


def apply_structured_workiq_discovery(
    *,
    plans: tuple[WorkIQQueryPlan, ...],
    program: Program,
    workstreams: tuple[Workstream, ...],
    as_of: datetime | None,
) -> tuple[WorkIQQueryPlan, ...]:
    """Render and expand FQ-01 broad plans; targeted plans remain untouched."""

    program_config = program.m365.retrieval if program.m365 and program.m365.retrieval else WorkIQRetrievalConfig()
    workstreams_by_id = {workstream.id: workstream for workstream in workstreams}
    end_date = (as_of or datetime.now(timezone.utc)).astimezone(timezone.utc).date()
    expanded: list[WorkIQQueryPlan] = []
    emitted_structured_keys: set[tuple[str, str]] = set()
    for plan in plans:
        workstream = workstreams_by_id.get(plan.workstream_id or "")
        signal_sources = workstream.signal_sources if workstream is not None else None
        mode = signal_sources.workiq_discovery_mode if signal_sources and signal_sources.workiq_discovery_mode else program_config.discovery_mode
        if plan.mcp_tool is not None or workstream is None or mode != WORKIQ_DISCOVERY_MODE_STRUCTURED:
            expanded.append(plan)
            continue
        union_runs = (
            signal_sources.workiq_discovery_union_runs
            if signal_sources and signal_sources.workiq_discovery_union_runs is not None
            else program_config.discovery_union_runs
        )
        lookback_days = (
            signal_sources.workiq_discovery_lookback_days
            if signal_sources and signal_sources.workiq_discovery_lookback_days is not None
            else program_config.discovery_lookback_days
        )
        start_date = end_date - timedelta(days=lookback_days)
        question = build_structured_discovery_question(
            DiscoveryRequest(
                lane_name=workstream.name,
                terms=plan.discovery_terms or (workstream.name, *workstream.aliases),
                window_start=start_date,
                window_end=end_date,
                limit=8,
            )
        )
        structured_key = (workstream.id, question)
        if structured_key in emitted_structured_keys:
            continue
        emitted_structured_keys.add(structured_key)
        if union_runs != 1:
            logger.warning(
                "WorkIQ discovery union_runs=%s is containment-clamped to 1 for workstream=%s",
                union_runs,
                workstream.id,
            )
        structured_plan = replace(
            plan,
            question=question,
            structured_window_start=start_date,
            structured_window_end=end_date,
            structured_result_limit=8,
        )
        expanded.extend(
            replace(structured_plan, bypass_ask_cache=repetition > 0)
            for repetition in range(1)
        )
    return tuple(expanded)


def workiq_source_type(query_name: str) -> str:
    normalized = query_name.strip().lower()
    if "team" in normalized:
        return "teams"
    if "transcript" in normalized or "meeting" in normalized:
        return "transcript"
    return "email"


def workiq_record_count(payload: Any) -> int | None:
    if not isinstance(payload, dict):
        return None
    decoded = coerce_workiq_json_payload(payload)
    if isinstance(decoded, dict):
        payload = decoded
    lists = [payload[key] for key in ("emails", "items", "results", "messages", "meetings", "events", "threads")
             if isinstance(payload.get(key), list)]
    if lists:
        return sum(len(records) for records in lists)
    if isinstance(payload.get("response"), str) or isinstance(payload.get("summary"), str):
        return 1
    return None


def workiq_reason_category(error: object) -> str | None:
    if not isinstance(error, str):
        return None
    value = error.casefold()
    if "deadline" in value or "budget exhausted" in value or "timed out" in value or "timeout" in value:
        return "timeout"
    if "no workiq payload" in value or "no response" in value:
        return "no_response"
    if "protocol" in value:
        return "protocol_error"
    if "nonzero" in value or "exit code" in value:
        return "nonzero_exit"
    return "exception"


def workiq_mcp_failure_category(bridge: Any) -> str | None:
    value = getattr(bridge, "mcp_failure_category", None)
    return value if isinstance(value, str) and value else None


def workiq_timestamp(record: dict[str, Any]) -> datetime | None:
    explicit = (
        record.get("receivedDateTime")
        or record.get("sentDateTime")
        or record.get("createdDateTime")
        or record.get("timestamp")
        or record.get("startDateTime")
    )
    if explicit:
        return _parse_datetime(explicit)
    return _parse_datetime(calendar_event_time(record))


def workiq_message_identity(record: dict[str, Any]) -> tuple[str | None, str | None]:
    thread_identity = None
    for field in ("conversationId", "threadId"):
        candidate = _normalize_discovery_identity(record.get(field))
        if candidate is not None and _is_native_workiq_identity(candidate):
            thread_identity = candidate
            break
    for field in ("id", "messageId", "emailId", "eventId", "transcriptId"):
        value = record.get(field)
        if not isinstance(value, str) or not value.strip():
            continue
        if value.strip().casefold().startswith(("http://", "https://")):
            continue
        normalized = _normalize_discovery_identity(value)
        if normalized is not None and _is_native_workiq_identity(normalized):
            if normalized == thread_identity:
                return normalized, "native_thread"
            return value, "native_message"
    if thread_identity is not None:
        return thread_identity, "native_thread"
    return None, None


def build_workiq_signal_text(*, source_type: str, subject: str | None, preview: str | None) -> str:
    label = f"WorkIQ {source_type.title()}"
    summary = subject or preview or "M365 activity requires review"
    if preview and subject and preview != subject:
        summary = f"{subject} - {preview}"
    sanitized = sanitize_ai_io(f"{label}: {summary}", max_excerpt_bytes=_WORKIQ_SIGNAL_TEXT_LIMIT).text
    return _truncate_signal_text(sanitized, limit=_WORKIQ_SIGNAL_TEXT_LIMIT)


def build_workiq_fragment_signal_text(*, source_type: str, fragment_text: str) -> str:
    sanitized = sanitize_ai_io(
        f"WorkIQ {source_type.title()}: {fragment_text}",
        max_excerpt_bytes=_WORKIQ_SIGNAL_TEXT_LIMIT,
    ).text
    return _truncate_signal_text(sanitized, limit=_WORKIQ_SIGNAL_TEXT_LIMIT)


def workiq_signal_fragments(*, subject: str | None, preview: str | None) -> tuple[str, ...]:
    preview_text = _optional_string(preview)
    if preview_text is None:
        fallback = _optional_string(subject)
        return (fallback,) if fallback is not None else ("M365 activity requires review",)
    fragments = split_signal_fragments(preview_text)
    if fragments:
        return fragments
    fallback = " ".join(preview_text.split())
    return (fallback,) if fallback else ("M365 activity requires review",)


def workiq_fragment_message_id(*, message_id: str, segment_index: int, segment_count: int) -> str:
    return fragment_resource_id(resource_id=message_id, segment_index=segment_index, segment_count=segment_count)


def extract_work_item_refs(value: str) -> tuple[str, ...]:
    return _extract_work_item_refs(value)


def _truncate_signal_text(value: str, *, limit: int = 240) -> str:
    normalized = " ".join(value.split())
    if len(normalized) <= limit:
        return normalized
    return normalized[: limit - 3].rstrip() + "..."


def _parse_datetime(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None
