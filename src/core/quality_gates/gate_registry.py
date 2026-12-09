"""Central QG-ID reservation registry (arch-fix.md Phase 0, §0.4).

Gate IDs (``QG-1``, ``QG-27``, ...) have historically been scattered as
string literals across ``src/core/quality_gates/*.py`` with no single
source of truth — which is exactly how the QG-27/WS-5b collision happened
(``ai_budget.py`` originally claimed QG-27 before it was renamed to
QG-WS5B; see that module's docstring). This module gives future gate
authors one place to check *before* claiming a number, and reserves
QG-29 for arch-fix.md's AF-3 fail-closed AI audit gate so nothing else
claims it before AF-3 lands (Phase 2b).

This module only tracks IDs; it does not evaluate gates.

ADF-W0.9 extends the registry with the full ``specs/arch-data-fix.md``
Section 12.1 policy matrix (QG-29, redefined as the AI Release Audit gate
that supersedes the arch-fix AF-3 reservation above, plus new QG-30..QG-40).
``QG_POLICY_MATRIX`` is the single source of truth for those columns; the
governance policy doc (``governance/decisions/adf-gate-policy.md``) and
``RESERVED_GATE_IDS`` below are both derived from it so they cannot drift
apart.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_QUALITY_GATES_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True, slots=True)
class GatePolicy:
    """One row of the arch-data-fix Section 12.1 quality-gate policy matrix."""

    id: str
    name: str
    enforcement_point: str
    enforce_behavior: str
    forceable: str
    activates: str
    delegates_to: str | None = None
    #: True once a real (non-delegating) evaluator module exists for this
    #: gate -- excludes it from RESERVED_GATE_IDS the same way delegates_to
    #: does, without conflating "delegates elsewhere" with "implemented here".
    implemented: bool = False


@dataclass(frozen=True, slots=True)
class GateReference:
    """One runtime or contract-only gate used to generate the spec registry."""

    id: str
    check: str
    forceable: bool
    test_anchor: str


RUNTIME_GATE_REFERENCES: tuple[GateReference, ...] = (
    GateReference("QG-1", "Freshness report contains no blocking items", True, "QG-1"),
    GateReference("QG-DM-1", "Hash-chain integrity", False, "QG-DM-1"),
    GateReference("QG-DM-4", "Hardlock immutability", False, "QG-DM-4"),
    GateReference("QG-DM-5", "Gap-detection SLA advisory", True, "QG-DM-5"),
    GateReference("QG-DM-6", "Candidate-triage latency advisory", True, "QG-DM-6"),
    GateReference("QG-DM-7", "Unresolved-conflict budget advisory", True, "QG-DM-7"),
    GateReference("QG-DM-13", "Claim freshness advisory", True, "QG-DM-13"),
    GateReference("QG-DM-10", "Projection freshness advisory", True, "QG-DM-10"),
    GateReference("QG-9", "No overdue target dates", True, "QG-9"),
    GateReference("QG-10", "Material ADO changes have narrative coverage", True, "QG-10"),
    GateReference("QG-11", "No ADO-state versus prior-claim contradictions", False, "QG-11"),
    GateReference("QG-17", "Contradiction packets have narrative acknowledgment", True, "QG-17"),
    GateReference("QG-12", "Chronic High dimensions have escalation coverage", True, "QG-12"),
    GateReference("QG-13", "Active High items have signal or narrative coverage", False, "QG-13"),
    GateReference("QG-14", "High dimensions have next-best-action coverage", True, "QG-14"),
    GateReference("QG-15", "Open actions have owner and due date", True, "QG-15"),
    GateReference("QG-16", "Risk-linked milestones have recent trajectory evidence", True, "QG-16"),
    GateReference("QG-19", "Dependency cascades have explicit resolution plans", True, "QG-19"),
    GateReference("QG-4", "Ban-list violations are absent", False, "QG-4"),
    GateReference("QG-5", "Verbosity violations are absent", False, "QG-5"),
    GateReference("QG-6", "Manifest exists and matches the expected snapshot hash", False, "QG-6"),
    GateReference("QG-8", "No dimension risk is Unknown / Needs Input", False, "QG-8"),
    GateReference("QG-2", "Hygiene warnings are absent", True, "QG-2"),
    GateReference("QG-3", "Review status is fully approved", True, "QG-3"),
    GateReference("QG-7", "Archive index is consistent", True, "QG-7"),
    GateReference("QG-18", "Rendered email remains Outlook-safe", True, "QG-18"),
    GateReference("CG-01", "Continuity health banner is absent above scorecards", False, "CG-01"),
    GateReference("CG-02", "Continuity decision strip is not standalone", False, "CG-02"),
    GateReference("CG-03", "Continuity What Changed feed is absent from published output", False, "CG-03"),
    GateReference("CG-04", "Continuity navigation uses the approved jump structure", False, "CG-04"),
    GateReference("CG-05", "Continuity scorecard and section order is preserved", False, "CG-05"),
    GateReference("CG-06", "Continuity cadence note precedes scorecards", False, "CG-06"),
    GateReference("CG-07", "Continuity output has no visible tool attribution", False, "CG-07"),
    GateReference("CG-08", "Continuity snapshot ribbon is absent", False, "CG-08"),
    GateReference("CG-09", "Continuity issue number appears only in the title line", False, "CG-09"),
    GateReference("QG-B1", "Trusted section roster continuity", True, "QG-B1"),
    GateReference("QG-B2", "Trusted scorecard composition continuity", True, "QG-B2"),
    GateReference("QG-B3", "Seeded narratives changed or received section approval", True, "QG-B3"),
    GateReference("QG-CE1", "Claim-extraction calibration", True, "QG-CE1"),
    GateReference("RELO-QG-05", "Claim evidence is release-blocking", False, "RELO-QG-05"),
    GateReference("QG-P", "Persona signal compliance", False, "QG-P"),
    GateReference("QG-CI-01", "Milestone WI IDs are not stub placeholders", True, "QG-CI-01"),
    GateReference("QG-CI-02", "Scorecard OData filters are valid", True, "QG-CI-02"),
    GateReference("QG-20", "Chart cache freshness", True, "QG-20"),
    GateReference("QG-21", "Decoded chart PNG size is at most 100 KiB", False, "QG-21"),
    GateReference("QG-22", "Blocking chart freshness", False, "QG-22"),
    GateReference("QG-23", "Executive summary evidence similarity", True, "QG-23"),
    GateReference("QG-24", "Metric injection and ADO field hygiene", True, "QG-24"),
    GateReference("QG-25", "Email signal yield circuit breaker", True, "QG-25"),
    GateReference("QG-SG-01", "Source health", True, "QG-SG-01"),
    GateReference("QG-SG-09", "High-confidence contradiction blocks", False, "QG-SG-09"),
    GateReference("QG-SG-20", "State-drift warning blocks", False, "QG-SG-20"),
    GateReference("QG-26", "External-dependency state", True, "QG-26"),
    GateReference("QG-WS5B", "AI per-run budget", True, "QG-WS5B"),
    GateReference("QG-28", "KPI degraded-query advisory", True, "QG-28"),
    GateReference("QG-WIQ-1", "Pending WorkIQ signal blocks confirmation", False, "QG-WIQ-1"),
    GateReference("QG-WIQ-2", "WorkIQ evidence presence advisory", True, "QG-WIQ-2"),
    GateReference("QG-WIQ-3", "Per-source WorkIQ freshness advisory", True, "QG-WIQ-3"),
    GateReference("QG-WIQ-4", "WorkIQ run-cost information", False, "QG-WIQ-4"),
    GateReference("QG-WIQ-5", "Transcript identifier doctor warning", False, "QG-WIQ-5"),
    GateReference("QG-WIQ-6", "M365 signal-recency doctor warning", False, "QG-WIQ-6"),
    GateReference("QG-WIQ-7", "Blurb provenance", True, "QG-WIQ-7"),
    GateReference("QG-WIQ-8", "Transcript-extraction doctor warning", False, "QG-WIQ-8"),
    GateReference("QG-WIQ-9", "workiq_latest divergence doctor warning", False, "QG-WIQ-9"),
)

CONTRACT_ONLY_GATE_REFERENCES: tuple[GateReference, ...] = (
    GateReference("QG-DM-2", "CI-only data-model contract 2", False, "QG-DM-2"),
    GateReference("QG-DM-3", "CI-only data-model contract 3", False, "QG-DM-3"),
    GateReference("QG-DM-8", "CI-only data-model contract 8", False, "QG-DM-8"),
    GateReference("QG-DM-9", "Backfill entity-resolution acceptance", False, "QG-DM-9"),
    GateReference("QG-DM-11", "CI-only data-model contract 11", False, "QG-DM-11"),
    GateReference("QG-DM-12", "CI-only data-model contract 12", False, "QG-DM-12"),
)


#: Section 12.1 of specs/arch-data-fix.md, verbatim. QG-33 delegates its
#: evaluation entirely to the pre-existing QG-WS5B cost guard
#: (src/core/quality_gates/adf_economics.py) so there is exactly one
#: economics enforcement path (audit reconciliation, Section 2).
QG_POLICY_MATRIX: tuple[GatePolicy, ...] = (
    GatePolicy(
        id="QG-29",
        name="AI Release Audit",
        enforcement_point="Before AI result consumption",
        enforce_behavior="Discard AI result and use deterministic fallback; state mutation remains blocked",
        forceable="No",
        activates="Slice 2 per migrated feature",
        # ADF-W2.8: src/core/ai_release_audit.py. The lifecycle recording +
        # terminal-release gate (assert_ai_output_released_or_raise) is
        # implemented and tested; no live AI feature call site has been
        # wired to call it yet (that is per-feature migration work, "Slice 2
        # per migrated feature" above -- unchanged from this row's own
        # activation condition).
        implemented=True,
    ),
    GatePolicy(
        id="QG-30",
        name="Source Completeness",
        enforcement_point="Gather and confirm",
        enforce_behavior=(
            "Required unbound/unknown source blocks; transient failures require explicit "
            "unexpired waiver through existing source_waiver_store.py"
        ),
        forceable="Only through waiver policy",
        activates="Slice 2",
    ),
    GatePolicy(
        id="QG-31",
        name="Channel Budget",
        enforcement_point="Channel runtime and report",
        enforce_behavior="Cancel/degrade over-budget optional channel; any inline-prohibited invocation blocks that path",
        forceable="No",
        activates="Slice 1",
    ),
    GatePolicy(
        id="QG-32",
        name="Context Budget",
        enforcement_point="Before provider invocation",
        enforce_behavior="Reject compile and use bounded fallback",
        forceable="No",
        activates="Slice 2",
    ),
    GatePolicy(
        id="QG-33",
        name="AI Economics",
        enforcement_point="Before and after provider invocation",
        enforce_behavior="Spend ceiling blocks additional frontier call; avoidance miss is cockpit/advisory until certification",
        forceable="Spend: no; avoidance: n/a",
        activates="Phase 0 telemetry, Slice 5 enforcement",
        delegates_to="QG-WS5B",
    ),
    GatePolicy(
        id="QG-34",
        name="Cross-Surface Consistency",
        enforcement_point="Before artifact write and confirm",
        enforce_behavior="Material conflict blocks affected artifact; non-material conflict warns",
        forceable="Material: no",
        activates="Slice 2",
        delegates_to="QG-17",
    ),
    GatePolicy(
        id="QG-35",
        name="Actuation Intent",
        enforcement_point="Before outbox enqueue and dispatch",
        enforce_behavior="Missing/stale intent, approval, preflight, or receipt blocks mutation",
        forceable="No",
        activates="Slice 1",
    ),
    GatePolicy(
        id="QG-36",
        name="Value Evidence",
        enforcement_point="Cockpit/value render",
        enforce_behavior="Unsupported metric is hidden and marked unavailable; never blocks program publication",
        forceable="n/a",
        activates="Phase 0",
    ),
    GatePolicy(
        id="QG-37",
        name="State Authority",
        enforcement_point="Startup of mutating command and doctor",
        enforce_behavior="Ambiguous authoritative path blocks mutation",
        forceable="No",
        activates="Slice 1",
        # ADF-W1.9: src/core/quality_gates/state_authority.py. The doctor-fail
        # half is wired (vertex doctor --storage escalates to fail when
        # ambiguous); the mutation-blocking half is built and tested but not
        # yet called from any live command -- see that module's docstring.
        implemented=True,
    ),
    GatePolicy(
        id="QG-38",
        name="Cockpit Freshness",
        enforcement_point="Cockpit build/show",
        enforce_behavior="Stale snapshot displays age and warns; rebuild when safe",
        forceable="n/a",
        activates="Phase 0",
    ),
    GatePolicy(
        id="QG-39",
        name="Source Semantic Integrity",
        enforcement_point="Gather/report/confirm",
        enforce_behavior="Missing required relation/metric semantics blocks affected material section; optional source warns",
        forceable="Through existing source-waiver policy",
        activates="Slice 2",
    ),
    GatePolicy(
        id="QG-40",
        name="Extraction Certification",
        enforcement_point="Proposal authority promotion",
        enforce_behavior=(
            "Uncertified risk/inferred-dependency/entity-binding classes remain advisory and "
            "cannot earn automatic authority"
        ),
        forceable="No",
        activates="Slice 4 pilot reporting; fleet certification in ADF-W6.2",
    ),
)


def _reservation_text(policy: GatePolicy) -> str:
    delegation = f" Delegates to {policy.delegates_to} (single economics path)." if policy.delegates_to else ""
    return (
        f"specs/arch-data-fix.md Section 12.1 -- {policy.name}. "
        f"Enforcement point: {policy.enforcement_point}. "
        f"Enforce behavior: {policy.enforce_behavior}. "
        f"Forceable: {policy.forceable}. Activates: {policy.activates}.{delegation}"
    )


# Gate IDs reserved for future work that has not landed yet. A reservation
# here does NOT mean the gate exists or is enforced — it means the ID is
# spoken for and must not be reused by unrelated work. Policies with
# ``delegates_to`` set (QG-33) already have a real implementation
# (src/core/quality_gates/adf_economics.py) and are therefore excluded here;
# ``scan_defined_gate_ids`` would otherwise find them and
# ``assert_no_reservation_collisions`` would (correctly) treat a still-reserved
# but already-implemented ID as a bug.
RESERVED_GATE_IDS: dict[str, str] = {
    policy.id: _reservation_text(policy)
    for policy in QG_POLICY_MATRIX
    if policy.delegates_to is None and not policy.implemented
}

# Gate IDs matched inline, e.g. GateEvaluation("QG-12", ...) or gate_id="QG-20".
_INLINE_GATE_ID_RE = re.compile(r'(?:GateEvaluation\(\s*|gate_id\s*=\s*)"(QG-[A-Za-z0-9]+)"')
# Gate IDs assigned to a module-level constant, e.g. GATE_ID = "QG-27".
_CONST_GATE_ID_RE = re.compile(r'^_?GATE_ID\s*=\s*"(QG-[A-Za-z0-9]+)"', re.MULTILINE)


def scan_defined_gate_ids(quality_gates_dir: Path = _QUALITY_GATES_DIR) -> set[str]:
    """Scan ``src/core/quality_gates/*.py`` for gate IDs already implemented in code."""
    found: set[str] = set()
    for path in quality_gates_dir.glob("*.py"):
        if path.name in {"gate_registry.py", "models.py"}:
            continue
        text = path.read_text(encoding="utf-8")
        found.update(_INLINE_GATE_ID_RE.findall(text))
        found.update(_CONST_GATE_ID_RE.findall(text))
    return found


def assert_no_reservation_collisions(quality_gates_dir: Path = _QUALITY_GATES_DIR) -> None:
    """Raise if any reserved gate ID is already implemented in code, or vice versa."""
    defined = scan_defined_gate_ids(quality_gates_dir)
    collisions = defined & RESERVED_GATE_IDS.keys()
    if collisions:
        raise ValueError(
            f"Gate ID(s) {sorted(collisions)} are both reserved (not yet implemented) "
            "and already defined in code — resolve the collision before proceeding."
        )
