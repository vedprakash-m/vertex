"""RELO-W2.4/W2.5: downgrade-only effective completeness projection.

Combines ``RealityCompletenessVector`` with the run's ``GatherRunManifest`` so no
live surface claims FULL completeness while any source in the run was partial,
truncated, failed or quarantined. Existing fields keep their meaning; this
projection never raises the vector's value.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from src.core.reality_completeness import RealityCompletenessVector

if TYPE_CHECKING:
    from src.core.gather_run_manifest import GatherRunManifest


def resolve_latest_committed_manifest(program_id: str, *, programs_root: Path) -> GatherRunManifest | None:
    from src.core.gather_run_manifest import (
        resolve_latest_committed_manifest as resolve,
    )

    return resolve(program_id, programs_root=programs_root)


_SOURCE_NAMES = {
    "ado": "ADO", "kusto": "Kusto", "icm": "IcM", "eml": "Email", "ics": "Calendar",
    "teams": "Teams", "workiq": "email and meetings", "engms": "Engineering docs",
    "sharepoint": "SharePoint", "analytics": "ADO analytics", "sprints": "ADO sprints",
    "pipelines": "ADO pipelines", "charts": "Charts", "email": "Email", "calendar": "Calendar",
    "transcript": "Meeting transcripts", "m365": "Microsoft 365", "manual": "Manual observation",
    "outlook": "Outlook", "lt_deck": "Leadership decks", "newsletters": "Newsletters",
    "artha_kb": "Knowledge base",
}
_SILENT_SOURCES = {"manual"}
_SOURCE_ALIASES = {
    "m365_workiq": "workiq", "sharepoint_docs": "sharepoint",
    "transcripts_export": "transcript", "transcripts": "transcript",
    "manual_observation": "manual", "operator_manual": "manual",
    "lt_decks": "lt_deck",
}


def _source_key(source: str) -> str:
    return _SOURCE_ALIASES.get(source, source)


def configured_optional_sources(program_id: str, programs_root: Path) -> tuple[str, ...]:
    from src.core.source_waiver_store import is_waiver_active, load_source_waivers

    path = programs_root / program_id / "source_contracts.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else None
    launch = document.get("launch_manifest") if isinstance(document, dict) else None
    launch = launch if isinstance(launch, dict) else {}
    optional = launch.get("optional_sources", ())
    sources = {_source_key(source) for source in optional if isinstance(source, str)} if isinstance(optional, (list, tuple)) else set()
    roles = launch.get("source_roles", {})
    if isinstance(roles, dict):
        for source, role in roles.items():
            if isinstance(role, dict):
                role = role.get("role")
            if isinstance(source, str) and role in ("optional", "optional_with_waiver", "waived"):
                sources.add(_source_key(source))
    known = set(_SOURCE_NAMES) | set(_SOURCE_ALIASES)
    if isinstance(roles, dict):
        known.update(source for source in roles if isinstance(source, str))
    for waiver in load_source_waivers(program_id, programs_root=programs_root):
        prefix, separator, source = waiver.contract_id.partition(".")
        if separator and prefix == program_id and source in known and is_waiver_active(waiver):
            sources.add(_source_key(source))
    return tuple(sorted(sources))


@dataclass(frozen=True, slots=True)
class EffectiveCompleteness:
    base: float | None
    value: float | None
    downgraded: bool
    reasons: tuple[str, ...]


def parse_effective_completeness(value: Any) -> EffectiveCompleteness | None:
    if not isinstance(value, dict):
        return None
    base, effective = value.get("base"), value.get("value")
    reasons = value.get("reasons")
    if (
        (base is not None and type(base) not in (int, float))
        or (effective is not None and type(effective) not in (int, float))
        or type(value.get("downgraded")) is not bool
        or not isinstance(reasons, (list, tuple))
        or any(not isinstance(reason, str) for reason in reasons)
    ):
        return None
    return EffectiveCompleteness(base, effective, value["downgraded"], tuple(reasons))


def render_effective_completeness(effective: EffectiveCompleteness | None) -> str:
    if effective is None:
        return "unknown (source completeness was not recorded for this issue)"
    if effective.value is None:
        unknown_population = any(
            reason.startswith(("population_unknown:", "source_unknown:", "query_evidence_missing"))
            for reason in effective.reasons
        )
        label = "unknown" if effective.base is not None or unknown_population else "unavailable"
    else:
        label = f"{effective.value:.0%}"
    if effective.reasons:
        label += f" ({', '.join(effective.reasons)})"
    return label


def source_completeness_notice(effective: EffectiveCompleteness | None) -> str | None:
    if effective is None:
        return None
    if effective.value is not None and not effective.reasons:
        return None
    sources: list[str] = []
    denied: set[str] = set()
    optional = set()
    diagnostic_partial = set()
    proven: set[str] = set()
    for reason in effective.reasons:
        prefix, _, source = reason.partition(":")
        if prefix in {"source_optional", "source_waived", "source_manual"}:
            optional.add(_source_key(source))
        elif prefix == "source_scope_unproven":
            diagnostic_partial.add(_source_key(source))
        elif prefix == "source_reads_complete":
            proven.add(_source_key(source))
    for reason in effective.reasons:
        prefix, separator, rest = reason.partition(":")
        source = rest.split(":", 1)[0] if separator else ""
        if prefix.startswith("query_"):
            source = "ado"
        if prefix in {"failed_refs", "manifest_status", "source_optional", "source_waived", "source_manual", "source_unavailable", "source_scope_unproven", "source_reads_complete", "query_oracle_weak"}:
            continue
        if not source:
            continue
        source = _source_key(source)
        if (
            source in optional or source in _SILENT_SOURCES
            or (prefix == "source_partial" and source in diagnostic_partial)
            or (prefix.startswith("checkpoint_") and source in proven)
        ):
            continue
        source_names = ("email", "meetings") if source == "workiq" else (_SOURCE_NAMES.get(source, "another source"),)
        if prefix in {"source_permission_denied", "source_unreadable", "source_unknown"}:
            denied.update(source_names)
        for name in source_names:
            if name not in sources and not any(existing.casefold() == name.casefold() for existing in sources):
                sources.append(name)
    if not sources:
        return None
    sources.sort(key=lambda name: (0 if name == "ADO" else 1 if name == "Kusto" else 3 if name == "email" else 4 if name == "meetings" else 2, name))
    if (len(sources) == 1 and denied) or (sources == ["email", "meetings"] and set(sources) <= denied):
        name = " and ".join(sources)
        name = name[0].upper() + name[1:]
        return f"{name} could not be read for this issue, so its items may be missing."
    names = sources[0] if len(sources) == 1 else f"{', '.join(sources[:-1])} and {sources[-1]}"
    if len(sources) == 1 and names != "another source" and names != "email":
        return f"Some {names} items may be missing, because we could not confirm that all of them were read."
    return f"Some items from {names} may be missing, because we could not confirm that all of them were read."


def ado_population_known(effective: EffectiveCompleteness | None) -> bool:
    if effective is None:
        return False
    return not any(
        reason.startswith(("population_unknown:ado", "source_unknown:ado", "source_unreadable:ado", "source_permission_denied:ado", "query_oracle_mismatch:"))
        or reason in {"query_evidence_missing", "manifest_missing"}
        for reason in effective.reasons
    )


def project_effective_completeness(
    vector: RealityCompletenessVector | None,
    manifest: GatherRunManifest | None,
    *,
    extra_reasons: tuple[str, ...] = (),
    optional_sources: tuple[str, ...] = (),
) -> EffectiveCompleteness:
    from src.core.gather_run_manifest import (
        GatherRunStatus,
        RequiredScopeStatus,
        is_mismatched_oracle_result,
        is_weak_oracle_result,
    )

    reasons: list[str] = list(extra_reasons)
    unavailable = {sv.surface for sv in vector.context_coverage.source_visibility if sv.status == "unavailable"} if vector else set()
    configured = {sv.surface for sv in vector.context_coverage.source_visibility if sv.status != "unavailable"} if vector else set()
    if manifest is not None:
        configured.update(entry.channel for entry in manifest.channel_outcomes)
        if manifest.query_results:
            configured.add("ado")
    unavailable.difference_update(configured)
    if manifest is None:
        if not reasons:
            reasons.append("manifest_missing")
        if "ado" not in unavailable and (not vector or "ado" in configured):
            reasons.append("population_unknown:ado")
    if vector is None:
        reasons.append("vector_unavailable")
    if vector is not None:
        reasons += [
            f"source_{sv.status}:{sv.surface}"
            for sv in vector.context_coverage.source_visibility
            if sv.status in ("partial", "unknown")
            and not (sv.surface == "ado" and sv.status == "unknown" and manifest is not None and manifest.query_results)
        ]
        if manifest is not None:
            for sv in vector.context_coverage.source_visibility:
                if (
                    sv.status == "partial" and sv.surface in {"ado", "kusto"}
                    and sv.reason and "bounded scope completeness unproven" in sv.reason
                    and any(outcome.channel == sv.surface and outcome.degraded is False for outcome in manifest.channel_outcomes)
                ):
                    reasons.append(f"source_scope_unproven:{sv.surface}")
    if manifest is not None:
        if manifest.status is not GatherRunStatus.COMMITTED:
            reasons.append(f"manifest_status:{manifest.status.value}")
        if manifest.required_scope_status is RequiredScopeStatus.PARTIAL:
            reasons.append("required_scope_partial")
        if not manifest.query_results and "ado" not in unavailable and (not vector or "ado" in configured):
            reasons.append("query_evidence_missing")
            reasons.append("population_unknown:ado")
        for entry in manifest.query_results:
            if (
                type(entry.page_count) is not int or entry.page_count <= 0
                or entry.completeness_state != "FULL" or entry.cap_reached or entry.failure_category
            ):
                reasons.append(f"population_unknown:ado:{entry.scope_id}")
            if entry.cap_reached:
                reasons.append(f"query_truncated:{entry.scope_id}")
            if (
                type(entry.page_count) is not int
                or entry.page_count <= 0
            ):
                reasons.append(f"query_page_evidence_missing:{entry.scope_id}")
            if entry.completeness_state != "FULL":
                reasons.append(f"query_incomplete:{entry.scope_id}:{entry.completeness_state}")
            if entry.failure_category:
                reasons.append(f"query_failed:{entry.scope_id}")
            if is_mismatched_oracle_result(entry.oracle_result):
                reasons.append(f"query_oracle_mismatch:{entry.scope_id}")
                reasons.append(f"population_unknown:ado:{entry.scope_id}")
            elif is_weak_oracle_result(entry.oracle_result):
                reasons.append(f"query_oracle_weak:{entry.scope_id}")
        reasons += [f"channel_degraded:{c.channel}" for c in manifest.channel_outcomes if c.degraded and c.channel not in unavailable]
        reasons += [
            reason
            for outcome in manifest.channel_outcomes
            if outcome.channel not in unavailable
            for reason in (
                (f"source_permission_denied:{outcome.channel}",)
                if outcome.source_permission_status == "denied"
                else ()
            ) + (
                (f"exact_target_partial:{outcome.channel}",)
                if outcome.exact_target_status == "partial"
                else ()
            ) + (
                (f"source_quarantine:{outcome.channel}",)
                if outcome.quarantine_status == "present"
                else ()
            ) + (
                (f"checkpoint_incomplete:{outcome.channel}",)
                if outcome.checkpoint_status == "partial"
                else ()
            )
        ]
        for outcome in manifest.channel_outcomes:
            if outcome.channel in unavailable:
                continue
            if not outcome.degraded and outcome.source_permission_status == "unknown" and outcome.exact_target_status == "unknown" and outcome.checkpoint_status == "unknown":
                continue
            if outcome.source_permission_status == "unknown":
                reasons.append(f"source_permission_unknown:{outcome.channel}")
            if outcome.exact_target_status == "unknown":
                reasons.append(f"exact_target_unknown:{outcome.channel}")
            if outcome.quarantine_status == "unknown":
                reasons.append(f"source_quarantine_unknown:{outcome.channel}")
            if outcome.checkpoint_status == "unknown":
                reasons.append(f"checkpoint_unknown:{outcome.channel}")
            if outcome.checkpoint_reseed_reasons:
                reasons.append(f"checkpoint_reseed:{outcome.channel}")
        if manifest.failed_refs:
            reasons.append(f"failed_refs:{len(manifest.failed_refs)}")
    base = vector.context_coverage.enumeration_completeness if vector is not None else None
    if manifest is not None and vector is not None and "ado" in unavailable:
        reasons = [reason for reason in reasons if not reason.startswith(("population_unknown:ado", "query_"))]
    proven: set[str] = set()
    if manifest is not None:
        if vector is not None:
            proven.update(sv.surface for sv in vector.context_coverage.source_visibility if sv.status == "complete" and sv.surface != "ado")
        if manifest.query_results and all(
            type(query.page_count) is int and query.page_count > 0
            and query.completeness_state == "FULL" and not query.cap_reached
            and not query.failure_category and not is_mismatched_oracle_result(query.oracle_result)
            for query in manifest.query_results
        ):
            proven.add("ado")
        proven.difference_update(outcome.channel for outcome in manifest.channel_outcomes if outcome.degraded is True)
        reasons += [
            f"source_reads_complete:{source}"
            for source in proven
            if any(reason.startswith("checkpoint_") and reason.partition(":")[2] == source for reason in reasons)
        ]
    affected = {
        "ado" if reason.startswith("query_") else reason.partition(":")[2].split(":", 1)[0]
        for reason in reasons
    }
    reasons += [f"source_optional:{_source_key(source)}" for source in optional_sources if _source_key(source) in affected]
    ordered = tuple(sorted(set(reasons)))
    population_unknown = any(reason.startswith("population_unknown:") for reason in ordered)
    diagnostic_partial = {reason.partition(":")[2] for reason in ordered if reason.startswith("source_scope_unproven:")}
    optional = {_source_key(reason.partition(":")[2]) for reason in ordered if reason.startswith("source_optional:")}
    proven = {_source_key(reason.partition(":")[2]) for reason in ordered if reason.startswith("source_reads_complete:")}
    reader_reasons = [
        reason for reason in ordered
        if reason.partition(":")[0] not in {"query_oracle_weak", "source_optional", "source_scope_unproven", "source_reads_complete"}
        and not (reason.startswith("source_partial:") and reason.partition(":")[2] in diagnostic_partial)
        and not (reason.startswith("checkpoint_") and reason.partition(":")[2] in proven)
        and not (reason.partition(":")[0].startswith("query_") and "ado" in optional)
        and not (reason.partition(":")[2].split(":", 1)[0] in optional)
        and not (reason == "manifest_missing" and vector is not None and "ado" in unavailable)
    ]
    value = None if reader_reasons and base is not None and (base >= 1.0 or base <= 0.0 or population_unknown) else base
    return EffectiveCompleteness(base=base, value=value, downgraded=value != base, reasons=ordered)


def load_effective_completeness(
    vector: RealityCompletenessVector | None, program_id: str, *, programs_root: Path
) -> EffectiveCompleteness:
    """Resolve the latest committed manifest and project; unreadable evidence is a reason."""
    try:
        manifest = resolve_latest_committed_manifest(program_id, programs_root=programs_root)
    except (OSError, ValueError, KeyError, TypeError):
        return project_effective_completeness(vector, None, extra_reasons=("manifest_unreadable",), optional_sources=configured_optional_sources(program_id, programs_root))
    return project_effective_completeness(vector, manifest, optional_sources=configured_optional_sources(program_id, programs_root))


__all__ = [
    "EffectiveCompleteness", "ado_population_known", "configured_optional_sources", "load_effective_completeness", "parse_effective_completeness",
    "project_effective_completeness", "render_effective_completeness", "source_completeness_notice",
]
