"""WorkIQ discovery query planning and adaptive state for gather."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.commands.gather_pipeline.m365_discovery_stage import (
    configured_m365_artifact_ids as _configured_m365_artifact_ids_impl,
)
from src.commands.gather_workiq_helpers import (
    WorkIQQueryPlan as _WorkIQQueryPlan,
    apply_structured_workiq_discovery as _apply_structured_workiq_discovery,
)
from src.core.channel_registry_store import ChannelRegistryStore
from src.core.exceptions import ConfigError
from src.core.keyword_topic_router import suggest_keyword_expansions
from src.core.m365_discovery_support import (
    build_m365_discovery_queries as _core_build_m365_discovery_queries,
    build_m365_discovery_query as _core_build_m365_discovery_query,
    build_m365_discovery_query_for_workstream as _core_build_m365_discovery_query_for_workstream,
    registry_keywords_for_workstream as _core_registry_keywords_for_workstream,
)
from src.core.m365_identifiers import normalize_thread_id
from src.core.m365_registry_store import (
    M365RegistryArtifact,
    _artifact_meets_auto_promotion_confidence_gate,
    describe_current_m365_registry_promotion_blockers,
)
from src.core.m365_signal_corpus import (
    build_m365_corpus_texts_by_workstream,
    build_m365_rejected_texts_by_workstream,
    load_approved_m365_corpus_signals,
)
from src.core.models import WorkItem
from src.core.models_v2 import Milestone, Program, Workstream
from src.core.program_fact_store import load_current_milestones
from src.core.program_paths import resolve_channel_registry_path_for_read
from src.core.workstream_path_resolver import resolve_workstream_id_loose_longest as _resolve_workstream_id
from src.m365.workiq_direct import DirectFetchError, validate_identity


_M365_DISCOVERY_RESULT_LIMIT = 50
_ADAPTIVE_WORKIQ_LEARNED_KEYWORD_LIMIT = 3
# Structural source-type labels mined from artifact names are not search content.
_ADAPTIVE_KEYWORD_STOPWORDS = frozenset({
    "chat", "chats", "channel", "channels", "mail", "email", "emails",
    "thread", "threads", "meeting", "meetings", "series", "sync", "weekly",
    "review", "reviews", "standup", "stand-up",
})
_ADAPTIVE_WORKIQ_EXPLORATION_TERM_LIMIT = 3


def _configured_m365_artifact_ids(workstreams: tuple[Workstream, ...]) -> set[str]:
    from src.commands import gather as gather_module

    return _configured_m365_artifact_ids_impl(
        workstreams,
        normalize_thread_id=gather_module.normalize_thread_id,
    )

def _build_m365_discovery_queries(
    *,
    workstreams: tuple[Workstream, ...],
    registry_artifacts: tuple[M365RegistryArtifact, ...],
    feedback_events: tuple[Any, ...] = (),
    as_of: datetime | None = None,
) -> tuple[str, ...]:
    return _core_build_m365_discovery_queries(
        workstreams=workstreams,
        registry_artifacts=registry_artifacts,
        feedback_events=feedback_events,
        as_of=as_of,
    )


def _build_m365_discovery_query_for_workstream(
    *,
    workstream: Workstream,
    registry_artifacts: tuple[M365RegistryArtifact, ...],
    feedback_events: tuple[Any, ...] = (),
    as_of: datetime | None = None,
) -> str | None:
    return _core_build_m365_discovery_query_for_workstream(
        workstream=workstream,
        registry_artifacts=registry_artifacts,
        feedback_events=feedback_events,
        as_of=as_of,
    )


def _build_m365_discovery_query(
    *,
    workstreams: tuple[Workstream, ...],
    registry_artifacts: tuple[M365RegistryArtifact, ...],
    feedback_events: tuple[Any, ...] = (),
    as_of: datetime | None = None,
) -> str | None:
    return _core_build_m365_discovery_query(
        workstreams=workstreams,
        registry_artifacts=registry_artifacts,
        feedback_events=feedback_events,
        as_of=as_of,
    )


def _build_workiq_query_plans(
    *,
    program: Program,
    workstreams: tuple[Workstream, ...],
    items: tuple[WorkItem, ...] = (),
    milestones: tuple[Milestone, ...] = (),
    registry_artifacts: tuple[M365RegistryArtifact, ...] = (),
    approved_signals_by_workstream: dict[str, tuple[str, ...]] | None = None,
    rejected_signals_by_workstream: dict[str, tuple[str, ...]] | None = None,
    feedback_events: tuple[Any, ...] = (),
    as_of: datetime | None = None,
) -> tuple[_WorkIQQueryPlan, ...]:
    if program.m365 is None or not program.m365.enabled:
        return ()

    plans: list[_WorkIQQueryPlan] = []
    legacy_queries = dict(program.m365.workiq_queries or {})
    approved_signals_by_workstream = approved_signals_by_workstream or {}
    rejected_signals_by_workstream = rejected_signals_by_workstream or {}

    configured_artifact_ids = _configured_m365_artifact_ids(workstreams)
    for workstream in workstreams:
        signal_sources = workstream.signal_sources
        # base_keywords = authored (or registry-fallback) keywords used for *precise*
        # thread-targeted queries, which already carry the exact display + durable id.
        # The adaptively-expanded `keywords` below (ADO/milestone/approved-signal terms)
        # are for the broad NL/exploration queries only — injecting them into a targeted
        # query just adds noise (e.g. "mail"/"chat" tokens).
        base_keywords = signal_sources.workiq_keywords if signal_sources is not None else ()
        exclude_keywords = signal_sources.workiq_exclude_keywords if signal_sources is not None else ()
        if not base_keywords:
            base_keywords = _registry_keywords_for_workstream(
                workstream.id,
                registry_artifacts,
                feedback_events=feedback_events,
                as_of=as_of,
            )
        keywords, exclude_keywords, exploration_terms = _build_adaptive_workiq_terms(
            workstream=workstream,
            items=items,
            milestones=milestones,
            base_keywords=base_keywords,
            exclude_keywords=exclude_keywords,
            approved_signals=approved_signals_by_workstream.get(workstream.id, ()),
            rejected_signals=rejected_signals_by_workstream.get(workstream.id, ()),
        )
        meeting_series_entries = signal_sources.teams_meeting_series if signal_sources is not None else ()
        for meeting_series in meeting_series_entries:
            if meeting_series.series_id is None:
                continue
            try:
                normalized_series_id = validate_identity(meeting_series.series_id)
            except DirectFetchError:
                normalized_series_id = "invalid_identity"
            search_query = _build_m365_artifact_search_query(
                display_name=meeting_series.display_name,
                artifact_id=normalized_series_id,
                keywords=base_keywords,
            )
            plans.append(
                _WorkIQQueryPlan(
                    query_name=f"meeting_series:{workstream.id}:{normalized_series_id}",
                    question=search_query,
                    workstream_id=workstream.id,
                    exclude_keywords=exclude_keywords,
                    mcp_tool="calendar_gather",
                    tool_args={"query": search_query, "limit": _M365_DISCOVERY_RESULT_LIMIT},
                    allowed_thread_ids=(normalized_series_id,),
                    include_transcripts=meeting_series.include_transcripts,
                    native_id=meeting_series.series_id,
                )
            )
        email_threads = signal_sources.email_threads if signal_sources is not None else ()
        for email_thread in email_threads:
            search_query = _build_m365_artifact_search_query(
                display_name=email_thread.display_name,
                artifact_id=email_thread.thread_id,
                keywords=base_keywords,
            )
            plans.append(
                _WorkIQQueryPlan(
                    query_name=f"email_thread:{workstream.id}:{email_thread.thread_id}",
                    question=search_query,
                    workstream_id=workstream.id,
                    exclude_keywords=exclude_keywords,
                    mcp_tool="search_emails",
                    tool_args={"query": search_query, "limit": _M365_DISCOVERY_RESULT_LIMIT},
                    allowed_thread_ids=(email_thread.thread_id,),
                )
            )
        teams_chats = signal_sources.teams_chats if signal_sources is not None else ()
        for teams_chat in teams_chats:
            normalized_thread_id = normalize_thread_id(teams_chat.thread_id)
            if normalized_thread_id is None:
                continue
            search_query = _build_m365_artifact_search_query(
                display_name=teams_chat.display_name,
                artifact_id=normalized_thread_id,
                keywords=base_keywords,
            )
            plans.append(
                _WorkIQQueryPlan(
                    query_name=f"teams_chat:{workstream.id}:{normalized_thread_id}",
                    question=search_query,
                    workstream_id=workstream.id,
                    exclude_keywords=exclude_keywords,
                    mcp_tool="teams_chat",
                    tool_args={"channel": "all", "query": search_query, "limit": _M365_DISCOVERY_RESULT_LIMIT},
                    allowed_thread_ids=(normalized_thread_id,),
                )
            )
        for artifact in _targeted_registry_artifacts_for_workstream(
            workstream_id=workstream.id,
            registry_artifacts=registry_artifacts,
            configured_artifact_ids=configured_artifact_ids,
            feedback_events=feedback_events,
            as_of=as_of,
        ):
            normalized_artifact_id: str | None
            if artifact.artifact_type == "meeting_series":
                try:
                    normalized_artifact_id = validate_identity(artifact.series_id or "")
                except DirectFetchError:
                    normalized_artifact_id = "invalid_identity"
            else:
                normalized_artifact_id = normalize_thread_id(artifact.series_id or artifact.thread_id)
            if normalized_artifact_id is None:
                continue
            search_query = _build_m365_artifact_search_query(
                display_name=artifact.display_name or "",
                artifact_id=normalized_artifact_id,
                keywords=keywords,
            )
            if artifact.artifact_type == "meeting_series":
                native_series_id: str | None
                try:
                    native_series_id = validate_identity(artifact.series_id or "")
                except DirectFetchError:
                    native_series_id = None
                plans.append(
                    _WorkIQQueryPlan(
                        query_name=f"meeting_series:{workstream.id}:{native_series_id or 'invalid_identity'}",
                        question=search_query,
                        workstream_id=workstream.id,
                        exclude_keywords=exclude_keywords,
                        mcp_tool="calendar_gather",
                        tool_args={"query": search_query, "limit": _M365_DISCOVERY_RESULT_LIMIT},
                        allowed_thread_ids=(normalized_artifact_id,),
                        include_transcripts=True,
                        native_id=native_series_id,
                    )
                )
            elif artifact.artifact_type == "email_thread":
                plans.append(
                    _WorkIQQueryPlan(
                        query_name=f"email_thread:{workstream.id}:{normalized_artifact_id}",
                        question=search_query,
                        workstream_id=workstream.id,
                        exclude_keywords=exclude_keywords,
                        mcp_tool="search_emails",
                        tool_args={"query": search_query, "limit": _M365_DISCOVERY_RESULT_LIMIT},
                        allowed_thread_ids=(normalized_artifact_id,),
                    )
                )
            elif artifact.artifact_type == "teams_channel":
                plans.append(
                    _WorkIQQueryPlan(
                        query_name=f"teams_chat:{workstream.id}:{normalized_artifact_id}",
                        question=search_query,
                        workstream_id=workstream.id,
                        exclude_keywords=exclude_keywords,
                        mcp_tool="teams_chat",
                        tool_args={"channel": "all", "query": search_query, "limit": _M365_DISCOVERY_RESULT_LIMIT},
                        allowed_thread_ids=(normalized_artifact_id,),
                    )
                )
        # G10/G13 fix: generate an email subject search from email_subject_filters.
        # email_subject_filters is an explicit, operator-configured email signal source
        # (distinct from workiq_keywords, which drives general WorkIQ feedback search).
        # It is suppressed only when precise email_threads are configured for the
        # workstream — threads target the same email source more precisely, so emitting
        # a broad subject search alongside them would double-count. Keywords do NOT
        # suppress it, so a workstream can carry both feedback-search and email coverage.
        email_subject_filters = signal_sources.email_subject_filters if signal_sources else ()
        if not email_threads and email_subject_filters:
            terms = tuple(kw for kw in email_subject_filters if kw.strip())
            if terms:
                or_joined_filters = " OR ".join(f'"{term}"' for term in terms)
                plans.append(
                    _WorkIQQueryPlan(
                        query_name=f"subject_filter:{workstream.id}",
                        question=f"Search emails about: {or_joined_filters}",
                        workstream_id=workstream.id,
                        exclude_keywords=exclude_keywords,
                        mcp_tool="search_emails",
                        tool_args={"query": or_joined_filters, "limit": _M365_DISCOVERY_RESULT_LIMIT},
                        direct_terms=terms,
                    )
                )
        if keywords:
            if legacy_queries:
                for base_query_name, base_question in legacy_queries.items():
                    plans.append(
                        _WorkIQQueryPlan(
                            query_name=f"{base_query_name}:{workstream.id}",
                            question=_build_scoped_workiq_question(
                                workstream_name=workstream.name,
                                base_question=base_question,
                                keywords=keywords,
                                exclude_keywords=exclude_keywords,
                            ),
                            workstream_id=workstream.id,
                            exclude_keywords=exclude_keywords,
                            discovery_terms=keywords,
                        )
                    )
            else:
                plans.append(
                    _WorkIQQueryPlan(
                        query_name=f"feedback_search:{workstream.id}",
                        question=_build_scoped_workiq_question(
                            workstream_name=workstream.name,
                            base_question=None,
                            keywords=keywords,
                            exclude_keywords=exclude_keywords,
                        ),
                        workstream_id=workstream.id,
                        exclude_keywords=exclude_keywords,
                        discovery_terms=keywords,
                    )
                    )
            continue

        if exploration_terms:
            if legacy_queries:
                # Never drop operator-authored workiq_queries: scope each one with the
                # adaptive exploration terms instead of replacing it with a generic probe.
                for base_query_name, base_question in legacy_queries.items():
                    plans.append(
                        _WorkIQQueryPlan(
                            query_name=f"{base_query_name}:{workstream.id}",
                            question=_build_scoped_workiq_question(
                                workstream_name=workstream.name,
                                base_question=base_question,
                                keywords=exploration_terms,
                                exclude_keywords=exclude_keywords,
                            ),
                            workstream_id=workstream.id,
                            exclude_keywords=exclude_keywords,
                            discovery_terms=exploration_terms,
                        )
                    )
            else:
                plans.append(
                    _WorkIQQueryPlan(
                        query_name=f"feedback_explore:{workstream.id}",
                        question=_build_scoped_workiq_question(
                            workstream_name=workstream.name,
                            base_question="Find recent decisions, risks, blockers, and stakeholder feedback",
                            keywords=exploration_terms,
                            exclude_keywords=exclude_keywords,
                        ),
                        workstream_id=workstream.id,
                        exclude_keywords=exclude_keywords,
                        discovery_terms=exploration_terms,
                    )
                )
            continue

        fallback_question = legacy_queries.get(workstream.id)
        if isinstance(fallback_question, str) and fallback_question.strip():
            plans.append(
                _WorkIQQueryPlan(
                    query_name=workstream.id,
                    question=fallback_question.strip(),
                    workstream_id=workstream.id,
                    discovery_terms=(workstream.name,),
                )
            )

    if plans:
        return _apply_structured_workiq_discovery(
            plans=tuple(plans),
            program=program,
            workstreams=workstreams,
            as_of=as_of,
        )

    return tuple(
        _WorkIQQueryPlan(query_name=query_name, question=question)
        for query_name, question in legacy_queries.items()
        if isinstance(question, str) and question.strip()
    )

def _build_adaptive_workiq_terms(
    *,
    workstream: Workstream,
    items: tuple[WorkItem, ...],
    milestones: tuple[Milestone, ...],
    base_keywords: tuple[str, ...],
    exclude_keywords: tuple[str, ...],
    approved_signals: tuple[str, ...],
    rejected_signals: tuple[str, ...],
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    effective_keywords = _dedupe_workiq_terms(base_keywords)
    learned_keywords = suggest_keyword_expansions(
        existing_keywords=effective_keywords,
        texts=approved_signals,
        max_suggestions=_ADAPTIVE_WORKIQ_LEARNED_KEYWORD_LIMIT,
        min_frequency=1,
    )
    # Drop structural source-type labels (e.g. "chat"/"mail"/"thread") mined from
    # artifact display names — they are noise as search keywords, not content.
    learned_keywords = tuple(
        kw for kw in learned_keywords if kw.strip().lower() not in _ADAPTIVE_KEYWORD_STOPWORDS
    )
    if learned_keywords:
        effective_keywords = _dedupe_workiq_terms((*effective_keywords, *learned_keywords))

    effective_excludes = _dedupe_workiq_terms(exclude_keywords)
    learned_excludes = suggest_keyword_expansions(
        existing_keywords=effective_excludes,
        texts=rejected_signals,
        max_suggestions=_ADAPTIVE_WORKIQ_LEARNED_KEYWORD_LIMIT,
        min_frequency=1,
    )
    if learned_excludes:
        effective_excludes = _dedupe_workiq_terms((*effective_excludes, *learned_excludes))

    exploration_terms = _derive_workiq_exploration_terms(
        workstream=workstream,
        items=items,
        milestones=milestones,
        existing_keywords=effective_keywords,
        exclude_keywords=effective_excludes,
    )
    return effective_keywords, effective_excludes, exploration_terms

def _derive_workiq_exploration_terms(
    *,
    workstream: Workstream,
    items: tuple[WorkItem, ...],
    milestones: tuple[Milestone, ...],
    existing_keywords: tuple[str, ...],
    exclude_keywords: tuple[str, ...],
) -> tuple[str, ...]:
    item_titles = tuple(
        item.title
        for item in items
        if item.title.strip() and _resolve_workstream_id(item.area_path, (workstream,)) == workstream.id
    )
    title_terms = suggest_keyword_expansions(
        existing_keywords=existing_keywords,
        texts=item_titles,
        max_suggestions=_ADAPTIVE_WORKIQ_EXPLORATION_TERM_LIMIT,
        min_frequency=1,
    )
    terms = list(title_terms)
    milestone_names = tuple(
        milestone.name
        for milestone in milestones
        if milestone.name.strip() and workstream.id in milestone.linked_workstream_ids
    )
    milestone_terms = suggest_keyword_expansions(
        existing_keywords=(*existing_keywords, *tuple(terms)),
        texts=milestone_names,
        max_suggestions=_ADAPTIVE_WORKIQ_EXPLORATION_TERM_LIMIT,
        min_frequency=1,
    )
    for term in milestone_terms:
        if len(terms) >= _ADAPTIVE_WORKIQ_EXPLORATION_TERM_LIMIT:
            break
        terms.append(term)
    for alias in _workstream_owner_aliases(workstream):
        if len(terms) >= _ADAPTIVE_WORKIQ_EXPLORATION_TERM_LIMIT:
            break
        terms.append(alias)
    return tuple(
        term
        for term in _dedupe_workiq_terms(tuple(terms))
        if not _workiq_term_is_excluded(term, existing_keywords=existing_keywords, exclude_keywords=exclude_keywords)
    )[:_ADAPTIVE_WORKIQ_EXPLORATION_TERM_LIMIT]

def _workstream_owner_aliases(workstream: Workstream) -> tuple[str, ...]:
    aliases: list[str] = []
    for value in (
        workstream.pm_owner,
        workstream.eng_owner,
        workstream.alternate_owner,
        workstream.accountable_owner,
        workstream.dri_email,
        *workstream.aliases,
    ):
        alias = _normalize_workiq_alias(value)
        if alias:
            aliases.append(alias)
    return _dedupe_workiq_terms(tuple(aliases))

def _normalize_workiq_alias(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip().lower()
    if not text:
        return None
    if "@" in text:
        text = text.split("@", 1)[0].strip()
    else:
        text = text.split()[0].strip()
    return text or None

def _dedupe_workiq_terms(terms: tuple[str, ...]) -> tuple[str, ...]:
    deduped: list[str] = []
    seen: set[str] = set()
    for candidate in terms:
        normalized = " ".join(candidate.split())
        if not normalized:
            continue
        lowered = normalized.lower()
        if lowered in seen:
            continue
        seen.add(lowered)
        deduped.append(normalized)
    return tuple(deduped)

def _workiq_term_is_excluded(
    term: str,
    *,
    existing_keywords: tuple[str, ...],
    exclude_keywords: tuple[str, ...],
) -> bool:
    normalized = term.strip().lower()
    if not normalized:
        return True
    existing = {keyword.strip().lower() for keyword in existing_keywords if keyword.strip()}
    excluded = {keyword.strip().lower() for keyword in exclude_keywords if keyword.strip()}
    return normalized in existing or normalized in excluded

def _load_discovery_milestones(program_id: str, *, programs_root: Path) -> tuple[Milestone, ...]:
    try:
        # INV-SG-10: migrated readers must read current state via the Program Fact
        # Store, not the raw milestone-engine loader. Names feed adaptive discovery.
        return load_current_milestones(program_id, programs_root=programs_root)
    except (ConfigError, OSError, TypeError, ValueError):
        return ()

def _build_adaptive_workiq_state(
    *,
    program_id: str,
    programs_root: Path,
    workstreams: tuple[Workstream, ...],
    items: tuple[WorkItem, ...],
    milestones: tuple[Milestone, ...],
    registry_artifacts: tuple[M365RegistryArtifact, ...],
    feedback_events: tuple[Any, ...],
    as_of: datetime | None,
) -> dict[str, Any]:
    approved_signals_by_workstream = build_m365_corpus_texts_by_workstream(
        workstreams=workstreams,
        registry_artifacts=registry_artifacts,
        feedback_events=feedback_events,
        approved_signals=load_approved_m365_corpus_signals(program_id, as_of=as_of or datetime.now(timezone.utc), programs_root=programs_root),
        as_of=as_of,
    )
    rejected_signals_by_workstream = build_m365_rejected_texts_by_workstream(
        workstreams=workstreams,
        registry_artifacts=registry_artifacts,
        feedback_events=feedback_events,
        as_of=as_of,
    )
    source_yield_by_workstream = _load_workstream_source_yield_state(
        program_id=program_id,
        programs_root=programs_root,
        workstreams=workstreams,
    )

    profiles: dict[str, dict[str, Any]] = {}
    for workstream in workstreams:
        signal_sources = workstream.signal_sources
        base_keywords = signal_sources.workiq_keywords if signal_sources is not None else ()
        exclude_keywords = signal_sources.workiq_exclude_keywords if signal_sources is not None else ()
        if not base_keywords:
            base_keywords = _registry_keywords_for_workstream(
                workstream.id,
                registry_artifacts,
                feedback_events=feedback_events,
                as_of=as_of,
            )
        effective_keywords, effective_excludes, exploration_terms = _build_adaptive_workiq_terms(
            workstream=workstream,
            items=items,
            milestones=milestones,
            base_keywords=base_keywords,
            exclude_keywords=exclude_keywords,
            approved_signals=approved_signals_by_workstream.get(workstream.id, ()),
            rejected_signals=rejected_signals_by_workstream.get(workstream.id, ()),
        )
        source_yield = source_yield_by_workstream.get(workstream.id, {"active_source_count": 0, "yield_total_last_3": 0, "top_sources": []})
        profiles[workstream.id] = {
            "effective_keywords": list(effective_keywords),
            "effective_excludes": list(effective_excludes),
            "exploration_terms": list(exploration_terms),
            "approved_signal_count": len(approved_signals_by_workstream.get(workstream.id, ())),
            "rejected_signal_count": len(rejected_signals_by_workstream.get(workstream.id, ())),
            "active_source_count": int(source_yield["active_source_count"]),
            "yield_total_last_3": int(source_yield["yield_total_last_3"]),
            "top_sources": list(source_yield["top_sources"]),
        }
    return {
        "workstream_count": len(profiles),
        "workstreams": profiles,
    }

def _load_workstream_source_yield_state(
    *,
    program_id: str,
    programs_root: Path,
    workstreams: tuple[Workstream, ...],
) -> dict[str, dict[str, Any]]:
    db_path = resolve_channel_registry_path_for_read(program_id, programs_root=programs_root)
    if not db_path.exists():
        return {}
    store = ChannelRegistryStore(db_path, program_id, ensure_schema=False)
    snapshots: dict[str, dict[str, Any]] = {}
    for workstream in workstreams:
        sources: list[dict[str, Any]] = []
        for channel in store.registered_channels():
            for registration in store.active_registrations(channel, workstream_id=workstream.id):
                yield_total = sum(registration.signal_yield_last_3)
                sources.append(
                    {
                        "channel": registration.channel,
                        "ref_kind": registration.ref_kind,
                        "ref_id": registration.ref_id,
                        "ref_title": registration.ref_title,
                        "signal_yield_last_3": list(registration.signal_yield_last_3),
                        "yield_total_last_3": yield_total,
                    }
                )
        sources.sort(
            key=lambda entry: (
                -int(entry["yield_total_last_3"]),
                -int((entry["signal_yield_last_3"] or [0])[0]),
                str(entry["ref_title"] or entry["ref_id"]),
            )
        )
        snapshots[workstream.id] = {
            "active_source_count": len(sources),
            "yield_total_last_3": sum(int(entry["yield_total_last_3"]) for entry in sources),
            "top_sources": sources[:3],
        }
    return snapshots

def _build_m365_artifact_search_query(
    *,
    display_name: str,
    artifact_id: str,
    keywords: tuple[str, ...],
) -> str:
    terms: list[str] = []
    seen: set[str] = set()
    for candidate in (display_name, artifact_id, *keywords):
        normalized = candidate.strip()
        if not normalized:
            continue
        lowered = normalized.lower()
        if lowered in seen:
            continue
        seen.add(lowered)
        terms.append(f'"{normalized}"' if " " in normalized else normalized)
    return " OR ".join(terms[:12])

def _registry_keywords_for_workstream(
    workstream_id: str,
    registry_artifacts: tuple[M365RegistryArtifact, ...],
    *,
    feedback_events: tuple[Any, ...] = (),
    as_of: datetime | None = None,
) -> tuple[str, ...]:
    return _core_registry_keywords_for_workstream(
        workstream_id,
        registry_artifacts,
        feedback_events=feedback_events,
        as_of=as_of,
    )

def _targeted_registry_artifacts_for_workstream(
    *,
    workstream_id: str,
    registry_artifacts: tuple[M365RegistryArtifact, ...],
    configured_artifact_ids: set[str],
    feedback_events: tuple[Any, ...] = (),
    as_of: datetime | None = None,
) -> tuple[M365RegistryArtifact, ...]:
    targeted_artifacts: list[M365RegistryArtifact] = []
    seen_ids: set[str] = set()
    for artifact in registry_artifacts:
        if artifact.inferred_workstream != workstream_id:
            continue
        if not artifact.pm_confirmed and not _artifact_meets_auto_promotion_confidence_gate(artifact):
            continue
        if "recent_rejection" in describe_current_m365_registry_promotion_blockers(
            artifact,
            feedback_events=feedback_events,
            as_of=as_of,
        ):
            continue
        normalized_artifact_id = normalize_thread_id(artifact.series_id or artifact.thread_id)
        if normalized_artifact_id is None:
            continue
        if normalized_artifact_id in configured_artifact_ids or normalized_artifact_id in seen_ids:
            continue
        if artifact.artifact_type not in {"meeting_series", "email_thread", "teams_channel"}:
            continue
        seen_ids.add(normalized_artifact_id)
        targeted_artifacts.append(artifact)
    return tuple(targeted_artifacts)

def _build_scoped_workiq_question(
    *,
    workstream_name: str,
    base_question: str | None,
    keywords: tuple[str, ...],
    exclude_keywords: tuple[str, ...],
) -> str:
    kw_string = ", ".join(keyword for keyword in keywords if keyword.strip())
    exclude_suffix = f" Exclude: {', '.join(exclude_keywords)}." if exclude_keywords else ""
    if base_question is not None and base_question.strip():
        return f"{base_question.strip()}. Focus on {workstream_name}. Keywords: {kw_string}.{exclude_suffix}".strip()
    return f"What is the latest status on {workstream_name}? Focus on: {kw_string}.{exclude_suffix}".strip()
