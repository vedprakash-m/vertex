"""Chat-recorded status confirmation and named force policy."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.core.exceptions import ConfirmError
from src.core.manifest_writer import hash_content, hash_jsonable
from src.core.quality_gates import GateEvaluation

CHOICE_LABEL = "owner choice recorded by agent in chat"
REASONS = {
    "FRESHNESS_DEFERRED": ("Freshness check deferred", {"QG-1"}),
    "ADO_DATE_UNVERIFIED": ("ADO date unverified", {"QG-1", "QG-9"}),
    "ACTION_DATE_MISSING": ("Action due date missing", {"QG-15"}),
    "EDITORIAL_WARNING": ("Editorial warning accepted", {"QG-2", "QG-18"}),
    "OTHER_POLICY_APPROVED": ("Other policy approved", set()),
}
HASH = re.compile(r"sha256:[0-9a-f]{64}")


def timestamp(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ConfirmError("Invalid choice timestamp; use UTC ISO-8601.")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise ConfirmError("Invalid choice timestamp; use UTC ISO-8601.") from error
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ConfirmError("Invalid choice timestamp; use UTC ISO-8601.")
    return parsed.astimezone(timezone.utc)  # noqa: UP017


def validate_choice(choice: Mapping[str, Any] | None, *, option: str = "Confirm issue", edition: str | None = None, issue: int | None = None, version: str | None = None) -> dict[str, Any]:
    if not isinstance(choice, Mapping):
        raise ConfirmError("A real confirmation requires an owner choice recorded by agent in chat.")
    if not all(isinstance(choice.get(key), str) and choice[key].strip() for key in ("who", "when", "question", "option")):
        raise ConfirmError("Invalid owner choice: who, when, question and option are required.")
    if choice["option"] != option and not (option == "Confirm issue" and choice["option"] == "Yes, this is final"):
        raise ConfirmError(f"Owner choice must be {option!r}.")
    if not isinstance(choice.get("edition"), str) or not choice["edition"].strip() or type(choice.get("issue")) is not int or choice["issue"] < 1 or not isinstance(choice.get("version"), str) or HASH.fullmatch(choice["version"]) is None:
        raise ConfirmError("Owner choice must include edition, issue and a valid version hash.")
    if (edition is not None and choice["edition"] != edition) or (issue is not None and choice["issue"] != issue) or (version is not None and choice["version"] != version):
        raise ConfirmError("Owner choice edition, issue or version does not match this confirmation.")
    when = timestamp(choice["when"])
    if when > datetime.now(timezone.utc) + timedelta(minutes=5):  # noqa: UP017
        raise ConfirmError("Owner choice timestamp is in the future.")
    return {**{key: choice[key] for key in ("who", "when", "question", "option", "edition", "issue", "version")}, "label": CHOICE_LABEL}


def parse_forces(values: Sequence[str]) -> dict[str, str]:
    forces: dict[str, str] = {}
    for value in values:
        if value.count(":") != 1:
            raise ConfirmError("Force selection must name a gate and reason: GATE:REASON.")
        gate, reason = value.split(":")
        if reason not in REASONS:
            raise ConfirmError(f"Unknown force reason code: {reason}.")
        if gate in forces:
            raise ConfirmError(f"Duplicate force gate: {gate}.")
        forces[gate] = reason
    return forces


def force_results(gates: Sequence[GateEvaluation], forces: Mapping[str, str]) -> tuple[tuple[GateEvaluation, ...], tuple[GateEvaluation, ...]]:
    for gate, reason in forces.items():
        matching = next((result for result in gates if result.gate_id == gate and not result.passed), None)
        if matching is None:
            raise ConfirmError(f"Named force gate is not a current failure: {gate}.")
        if not matching.forceable or matching.exit_code <= 1:
            raise ConfirmError(f"Named gate is hard or not forceable: {gate}.")
        if gate == "QG-3":
            raise ConfirmError("QG-3 requires section approval; it cannot be forced.")
        if gate not in REASONS.get(reason, ("", set()))[1]:
            raise ConfirmError(f"Force reason {reason} is not allowed for gate {gate}.")
    selected = tuple(gate for gate in gates if not gate.passed and gate.gate_id in forces)
    blocked = tuple(gate for gate in gates if not gate.passed and gate.gate_id not in forces and gate.exit_code > 1)
    return selected, blocked


def validate_forces(forces: Mapping[str, str], gates: Sequence[GateEvaluation], *, now: datetime, decided_at: datetime) -> None:
    force_results(gates, forces)
    if now >= decided_at + timedelta(hours=24):
        raise ConfirmError("Force choice expired; choose a new reason or keep it blocked.")


def require_version(expected: str | None, current: str) -> None:
    if not isinstance(expected, str) or HASH.fullmatch(expected) is None:
        raise ConfirmError("A valid approved version hash is required.")
    if expected != current:
        raise ConfirmError("The confirmation version changed since the owner saw it; review the new version.")


def candidate_hash(html: bytes, markdown: bytes, eml: bytes, evidence: Any) -> str:
    return hash_jsonable({"html": hash_content(html), "markdown": hash_content(markdown), "eml": hash_content(eml), "evidence": hash_jsonable(evidence)})


def read_candidate(html: Path, markdown: Path, eml: Path, evidence: Any) -> str:
    return candidate_hash(html.read_bytes(), markdown.read_bytes(), eml.read_bytes(), evidence)


def gate_details(gate: GateEvaluation, report: Any, programs_root: Path | None = None) -> list[dict[str, Any]]:
    if gate.gate_id == "QG-1":
        from src.core.ado_semantics import work_item_changed_date

        items = {item.id: item for item in report.items}
        rows = []
        for item in report.freshness.items:
            if item.severity != "block":
                continue
            work_item = items.get(item.work_item_id)
            changed = work_item_changed_date(work_item) if work_item is not None else None
            date = work_item.target_date if work_item is not None and work_item.target_date is not None else changed.date() if changed is not None else None
            rows.append({"id": item.work_item_id, "date": date.isoformat() if date is not None else None, "rule": item.rule_id})
        return rows
    if gate.gate_id == "QG-9":
        from src.core.quality_gates.operational import has_overdue_target
        return [{"id": item.id, "date": item.target_date.isoformat()} for item in report.items if has_overdue_target(item, report.ado_data_as_of.date())]
    if gate.gate_id == "QG-15":
        from src.core.models_v2 import ActionStatus
        from src.core.quality_gates.current_state import load_current_actions
        if programs_root is None or not hasattr(report, "program"):
            return []
        actions = load_current_actions(report.program.id, programs_root=programs_root)
        return [{"id": action.id, "date": action.due_date.isoformat() if action.due_date else None, "owner": action.owner_alias}
                for action in actions if action.status in {ActionStatus.OPEN, ActionStatus.IN_PROGRESS}
                and (not action.owner_alias.strip() or action.owner_alias.strip().lower() == "unknown" or action.due_date is None)]
    return []


def blockers(gates: Sequence[GateEvaluation], report: Any, failures: Sequence[str], forces: Mapping[str, str], programs_root: Path | None = None) -> list[dict[str, Any]]:
    rows = []
    for gate in gates:
        if gate.passed or gate.exit_code <= 1:
            continue
        details = gate_details(gate, report, programs_root)
        sections = []
        if gate.gate_id == "QG-3":
            from src.core.models import ReviewState
            sections = [section.section_id for section in report.review_status.sections if section.state not in {ReviewState.APPROVED, ReviewState.SKIPPED_NO_DELTA}]
        rows.append({
            "gate": gate.gate_id, "message": gate.message, "items": details,
            "forceable": gate.forceable and gate.gate_id != "QG-3", "can_publish_openly": gate.forceable and gate.gate_id != "QG-3",
            "reasons": [code for code, (_, allowed) in REASONS.items() if gate.gate_id in allowed and gate.gate_id != "QG-3"],
            "selected": gate.gate_id in forces,
            "selected_reason": forces.get(gate.gate_id),
            **({"sections": sections} if gate.gate_id == "QG-3" else {}),
        })
    known = {gate.message for gate in gates}
    for failure in failures:
        if failure not in known:
            rows.append({"gate": None, "message": failure, "items": [], "forceable": False, "can_publish_openly": False, "reasons": [], "selected": False})
    return rows


def force_record(forces: Mapping[str, str], gates: Sequence[GateEvaluation], report: Any, *, actor: str, decided_at: datetime, version: str, programs_root: Path | None = None) -> dict[str, Any]:
    return {
        "schema_version": 1, "actor": actor, "candidate_hash": version, "decided_at": decided_at.isoformat(),
        "expires_at": (decided_at + timedelta(hours=24)).isoformat(), "label": CHOICE_LABEL,
        "gates": [{
            "gate": gate.gate_id, "reason_code": forces[gate.gate_id], "affected_items": gate_details(gate, report, programs_root),
            "gate_fingerprint": hash_jsonable({"gate": asdict(gate), "items": gate_details(gate, report, programs_root)}),
        } for gate in gates if gate.gate_id in forces],
    }


def notice(gates: Sequence[GateEvaluation], report: Any, forces: Mapping[str, str], programs_root: Path | None = None) -> str:
    messages = []
    overdue = {row["id"] for gate in gates if gate.gate_id == "QG-9" and gate.gate_id in forces for row in gate_details(gate, report, programs_root)}
    for gate in gates:
        if gate.gate_id not in forces:
            continue
        details = gate_details(gate, report, programs_root)
        if gate.gate_id == "QG-9":
            count = len(details)
            messages.append(f"{count} target date{'s are' if count != 1 else ' is'} past due and {'have' if count != 1 else 'has'} not been updated.")
        elif gate.gate_id == "QG-1":
            count = len({row["id"] for row in details} - overdue)
            if count:
                messages.append(f"{count} item{'s need' if count != 1 else ' needs'} a current freshness check.")
        elif gate.gate_id == "QG-15":
            messages.append("An open action has no due date.")
        else:
            messages.append(gate.message)
    return " ".join(messages)
