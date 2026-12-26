from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any, Callable

from src.core.edition_resolver import resolve_edition
from src.core.forecast_engine import ETAForecast
from src.core.config_loader import ReportBundle
from src.core.attribution_engine import build_query_citation
from src.core.jinja_filters import build_anchor, format_date, risk_label, strip_internal_action_tag
from src.core.knowledge_store import load_program_knowledge
from src.core.models import DeltaSet, DimensionRisk, EditionType, EvidencePacket, ReviewState, RiskLevel, ScorecardDelta, ScorecardEvidencePacket, WorkItem
from src.core.models_v2 import ActionItem, ActionStatus, PersonDirectory
from src.core.overrides_store import OverridesDocument
from src.core.quality_gates.current_state import load_current_actions
from src.core.view_models import ScorecardData, Top3Item, WorkstreamData
from src.core.workspace_paths import PROGRAMS_ROOT


class _DetailSection(tuple):
    workstream_id: str | None
    program_id: str | None
    ownership: dict[tuple[str, str], tuple[str, tuple[int, ...]]]

    def __new__(cls, values: tuple, *, workstream_id: str | None, program_id: str | None,
                ownership: dict[tuple[str, str], tuple[str, tuple[int, ...]]] | None = None) -> _DetailSection:
        instance = super().__new__(cls, values)
        instance.workstream_id = workstream_id
        instance.program_id = program_id
        instance.ownership = ownership or {}
        return instance


def _configured_workstream_ids(
    bundle: ReportBundle, slice_contracts: dict[tuple[str, str], Any], *, programs_root: Path = PROGRAMS_ROOT,
) -> dict[tuple[str, str], str]:
    ids: dict[tuple[str, str], str] = {}
    for (scorecard_name, dimension_name), contract in slice_contracts.items():
        workstream_id = getattr(contract, "workstream_id", None)
        if not workstream_id and getattr(contract, "section", None) == getattr(contract, "workstream", None):
            workstream_id = getattr(contract, "workstream", None)
        if isinstance(workstream_id, str) and workstream_id.strip():
            ids[(scorecard_name, dimension_name)] = workstream_id
    edition_name = getattr(getattr(bundle, "config", None), "edition", None)
    edition_name = getattr(edition_name, "name", None)
    if edition_name:
        resolved = resolve_edition(edition_name, programs_root=programs_root)
        if resolved is not None:
            for scorecard in resolved.scorecards:
                for dimension in scorecard.dimensions:
                    ids[(scorecard.name, dimension.name)] = dimension.workstream_id
    return ids


def _detail_section_id(scorecard_name: str, dimension_name: str) -> str:
    return build_anchor(f"{scorecard_name}-{dimension_name}")


def _is_presented_scorecard_dimension(dimension: Any) -> bool:
    # Linked dimensions should still appear in scorecards so layout and
    # executive visuals stay consistent with vetted scorecard definitions.
    return True


def _hidden_detail_dimensions(overrides_document: OverridesDocument) -> set[tuple[str, str]]:
    return {
        (scorecard.name, dimension.name)
        for scorecard in overrides_document.scorecards
        for dimension in scorecard.dimensions
        if dimension.hide_details
    }


def _slice_contract_map(bundle: ReportBundle) -> dict[tuple[str, str], Any]:
    return {
        (contract.scorecard_name, contract.title): contract
        for contract in (bundle.slice_contracts or ())
    }


def _focused_delta_item_ids(deltas: DeltaSet | None) -> set[int]:
    if deltas is None:
        return set()
    return {
        delta.work_item_id
        for delta_group in (deltas.new_items, deltas.closed_items, deltas.risk_changes, deltas.eta_changes)
        for delta in delta_group
    }


def _visible_detail_section_ids(
    bundle: ReportBundle,
    overrides_document: OverridesDocument,
    *,
    edition_type: EditionType | str | None = None,
    items: tuple[WorkItem, ...] = (),
    scorecards: tuple[ScorecardData, ...] = (),
    scorecard_packets: dict[str, dict[str, ScorecardEvidencePacket]] | None = None,
    deltas: DeltaSet | None = None,
    scorecard_deltas: tuple[ScorecardDelta, ...] = (),
    top_items: tuple[Top3Item, ...] = (),
    assign_dimension_items: Callable[..., Any],
    ado_query_base_url: str,
    slice_contracts: dict[tuple[str, str], Any],
) -> set[str]:
    hidden_dimensions = _hidden_detail_dimensions(overrides_document)
    base_visible_ids = {
        _detail_section_id(scorecard.name, dimension.name)
        for scorecard in bundle.config.scorecards
        for dimension in scorecard.dimensions
        if _is_presented_scorecard_dimension(dimension)
        if (scorecard.name, dimension.name) not in hidden_dimensions
    }
    base_visible_ids -= set(overrides_document.removed_sections)
    if edition_type is None:
        resolved_edition_type = EditionType.DETAILED
    elif isinstance(edition_type, EditionType):
        resolved_edition_type = edition_type
    else:
        resolved_edition_type = EditionType.from_string(str(edition_type))
    if resolved_edition_type != EditionType.FOCUSED:
        return base_visible_ids

    forced_section_ids = {section_id for section_id in overrides_document.focused_include if section_id in base_visible_ids}
    if not scorecards:
        return forced_section_ids

    changed_item_ids = _focused_delta_item_ids(deltas)
    changed_dimensions = {delta.dimension for delta in scorecard_deltas}
    top_item_anchors = {item.anchor for item in top_items}
    packet_maps = scorecard_packets or {}
    visible_section_ids = set(forced_section_ids)

    for scorecard in bundle.config.scorecards:
        scorecard_anchor = build_anchor(scorecard.name)
        packet_map = packet_maps.get(scorecard.name, {})
        for dimension in scorecard.dimensions:
            section_id = _detail_section_id(scorecard.name, dimension.name)
            if section_id not in base_visible_ids or section_id in visible_section_ids:
                continue
            if section_id in top_item_anchors or scorecard_anchor in top_item_anchors:
                visible_section_ids.add(section_id)
                continue
            if dimension.name in changed_dimensions:
                visible_section_ids.add(section_id)
                continue
            matching_items = assign_dimension_items(
                items,
                dimension,
                slice_contract=slice_contracts.get((scorecard.name, dimension.name)),
                ado_query_base_url=ado_query_base_url,
            ).items
            if any(item.id in changed_item_ids for item in matching_items):
                visible_section_ids.add(section_id)
                continue
            packet = packet_map.get(dimension.name)
            if packet is not None and any(item_id in changed_item_ids for item_id in packet.item_ids):
                visible_section_ids.add(section_id)

    return visible_section_ids


def _iter_detail_sections(
    *,
    bundle: ReportBundle,
    items: tuple[WorkItem, ...],
    scorecards: tuple[ScorecardData, ...],
    scorecard_packets: dict[str, dict[str, ScorecardEvidencePacket]],
    overrides_document: OverridesDocument,
    assign_dimension_items: Callable[..., Any],
    ado_query_base_url: str,
    slice_contracts: dict[tuple[str, str], Any],
    dimension_sort_rank: Callable[[DimensionRisk], int],
    programs_root: Path = PROGRAMS_ROOT,
    include_hidden: bool = False,
) -> tuple[tuple[str, str, DimensionRisk, ScorecardEvidencePacket, tuple[WorkItem, ...]], ...]:
    dimension_lookup = {
        (scorecard.scorecard_name, dimension.name): dimension
        for scorecard in scorecards
        for dimension in scorecard.dimensions
    }
    workstream_ids = _configured_workstream_ids(bundle, slice_contracts, programs_root=programs_root)
    program_id = getattr(bundle, "program_id", None) or getattr(getattr(bundle, "program", None), "id", None)
    ownership = {}
    for scorecard in bundle.config.scorecards:
        for dimension in scorecard.dimensions:
            key = (scorecard.name, dimension.name)
            if key not in workstream_ids:
                continue
            packet = scorecard_packets.get(scorecard.name, {}).get(dimension.name)
            item_ids = set(getattr(packet, "item_ids", ()))
            if packet is None and items and (getattr(dimension, "ado_filter", None) is not None or key in slice_contracts):
                item_ids.update(item.id for item in assign_dimension_items(
                    items, dimension, slice_contract=slice_contracts.get(key), ado_query_base_url=ado_query_base_url,
                ).items)
            ownership[key] = (workstream_ids[key], tuple(sorted(item_ids)))
    hidden_dimensions = _hidden_detail_dimensions(overrides_document)
    sections: list[tuple[str, str, DimensionRisk, ScorecardEvidencePacket, tuple[WorkItem, ...]]] = []
    for scorecard in bundle.config.scorecards:
        packet_map = scorecard_packets.get(scorecard.name, {})
        for dimension in scorecard.dimensions:
            if not _is_presented_scorecard_dimension(dimension):
                continue
            if not include_hidden and (scorecard.name, dimension.name) in hidden_dimensions:
                continue
            section_id = _detail_section_id(scorecard.name, dimension.name)
            if section_id in overrides_document.removed_sections:
                continue
            model = dimension_lookup.get((scorecard.name, dimension.name))
            packet = packet_map.get(dimension.name)
            if model is None or packet is None:
                continue
            if bundle.config.scorecard_sort != "fixed" and model.risk == RiskLevel.DONE:
                continue
            matching_items = assign_dimension_items(
                items,
                dimension,
                slice_contract=slice_contracts.get((scorecard.name, dimension.name)),
                ado_query_base_url=ado_query_base_url,
            ).items
            sections.append(
                _DetailSection((
                    scorecard.name,
                    section_id,
                    model,
                    packet,
                    matching_items,
                ), workstream_id=workstream_ids.get((scorecard.name, dimension.name)), program_id=program_id,
                    ownership=ownership)
            )
    if bundle.config.scorecard_sort != "fixed":
        sections.sort(key=lambda entry: -dimension_sort_rank(entry[2]))
    return tuple(sections)


def _build_workstream_templates(
    issue_number: int,
    bundle: ReportBundle,
    items: tuple[WorkItem, ...],
    scorecards: tuple[ScorecardData, ...],
    scorecard_packets: dict[str, dict[str, ScorecardEvidencePacket]],
    overrides_document: OverridesDocument,
    *,
    assign_dimension_items: Callable[..., Any],
    ado_query_base_url: str,
    slice_contracts: dict[tuple[str, str], Any],
    dimension_sort_rank: Callable[[DimensionRisk], int],
) -> dict[str, str]:
    templates: dict[str, str] = {}
    for scorecard_name, section_id, model, packet, _ in _iter_detail_sections(
        bundle=bundle,
        items=items,
        scorecards=scorecards,
        scorecard_packets=scorecard_packets,
        overrides_document=overrides_document,
        assign_dimension_items=assign_dimension_items,
        ado_query_base_url=ado_query_base_url,
        slice_contracts=slice_contracts,
        dimension_sort_rank=dimension_sort_rank,
    ):
        templates[f"ws_{section_id}.md"] = "\n".join(
            [
                f"<!-- vertex:scaffold Issue {issue_number} — {model.display_name or model.name} -->",
                f"<!-- vertex:scaffold Scorecard: {scorecard_name} -->",
                f"<!-- vertex:scaffold Current call: {risk_label(model.risk)}. {model.summary} -->",
                f"<!-- vertex:scaffold Evidence: {packet.total_items} items ({packet.items_by_risk.get('high', 0)} High, {packet.items_by_risk.get('medium', 0)} Medium, {packet.items_by_risk.get('low', 0)} Low, {packet.items_by_risk.get('done', 0)} Done), {packet.stale_count} stale -->",
                "<!-- vertex:scaffold Editorial: Lead with delta. Max 3 sentences, 60 words. -->",
                "",
                "[Your narrative here]",
                "",
            ]
        )
    return templates


def _normalize_workstream_blurb(text: str) -> str:
    normalized = re.sub(r"^\s*Objective:\s*", "", text, count=1, flags=re.IGNORECASE).strip()
    if normalized and normalized[0].islower():
        normalized = normalized[0].upper() + normalized[1:]
    return normalized


def _resolve_workstream_blurb(
    *,
    section_id: str,
    workstream_blurbs: dict[str, str],
    model: DimensionRisk,
    packet: ScorecardEvidencePacket,
) -> str:
    if section_id not in workstream_blurbs:
        return _normalize_workstream_blurb(getattr(model, "summary", ""))
    explicit_blurb = workstream_blurbs.get(section_id, "").strip()
    if explicit_blurb:
        return _normalize_workstream_blurb(explicit_blurb)
    if model.risk in {RiskLevel.LOW, RiskLevel.DONE}:
        return f"{getattr(packet, 'total_items', 0)} items at {risk_label(model.risk)} - see ADO for current status."
    return ""


def _owner_display_name(alias: str | None, people: tuple[PersonDirectory, ...]) -> str:
    if alias is None or not alias.strip():
        return "Unknown"
    key = alias.strip().casefold()
    for person in people:
        if person.alias.strip().casefold() == key and person.display_name and person.display_name.strip():
            return person.display_name
    return alias


def _build_detail_workstream_data(
    *,
    issue_number: int,
    detail_sections: tuple[tuple[str, str, DimensionRisk, ScorecardEvidencePacket, tuple[WorkItem, ...]], ...],
    workstream_blurbs: dict[str, str],
    dependency_cascades: tuple[Any, ...],
    review_lookup: dict[str, ReviewState],
    evidence_by_item: dict[int, EvidencePacket],
    build_workstream_citations: Callable[[tuple[WorkItem, ...], dict[int, EvidencePacket]], tuple[Any, ...]],
    workstream_significant_findings: Callable[[tuple[WorkItem, ...]], tuple[str, ...]],
    cascade_messages_for_section: Callable[[str, str, tuple[Any, ...]], tuple[str, ...]],
    continuity_packet_eta_label: Callable[[ScorecardEvidencePacket, str], str | None],
    eta_forecasts: dict[int, ETAForecast],
    source_footnotes: dict[str, str] | None = None,
    overrides_document: OverridesDocument | None = None,
    actions: tuple[ActionItem, ...] | None = None,
    workstream_ids: dict[tuple[str, str], str] | None = None,
    programs_root: Path = PROGRAMS_ROOT,
    ownership: dict[tuple[str, str], tuple[str, tuple[int, ...]]] | None = None,
    issue_day: date | None = None,
) -> tuple[WorkstreamData, ...]:
    workstreams: list[WorkstreamData] = []
    source_footnotes = source_footnotes or {}
    workstream_ids = workstream_ids or {}
    ownership = dict(ownership or {})
    for section in detail_sections:
        ownership.update(getattr(section, "ownership", {}))
    if actions is None:
        program_ids = {getattr(section, "program_id", None) for section in detail_sections}
        actions = tuple(
            action
            for program_id in program_ids
            if isinstance(program_id, str) and (programs_root / program_id).is_dir() and any(
                getattr(section, "workstream_id", None) for section in detail_sections
            )
            for action in load_current_actions(program_id, programs_root=programs_root)
        )
    program_id = next((getattr(section, "program_id", None) for section in detail_sections
                       if getattr(section, "program_id", None)), None)
    if program_id is None:
        program_id = next((action.program_id for action in actions if action.program_id), None)
    people = load_program_knowledge(program_id, programs_root=programs_root).people_directory if program_id else ()
    for section in detail_sections:
        scorecard_name, section_id, model, packet, workstream_items = section
        workstream_id = workstream_ids.get((scorecard_name, model.name)) or getattr(section, "workstream_id", None)
        citations = build_workstream_citations(workstream_items, evidence_by_item)
        ado_query_url = getattr(packet, "ado_query_url", None) or None
        if not citations and ado_query_url:
            citations = (
                build_query_citation(
                    title=getattr(model, "display_name", None) or model.name,
                    ado_url=ado_query_url,
                ),
            )
        next_step, note = _next_step_and_note(
            _next_step_for_dimension(workstream_id, packet, detail_sections, actions, workstream_ids, model.risk, ownership, people),
            next((dimension.note for scorecard in (overrides_document.scorecards if overrides_document else ())
                  for dimension in scorecard.dimensions if scorecard.name == scorecard_name and dimension.name == model.name),
                 getattr(model, "note", None)),
        )
        workstreams.append(
            WorkstreamData(
                section_id=section_id,
                title=(getattr(model, "display_name", None) or model.name).rstrip("*").strip(),
                blurb=_resolve_workstream_blurb(
                    section_id=section_id,
                    workstream_blurbs=workstream_blurbs,
                    model=model,
                    packet=packet,
                ),
                significant_findings=workstream_significant_findings(workstream_items),
                dependency_cascades=cascade_messages_for_section(scorecard_name, model.name, dependency_cascades),
                items=workstream_items,
                citations=citations,
                review_state=review_lookup.get(f"ws:{section_id}", ReviewState.PENDING),
                scorecard_name=scorecard_name,
                risk=model.risk,
                prior_risk=getattr(packet, "prior_confirmed_risk", None),
                derived_risk=getattr(model, "derived_risk", RiskLevel.UNKNOWN),
                override_risk=getattr(model, "override_risk", None),
                eta_label=_append_eta_forecast_annotation(
                    continuity_packet_eta_label(packet, "%m/%d"),
                    eta_forecasts.get(workstream_items[0].id) if workstream_items else None,
                    issue_day=issue_day,
                ),
                summary=getattr(model, "summary", ""),
                ado_query_url=ado_query_url,
                total_items=getattr(packet, "total_items", 0),
                blocked_count=getattr(packet, "blocked_count", 0),
                overdue_count=getattr(packet, "overdue_count", 0),
                unowned_count=getattr(packet, "unowned_count", 0),
                edit_path=f"narratives/issue_{issue_number:03d}/ws_{section_id}.md",
                edit_line=1,
                narrative_empty=section_id in workstream_blurbs and not workstream_blurbs.get(section_id, "").strip(),
                note=note,
                source_footnote=source_footnotes.get(section_id),
                workstream_id=workstream_id,
                next_step=next_step,
            )
        )
    return tuple(workstreams)


def _next_step_for_dimension(
    workstream_id: str | None,
    packet: ScorecardEvidencePacket,
    sections: tuple,
    actions: tuple[ActionItem, ...],
    workstream_ids: dict[tuple[str, str], str],
    risk: RiskLevel,
    ownership: dict[tuple[str, str], tuple[str, tuple[int, ...]]] | None = None,
    people: tuple[PersonDirectory, ...] = (),
) -> str | None:
    if risk != RiskLevel.HIGH:
        return None
    if workstream_id is None:
        return "Unknown"
    candidates = []
    ownership = ownership or {}
    for section in sections:
        section_id = workstream_ids.get((section[0], section[2].name)) or getattr(section, "workstream_id", None)
        if section_id == workstream_id:
            candidates.append(((section[0], section[2].name), getattr(section[3], "item_ids", ()), section[3] is packet))
    for key, (section_id, item_ids) in ownership.items():
        if section_id == workstream_id and all(candidate[0] != key for candidate in candidates):
            candidates.append((key, item_ids, False))
    selected = []
    for action in actions:
        if action.workstream_id != workstream_id or action.status not in {ActionStatus.OPEN, ActionStatus.IN_PROGRESS} or not action.text.strip():
            continue
        if len(candidates) > 1:
            matching = [
                candidate for candidate in candidates
                if set(action.linked_work_item_ids) & set(candidate[1])
            ]
            if len(matching) != 1 or not matching[0][2]:
                continue
        selected.append(action)
    if not selected:
        return "Unknown"
    action = min(selected, key=lambda entry: (entry.due_date is None, entry.due_date or date.max, entry.id))
    return f"{strip_internal_action_tag(action.text.strip())} (owner: {_owner_display_name(action.owner_alias, people)}; due: {format_date(action.due_date) if action.due_date is not None else 'Unknown'})"


def _next_step_and_note(next_step: str | None, note: str | None) -> tuple[str | None, str | None]:
    if next_step == "Unknown" and note is not None:
        match = re.match(r"^\s*Next step:\s*(\S.*)$", note, flags=re.IGNORECASE)
        if match is not None:
            return match.group(1).strip(), None
    return next_step, note


def _append_eta_forecast_annotation(
    base_label: str | None, forecast: ETAForecast | None, *, issue_day: date | None = None,
) -> str | None:
    if forecast is None or forecast.display_annotation is None:
        return base_label
    percentiles = (forecast.p50_date, forecast.p80_date, forecast.p95_date)
    if issue_day is not None and all(value is not None and value < issue_day for value in percentiles):
        return base_label
    if base_label is None:
        return forecast.display_annotation
    return f"{base_label} ({forecast.display_annotation})"
