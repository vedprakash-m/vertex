from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from typing import Any

from src.core.m365_discovery_support import build_m365_discovery_queries
from src.core.m365_payload_support import (
    optional_string,
    sender_alias,
    workiq_participant_aliases,
    workiq_payload_records,
    workiq_preview,
    workiq_subject,
    workiq_thread_id,
)
from src.core.m365_router_interface import IM365TopicRouter, M365ReassignCorrection
from src.core.m365_signal_corpus import (
    build_m365_corpus_texts_by_workstream,
    build_m365_reassign_corrections_by_workstream,
    build_m365_rejected_texts_by_workstream,
    load_approved_m365_corpus_signals,
)
from src.core.m365_identifiers import normalize_meeting_id, safe_workiq_provider_error, workiq_query_id
from src.core.m365_registry_store import (
    M365RegistryArtifact,
    build_auto_meeting_artifact_id,
    build_auto_thread_artifact_id,
    load_m365_registry,
    read_m365_routing_feedback_events,
    tracked_registry_thread_ids,
    upsert_m365_registry_artifacts,
)
from src.core.gather_run_manifest import WorkIQPlanReceipt
from src.core.models_v2 import Workstream
from src.m365.agency_bridge import AgencyBridge
from src.m365.graph_calendar_client import CalendarEventRecord, GraphCalendarClient
from src.m365.graph_mail_client import GraphMailClient, MailRecord
from src.m365.teams_reader import TeamsMessageRecord, TeamsReader
from src.m365.workiq_retriever import WorkIQRunBudget, workiq_query_scope
from src.m365.workiq_ask_support import coerce_workiq_json_payload


def run_m365_discovery_pass(
    *,
    program_id: str,
    as_of: datetime,
    workstreams: tuple[Workstream, ...],
    bridge_client: AgencyBridge,
    topic_router: IM365TopicRouter,
    programs_root: Path,
    result_limit: int,
    plan_receipt_sink: list[WorkIQPlanReceipt] | None = None,
) -> tuple[tuple[M365RegistryArtifact, ...], tuple[str, ...]]:
    registry = load_m365_registry(program_id, programs_root)
    feedback_events = read_m365_routing_feedback_events(program_id, programs_root)
    recent_confirmed_signals_by_workstream = build_m365_corpus_texts_by_workstream(
        workstreams=workstreams,
        registry_artifacts=registry.artifacts,
        feedback_events=feedback_events,
        approved_signals=load_approved_m365_corpus_signals(program_id, as_of=as_of, programs_root=programs_root),
        as_of=as_of,
    )
    recent_rejected_signals_by_workstream = build_m365_rejected_texts_by_workstream(
        workstreams=workstreams,
        registry_artifacts=registry.artifacts,
        feedback_events=feedback_events,
        as_of=as_of,
    )
    recent_reassign_corrections_by_workstream = build_m365_reassign_corrections_by_workstream(
        workstreams=workstreams,
        registry_artifacts=registry.artifacts,
        feedback_events=feedback_events,
        as_of=as_of,
    )
    discovery_queries = build_m365_discovery_queries(
        workstreams=workstreams,
        registry_artifacts=registry.artifacts,
        feedback_events=feedback_events,
        as_of=as_of,
    )
    if not discovery_queries:
        if plan_receipt_sink is not None:
            for source in ("calendar", "email", "teams"):
                plan_receipt_sink.append(_discovery_receipt(f"discovery:{source}", "finished", 0.0, 0, 0, 0))
        return (), ()
    budget = getattr(bridge_client, "budget", None)
    if isinstance(budget, WorkIQRunBudget):
        for source in ("calendar", "email", "teams"):
            budget.pending_queries.pop(f"discovery:{source}", None)
        budget.register_queries(tuple(
            workiq_query_id(source, query)
            for source in ("calendar", "email", "teams") for query in discovery_queries
        ))

    tracked_ids = tracked_registry_thread_ids(
        registry.artifacts,
        feedback_events=feedback_events,
        as_of=as_of,
    )
    discovered_artifacts: list[M365RegistryArtifact] = []
    discovery_errors: list[str] = []
    mail_client = GraphMailClient(bridge_client)
    teams_reader = TeamsReader(bridge_client)
    calendar_client = GraphCalendarClient(bridge_client)
    discovery_requests = [
        (
            "calendar",
            lambda query, limit, counts: discover_calendar_registry_artifacts(
                query=query,
                limit=limit,
                as_of=as_of,
                tracked_ids=tracked_ids,
                workstreams=workstreams,
                topic_router=topic_router,
                recent_confirmed_signals=recent_confirmed_signals_by_workstream,
                recent_rejected_signals=recent_rejected_signals_by_workstream,
                recent_reassign_corrections=recent_reassign_corrections_by_workstream,
                calendar_client=calendar_client,
                bridge_client=bridge_client,
                record_counts=counts,
            ),
        ),
        (
            "email",
            lambda query, limit, counts: discover_thread_registry_artifacts(
                source_hint="email",
                query=query,
                limit=limit,
                as_of=as_of,
                tracked_ids=tracked_ids,
                workstreams=workstreams,
                topic_router=topic_router,
                recent_confirmed_signals=recent_confirmed_signals_by_workstream,
                recent_rejected_signals=recent_rejected_signals_by_workstream,
                recent_reassign_corrections=recent_reassign_corrections_by_workstream,
                mail_client=mail_client,
                teams_reader=None,
                bridge_client=bridge_client,
                record_counts=counts,
            ),
        ),
        (
            "teams",
            lambda query, limit, counts: discover_thread_registry_artifacts(
                source_hint="teams",
                query=query,
                limit=limit,
                as_of=as_of,
                tracked_ids=tracked_ids,
                workstreams=workstreams,
                topic_router=topic_router,
                recent_confirmed_signals=recent_confirmed_signals_by_workstream,
                recent_rejected_signals=recent_rejected_signals_by_workstream,
                recent_reassign_corrections=recent_reassign_corrections_by_workstream,
                mail_client=None,
                teams_reader=teams_reader,
                bridge_client=bridge_client,
                record_counts=counts,
            ),
        ),
    ]
    remaining_budget = result_limit
    for index, (_source_hint, discovery_loader) in enumerate(discovery_requests):
        source_start = (budget.clock or monotonic)() if isinstance(budget, WorkIQRunBudget) else monotonic()
        source_counts = [0, 0, 0]
        source_known = True
        source_entered = False
        remaining_sources = len(discovery_requests) - index
        per_source_limit = max(1, remaining_budget // remaining_sources)
        per_query_limit = max(1, per_source_limit // max(1, len(discovery_queries)))
        source_artifacts: list[M365RegistryArtifact] = []
        for query in discovery_queries:
            query_name = workiq_query_id(_source_hint, query)
            if isinstance(budget, WorkIQRunBudget) and (
                budget.step_exhausted() or budget.calls_made >= budget.max_calls
            ):
                if plan_receipt_sink is not None:
                    plan_receipt_sink.append(_discovery_receipt(query_name, "not_started", 0.0, None, None, None))
                continue
            source_entered = True
            with workiq_query_scope(bridge_client, query_name):
                begin = getattr(bridge_client, "begin_workiq_transport_scope", None)
                if callable(begin):
                    begin()
                counts: dict[str, int] = {}
                query_start = (budget.clock or monotonic)() if isinstance(budget, WorkIQRunBudget) else monotonic()
                try:
                    query_artifacts, query_error = discovery_loader(query, per_query_limit, counts)
                except Exception:
                    if plan_receipt_sink is not None:
                        plan_receipt_sink.append(_discovery_receipt(query_name, "failed", 0.0, None, None, None, "exception"))
                    discovery_errors.append(f"{query_name}: WorkIQ provider returned an error for this query.")
                    source_known = False
                    continue
            if isinstance(budget, WorkIQRunBudget):
                arrival = getattr(bridge_client, "last_workiq_received_at", None)
                if not isinstance(arrival, (int, float)):
                    arrival = (budget.clock or monotonic)()
                if arrival >= budget.retrieval_cutoff():
                    query_artifacts = ()
                    query_error = query_error or "WorkIQ query deadline exhausted."
            if counts:
                source_counts[0] += counts.get("received", 0)
                source_counts[1] += len(query_artifacts)
                source_counts[2] += counts.get("received", 0) - len(query_artifacts)
            else:
                source_known = False
            if plan_receipt_sink is not None:
                elapsed = ((budget.clock or monotonic)() if isinstance(budget, WorkIQRunBudget) else monotonic()) - query_start
                status = "failed" if query_error else "finished"
                plan_receipt_sink.append(_discovery_receipt(query_name, status, elapsed,
                    counts.get("received"), len(query_artifacts) if counts else None,
                    counts.get("received", 0) - len(query_artifacts) if counts else None,
                    "provider_error" if query_error else None))
            source_artifacts.extend(query_artifacts)
            if isinstance(budget, WorkIQRunBudget) and query_name in budget.incomplete_queries:
                query_error = query_error or budget.incomplete_queries[query_name]
            if query_error:
                if isinstance(budget, WorkIQRunBudget) and budget.incomplete_queries.get(query_name) not in {"cut_off", "not_started"}:
                    budget.mark_incomplete(query_name, "provider_error")
                discovery_errors.append(f"{query_name}: {safe_workiq_provider_error(query_error, sensitive=query)}")
        remaining_budget = max(0, remaining_budget - per_source_limit)
        discovered_artifacts.extend(source_artifacts)
        if plan_receipt_sink is not None:
            elapsed = ((budget.clock or monotonic)() if isinstance(budget, WorkIQRunBudget) else monotonic()) - source_start
            status = "not_started" if not source_entered else "finished"
            if any(receipt.query_name.startswith(f"discovery:{_source_hint}:") and receipt.status == "failed" for receipt in plan_receipt_sink):
                status = "failed"
            plan_receipt_sink.append(_discovery_receipt(f"discovery:{_source_hint}", status, elapsed,
                source_counts[0] if source_known and source_entered else None,
                source_counts[1] if source_known and source_entered else None,
                source_counts[2] if source_known and source_entered else None,
                "provider_error" if status == "failed" else None))

    if not discovered_artifacts:
        return (), tuple(discovery_errors)

    if isinstance(budget, WorkIQRunBudget) and budget.stage_expired():
        return (), tuple(discovery_errors)
    upsert_m365_registry_artifacts(
        program_id,
        artifacts=tuple(discovered_artifacts),
        programs_root=programs_root,
        as_of=as_of,
    )
    return tuple(discovered_artifacts), tuple(discovery_errors)


def _discovery_receipt(name: str, status: str, elapsed: float, received: int | None,
                       kept: int | None, discarded: int | None,
                       reason: str | None = None) -> WorkIQPlanReceipt:
    return WorkIQPlanReceipt(plan_index=0, query_name=name, transport="workiq", status=status,
        elapsed_seconds=elapsed, started_at=datetime.now(timezone.utc), finished_at=datetime.now(timezone.utc),
        reason_category=reason or ("not_started" if status == "not_started" else None),
        received=received, kept=kept, discarded=discarded)


def discover_thread_registry_artifacts(
    *,
    source_hint: str,
    query: str,
    limit: int,
    as_of: datetime,
    tracked_ids: set[str],
    workstreams: tuple[Workstream, ...],
    topic_router: IM365TopicRouter,
    recent_confirmed_signals: dict[str, tuple[str, ...]],
    recent_rejected_signals: dict[str, tuple[str, ...]],
    recent_reassign_corrections: dict[str, tuple[M365ReassignCorrection, ...]],
    mail_client: GraphMailClient | None,
    teams_reader: TeamsReader | None,
    bridge_client: AgencyBridge,
    record_counts: dict[str, int] | None = None,
) -> tuple[tuple[M365RegistryArtifact, ...], str | None]:
    if source_hint == "email":
        payload = {
            "emails": [
                _mail_record_payload(record)
                for record in (mail_client or GraphMailClient(bridge_client)).search_emails(query=query, limit=limit).records
            ]
        }
    else:
        payload = {
            "messages": [
                _teams_record_payload(record)
                for record in (teams_reader or TeamsReader(bridge_client)).search_messages(
                    channel="all",
                    query=query,
                    limit=limit,
                ).records
            ]
        }
    last_error = bridge_client.last_mcp_error() if hasattr(bridge_client, "last_mcp_error") else None
    if record_counts is not None and (workiq_payload_records(payload) or not last_error):
        raw = getattr(bridge_client, "last_workiq_payload", None)
        raw_count = _raw_record_count(raw)
        record_counts["received"] = raw_count if raw_count is not None else len(workiq_payload_records(payload))
    if not workiq_payload_records(payload) and last_error:
        return (), f"{source_hint} discovery failed: {last_error}"
    discovered_artifacts: list[M365RegistryArtifact] = []
    for record in workiq_payload_records(payload):
        thread_id = workiq_thread_id(record)
        if thread_id is None or thread_id in tracked_ids:
            continue
        channel_name = optional_string(record.get("channel") or record.get("teamChannel"))
        decision = topic_router.route_artifact(
            display_name=channel_name,
            subject_or_title=workiq_subject(record),
            participant_aliases=workiq_participant_aliases(record),
            sample_text=workiq_preview(record),
            workstream_profiles=workstreams,
            recent_confirmed_signals=recent_confirmed_signals,
            recent_rejected_signals=recent_rejected_signals,
            recent_reassign_corrections=recent_reassign_corrections,
        )
        discovered_artifacts.append(
            M365RegistryArtifact(
                artifact_id=build_auto_thread_artifact_id(thread_id),
                artifact_type="teams_channel" if source_hint == "teams" else "email_thread",
                display_name=workiq_subject(record) or channel_name or f"M365 thread {thread_id[:8]}",
                thread_id=thread_id,
                inferred_workstream=decision.workstream_id or workstreams[0].id,
                confidence=decision.confidence,
                confidence_source=decision.confidence_source,
                pm_confirmed=False,
                promoted_to_workstreams_yaml=False,
                first_seen=as_of.date(),
                last_seen=as_of.date(),
                topics=decision.topics,
                routing_reasoning=decision.reasoning,
            )
        )
        tracked_ids.add(thread_id)
    return tuple(discovered_artifacts), None


def _raw_record_count(payload: Any) -> int | None:
    if not isinstance(payload, dict):
        return None
    decoded = coerce_workiq_json_payload(payload)
    if isinstance(decoded, dict):
        payload = decoded
    for key in ("emails", "messages", "items", "results", "threads"):
        value = payload.get(key)
        if isinstance(value, list):
            return len(value)
    return None


def discover_calendar_registry_artifacts(
    *,
    query: str,
    limit: int,
    as_of: datetime,
    tracked_ids: set[str],
    workstreams: tuple[Workstream, ...],
    topic_router: IM365TopicRouter,
    recent_confirmed_signals: dict[str, tuple[str, ...]],
    recent_rejected_signals: dict[str, tuple[str, ...]],
    recent_reassign_corrections: dict[str, tuple[M365ReassignCorrection, ...]],
    calendar_client: GraphCalendarClient,
    bridge_client: AgencyBridge,
    record_counts: dict[str, int] | None = None,
) -> tuple[tuple[M365RegistryArtifact, ...], str | None]:
    page = calendar_client.search_events(query=query, limit=limit)
    last_error = bridge_client.last_mcp_error() if hasattr(bridge_client, "last_mcp_error") else None
    if record_counts is not None and (bool(page.records) or page.discarded_count > 0 or not last_error):
        record_counts["received"] = len(page.records) + page.discarded_count
    if not page.records and last_error:
        return (), f"calendar discovery failed: {last_error}"
    discovered_artifacts: list[M365RegistryArtifact] = []
    for record in page.records:
        series_id = normalize_meeting_id(record.series_master_id or record.meeting_id or record.web_url or record.source_id)
        if series_id is None or series_id in tracked_ids:
            continue
        label = (record.subject or f"M365 meeting {series_id[:8]}").strip()
        preview_parts = [label]
        if record.organizer:
            preview_parts.append(f"Organizer: {record.organizer}")
        if record.attendees:
            preview_parts.append(f"Attendees: {', '.join(record.attendees[:4])}")
        decision = topic_router.route_artifact(
            display_name=label,
            subject_or_title=label,
            participant_aliases=tuple(
                dict.fromkeys(
                    alias
                    for alias in (
                        sender_alias(record.organizer),
                        *(sender_alias(attendee) for attendee in record.attendees),
                    )
                    if alias
                )
            ),
            sample_text="; ".join(preview_parts),
            workstream_profiles=workstreams,
            recent_confirmed_signals=recent_confirmed_signals,
            recent_rejected_signals=recent_rejected_signals,
            recent_reassign_corrections=recent_reassign_corrections,
        )
        discovered_artifacts.append(
            M365RegistryArtifact(
                artifact_id=build_auto_meeting_artifact_id(series_id),
                artifact_type="meeting_series",
                display_name=label,
                series_id=series_id,
                inferred_workstream=decision.workstream_id or workstreams[0].id,
                confidence=decision.confidence,
                confidence_source=decision.confidence_source,
                pm_confirmed=False,
                promoted_to_workstreams_yaml=False,
                first_seen=as_of.date(),
                last_seen=as_of.date(),
                topics=decision.topics,
                routing_reasoning=decision.reasoning,
            )
        )
        tracked_ids.add(series_id)
    return tuple(discovered_artifacts), None


def _mail_record_payload(record: MailRecord) -> dict[str, Any]:
    return {
        "id": record.source_id,
        "subject": record.subject,
        "from": {"emailAddress": {"address": record.sender}} if record.sender else None,
        "toRecipients": [{"emailAddress": {"address": recipient}} for recipient in record.recipients],
        "receivedDateTime": record.received_at,
        "webUrl": record.web_url,
        "bodyPreview": record.preview,
        "threadId": record.thread_id,
        "conversationId": record.conversation_id,
    }


def _teams_record_payload(record: TeamsMessageRecord) -> dict[str, Any]:
    return {
        "id": record.source_id,
        "channel": record.channel,
        "from": {"user": {"displayName": record.sender}} if record.sender else None,
        "createdDateTime": record.sent_at,
        "webUrl": record.web_url,
        "bodyPreview": record.preview,
        "threadId": record.thread_id,
        "conversationId": record.conversation_id,
        "title": record.title,
    }
