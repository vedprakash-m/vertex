from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from src.core._db import open_program_db
from src.core.dependency_graph import load_dependencies
from src.core.edition_resolver import PROGRAMS_ROOT
from src.core.exceptions import ConfigError
from src.core.fact_db_root import _resolve_fact_db_root
from src.core.milestone_engine import load_milestones
from src.core.models import RiskLevel
from src.core.models_v2 import DependencyScheduleStatus, DependencyStatus
from src.core.overrides_store import load_latest_program_overrides
from src.core.program_verdict import load_latest_program_verdict
from src.core.reality_store import get_program_reality_db_path

_RANK = {RiskLevel.DONE: 0, RiskLevel.LOW: 1, RiskLevel.UNKNOWN: 2, RiskLevel.MEDIUM: 3, RiskLevel.HIGH: 4, RiskLevel.BLOCKED: 5}
_ADVERSE = {"failed", "broken", "reverted", "withdrawn", "ineffective", "not_met", "missed"}
_HISTORY = ("fact.conflict", "decision.lifecycle", "dependency.lifecycle", "risk.lifecycle", "action.lifecycle", "claim.lifecycle", "intervention.lifecycle")


@dataclass(frozen=True, slots=True)
class HealthExplanation:
    program: str
    issue: int | None
    today: str
    proposed: str
    reasons: tuple[str, ...]
    warnings: tuple[str, ...]
    codes: tuple[str, ...]

    def payload(self) -> dict[str, object]:
        return {
            "program": self.program, "issue": self.issue, "today": self.today, "proposed": self.proposed,
            "reasons": list(self.reasons), "warnings": list(self.warnings), "detail": {"codes": list(self.codes)},
        }


def _issue(path: Path) -> int | None:
    match = re.search(r"issue_(\d+)", path.name)
    return int(match.group(1)) if match else None


def _selected_manifest(program: str, root: Path, issue: int | None, edition: str | None) -> tuple[Path | None, dict]:
    if issue is None:
        return None, {}
    base = root / program
    paths = sorted((base / "publications").glob(f"*/issue_{issue:03d}/issue_{issue:03d}.manifest.json"))
    paths += sorted((base / "archive").glob(f"*/manifests/issue_{issue:03d}.json"))
    for path in paths:
        if edition is not None and edition not in path.parts:
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict):
            return path, payload
    return None, {}


def health_surfaces(program: str, *, programs_root: Path = PROGRAMS_ROOT, issue: int | None = None, edition: str | None = None) -> tuple[dict[str, str], list[str], list[str], list[str]]:
    selected_path, selected = _selected_manifest(program, programs_root, issue, edition)
    try:
        latest = load_latest_program_verdict(program, programs_root=programs_root)
    except (ConfigError, OSError, UnicodeError):
        latest = None
    if selected_path is None and latest is not None:
        selected_path = latest.manifest_path
        try:
            selected = json.loads(selected_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            selected = {}
    metadata = selected.get("metadata") if isinstance(selected, dict) else None
    comparison = metadata.get("program_verdict_comparison") if isinstance(metadata, dict) else None
    report = comparison.get("report_risk") if isinstance(comparison, dict) else None
    report = report if isinstance(report, str) else "unknown"
    retained = latest.health.value if latest is not None else "unknown"
    cockpit = {"blocked": "red", "high": "red", "medium": "yellow", "low": "green", "done": "green", "unknown": "unknown"}[retained]
    expected = " (expected, from the shared saved rating)"
    surfaces = {"report": report, "status": "not shown", "cockpit": cockpit + expected, "brief": retained + expected, "escalate": retained + expected, "review": retained + expected}
    differences = []
    codes = []
    notes = ["Surface comparison is partial."]
    if report != retained:
        differences.append(f"Report shows {report}; the shared saved rating is {retained}.")
        codes.append("report_differs")
    if latest is not None and selected_path is not None and latest.manifest_path != selected_path:
        differences.append("The shared surfaces use a different saved issue from the requested issue.")
        codes.append("different_issue")
    notes.append("Status does not show a program rating.")
    return surfaces, differences, codes, notes


def _history(program: str, root: Path) -> tuple[list[dict], list[dict], str | None]:
    path = get_program_reality_db_path(program, db_root=_resolve_fact_db_root(root))
    if not path.is_file():
        return [], [], "history_unavailable"
    try:
        with open_program_db(path, read_only=True) as connection:
            rows = connection.execute(
                "SELECT fact_type, payload_json, entity_refs_json FROM program_fact_revisions "
                "WHERE program_id=? AND review_state='accepted'", (program,),
            ).fetchall()
    except sqlite3.Error:
        return [], [], "history_unavailable"
    conflicts: list[dict] = []
    outcomes: list[dict] = []
    malformed = False
    for family, raw, refs in rows:
        if family not in _HISTORY:
            continue
        try:
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise TypeError
            if isinstance(refs, str):
                refs = json.loads(refs)
            if not isinstance(refs, list):
                raise TypeError
        except (TypeError, ValueError):
            malformed = True
            continue
        if family == "fact.conflict" and not payload.get("resolved"):
            conflicts.append({"target": payload.get("target_natural_key"), "refs": refs})
        elif family != "fact.conflict":
            outcomes.append(payload)
    return conflicts, outcomes, "history_unreadable" if malformed else None


def explain_health(program: str, *, programs_root: Path = PROGRAMS_ROOT, as_of: datetime | None = None, issue: int | None = None, edition: str | None = None) -> HealthExplanation:
    clock = as_of or datetime.now(timezone.utc)  # noqa: UP017
    reasons: list[str] = []
    warnings: list[str] = []
    codes: list[str] = []
    try:
        published = load_latest_program_verdict(program, programs_root=programs_root)
    except (ConfigError, OSError, UnicodeError):
        published = None
        warnings.append("The saved rating could not be read; today's rating is unknown.")
        codes.append("saved_unreadable")
    baseline = published.health if published is not None else RiskLevel.UNKNOWN
    proposed = baseline
    if issue is not None:
        _, selected = _selected_manifest(program, programs_root, issue, edition)
        metadata = selected.get("metadata") if isinstance(selected, dict) else None
        observation = metadata.get("program_verdict_observation") if isinstance(metadata, dict) else None
        verdict = observation.get("verdict") if isinstance(observation, dict) else None
        raw = verdict.get("health") if isinstance(verdict, dict) else None
        try:
            baseline = RiskLevel(raw) if isinstance(raw, str) else RiskLevel.UNKNOWN
        except ValueError:
            baseline = RiskLevel.UNKNOWN
        proposed = baseline
    issue = issue if issue is not None else _issue(published.manifest_path) if published is not None else None
    conflicts, outcomes, history_code = _history(program, programs_root)
    if history_code is not None:
        warnings.append("Optional history is unreadable or unavailable; its evidence is unknown.")
        codes.append(history_code)
    try:
        dependencies = load_dependencies(program, programs_root=programs_root)
    except (ConfigError, OSError, UnicodeError, ValueError):
        dependencies = ()
        warnings.append("Dependency evidence could not be read; it is unknown.")
        codes.append("dependencies_unreadable")
    disputed = {
        str(ref).removeprefix("DEPENDENCY:") for conflict in conflicts
        for ref in conflict["refs"] if isinstance(ref, str) and ref.startswith("DEPENDENCY:")
    } | {
        str(conflict["target"]).removeprefix("dependency:") for conflict in conflicts
        if isinstance(conflict["target"], str) and conflict["target"].startswith("dependency:")
    }
    for dependency in dependencies:
        if dependency.id in disputed:
            proposed = max((proposed, RiskLevel.UNKNOWN), key=_RANK.__getitem__)
            reasons.append("A dependency is disputed; its effect is unknown.")
            codes.append("dependency_disputed")
            continue
        if dependency.status == DependencyStatus.RESOLVED:
            continue
        if dependency.status == DependencyStatus.BROKEN or dependency.schedule_status == DependencyScheduleStatus.BLOCKED:
            proposed = max((proposed, RiskLevel.HIGH), key=_RANK.__getitem__)
            reasons.append("A dependency is broken or blocked.")
            codes.append("dependency_blocked")
        elif dependency.schedule_status in {DependencyScheduleStatus.AT_RISK, DependencyScheduleStatus.SLIPPED}:
            proposed = max((proposed, RiskLevel.MEDIUM), key=_RANK.__getitem__)
            reasons.append("A dependency is at risk or slipped.")
            codes.append("dependency_at_risk")
    try:
        milestones = load_milestones(program, programs_root=programs_root)
    except (ConfigError, OSError, UnicodeError):
        milestones = ()
        warnings.append("Completion evidence could not be read; it is unknown.")
        codes.append("completion_unreadable")
    if milestones:
        try:
            payload = json.loads(published.manifest_path.read_text(encoding="utf-8")) if published is not None else {}
            observation = payload.get("metadata", {}).get("program_verdict_observation", {})
            assessments = observation.get("inputs", {}).get("milestone_assessments") or ()
            by_id = {row.get("milestone_id"): row for row in assessments if isinstance(row, dict)}
        except (OSError, UnicodeError, ValueError, AttributeError):
            by_id = {}
        for milestone in milestones:
            row = by_id.get(milestone.id)
            if row is None or row.get("blocked_criteria") or (milestone.exit_criteria and row.get("computed_health") == "completed" and row.get("completion_date") is None):
                proposed = max((proposed, RiskLevel.UNKNOWN), key=_RANK.__getitem__)
                reasons.append("Required completion validation is unknown.")
                codes.append("completion_unknown")
    try:
        document = load_latest_program_overrides(program, programs_root=programs_root)
    except (ConfigError, OSError, UnicodeError, ValueError):
        document = None
        warnings.append("Recorded overrides could not be read; they are unknown.")
        codes.append("overrides_unreadable")
    active = []
    for scorecard in document.scorecards if document is not None else ():
        for dimension in scorecard.dimensions:
            if dimension.risk is None or dimension.hide_from_scorecard:
                continue
            if dimension.expiry_date is not None and dimension.expiry_date < clock.date():
                reasons.append("A recorded override expired.")
                codes.append("override_expired")
                continue
            active.append(dimension.risk)
            codes.append("human_override_active")
    if active:
        proposed = max((proposed, *active), key=_RANK.__getitem__)
        area_word = "area" if len(active) == 1 else "areas"
        reasons.append(f"A recorded human override is active for {len(active)} {area_word}.")
    if conflicts:
        reasons.append("Some evidence is disputed; its effect is unknown.")
        codes.append("evidence_disputed")
    if any(str(row.get("status") or row.get("outcome") or "").lower() in _ADVERSE for row in outcomes):
        if not active:
            proposed = max((proposed, RiskLevel.MEDIUM), key=_RANK.__getitem__)
        reasons.append("A prior outcome was adverse.")
        codes.append("horizon_outcome_adverse")
    if published is not None:
        try:
            payload = json.loads(published.manifest_path.read_text(encoding="utf-8"))
            inputs = payload["metadata"]["program_verdict_observation"].get("inputs", {})
            assessments = inputs.get("risk_assessments") if isinstance(inputs, dict) else None
        except (OSError, UnicodeError, ValueError, KeyError, TypeError, AttributeError):
            assessments = None
        if isinstance(assessments, list):
            for assessment in assessments:
                if not isinstance(assessment, dict):
                    warnings.append("Risk evidence could not be read; it is unknown.")
                    codes.append("trust_unreadable")
                    continue
                if assessment.get("disputed"):
                    if _RANK[proposed] < _RANK[RiskLevel.UNKNOWN]:
                        proposed = RiskLevel.UNKNOWN
                    reasons.append("Risk evidence is disputed; its effect is unknown.")
                    codes.append("risk_disputed")
                if assessment.get("truth_level") in {"raw_observed", "source_validated"}:
                    reasons.append("Some risk evidence has lower trust.")
                    codes.append("lower_trust_risk")
        for code in published.evidence_gap_codes:
            if "trust" in code or "disputed" in code:
                reasons.append("Evidence trust or disagreement is unknown.")
                codes.append(code)
    return HealthExplanation(program, issue, baseline.value, proposed.value, tuple(dict.fromkeys(reasons)), tuple(dict.fromkeys(warnings)), tuple(dict.fromkeys(codes)))
