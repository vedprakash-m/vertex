"""Read-only risk lifecycle observations for an explicit operator surface."""

from datetime import UTC, date, datetime
from pathlib import Path

from src.core.action_tracker import load_actions
from src.core.fact_db_root import _resolve_fact_db_root
from src.core.models_v2 import ActionStatus, LifecycleEventKind
from src.core.program_fact_store import (
    ProgramFactStore,
    is_fact_stale,
    project_action_items,
    project_risk_entries,
)
from src.core.reality_store import get_program_reality_db_path
from src.core.risk_register_engine import assess_risk_staleness, load_risk_register


def risk_advisory_lines(
    program_id: str, *, programs_root: Path, as_of: date | None = None,
) -> tuple[str, ...]:
    today = as_of or datetime.now(UTC).date()
    lines = ["RISK LIFECYCLE ADVISORY (read-only; not a published verdict)"]
    risks = {risk.id: risk for risk in load_risk_register(program_id, programs_root)}
    actions = {action.id: action for action in load_actions(program_id, programs_root, repair_corruption=False)}
    db_root = _resolve_fact_db_root(programs_root)
    db_path = get_program_reality_db_path(program_id, db_root=db_root)
    snapshot = ProgramFactStore(program_id, db_root=db_root).snapshot(read_only=True) if db_path.exists() else None
    facts = snapshot.facts if snapshot else ()
    risk_facts = {str(fact.payload.get("id") or ""): fact for fact in facts if fact.fact_type == "risk.entry"}
    if snapshot is not None:
        for risk in project_risk_entries(snapshot):
            risks.setdefault(risk.id, risk)
        for action in project_action_items(snapshot):
            actions.setdefault(action.id, action)
    for risk in risks.values():
        events = sorted((fact for fact in facts if fact.fact_type == "risk.lifecycle" and fact.payload.get("object_id") == risk.id),
                        key=lambda fact: (str(fact.payload["occurred_at"]), fact.fact_id))
        next_reviews = [event.payload["next_review_at"] for event in events if event.payload.get("next_review_at") is not None]
        effectiveness = [event.payload.get("effective") for event in events
                         if event.payload.get("event_kind") == LifecycleEventKind.MITIGATION_EFFECTIVENESS.value]
        linked = dict.fromkeys((*risk.linked_action_ids, *(action.id for action in actions.values() if action.linked_risk_id == risk.id)))
        missing = [action_id for action_id in linked if action_id not in actions]
        overdue = [
            action_id for action_id in linked if (linked_action := actions.get(action_id)) is not None
            and linked_action.due_date is not None and linked_action.due_date < today
            and linked_action.status not in {ActionStatus.DONE, ActionStatus.CANCELLED}
        ]
        effect = (
            (("effective" if effectiveness[-1] else "ineffective") if effectiveness[-1] is not None else "unknown")
            if effectiveness else risk.effectiveness or "unknown"
        )
        review = "stale" if assess_risk_staleness(risk, today) else "current"
        if risk.last_reviewed_date is None:
            review = "stale" if assess_risk_staleness(risk, today) else "unknown"
        fact = risk_facts.get(risk.id)
        provenance = tuple(dict.fromkeys((
            *risk.source_signal_ids, *(fact.source_signal_ids if fact else ()),
        )))
        if fact is not None:
            lineage = fact.build_lineage()
            provenance = tuple(dict.fromkeys((
                *provenance, *[value for value in (
                    lineage.source_document_key, lineage.source_hash, lineage.evidence_ref, lineage.domain_event_id,
                ) if value],
            )))
        conflicts = tuple(conflict.fact_id for conflict in facts if conflict.fact_type == "fact.conflict"
                          and not conflict.payload.get("resolved", False) and fact is not None
                          and (conflict.payload.get("target_natural_key") == fact.natural_key
                               or any(ref in fact.entity_refs for ref in conflict.entity_refs)))
        disputed = bool(fact and any(conflict.fact_type == "fact.conflict" and not conflict.payload.get("resolved", False)
                                     and conflict.payload.get("target_natural_key") == fact.natural_key for conflict in facts))
        unknowns = []
        if not linked or missing:
            unknowns.append("mitigation links")
        if effect == "unknown":
            unknowns.append("effectiveness")
        if not next_reviews:
            unknowns.append("next review")
        if not provenance:
            unknowns.append("provenance")
        if fact and any(signal.fact_type == "signal.observation" and signal.fact_id in fact.source_signal_ids
                        and signal.review_state.value not in ("accepted", "rejected") for signal in facts):
            unknowns.append("provisional inputs")
        lines.append(
            f"{risk.id} | mitigation={risk.mitigation_plan or 'unknown'} | "
            f"links={','.join(linked) or 'none'} | missing link={','.join(missing) or 'none'} | "
            f"overdue={','.join(overdue) or 'none'} | effectiveness={effect} | "
            f"review={review} (30-day rule) | next_review={next_reviews[-1] if next_reviews else 'unknown'} | "
            f"provenance={','.join(provenance) or 'unknown'} | disputed={disputed} | "
            f"conflicts={','.join(conflicts) or 'none'} | fact_stale={is_fact_stale(fact, datetime.now(UTC)) if fact else False} | "
            f"unknowns={','.join(unknowns) or 'none'}"
        )
    return tuple(lines)
