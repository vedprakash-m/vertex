"""ADF-W0.8: build a read-only ``CockpitSnapshot`` from existing stores.

The cockpit is a projection, never a new source of truth (audit
reconciliation, Section 2: "Build another observability subsystem" ->
Rejected). Every field is either a real value read from an existing durable
store, or an explicit ``None``/``0``/empty value paired with a
``CockpitFinding`` explaining what has not landed yet and which work item
owns it. No field is ever a fabricated or formula-guessed placeholder
(INV-ADF-11 spirit, applied to every summary, not only value metrics).
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from src.core.adf_config import ArchDataFixConfig, load_arch_data_fix
from src.core.actuation_outbox import outbox_db_path
from src.core.ai_telemetry import read_ai_telemetry
from src.core.cockpit_models import (
    COCKPIT_SCHEMA_VERSION,
    CockpitExceptionClass,
    CockpitExceptionView,
    CockpitFinding,
    CockpitSnapshot,
    EconomicsCockpitSummary,
    IntelligenceCockpitSummary,
    ProgramCockpitSummary,
    ProposalClassTrustSummary,
    ReliabilityCockpitSummary,
    SourceCockpitSummary,
    TrustCockpitSummary,
    ValueCockpitSummary,
    ValueConfidence,
    ValueMetric,
    finalize_cockpit_snapshot,
    select_cockpit_exceptions,
)
from src.core.context_proposal_review import load_context_maintenance_review
from src.core.edition_resolver import PROGRAMS_ROOT
from src.core.exceptions import ConfigError, StateError
from src.core.fact_lineage_coverage import compute_lineage_coverage
from src.core.fact_sor_state import resolve_family_sor_mode
from src.core.maturity_engine import load_earned_autonomy_state
from src.core.outcome_metrics import canary_window_status, compute_om4_audit_coverage
from src.core.program_synthesis import load_latest_released_program_synthesis
from src.core.ledger.event_log import EventEnvelope, read_events
from src.core.ledger.durable_outbox_store import OutboxError, read_status_counts
from src.core.measurement_store import (
    TIER_DECISIONS_REL,
    TIER_MEASUREMENT_FAILURES_REL,
    MeasurementReadError,
    read_in_process_tier_measurement_failures,
    read_measurements,
    read_tier_measurement_failures,
    tier_decision_store_path,
)
from src.core.proposal_autonomy_ladder import PROPOSAL_CLASSES, resolve_ceiling
from src.core.risk_register_engine import HIGH_RISK_SCORE_THRESHOLD, compute_risk_score, load_risk_register
from src.core.risk_dedupe import active_risk_entries, detect_risk_duplicates
from src.core.run_telemetry import read_run_telemetry
from src.core.workspace_lease import ACTUATION_DISPATCH_DOMAIN
from src.core.workspace_paths import is_bare_identifier

#: Section 8.15.1's "Authority" column, by ladder level.
_AUTONOMY_LEVEL_PERMITTED_ACTION = {
    "l0": "Deterministic detection/render only",
    "l1": "Advisory proposal",
    "l2": "Proposal with guided batch review",
    "l3": "Approved-batch execution or sampled review",
    "l4": "Standing-policy low-risk execution",
}

_FRESH_EXCEPTION_REVALIDATION_EFFECT = (
    "Rechecks the current finding before any operator action. "
    "The cockpit view itself performs no mutation or dispatch."
)
_RETAINED_EXCEPTION_REVALIDATION_EFFECT = (
    "Verifies that the retained finding matches the recorded snapshot input hash. "
    "It does not evaluate current state or perform mutation or dispatch."
)
_SAFE_CLI_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
_SAFE_HASH = re.compile(r"^[0-9a-f]{64}$")


def build_cockpit_snapshot(
    program_id: str,
    *,
    programs_root: Path = PROGRAMS_ROOT,
    edition_id: str | None = None,
    now: datetime | None = None,
) -> CockpitSnapshot:
    generated_at = now or datetime.now(timezone.utc)
    config = load_arch_data_fix(program_id, programs_root=programs_root)
    events = read_events(program_id, programs_root=programs_root, repair_corruption=False)

    findings: list[CockpitFinding] = []

    economics_summary, economics_findings = _build_economics_summary(
        program_id, programs_root=programs_root, observed_at=generated_at
    )
    findings.extend(economics_findings)

    program_summary, risk_findings = _build_program_summary(
        program_id, programs_root=programs_root, observed_at=generated_at
    )
    findings.extend(risk_findings)

    source_summary, source_findings = _build_source_summary(config, observed_at=generated_at)
    findings.extend(source_findings)
    findings.extend(_build_completeness_findings(program_id, programs_root=programs_root, observed_at=generated_at))

    intelligence_summary, intelligence_findings = _build_intelligence_summary(
        program_id, programs_root=programs_root, observed_at=generated_at
    )
    findings.extend(intelligence_findings)

    value_summary, value_findings = _build_value_summary(
        program_id, edition_id=edition_id, programs_root=programs_root, observed_at=generated_at
    )
    findings.extend(value_findings)

    reliability_summary, reliability_findings = _build_reliability_summary(
        program_id, programs_root=programs_root, observed_at=generated_at, events=events,
    )
    findings.extend(reliability_findings)

    trust_summary, trust_findings = _build_trust_summary(
        program_id, programs_root=programs_root, observed_at=generated_at
    )
    findings.extend(trust_findings)
    findings.extend(
        _build_context_proposal_findings(
            program_id, programs_root=programs_root, observed_at=generated_at, edition_id=edition_id,
        )
    )

    if config.is_off:
        findings.append(
            CockpitFinding(
                finding_id="platform.governance.mode_off",
                area="platform",
                status="info",
                summary="arch_data_fix governance is off for this program.",
                detail=(
                    "programs/<id>/program.yaml has no arch_data_fix block (or mode: off). Telemetry "
                    "still records; enforcement gates stay in observe/inactive state."
                ),
                owner=None,
                next_command=None,
                evidence_refs=(),
                observed_at=generated_at,
            )
        )

    as_of = generated_at

    # ADF-W1.11: the single highest-priority next action, surfaced once all
    # findings are known (blocked beats warn; first-found wins within a tier,
    # matching the deterministic findings-append order above).
    next_action = _pick_next_action(findings)
    if next_action is not None:
        program_summary = replace(program_summary, next_action=next_action)

    snapshot = CockpitSnapshot(
        schema_version=COCKPIT_SCHEMA_VERSION,
        program_id=program_id,
        edition_id=edition_id,
        generated_at=generated_at,
        as_of=as_of,
        program_summary=program_summary,
        source_summary=source_summary,
        intelligence_summary=intelligence_summary,
        economics_summary=economics_summary,
        value_summary=value_summary,
        reliability_summary=reliability_summary,
        findings=tuple(findings),
        input_hash="",
        trust_summary=trust_summary,
    )
    return finalize_cockpit_snapshot(snapshot)


def _build_context_proposal_findings(
    program_id: str, *, programs_root: Path, observed_at: datetime, edition_id: str | None = None,
) -> list[CockpitFinding]:
    """Expose pending NCFL revisions without treating them as applied state."""
    review = load_context_maintenance_review(program_id, programs_root=programs_root, as_of=observed_at)
    findings = [
        CockpitFinding(
            finding_id=f"trust.context_proposal.{row.proposal_id}",
            area="trust",
            status="warn",
            summary=f"Pending context revision: {row.target}",
            detail=(
                f"proposed_value={row.proposed_value!r}; current_value_hash={row.current_hash_label}; "
                f"evidence={row.evidence}; conflict_state={row.conflict_state}; "
                f"next_command={row.next_command}"
            ),
            owner=None,
            next_command=row.next_command,
            evidence_refs=(row.evidence,),
            observed_at=observed_at,
        )
        for row in review.proposals
    ]
    next_command = f"vertex doctor --context --ranked --edition {edition_id}" if edition_id else None
    if review.proposal_diagnostic:
        findings.append(CockpitFinding(
            finding_id="trust.context_proposals.unavailable", area="trust", status="warn",
            summary=review.proposal_diagnostic,
            detail=f"Evaluated: {review.evaluated_at.isoformat()}; owner=unknown / due=unknown; no review renewal.",
            owner=None, next_command=f"vertex context proposals --edition {edition_id}" if edition_id else None,
            evidence_refs=("context_proposals",), observed_at=observed_at,
        ))
    if review.gap_diagnostic:
        findings.append(CockpitFinding(
            finding_id="trust.context_gaps.unavailable", area="trust", status="warn",
            summary=review.gap_diagnostic,
            detail=f"Evaluated: {review.evaluated_at.isoformat()}; owner=unknown / due=unknown; no review renewal.",
            owner=None, next_command=next_command, evidence_refs=("_feedback/context_gaps.jsonl",),
            observed_at=observed_at,
        ))
    for gap in review.gaps:
        findings.append(CockpitFinding(
            finding_id=f"trust.context_gap.{gap.feature}:{gap.lane or ''}:{gap.field}",
            area="trust", status="warn", summary=f"Active context gap: {gap.message}",
            detail=(
                f"{gap.program}:{gap.lane or 'global'}:{gap.field}; feature={gap.feature}; "
                f"{gap.impact_estimate if gap.impact_estimate not in (None, '', 'None') else 'unknown'} impact / "
                f"{gap.severity}; {gap.count} observation(s); "
                f"first={gap.first_seen.isoformat()} / last={gap.last_seen.isoformat()}; "
                f"evaluated={review.evaluated_at.isoformat()} (not a review renewal); owner=unknown / due=unknown; "
                f"Fix: {gap.fix_hint}"
            ),
            owner=None, next_command=next_command, evidence_refs=("_feedback/context_gaps.jsonl",),
            observed_at=observed_at,
        ))
    return findings


def _build_economics_summary(
    program_id: str, *, programs_root: Path, observed_at: datetime
) -> tuple[EconomicsCockpitSummary, list[CockpitFinding]]:
    findings: list[CockpitFinding] = []
    telemetry_rows = read_ai_telemetry(program_id, programs_root=programs_root)
    frontier_cost_usd = sum((row.cost_usd or 0.0) for row in telemetry_rows)
    context_tokens_in = sum((row.tokens_in or 0) for row in telemetry_rows)
    tier_measurement_degraded = False
    in_process_tier_measurement_failures = read_in_process_tier_measurement_failures(
        program_id, programs_root=programs_root
    )
    try:
        tier_measurement_failures = read_tier_measurement_failures(
            program_id, programs_root=programs_root
        )
    except MeasurementReadError:
        tier_measurement_degraded = True
        tier_failure_detail = (
            "Tier-measurement failure health is unavailable, so efficiency ratios "
            "are excluded from certification."
        )
    else:
        tier_measurement_degraded = bool(
            tier_measurement_failures or in_process_tier_measurement_failures
        )
        tier_failure_run_ids = tuple(dict.fromkeys(
            tuple(str(row["run_id"]) for row in tier_measurement_failures)
            + tuple(
                failure.run_id
                for failure in in_process_tier_measurement_failures
            )
        ))
        tier_failure_detail = (
            f"Tier-measurement sink failures were recorded for run(s): "
            f"{', '.join(tier_failure_run_ids)}. The affected efficiency window is "
            f"excluded from certification. "
            f"{len(in_process_tier_measurement_failures)} failure(s) are in-process "
            "only because durable health and alert persistence both failed."
        )
    if tier_measurement_degraded:
        findings.append(
            CockpitFinding(
                finding_id="economics.tier_decisions.degraded",
                area="economics",
                status="warn",
                summary="AI tier-routing efficiency is unqualified.",
                detail=tier_failure_detail,
                owner=None,
                next_command=None,
                evidence_refs=(TIER_MEASUREMENT_FAILURES_REL,),
                observed_at=observed_at,
            )
        )

    try:
        tier_rows = read_measurements(tier_decision_store_path(program_id, programs_root=programs_root))
    except MeasurementReadError:
        tier_rows = None
        findings.append(
            CockpitFinding(
                finding_id="economics.tier_decisions.unavailable",
                area="economics",
                status="warn",
                summary="AI tier-routing measurements are unavailable.",
                detail=(
                    "Review the tier-decision store and reconcile its integrity before using either ratio. "
                    "No automatic repair was attempted."
                ),
                owner=None,
                next_command=None,
                evidence_refs=(TIER_DECISIONS_REL,),
                observed_at=observed_at,
            )
        )

    frontier_avoidance: float | None = None
    cache_hit_rate: float | None = None
    if tier_rows:
        total_decisions = len(tier_rows)
        cache_hits = sum(1 for row in tier_rows if row.get("chosen_tier") == "cache" or row.get("cache_hit") is True)
        if not tier_measurement_degraded:
            cache_hit_rate = cache_hits / total_decisions
        findings.append(
            CockpitFinding(
                finding_id="economics.tier_decisions.unqualified",
                area="economics",
                status="warn",
                summary="Frontier-model avoidance is unavailable.",
                detail=(
                    "Current tier records do not establish eligible attempts, actual frontier-model calls "
                    "or complete measurement coverage. The cache-hit rate counts markers in the active file "
                    "only; it is not a qualified window rate."
                ),
                owner=None,
                next_command=None,
                evidence_refs=(TIER_DECISIONS_REL,),
                observed_at=observed_at,
            )
        )
    elif tier_rows is not None:
        findings.append(
            CockpitFinding(
                finding_id="economics.tier_decisions.empty",
                area="economics",
                status="info",
                summary="No AI tier-routing measurements are available.",
                detail=(
                    "No decisions were found in the active tier file; cache-hit rate is unavailable. "
                    "Frontier avoidance also requires verified eligible attempts, actual frontier-model "
                    "calls and complete measurement coverage."
                ),
                owner=None,
                next_command=None,
                evidence_refs=(TIER_DECISIONS_REL,),
                observed_at=observed_at,
            )
        )

    if not telemetry_rows:
        findings.append(
            CockpitFinding(
                finding_id="economics.ai_telemetry.empty",
                area="economics",
                status="info",
                summary="No AI telemetry recorded yet.",
                detail="frontier_cost_usd and context_tokens_in are 0 because no provider call has been made for this program.",
                owner=None,
                next_command=None,
                evidence_refs=(),
                observed_at=observed_at,
            )
        )

    summary = EconomicsCockpitSummary(
        frontier_avoidance=frontier_avoidance,
        frontier_cost_usd=round(frontier_cost_usd, 6),
        cache_hit_rate=cache_hit_rate,
        context_tokens_in=context_tokens_in,
    )
    return summary, findings


def _build_program_summary(
    program_id: str, *, programs_root: Path, observed_at: datetime
) -> tuple[ProgramCockpitSummary, list[CockpitFinding]]:
    from src.core.program_verdict import load_latest_program_verdict

    try:
        verdict = load_latest_program_verdict(program_id, programs_root=programs_root)
    except (ConfigError, OSError, UnicodeError):
        return ProgramCockpitSummary(
            overall_risk="unknown",
            readiness_percent=None,
            blocker_count=None,
            top_three_candidates=(),
            next_action=None,
        ), [
            CockpitFinding(
                finding_id="program.verdict.read_failed",
                area="program",
                status="blocked",
                summary="Snapshot-bound program verdict is unavailable.",
                detail=(
                    "The latest retained verdict manifest is invalid or unreadable. "
                    "Do not substitute a live risk recomputation for that snapshot."
                ),
                owner=None,
                next_command=f"vertex report --edition <edition> --dry-run",
                evidence_refs=(),
                observed_at=observed_at,
            )
        ]
    if verdict is not None:
        risk_map = {
            "blocked": "red",
            "high": "red",
            "medium": "yellow",
            "low": "green",
            "done": "green",
            "unknown": "unknown",
        }
        overall_risk = risk_map[verdict.health.value]
        finding_status = (
            "warn"
            if verdict.health.value in {"blocked", "high", "medium"}
            else "info"
        )
        return ProgramCockpitSummary(
            overall_risk=overall_risk,
            readiness_percent=None,
            blocker_count=None,
            top_three_candidates=(),
            next_action="Review the latest snapshot-bound program verdict.",
        ), [
            CockpitFinding(
                finding_id="program.verdict.snapshot_bound",
                area="program",
                status=finding_status,
                summary="Program summary uses the latest snapshot-bound verdict.",
                detail=(
                    f"Verdict snapshot {verdict.snapshot_id} is selected for this cockpit projection; "
                    f"schedule risk is {verdict.schedule_risk.value}, {len(verdict.reason_codes)} adverse "
                    f"reason(s) and {len(verdict.evidence_gap_codes)} evidence gap(s) remain explicit. "
                    f"This observe mode confidence is {verdict.confidence.value}; this is not operational "
                    "authority or live-current-state qualification."
                ),
                owner=None,
                next_command=f"vertex report --edition <edition> --dry-run",
                evidence_refs=(verdict.snapshot_id, *verdict.source_refs),
                observed_at=observed_at,
            )
        ]

    findings: list[CockpitFinding] = []
    try:
        if resolve_family_sor_mode(
            program_id,
            "judgment",
            programs_root=programs_root,
        ) == "primary":
            from src.core.program_reality import ProgramReality

            reality = ProgramReality.load(
                program_id,
                programs_root=programs_root,
                archive_root=None,
                assessment_as_of=observed_at,
            )
            if reality.family_sor_mode("judgment") != "primary":
                raise ConfigError("Risk authority changed during cockpit read.")
            risks = tuple(assessment.record for assessment in reality.risks())
        else:
            risks = load_risk_register(program_id, programs_root=programs_root)
    except (OSError, ConfigError, UnicodeError) as error:
        findings.append(
            CockpitFinding(
                finding_id="program.risk.read_failed",
                area="program",
                status="blocked",
                summary="Risk data unavailable; program risk is unknown.",
                detail=(
                    f"The risk inputs could not be read ({type(error).__name__}). "
                    "Restore or correct the available risk source before relying on its summary."
                ),
                owner=None,
                next_command=f"vertex risks list --program {program_id}",
                evidence_refs=(),
                observed_at=observed_at,
            )
        )
        return ProgramCockpitSummary(
            overall_risk="unknown",
            readiness_percent=None,
            blocker_count=None,
            top_three_candidates=(),
            next_action=None,
        ), findings

    active_risks = list(active_risk_entries(tuple(risks)))
    active_risk_ids = {str(risk.id) for risk in active_risks}
    ambiguous_lifecycle_findings = tuple(
        finding
        for finding in detect_risk_duplicates(tuple(risks))
        if (
            finding.kind in {"supersede_dangling", "supersede_cycle", "supersede_fork"}
            and bool(active_risk_ids.intersection(finding.risk_ids))
        )
        or (
            finding.kind == "duplicate"
            and len(active_risk_ids.intersection(finding.risk_ids)) > 1
            and any(
                risk.id in active_risk_ids
                and risk.dedupe_key == finding.dedupe_key
                for risk in risks
            )
        )
        or (
            finding.kind == "supersede_merge"
            and len(active_risk_ids.intersection(finding.risk_ids)) > 1
        )
    )
    high_risk_ids: list[str] = []
    failed_risk_ids: list[str] = []
    for risk in active_risks:
        try:
            score = compute_risk_score(risk)
        except (KeyError, TypeError, ValueError):
            failed_risk_ids.append(str(risk.id))
            continue
        if score >= HIGH_RISK_SCORE_THRESHOLD:
            high_risk_ids.append(str(risk.id))
    high_risk_count = len(high_risk_ids)

    if ambiguous_lifecycle_findings:
        ambiguous_ids = tuple(sorted({
            risk_id
            for finding in ambiguous_lifecycle_findings
            for risk_id in finding.risk_ids
            if risk_id in active_risk_ids
        }))
        findings.append(
            CockpitFinding(
                finding_id="program.risk.lifecycle_ambiguous",
                area="program",
                status="blocked",
                summary="Active risk lifecycle is ambiguous; program risk is unknown.",
                detail=(
                    "Duplicate or conflicting lifecycle references prevent a trustworthy active-risk aggregate. "
                    "Review the referenced risks and reconcile their lifecycle before relying on the summary."
                ),
                owner=None,
                next_command=f"vertex risks list --program {program_id}",
                evidence_refs=ambiguous_ids,
                observed_at=observed_at,
            )
        )

    if failed_risk_ids or ambiguous_lifecycle_findings:
        overall_risk = "unknown"
        if failed_risk_ids:
            findings.append(
                CockpitFinding(
                    finding_id="program.risk.score_failed",
                    area="program",
                    status="blocked",
                    summary=f"{len(failed_risk_ids)} active risk(s) could not be scored; program risk is unknown.",
                    detail=(
                        "The total high-risk count is unavailable. Successfully scored high risks "
                        "remain visible separately; review the referenced entries before relying on the summary."
                    ),
                    owner=None,
                    next_command=f"vertex risks list --program {program_id}",
                    evidence_refs=tuple(failed_risk_ids),
                    observed_at=observed_at,
                )
            )
    elif high_risk_count > 0:
        overall_risk = "red"
    elif active_risks:
        overall_risk = "yellow"
    else:
        overall_risk = "green"

    if high_risk_count > 0:
        findings.append(
            CockpitFinding(
                finding_id="program.risk.high_active_count",
                area="program",
                status="warn",
                summary=f"{high_risk_count} active risk(s) at high probability*impact.",
                detail=(
                    "Derived from the existing human-assessed risk register (probability x impact >= "
                    f"{HIGH_RISK_SCORE_THRESHOLD}); this is a summary of already-assessed entries, not a "
                    "new risk judgment (INV-ADF-13)."
                ),
                owner=None,
                next_command=f"vertex risks list --program {program_id}",
                evidence_refs=tuple(high_risk_ids),
                observed_at=observed_at,
            )
        )

    summary = ProgramCockpitSummary(
        overall_risk=overall_risk,
        readiness_percent=None,
        blocker_count=None if failed_risk_ids or ambiguous_lifecycle_findings else high_risk_count,
        top_three_candidates=(),
        next_action=None,
    )
    return summary, findings


def _build_completeness_findings(
    program_id: str, *, programs_root: Path, observed_at: datetime
) -> list[CockpitFinding]:
    from src.core.effective_completeness import (
        render_effective_completeness,
        source_completeness_notice,
    )
    from src.core.rev.health import build_program_effective_completeness

    try:
        effective = build_program_effective_completeness(program_id, programs_root=programs_root)
    except (ConfigError, KeyError, OSError, StateError, TypeError, ValueError, sqlite3.DatabaseError):
        return [
            CockpitFinding(
                finding_id="source.completeness.unavailable",
                area="source",
                status="warn",
                summary="Completeness projection is unavailable.",
                detail=(
                    "The latest source-completeness projection could not be evaluated. "
                    "Do not interpret absence of this projection as complete coverage."
                ),
                owner=None,
                next_command=f"vertex doctor --rev-health --program {program_id}",
                evidence_refs=("completeness_projection_unavailable",),
                observed_at=observed_at,
            )
        ]
    if effective is None or (effective.value is not None and not effective.reasons):
        return []
    display_value = render_effective_completeness(effective).split(" (", 1)[0]
    notice = source_completeness_notice(effective)
    if notice is None and not effective.downgraded:
        return []
    if effective.value is None:
        summary = notice or f"Completeness is {display_value}: latest-run evidence is not complete."
    else:
        summary = f"Completeness remains {display_value}; source limitations are explicit."
    detail = f"Effective completeness is {display_value}." if effective.value is not None else ""
    return [
        CockpitFinding(
            finding_id="source.completeness.downgraded",
            area="source",
            status="warn",
            summary=summary,
            detail=detail,
            owner=None,
            next_command=f"vertex doctor --rev-health --program {program_id}",
            evidence_refs=effective.reasons,
            observed_at=observed_at,
        )
    ]


def _build_source_summary(
    config: ArchDataFixConfig, *, observed_at: datetime
) -> tuple[SourceCockpitSummary, list[CockpitFinding]]:
    findings: list[CockpitFinding] = []
    required_channels = tuple(name for name, budget in config.channels.items() if budget.required)
    summary = SourceCockpitSummary(
        required_healthy=0,
        required_total=len(required_channels),
        stale_sources=(),
        degraded_sources=(),
        manual_sources=(),
        newest_watermarks={},
    )
    findings.append(
        CockpitFinding(
            finding_id="source.health.not_probed",
            area="source",
            status="info",
            summary="Source health and watermarks are not probed yet (QG-38).",
            detail=(
                "Channel execution policy and watermark recording land with ADF-W1.4/ADF-W2.2 (Slice 1-2). "
                "required_healthy/newest_watermarks stay at their empty defaults rather than an assumed value."
            ),
            owner=None,
            next_command=None,
            evidence_refs=(),
            observed_at=observed_at,
        )
    )
    return summary, findings


def _build_value_summary(
    program_id: str, *, edition_id: str | None, programs_root: Path, observed_at: datetime
) -> tuple[ValueCockpitSummary, list[CockpitFinding]]:
    """ADF-W1.11: a real, measured report wall-time before/after metric.

    Sourced from ``run_telemetry.jsonl`` (WS-17), which already exists and
    is written on every real gather/report run -- no new measurement
    mechanism, matching the audit reconciliation's "no new observability
    subsystem" decision.
    """
    findings: list[CockpitFinding] = []
    try:
        records = read_run_telemetry(program_id, programs_root=programs_root, window=10)
    except Exception:
        records = ()

    metrics: list[ValueMetric] = []
    if len(records) >= 2:
        earliest, latest = records[0], records[-1]
        metrics.append(
            ValueMetric(
                metric_id="report_wall_time_seconds",
                program_id=program_id,
                edition_id=edition_id,
                scope="program_aggregate",
                label="Report wall-time (oldest retained run -> latest run)",
                value=latest.wall_time_seconds,
                unit="seconds",
                confidence=ValueConfidence.MEASURED,
                baseline_value=earliest.wall_time_seconds,
                delta_value=earliest.wall_time_seconds - latest.wall_time_seconds,
                formula_version="run_telemetry.v1",
                evidence_refs=(f"run:{earliest.run_id}", f"run:{latest.run_id}"),
                period_start=earliest.started_at,
                period_end=latest.finished_at,
            )
        )
    else:
        findings.append(
            CockpitFinding(
                finding_id="value.report_wall_time.insufficient_history",
                area="value",
                status="info",
                summary="Not enough run_telemetry history yet for a report wall-time before/after metric.",
                detail=(
                    f"{len(records)} run(s) recorded; at least 2 are needed to compute a before/after delta. "
                    "Run 'vertex report'/'vertex gather' a few more times to populate history."
                ),
                owner=None,
                next_command=None,
                evidence_refs=(),
                observed_at=observed_at,
            )
        )

    findings.append(
        CockpitFinding(
            finding_id="value.metrics.formula_derived_retired",
            area="value",
            status="info",
            summary="Only measured value metrics are shown (QG-36); no formula-derived estimate is substituted.",
            detail=(
                "ADF-W1.12 retired the formula-based productivity_dividend_hours claim. Additional measured "
                "workflow metrics land with ADF-W2.11/ADF-W3.8/ADF-W4.8/ADF-W5.5."
            ),
            owner=None,
            next_command=None,
            evidence_refs=(),
            observed_at=observed_at,
        )
    )
    return ValueCockpitSummary(metrics=tuple(metrics), time_savings_certification=None), findings


#: ADF-W2.4/W2.5: defect share above this fraction escalates the cockpit
#: finding from "info" to "warn" -- an arbitrary-but-reasonable early bar,
#: not a ratified quality gate threshold (no QG enforces this ratio yet).
_LINEAGE_DEFECT_WARN_RATIO = 0.10


def _latest_released_program_synthesis_kwargs(program_id: str, *, programs_root: Path) -> dict[str, str | None]:
    """ADF-W2.9: a deterministic, Zone-A-only read of the most recent
    QG-29-*released* ``ProgramSynthesis``, or all-``None`` if none exists
    yet (nothing has called ``src.ai.program_synthesizer.generate_program_synthesis``
    for this program). Never surfaces an unreleased draft."""
    synthesis = load_latest_released_program_synthesis(program_id, programs_root=programs_root)
    if synthesis is None:
        return {
            "program_synthesis_through_line": None,
            "program_synthesis_generated_at": None,
            "program_synthesis_ai_run_id": None,
        }
    return {
        "program_synthesis_through_line": synthesis.through_line,
        "program_synthesis_generated_at": synthesis.generated_at.isoformat(),
        "program_synthesis_ai_run_id": synthesis.ai_run_id,
    }


def _build_intelligence_summary(
    program_id: str, *, programs_root: Path, observed_at: datetime
) -> tuple[IntelligenceCockpitSummary, list[CockpitFinding]]:
    """ADF-W2.4/W2.5: ``lineage_coverage`` is real -- computed by
    ``fact_lineage_coverage.py`` as lineaged / (lineaged + waived + defect)
    across the program's active fact-store revisions (Section 8.14.2's
    three-way denominator). ``verification_coverage``/``extraction_quality``/
    ``contradiction_count`` remain unmeasured: separate, not-yet-built
    AI-extraction-quality and contradiction-resolution work, not part of
    this item.
    """
    findings: list[CockpitFinding] = []
    try:
        synthesis_kwargs = _latest_released_program_synthesis_kwargs(program_id, programs_root=programs_root)
    except ConfigError as error:
        synthesis_kwargs = {
            "program_synthesis_through_line": None,
            "program_synthesis_generated_at": None,
            "program_synthesis_ai_run_id": None,
        }
        findings.append(
            CockpitFinding(
                finding_id="intelligence.synthesis.read_failed",
                area="intelligence",
                status="blocked",
                summary="Program synthesis unavailable; retained assessment read failed.",
                detail=(
                    f"Retained program synthesis read failed for {program_id} ({type(error).__name__}). "
                    "Inspect retained synthesis files and permissions before retrying. "
                    "Retry after correction; no automatic retry or regeneration was attempted."
                ),
                owner=None,
                next_command=f"vertex cockpit explain --program {program_id} --finding intelligence.synthesis.read_failed",
                evidence_refs=(),
                observed_at=observed_at,
            )
        )
    if synthesis_kwargs["program_synthesis_through_line"] is not None:
        findings.append(
            CockpitFinding(
                finding_id="intelligence.synthesis.released",
                area="intelligence",
                status="ok",
                summary="A released program synthesis is available (ADF-W2.9, Section 8.10.5).",
                detail=f"ai_run_id={synthesis_kwargs['program_synthesis_ai_run_id']}",
                owner=None,
                next_command=None,
                evidence_refs=(),
                observed_at=observed_at,
            )
        )

    summary = IntelligenceCockpitSummary(
        lineage_coverage=None,
        verification_coverage=None,
        extraction_quality=(),
        contradiction_count=0,
        **synthesis_kwargs,
    )
    try:
        report = compute_lineage_coverage(program_id, programs_root=programs_root, now=observed_at)
    except (OSError, ConfigError, UnicodeError, sqlite3.OperationalError) as error:
        findings.append(
            CockpitFinding(
                finding_id="intelligence.lineage.read_failed",
                area="intelligence",
                status="blocked",
                summary="Lineage evaluation failed; coverage is unavailable.",
                detail=(
                    f"Lineage evaluation failed ({type(error).__name__}); this is not an empty fact set. "
                    "Inspect fact-store access and lineage waivers before retrying. No lineage repair was attempted."
                ),
                owner=None,
                next_command=None,
                evidence_refs=(),
                observed_at=observed_at,
            )
        )
        return summary, findings

    if report.total_count == 0:
        findings.append(
            CockpitFinding(
                finding_id="intelligence.lineage.no_facts",
                area="intelligence",
                status="info",
                summary="No program facts recorded yet; lineage coverage cannot be measured.",
                detail="lineage_coverage stays unset until at least one active fact-store revision exists.",
                owner=None,
                next_command=None,
                evidence_refs=(),
                observed_at=observed_at,
            )
        )
        return summary, findings

    summary = IntelligenceCockpitSummary(
        lineage_coverage=report.coverage_ratio,
        verification_coverage=None,
        extraction_quality=(),
        contradiction_count=0,
        **synthesis_kwargs,
    )
    if report.defect_count > 0:
        defect_ratio = report.defect_count / report.total_count
        findings.append(
            CockpitFinding(
                finding_id="intelligence.lineage.defects_present",
                area="intelligence",
                status="warn" if defect_ratio > _LINEAGE_DEFECT_WARN_RATIO else "info",
                summary=f"{report.defect_count} of {report.total_count} fact(s) have no traceable provenance.",
                detail=(
                    f"lineaged={report.lineaged_count}, waived={report.waived_count}, defect={report.defect_count}. "
                    f"Sample defect natural_key(s): {', '.join(report.sample_defect_natural_keys) or 'none'}. "
                    "Backfill lineage where durable source evidence exists, or grant an explicit, owned, "
                    "time-bounded waiver via programs/<id>/fact_lineage_waivers.yaml (Section 8.14.2)."
                ),
                owner=None,
                next_command=None,
                evidence_refs=report.sample_defect_natural_keys,
                observed_at=observed_at,
            )
        )
    else:
        findings.append(
            CockpitFinding(
                finding_id="intelligence.lineage.fully_covered",
                area="intelligence",
                status="ok",
                summary=f"All {report.total_count} fact(s) are lineaged or explicitly waived.",
                detail=f"lineaged={report.lineaged_count}, waived={report.waived_count}.",
                owner=None,
                next_command=None,
                evidence_refs=(),
                observed_at=observed_at,
            )
        )
    return summary, findings


def _read_actuation_status_counts(program_id: str, *, programs_root: Path) -> dict[str, int] | None:
    if not is_bare_identifier(program_id) or Path(program_id).is_reserved():
        raise OutboxError("Invalid program selection")
    try:
        root = programs_root.resolve()
        program = (root / program_id).resolve()
        if program != root / program_id:
            raise OutboxError("Program selection is not isolated")
        db_path = outbox_db_path(program_id, programs_root=programs_root)
        paths = (db_path, *(db_path.with_name(db_path.name + suffix) for suffix in ("-wal", "-shm", "-journal")))
        if any(not path.resolve().is_relative_to(program) for path in paths):
            raise OutboxError("Outbox selection leaves the program")
    except RuntimeError as error:
        raise OutboxError("Outbox selection cannot be resolved") from error
    return read_status_counts(db_path, ACTUATION_DISPATCH_DOMAIN)


def _build_reliability_summary(
    program_id: str, *, programs_root: Path, observed_at: datetime, events: tuple[EventEnvelope, ...],
) -> tuple[ReliabilityCockpitSummary, list[CockpitFinding]]:
    """Project local actuation status counts and existing ledger-based metrics."""
    findings: list[CockpitFinding] = []
    duplicate_preventions = sum(1 for event in events if event.event_type == "actuation.duplicate_prevented.v1")
    in_process_tier_measurement_failures = read_in_process_tier_measurement_failures(
        program_id, programs_root=programs_root
    )
    try:
        tier_measurement_failures = read_tier_measurement_failures(
            program_id, programs_root=programs_root
        )
    except MeasurementReadError:
        tier_measurement_failure_count = None
        findings.append(CockpitFinding(
            finding_id="reliability.tier_measurement.unavailable",
            area="reliability",
            status="warn",
            summary="AI tier-measurement health is unavailable.",
            detail=(
                "The tier-measurement failure store could not be read safely. "
                "Efficiency windows cannot be certified until integrity is restored."
            ),
            owner=None,
            next_command=None,
            evidence_refs=(TIER_MEASUREMENT_FAILURES_REL,),
            observed_at=observed_at,
        ))
    else:
        tier_measurement_failure_count = sum(
            int(row["tier_measurement_failure_count"])
            for row in tier_measurement_failures
        )
        in_process_count = len(in_process_tier_measurement_failures)
        tier_measurement_failure_count += in_process_count
        if tier_measurement_failure_count:
            run_ids = tuple(dict.fromkeys(
                tuple(
                    str(row["run_id"])
                    for row in tier_measurement_failures
                    if isinstance(row.get("run_id"), str)
                )
                + tuple(
                    failure.run_id
                    for failure in in_process_tier_measurement_failures
                )
            ))
            findings.append(CockpitFinding(
                finding_id="reliability.tier_measurement.degraded",
                area="reliability",
                status="warn",
                summary="AI tier-measurement health is degraded.",
                detail=(
                    f"{tier_measurement_failure_count} tier-measurement sink failure(s) recorded"
                    f" for run(s): {', '.join(run_ids) or 'unknown'}. "
                    f"{in_process_count} failure(s) are in-process only after durable "
                    "health and alert persistence both failed. "
                    "The affected efficiency window is excluded from certification."
                ),
                owner=None,
                next_command=(
                    f"vertex cockpit explain --program {program_id} "
                    "--finding reliability.tier_measurement.degraded"
                    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", program_id)
                    else None
                ),
                evidence_refs=(TIER_MEASUREMENT_FAILURES_REL,),
                observed_at=observed_at,
            ))
    try:
        counts = _read_actuation_status_counts(program_id, programs_root=programs_root)
    except (sqlite3.InternalError, sqlite3.NotSupportedError, sqlite3.ProgrammingError):
        raise
    except (OSError, sqlite3.DatabaseError, OutboxError):
        counts = None
        outbox_status = "warn"
        outbox_detail = (
            "The selected actuation journal could not be inspected safely. Under the strict no-write policy, "
            "WAL-mode journals and journals with SQLite sidecars are left unread; other access or structure "
            "failures also make counts unavailable. Check access and structure before drawing conclusions. "
            "No provider or recovery action was performed."
        )
    else:
        outbox_status = "info"
        outbox_detail = (
            "No selected actuation journal was found. Counts are unavailable, not zero; no journal was created."
        )

    if counts is None:
        findings.append(CockpitFinding(
            finding_id="reliability.outbox.unavailable",
            area="reliability",
            status=outbox_status,
            summary="Actuation journal status unavailable.",
            detail=outbox_detail,
            owner=None,
            next_command=(
                f"vertex cockpit explain --program {program_id} --finding reliability.outbox.unavailable"
                if outbox_status == "warn" and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", program_id)
                else None
            ),
            evidence_refs=(),
            observed_at=observed_at,
        ))
    else:
        findings.append(CockpitFinding(
            finding_id="reliability.outbox.observed",
            area="reliability",
            status="info",
            summary="Actuation journal status counts observed.",
            detail=(
                "Counts cover exact pending, uncertain_remote_state and dead_letter statuses in the selected "
                "local actuation journal only. Other statuses and outboxes are not pending counts; "
                "provider outcomes and journal integrity were not verified."
            ),
            owner=None,
            next_command=None,
            evidence_refs=("actuation journal",),
            observed_at=observed_at,
        ))
        warning_details = (
            (
                "uncertain_remote_state", "Remote outcome unknown",
                "The journal cannot establish whether the provider completed these intents. "
                "Do not retry until their outcomes are reviewed using the approved process.",
            ),
            (
                "dead_letter", "Dead-letter actuation intents",
                "These intents will not automatically continue. Review them using the approved process.",
            ),
            (
                "failed_terminal", "Terminally failed actuation intents",
                "Automatic processing stopped for these intents. Review them using the approved process.",
            ),
            (
                "compensation_required", "Actuation intents requiring compensation",
                "Automatic processing stopped for these intents. This inspection performed no compensation; "
                "review them using the approved process.",
            ),
        )
        for state, label, detail in warning_details:
            count = counts.get(state, 0)
            if count:
                finding_id = f"reliability.outbox.{state}"
                findings.append(CockpitFinding(
                    finding_id=finding_id,
                    area="reliability",
                    status="warn",
                    summary=f"{label}: {count}.",
                    detail=detail,
                    owner=None,
                    next_command=(
                        f"vertex cockpit explain --program {program_id} --finding {finding_id}"
                        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", program_id)
                        else None
                    ),
                    evidence_refs=("actuation journal",),
                    observed_at=observed_at,
                ))
    om4 = compute_om4_audit_coverage(program_id, programs_root=programs_root, events=events)
    summary = ReliabilityCockpitSummary(
        outbox_pending=counts.get("pending", 0) if counts is not None else None,
        uncertain_remote_state=counts.get("uncertain_remote_state", 0) if counts is not None else None,
        dead_letter_count=counts.get("dead_letter", 0) if counts is not None else None,
        duplicate_preventions=duplicate_preventions,
        audit_coverage=om4.value,
        tier_measurement_failure_count=tier_measurement_failure_count,
    )
    findings.append(
        CockpitFinding(
            finding_id="reliability.om4_audit_coverage",
            area="reliability",
            status="ok" if om4.confidence == ValueConfidence.MEASURED and (om4.value or 0) >= 1.0 else "info",
            summary=f"OM-4 (zero unaudited AI outputs consumed): {om4.confidence.value}.",
            detail=om4.detail,
            owner=None,
            next_command=None,
            evidence_refs=om4.evidence_refs,
            observed_at=observed_at,
        )
    )
    canary = canary_window_status(today=observed_at.date())
    findings.append(
        CockpitFinding(
            finding_id="reliability.bl_c6_canary_window",
            area="reliability",
            status="ok" if canary.elapsed else "info",
            summary=(
                f"BL-C6 re-baseline gate: {canary.elapsed_weeks:.1f}/{canary.window_weeks} live-canary weeks elapsed "
                f"(started {canary.start_date.isoformat()})."
            ),
            detail=(
                "The re-baseline gate for arch-fix.md Part B (AF-4..AF-10B) requires an 8-week live-canary "
                "observation window before OM-1/2/4/5 are measured against the DoD and each phase is "
                "re-authorized/re-scoped/cancelled. Reaching the window is necessary, not sufficient -- "
                "the actual OM-1/2/4/5 measurement and re-authorization decision still happens once elapsed=True."
            ),
            owner=None,
            next_command=None if not canary.elapsed else "See specs/bklg.md BL-C6 for the re-authorization steps.",
            evidence_refs=(),
            observed_at=observed_at,
        )
    )
    return summary, findings


def _build_trust_summary(
    program_id: str, *, programs_root: Path, observed_at: datetime
) -> tuple[TrustCockpitSummary, list[CockpitFinding]]:
    """ADF-W5.12 (Section 8.15.4): the trust cockpit, one row per proposal
    class governed by the autonomy ladder. Reads ``earned_autonomy_state.yaml``
    directly (a durable store, matching every other summary's read-only
    projection contract) rather than recomputing evaluation live -- the
    displayed state is exactly what the last ``autonomy-evaluate``/explicit
    promotion call persisted, not a fresh recomputation on every cockpit view."""
    findings: list[CockpitFinding] = []
    try:
        state = load_earned_autonomy_state(program_id, programs_root=programs_root)
    except ConfigError as error:
        findings.append(CockpitFinding(
            finding_id="trust.autonomy_ladder.read_failed",
            area="trust",
            status="blocked",
            summary="Earned-autonomy state unavailable; current trust was not evaluated.",
            detail=(
                f"earned_autonomy_state.yaml for program {program_id} could not be loaded "
                f"({type(error).__name__}). Inspect file access and persisted fields before retrying; "
                "no evaluation or repair was performed."
            ),
            owner=None,
            next_command=f"vertex cockpit explain --program {program_id} --finding trust.autonomy_ladder.read_failed",
            evidence_refs=(),
            observed_at=observed_at,
        ))
        return TrustCockpitSummary(classes=()), findings
    proposal_classes = state.proposal_classes if state else {}

    rows: list[ProposalClassTrustSummary] = []
    for proposal_class in PROPOSAL_CLASSES:
        entry = proposal_classes.get(proposal_class)
        level = entry.level if entry else "l0"
        counters = entry.counters if entry else None
        total_reviewed = (counters.accepted + counters.rejected) if counters else 0
        acceptance_rate = (counters.accepted / total_reviewed) if counters and total_reviewed else None
        reject_rate = (counters.rejected / total_reviewed) if counters and total_reviewed else None
        try:
            ceiling = resolve_ceiling(proposal_class, program_id=program_id, programs_root=programs_root)
        except Exception:
            ceiling = "l2"
        remaining = "no evaluation has run yet -- run `vertex cockpit autonomy-evaluate`" if entry is None else (
            "at governance ceiling" if level == ceiling else "see last_change_reason for the most recent evaluation outcome"
        )
        rows.append(ProposalClassTrustSummary(
            proposal_class=proposal_class,
            level=level,
            permitted_action=_AUTONOMY_LEVEL_PERMITTED_ACTION.get(level, level),
            ceiling=ceiling,
            acceptance_rate=acceptance_rate,
            reject_rate=reject_rate,
            reversal_rate=None,  # no reversal telemetry exists yet (honest, not an oversight)
            review_count=total_reviewed,
            current_sample_rate=entry.sample_rate if entry else 1.0,
            last_change_reason=entry.last_change_reason if entry else "",
            remaining_evidence=remaining,
        ))
        if entry and entry.demoted_at is not None and (entry.promoted_at is None or entry.demoted_at >= entry.promoted_at):
            findings.append(CockpitFinding(
                finding_id=f"trust.{proposal_class}.demoted",
                area="trust",
                status="warn",
                summary=f"{proposal_class} autonomy was demoted to {level}.",
                detail=entry.last_change_reason,
                owner=None,
                next_command=f"vertex cockpit autonomy-evaluate --program {program_id} --class {proposal_class}",
                evidence_refs=(),
                observed_at=observed_at,
            ))

    if not proposal_classes:
        findings.append(CockpitFinding(
            finding_id="trust.autonomy_ladder.not_evaluated",
            area="trust",
            status="info",
            summary="No proposal class has been evaluated for autonomy promotion yet.",
            detail="All classes default to L0 (Section 8.15.1's upcast rule) until `vertex cockpit autonomy-evaluate` runs.",
            owner=None,
            next_command=f"vertex cockpit autonomy-evaluate --program {program_id}",
            evidence_refs=(),
            observed_at=observed_at,
        ))

    return TrustCockpitSummary(classes=tuple(rows)), findings


def _pick_next_action(findings: list[CockpitFinding]) -> str | None:
    """ADF-W1.11: the single highest-priority next action across all
    findings -- blocked beats warn; first-found wins within a tier."""
    for finding in select_cockpit_exceptions(findings):
        if finding.next_command:
            return finding.next_command
    return None


def _exception_class_for_finding(finding: CockpitFinding) -> CockpitExceptionClass:
    token = f"{finding.area}.{finding.finding_id}".lower()
    if "approval" in token or ("proposal" in token and "expir" in token):
        return CockpitExceptionClass.APPROVAL_EXPIRY
    if "intent" in token or "uncertain" in token:
        return CockpitExceptionClass.UNCERTAIN_INTENT
    if "binding" in token or "lineage" in token:
        return CockpitExceptionClass.BINDING_AMBIGUITY
    if "knowledge" in token or "correction" in token or "context_gap" in token or "context_proposal" in token:
        return CockpitExceptionClass.KNOWLEDGE_CORRECTION
    if "draft" in token or finding.area == "program":
        return CockpitExceptionClass.BLOCKED_DRAFT
    if finding.area == "source" or "source" in token:
        return CockpitExceptionClass.SOURCE_GAP
    if finding.area in {"intelligence", "trust"}:
        return (
            CockpitExceptionClass.BINDING_AMBIGUITY
            if finding.area == "intelligence"
            else CockpitExceptionClass.KNOWLEDGE_CORRECTION
        )
    return CockpitExceptionClass.RUNTIME_INCIDENT


def _revalidation_command(
    snapshot: CockpitSnapshot, finding: CockpitFinding, *, retained: bool
) -> str | None:
    if (
        not is_bare_identifier(snapshot.program_id)
        or _SAFE_CLI_TOKEN.fullmatch(snapshot.program_id) is None
        or _SAFE_CLI_TOKEN.fullmatch(finding.finding_id) is None
        or (
            snapshot.edition_id is not None
            and _SAFE_CLI_TOKEN.fullmatch(snapshot.edition_id) is None
        )
    ):
        return None
    edition = (
        f" --edition {snapshot.edition_id}"
        if snapshot.edition_id is not None
        else ""
    )
    command = (
        f"vertex cockpit explain --program {snapshot.program_id}{edition} "
        f"--finding {finding.finding_id}"
    )
    if not retained:
        return command
    if _SAFE_HASH.fullmatch(snapshot.input_hash) is None:
        return None
    return (
        f"vertex cockpit explain --program {snapshot.program_id}{edition} "
        f"--as-of {snapshot.generated_at.isoformat()} "
        f"--finding {finding.finding_id} --expect-input-hash {snapshot.input_hash}"
    )


def build_cockpit_exception_views(
    snapshot: CockpitSnapshot, *, retained: bool = False
) -> tuple[CockpitExceptionView, ...]:
    views: list[CockpitExceptionView] = []
    for finding in select_cockpit_exceptions(snapshot.findings):
        revalidation_command = _revalidation_command(snapshot, finding, retained=retained)
        safe_options: tuple[str, ...] = (
            (
                "Verify the selected retained snapshot with the read-only revalidation command.",
                "Do not execute historical guidance until current CLI/TUI checks approve its payload, "
                "authority, target, revision, audience and policy state.",
            )
            if retained
            else (
                "Re-run the read-only finding explanation against current inputs.",
                "Do not execute a recorded next command until the owning CLI/TUI revalidates payload, "
                "authority, target, revision, audience and policy state.",
            )
        )
        if revalidation_command is None:
            safe_options = (
                "A safe revalidation command is not available because the selected identifiers are not "
                "valid copyable CLI tokens.",
            )
        views.append(CockpitExceptionView(
            exception_class=_exception_class_for_finding(finding),
            finding_id=finding.finding_id,
            area=finding.area,
            status=finding.status,
            what_failed=finding.summary,
            consequence=finding.detail,
            owner=finding.owner,
            evidence_refs=finding.evidence_refs,
            snapshot_generated_at=snapshot.generated_at,
            snapshot_input_hash=snapshot.input_hash,
            confidence=None,
            safe_options=safe_options,
            expected_effect=(
                _RETAINED_EXCEPTION_REVALIDATION_EFFECT
                if retained
                else _FRESH_EXCEPTION_REVALIDATION_EFFECT
            ),
            diff_preview=None,
            next_command=finding.next_command,
            authority_required=None,
            expiry_or_escalation=None,
            revalidation_command=revalidation_command,
            observed_at=finding.observed_at,
        ))
    return tuple(views)


__all__ = ["build_cockpit_exception_views", "build_cockpit_snapshot"]
