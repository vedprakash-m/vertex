"""ADF-W2.4/W2.5 (specs/arch-data-fix.md Section 8.14.1/8.14.2): the fact
lineage coverage denominator.

This module measures whether accepted program facts carry traceable
provenance -- it does not (yet) retrofit lineage population into every
fact-acceptance call site. Section 8.14.1 requires *new* material facts to
be lineage-full; Section 8.14.2 requires the *existing* population to be
split into fully lineaged / explicitly waived / unlineaged defect. Building
that visibility is a prerequisite for closing the gap it measures, and is
this module's whole job.

A fact revision counts as "lineaged" if it carries ANY real provenance:
either the newer 12-field envelope (``domain_event_id``/``candidate_id``/
``source_document_key``/``evidence_ref``/``source_hash`` -- populated today
mainly by the REV/EML pipeline) or the broader, older
``source_signal_ids`` link back to the signal(s) that produced it (the
common case for ADO/Kusto-sourced facts via ``signal_promotion.py``). It
deliberately does NOT re-resolve every signal id to verify its own
``raw_ref`` is non-empty -- that would require a second full read of the
program's signal store on every coverage computation; a fact that names at
least one signal id already has a traceable path an operator can follow.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
import re
from typing import Literal

from src.core.edition_resolver import PROGRAMS_ROOT
from src.core.fact_lineage_waiver_store import FactLineageWaiver, load_fact_lineage_waivers
from src.core.program_fact_store import ProgramFactRevision, load_program_facts

LineageState = Literal["lineaged", "waived", "defect"]
_SOURCE_REFERENCE_PATTERN = re.compile(
    r"^(?:SRC-|ADO[:#]|M365[:#]|MEET[:#]|MAIL[:#]|TRANSCRIPT[:#]|VAULT[:#])",
    re.IGNORECASE,
)
_SOURCE_NOTE_PATTERN = re.compile(r"\bSource:\s*([^.;\s]+)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class LineageCoverageReport:
    program_id: str
    total_count: int
    lineaged_count: int
    waived_count: int
    defect_count: int
    #: Bounded sample for operator triage, not a complete list.
    sample_defect_natural_keys: tuple[str, ...]
    computed_at: datetime

    @property
    def coverage_ratio(self) -> float | None:
        """Section 8.14.2: "the lineage denominator distinguishes" all
        three states -- the ratio is lineaged over the FULL denominator
        (lineaged + waived + defect), matching "only fully lineaged facts
        satisfy ADF-OM2" (a waiver is an accepted gap, not a pass)."""
        if self.total_count == 0:
            return None
        return self.lineaged_count / self.total_count


def has_fact_provenance(revision: ProgramFactRevision) -> bool:
    if revision.source_signal_ids:
        return True
    if any(
        value is not None
        for value in (
            revision.domain_event_id,
            revision.candidate_id,
            revision.source_document_key,
            revision.evidence_ref,
            revision.source_hash,
        )
    ):
        return True

    source_signal_id = revision.payload.get("source_signal_id")
    if isinstance(source_signal_id, str) and source_signal_id.strip():
        return True
    payload_signal_ids = revision.payload.get("source_signal_ids")
    if isinstance(payload_signal_ids, (list, tuple)) and any(
        isinstance(value, str) and value.strip() for value in payload_signal_ids
    ):
        return True

    refs = list(revision.entity_refs)
    payload_refs = revision.payload.get("entity_refs")
    if isinstance(payload_refs, (list, tuple)):
        refs.extend(str(value) for value in payload_refs)
    elif isinstance(payload_refs, str):
        refs.append(payload_refs)
    if any(_SOURCE_REFERENCE_PATTERN.match(ref.strip()) for ref in refs if isinstance(ref, str)):
        return True

    notes = revision.payload.get("notes")
    if isinstance(notes, str):
        return any(
            _SOURCE_REFERENCE_PATTERN.match(match.group(1))
            for match in _SOURCE_NOTE_PATTERN.finditer(notes)
        )
    return False


def classify_fact_lineage(
    revision: ProgramFactRevision,
    *,
    waivers_by_natural_key: dict[str, FactLineageWaiver],
    as_of: date,
) -> LineageState:
    if has_fact_provenance(revision):
        return "lineaged"
    waiver = waivers_by_natural_key.get(revision.natural_key)
    if waiver is not None and waiver.is_active(as_of=as_of):
        return "waived"
    return "defect"


def compute_lineage_coverage(
    program_id: str,
    *,
    programs_root: Path = PROGRAMS_ROOT,
    archive_root: Path | None = None,
    now: datetime | None = None,
) -> LineageCoverageReport:
    resolved_now = now or datetime.now(timezone.utc)
    resolved_archive_root = archive_root if archive_root is not None else programs_root.parent / "archive"
    snapshot = load_program_facts(program_id, programs_root=programs_root, archive_root=resolved_archive_root)
    waivers = load_fact_lineage_waivers(program_id, programs_root=programs_root)
    waivers_by_key = {waiver.natural_key: waiver for waiver in waivers}

    states = {
        fact.revision_id: classify_fact_lineage(
            fact,
            waivers_by_natural_key=waivers_by_key,
            as_of=resolved_now.date(),
        )
        for fact in snapshot.facts
    }
    parent_states: dict[tuple[str, str], LineageState] = {}
    parent_fact_types = {
        "assumption.entry": "assumption",
        "decision.entry": "decision",
        "milestone.entry": "milestone",
        "risk.entry": "risk",
        "workstream.entry": "workstream",
    }
    for fact in snapshot.facts:
        entity_type = parent_fact_types.get(fact.fact_type)
        entity_id = fact.payload.get("id")
        if entity_type is not None and isinstance(entity_id, str) and entity_id.strip():
            parent_states[(entity_type, entity_id)] = states[fact.revision_id]

    lineaged_count = 0
    waived_count = 0
    defect_keys: list[str] = []
    for fact in snapshot.facts:
        state = states[fact.revision_id]
        if state == "defect" and fact.fact_type.startswith("plane1."):
            entity_type = fact.payload.get("entity_type")
            entity_id = fact.payload.get("entity_id")
            if isinstance(entity_type, str) and isinstance(entity_id, str):
                state = parent_states.get((entity_type.strip(), entity_id.strip()), state)
        if state == "lineaged":
            lineaged_count += 1
        elif state == "waived":
            waived_count += 1
        else:
            defect_keys.append(fact.natural_key)

    return LineageCoverageReport(
        program_id=program_id,
        total_count=len(snapshot.facts),
        lineaged_count=lineaged_count,
        waived_count=waived_count,
        defect_count=len(defect_keys),
        sample_defect_natural_keys=tuple(sorted(defect_keys)[:10]),
        computed_at=resolved_now,
    )


__all__ = [
    "LineageCoverageReport",
    "LineageState",
    "classify_fact_lineage",
    "compute_lineage_coverage",
    "has_fact_provenance",
]
