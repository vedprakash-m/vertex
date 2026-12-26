from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import monotonic
from typing import Any

from src.core.m365_discovery_support import build_m365_discovery_queries, build_m365_discovery_query_for_workstream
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
from src.core.gather_run_manifest import WorkIQPlanReceipt, list_recent_committed_manifests
from src.core.models_v2 import Workstream
from src.m365.agency_bridge import AgencyBridge
from src.m365.graph_calendar_client import CalendarEventRecord, GraphCalendarClient
from src.m365.graph_mail_client import GraphMailClient, MailRecord
from src.m365.teams_reader import TeamsMessageRecord, TeamsReader
from src.m365.workiq_retriever import WorkIQRunBudget, workiq_query_scope
from src.m365.workiq_ask_support import coerce_workiq_json_payload
from src.m365.workiq_direct import DirectFetchError, calendar_path, discovery_fetch, mail_path, page_limit as derive_page_limit, validate_identity

WORKIQ_DISCOVERY_MIN_SECONDS = 90


def _direct_discovery_terms(workstream: Workstream | None) -> tuple[str, ...]:
    if workstream is None:
        return ()
    sources = workstream.signal_sources
    return tuple(dict.fromkeys((sources.email_subject_filters or sources.workiq_keywords) if sources and
        (sources.email_subject_filters or sources.workiq_keywords) else (workstream.name, *workstream.aliases)))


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
    previous_receipts: tuple[WorkIQPlanReceipt, ...] = (),
    lookback_days: int = 14,
) -> tuple[tuple[M365RegistryArtifact, ...], tuple[str, ...]]:
    supplied_history = bool(previous_receipts)
    if not previous_receipts:
        history_rows = []
        for manifest in list_recent_committed_manifests(program_id, limit=20, programs_root=programs_root):
            skipped: set[str] = set()
            for outcome in manifest.channel_outcomes:
                if outcome.channel != "workiq":
                    continue
                for receipt in outcome.plan_receipts:
                    if receipt.status == "not_started":
                        if receipt.query_name in skipped:
                            continue
                        skipped.add(receipt.query_name)
                    history_rows.append(receipt)
        previous_receipts = tuple(history_rows)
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
    direct_session = getattr(bridge_client, "direct_session", None)
    requests: list[tuple[str, Workstream | None]]
    if direct_session is None:
        requests = [(query, None) for query in build_m365_discovery_queries(
            workstreams=workstreams, registry_artifacts=registry.artifacts, feedback_events=feedback_events, as_of=as_of)]
    else:
        requests = [(query, ws) for ws in workstreams if (query := build_m365_discovery_query_for_workstream(
            workstream=ws, registry_artifacts=registry.artifacts, feedback_events=feedback_events, as_of=as_of))]
    def configured_lookback(workstream: Workstream | None) -> int:
        sources = workstream.signal_sources if workstream is not None else None
        return sources.workiq_discovery_lookback_days if sources is not None and sources.workiq_discovery_lookback_days is not None else lookback_days
    if not requests:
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
            for source in ("calendar", "email", "teams") for query, _ in requests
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
            lambda query, limit, counts, workstream: discover_calendar_registry_artifacts(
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
                lookback_days=configured_lookback(workstream),
            ),
        ),
        (
            "email",
            lambda query, limit, counts, workstream: discover_thread_registry_artifacts(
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
                direct_terms=_direct_discovery_terms(workstream),
                lookback_days=configured_lookback(workstream),
            ),
        ),
        (
            "teams",
            lambda query, limit, counts, workstream: discover_thread_registry_artifacts(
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
    sources = discovery_requests
    attempts: dict[str, int] = {}
    not_started: dict[str, int] = {}
    source_not_started: dict[str, int] = {}
    seen_queries: set[str] = set()
    history = (sorted(previous_receipts, key=lambda row: row.finished_at or row.started_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
               if supplied_history else previous_receipts)
    for index, row in enumerate(history):
        seen_queries.add(row.query_name)
        if row.status in {"finished", "failed"}:
            attempts.setdefault(row.query_name, index)
        elif row.status == "not_started":
            not_started[row.query_name] = not_started.get(row.query_name, 0) + 1
            if row.query_name in {f"discovery:{source}" for source, _ in sources}:
                source_not_started[row.query_name] = source_not_started.get(row.query_name, 0) + 1
    def times_skipped(name: str, source: str, query_index: int) -> int:
        if name in seen_queries:
            return not_started.get(name, 0)
        return source_not_started.get(f"discovery:{source}", 0) if supplied_history and query_index == 0 else 0
    distinct: dict[str, Workstream | None] = {}
    for query, ws in requests:
        distinct.setdefault(query, ws)
    distinct_requests = list(distinct.items())
    by_source = {source: requests if source == "email" and direct_session is not None else distinct_requests
                 for source, _ in sources}
    pairs = [(query, source, loader, query_index, source_index, ws)
             for source_index, (source, loader) in enumerate(sources)
             for query_index, (query, ws) in enumerate(by_source[source])]
    pairs.sort(key=lambda item: (
        workiq_query_id(item[1], item[0]) in attempts,
        -times_skipped(workiq_query_id(item[1], item[0]), item[1], item[3]) if workiq_query_id(item[1], item[0]) not in attempts else -attempts[workiq_query_id(item[1], item[0])],
        item[3], item[4],
    ))
    source_limits = {source: result_limit // len(sources) + int(index >= 1 and index <= result_limit % len(sources))
                     for index, (source, _) in enumerate(sources)}
    own_limit = getattr(bridge_client, "max_call_timeout_seconds", AgencyBridge.WORKIQ_TIMEOUT)
    minimum = min(WORKIQ_DISCOVERY_MIN_SECONDS, own_limit)
    source_counts = {source: [0, 0, 0] for source, _ in sources}
    source_reasons: dict[str, dict[str, int]] = {source: {} for source, _ in sources}
    source_known = {source: True for source, _ in sources}
    source_entered = {source: False for source, _ in sources}
    source_stopped: dict[str, str | None] = {source: None for source, _ in sources}
    direct_calendar_seen = False
    source_start = {source: (budget.clock or monotonic)() if isinstance(budget, WorkIQRunBudget) else monotonic()
                    for source, _ in sources}
    for query, source, loader, query_index, _, workstream in pairs:
            query_name = workiq_query_id(source, query)
            route = "direct_fetch" if source in {"calendar", "email"} and direct_session is not None else None
            if source == "calendar" and route:
                if direct_calendar_seen:
                    continue
                direct_calendar_seen = True
            if isinstance(budget, WorkIQRunBudget) and not (
                budget.step_remaining() >= minimum if route else budget.discovery_admitted(minimum)
            ):
                reason: str | None = "time_limit" if route else budget.stop_reason() or "time_limit"
                source_stopped[source] = reason
                if plan_receipt_sink is not None:
                    plan_receipt_sink.append(_discovery_receipt(query_name, "not_started", 0.0, None, None, None, reason, route=route))
                continue
            source_entered[source] = True
            with workiq_query_scope(bridge_client, query_name):
                begin = getattr(bridge_client, "begin_workiq_transport_scope", None)
                if callable(begin):
                    begin()
                counts: dict[str, int] = {}
                query_start = (budget.clock or monotonic)() if isinstance(budget, WorkIQRunBudget) else monotonic()
                try:
                    quotient, remainder = divmod(source_limits[source], len(by_source[source]))
                    query_artifacts, query_error = loader(query, max(1, quotient) + int(query_index < remainder), counts, workstream)
                except Exception:
                    if plan_receipt_sink is not None:
                        plan_receipt_sink.append(_discovery_receipt(query_name, "failed", 0.0, None, None, None, "exception", route=route))
                    discovery_errors.append(f"{query_name}: WorkIQ provider returned an error for this query.")
                    source_known[source] = False
                    continue
            if isinstance(budget, WorkIQRunBudget):
                arrival = getattr(bridge_client, "last_workiq_received_at", None)
                if not isinstance(arrival, (int, float)):
                    arrival = (budget.clock or monotonic)()
                if arrival >= budget.retrieval_cutoff():
                    query_artifacts = ()
                    query_error = query_error or "WorkIQ query deadline exhausted."
            if counts:
                source_counts[source][0] += counts.get("received", 0)
                source_counts[source][1] += len(query_artifacts)
                source_counts[source][2] += counts.get("received", 0) - len(query_artifacts)
                for key, value in counts.items():
                    if key.startswith("reason:"):
                        reason = key.removeprefix("reason:")
                        source_reasons[source][reason] = source_reasons[source].get(reason, 0) + value
            else:
                source_known[source] = False
            if plan_receipt_sink is not None:
                elapsed = ((budget.clock or monotonic)() if isinstance(budget, WorkIQRunBudget) else monotonic()) - query_start
                status = "stopped_by_limit" if query_error in {"incomplete", "stopped_by_limit"} else "failed" if query_error else "finished"
                reason = query_error if query_error in {"not_read", "invalid_cursor", "incomplete", "stopped_by_limit", "invalid_term", "death_mid_run"} else "time_limit" if query_error and any(word in query_error.casefold() for word in ("timed out", "timeout", "deadline", "budget exhausted")) else "provider_error" if query_error else None
                plan_receipt_sink.append(_discovery_receipt(query_name, status, elapsed,
                    counts.get("received"), len(query_artifacts) if counts else None,
                    counts.get("received", 0) - len(query_artifacts) if counts else None,
                    reason, _discard_reason_rows(counts, len(query_artifacts)),
                    route=route,
                    pages=counts.get("pages"), coverage="candidate_only" if source == "email" and getattr(bridge_client, "direct_session", None) is not None else None))
            discovered_artifacts.extend(query_artifacts)
            if isinstance(budget, WorkIQRunBudget) and query_name in budget.incomplete_queries:
                query_error = query_error or budget.incomplete_queries[query_name]
            if query_error:
                if isinstance(budget, WorkIQRunBudget) and budget.incomplete_queries.get(query_name) not in {"cut_off", "not_started"}:
                    budget.mark_incomplete(query_name, "provider_error")
                discovery_errors.append(f"{query_name}: {safe_workiq_provider_error(query_error, sensitive=query)}")
    for source, _ in sources:
        if plan_receipt_sink is not None:
            elapsed = ((budget.clock or monotonic)() if isinstance(budget, WorkIQRunBudget) else monotonic()) - source_start[source]
            status = "not_started" if not source_entered[source] else "finished"
            if any(receipt.query_name.startswith(f"discovery:{source}:") and receipt.status == "failed" for receipt in plan_receipt_sink):
                status = "failed"
            if any(receipt.query_name.startswith(f"discovery:{source}:") and receipt.status == "stopped_by_limit" for receipt in plan_receipt_sink):
                status = "stopped_by_limit"
            if source_stopped[source] and source_entered[source] and status == "finished":
                status = "failed"
            reason = source_stopped[source] or ("provider_error" if status == "failed" else None)
            if direct_session is not None and source in {"calendar", "email"} and not direct_session.available:
                status, reason = "not_read", "not_read"
            plan_receipt_sink.append(_discovery_receipt(f"discovery:{source}", status, elapsed,
                source_counts[source][0] if source_known[source] and source_entered[source] else None,
                source_counts[source][1] if source_known[source] and source_entered[source] else None,
                source_counts[source][2] if source_known[source] and source_entered[source] else None,
                reason, _discard_reason_rows(source_reasons[source], source_counts[source][2], aggregate=True),
                route="direct_fetch" if source in {"calendar", "email"} and getattr(bridge_client, "direct_session", None) is not None else None,
                coverage="candidate_only" if source == "email" and getattr(bridge_client, "direct_session", None) is not None else None))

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
                       reason: str | None = None,
                       discard_reasons: tuple[tuple[str, int], ...] = (), *, route: str | None = None,
                       pages: int | None = None, coverage: str | None = None) -> WorkIQPlanReceipt:
    return WorkIQPlanReceipt(plan_index=0, query_name=name, transport="workiq", status=status,
        elapsed_seconds=elapsed, started_at=datetime.now(timezone.utc), finished_at=datetime.now(timezone.utc),
        reason_category=reason or ("not_started" if status == "not_started" else None),
        received=received, kept=kept, discarded=discarded, discard_reasons=discard_reasons,
        route=route, pages=pages, coverage=coverage)


def _discard_reason_rows(counts: dict[str, int], kept_or_discarded: int, *, aggregate: bool = False) -> tuple[tuple[str, int], ...]:
    discarded = kept_or_discarded if aggregate else max(0, counts.get("received", 0) - kept_or_discarded)
    reasons = {key.removeprefix("reason:"): value for key, value in counts.items() if aggregate or key.startswith("reason:")}
    remaining = discarded
    bounded = []
    for reason, value in reasons.items():
        amount = max(0, value) if reason == "invalid_term" else min(max(0, value), remaining)
        if amount:
            bounded.append((reason, amount))
            if reason != "invalid_term":
                remaining -= amount
    if remaining:
        bounded.append(("unknown", remaining))
    return tuple(bounded)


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
    direct_terms: tuple[str, ...] | None = None,
    lookback_days: int = 14,
) -> tuple[tuple[M365RegistryArtifact, ...], str | None]:
    direct_error = None
    if source_hint == "email":
        session = getattr(bridge_client, "direct_session", None)
        if session is not None:
            if not session.available:
                return (), "not_read"
            if record_counts is None:
                record_counts = {}
            records = []
            terms = direct_terms if direct_terms is not None else tuple(term for ws in workstreams for term in _direct_discovery_terms(ws))
            day = as_of.astimezone(timezone.utc).date()
            window_start, window_end = day - timedelta(days=lookback_days), day + timedelta(days=1)
            requests = []
            for term in terms:
                try:
                    requests.append((term, mail_path(term, window_start - timedelta(days=1))))
                except DirectFetchError as term_error:
                    record_counts[f"reason:{term_error.reason}"] = record_counts.get(f"reason:{term_error.reason}", 0) + 1
                    direct_error = term_error.reason
            found, error = discovery_fetch(session, requests, bridge_client, record_counts)
            from src.commands.gather_workiq_helpers import workiq_timestamp
            for record in found:
                timestamp = workiq_timestamp(record)
                if timestamp is None or not (window_start <= timestamp.astimezone(timezone.utc).date() < window_end):
                    reason = "no_time" if timestamp is None else "outside_window"
                    record_counts[f"reason:{reason}"] = record_counts.get(f"reason:{reason}", 0) + 1
                    continue
                records.append(record)
            payload = {"emails": records}
            direct_error = error or direct_error
        else:
            payload = {"emails": [_mail_record_payload(record) for record in
                (mail_client or GraphMailClient(bridge_client)).search_emails(query=query, limit=limit).records]}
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
    direct_email = source_hint == "email" and getattr(bridge_client, "direct_session", None) is not None
    last_error = bridge_client.last_mcp_error() if not direct_email and hasattr(bridge_client, "last_mcp_error") else None
    if record_counts is not None and (workiq_payload_records(payload) or not last_error):
        raw = getattr(bridge_client, "last_workiq_payload", None)
        raw_count = _raw_record_count(raw)
        if source_hint != "email" or getattr(bridge_client, "direct_session", None) is None:
            record_counts["received"] = raw_count if raw_count is not None else len(workiq_payload_records(payload))
        if raw_count is not None and raw_count > len(workiq_payload_records(payload)):
            record_counts["reason:no_usable_record"] = raw_count - len(workiq_payload_records(payload))
    if not workiq_payload_records(payload) and last_error:
        return (), f"{source_hint} discovery failed: {last_error}"
    discovered_artifacts: list[M365RegistryArtifact] = []
    for record in workiq_payload_records(payload):
        thread_id = workiq_thread_id(record)
        if thread_id in tracked_ids:
            if record_counts is not None:
                record_counts["reason:duplicate"] = record_counts.get("reason:duplicate", 0) + 1
            continue
        if thread_id is None or thread_id.casefold().startswith(("http://", "https://")):
            if record_counts is not None:
                record_counts["reason:no_identity"] = record_counts.get("reason:no_identity", 0) + 1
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
        if decision.confidence <= 0:
            if record_counts is not None:
                record_counts["reason:zero_score"] = record_counts.get("reason:zero_score", 0) + 1
            continue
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
    return tuple(discovered_artifacts), direct_error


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
    lookback_days: int = 14,
) -> tuple[tuple[M365RegistryArtifact, ...], str | None]:
    session = getattr(bridge_client, "direct_session", None)
    error = None
    if session is not None:
        if not session.available:
            return (), "not_read"
        start = as_of.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        start -= timedelta(days=lookback_days)
        def utc(value: datetime) -> str:
            return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        records, error = discovery_fetch(session, calendar_path(utc(start), utc(end), 50), bridge_client, record_counts, page_limit=derive_page_limit(limit))
        if error and error != "stopped_by_limit":
            return (), error
        admitted = []
        for raw_record in records:
            try:
                validate_identity(raw_record.get("seriesMasterId"))
            except DirectFetchError:
                if record_counts is not None:
                    record_counts["reason:no_identity"] = record_counts.get("reason:no_identity", 0) + 1
            else:
                admitted.append(raw_record)
        page = calendar_client._build_page({"events": admitted})
    else:
        page = calendar_client.search_events(query=query, limit=limit)
    last_error = bridge_client.last_mcp_error() if session is None and hasattr(bridge_client, "last_mcp_error") else None
    if record_counts is not None and session is None and (bool(page.records) or page.discarded_count > 0 or not last_error):
        record_counts["received"] = len(page.records) + page.discarded_count
        for reason, count in getattr(page, "discard_reasons", ()):
            record_counts[f"reason:{reason}"] = record_counts.get(f"reason:{reason}", 0) + count
    if not page.records and last_error:
        return (), f"calendar discovery failed: {last_error}"
    discovered_artifacts: list[M365RegistryArtifact] = []
    for record in page.records:
        series_id = normalize_meeting_id(record.series_master_id if session is not None else
                                         record.series_master_id or record.meeting_id or record.web_url or record.source_id)
        if series_id is None:
            if record_counts is not None:
                record_counts["reason:no_identity"] = record_counts.get("reason:no_identity", 0) + 1
            continue
        if series_id in tracked_ids:
            if record_counts is not None:
                record_counts["reason:duplicate"] = record_counts.get("reason:duplicate", 0) + 1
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
        if decision.confidence <= 0:
            if record_counts is not None:
                record_counts["reason:zero_score"] = record_counts.get("reason:zero_score", 0) + 1
            continue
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
    return tuple(discovered_artifacts), error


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
