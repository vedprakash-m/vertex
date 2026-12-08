"""Derive separate RELO implementation, acceptance, and ledger progress."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
from typing import Any

import yaml


REPO_ROOT = Path(__file__).resolve().parents[1]
_PARENT_ID = re.compile(r"^RELO-W\d+\.\d+$")
_RVX_GATE_ID = re.compile(r"^RVX-G[1-8]$")
_RVX_GATE_STATUSES = frozenset({
    "missing",
    "planned",
    "partial",
    "blocked",
    "completed",
    "passed",
    "failed",
    "deferred",
    "advisory",
})

RVX_GATE_ROWS = (
    {
        "id": "RVX-G1",
        "pass_condition": "Durable private decisions, independence, ledger and manifest; RVX-FR-18 disclosure disposition",
        "blocking_result": "No activation beyond separately authorized containment; no GitHub upload with prohibited or unknown eligibility",
    },
    {
        "id": "RVX-G2",
        "pass_condition": "Every program home resolved under the approved layout; unambiguous identity/edition; scoped shared dependencies; coherent recovery proven",
        "blocking_result": "No production workspace cutover",
    },
    {
        "id": "RVX-G3",
        "pass_condition": "Honest identity/time/coverage; contract-valid metrics; explicit unresolved gaps",
        "blocking_result": "No unqualified source or metric correctness claim",
    },
    {
        "id": "RVX-G4",
        "pass_condition": "Every enabled launch-manifest consumer uses one reproducible pin/verdict and safe output gates",
        "blocking_result": "No launch-profile publication qualification",
    },
    {
        "id": "RVX-G5",
        "pass_condition": "Accountable packet/reply review; enabled-operation fault contracts and business closure proven",
        "blocking_result": "Unqualified operations remain draft/manual/disabled",
    },
    {
        "id": "RVX-G6",
        "pass_condition": "Actual AI callers qualified; matched operating cohort meets frozen quality/time/cost budgets",
        "blocking_result": "No AI-feature or launch-efficiency graduation",
    },
    {
        "id": "RVX-G7",
        "pass_condition": "Synthetic clean-clone/onboarding, package guards, caller retirement and current runbook evidence",
        "blocking_result": "Ineligible candidates cannot upload or claim completed convergence",
    },
    {
        "id": "RVX-G8",
        "pass_condition": "Scheduled or self-service authority plus fault/privacy gates pass independently",
        "blocking_result": "Base qualification does not authorize an extension",
    },
)


def _prd_gate_drift(repo_root: Path) -> list[str]:
    spec_path = repo_root / "specs" / "vertex-prd.md"
    if not spec_path.is_file():
        return []
    content = spec_path.read_text(encoding="utf-8")
    drift: list[str] = []
    for gate in RVX_GATE_ROWS:
        gate_id = gate["id"]
        marker = gate_id.replace("RVX-", "")
        gate_lines = [
            line
            for line in content.splitlines()
            if marker in line and "|" in line
        ]
        if not gate_lines:
            drift.append(f"{gate_id}: PRD gate row missing")
            continue
        pass_fragment = gate["pass_condition"].split(";")[0].strip().lower()
        if pass_fragment and pass_fragment not in gate_lines[0].lower():
            drift.append(f"{gate_id}: PRD pass condition drift")
    return drift


def _prd_gate_drift(repo_root: Path) -> list[str]:
    spec_path = repo_root / "specs" / "vertex-prd.md"
    if not spec_path.is_file():
        return []
    content = spec_path.read_text(encoding="utf-8")
    drift: list[str] = []
    for gate in RVX_GATE_ROWS:
        marker = gate["id"].replace("RVX-", "")
        expected_pass_fragment = gate["pass_condition"].split(";")[0].strip()
        gate_lines = [
            line
            for line in content.splitlines()
            if marker in line and "|" in line
        ]
        if not gate_lines:
            drift.append(f"{gate['id']}: PRD gate row missing")
            continue
        if expected_pass_fragment.lower() not in gate_lines[0].lower():
            drift.append(f"{gate['id']}: pass condition drift")
    return drift


def _ratio(completed: int, total: int) -> float:
    return round(completed / total, 4) if total else 0.0


def _summary(rows: list[dict[str, Any]]) -> dict[str, int | float]:
    completed = sum(row.get("status") == "completed" for row in rows)
    return {
        "total": len(rows),
        "completed": completed,
        "ratio": _ratio(completed, len(rows)),
        "open": len(rows) - completed,
    }


def derive(
    repo_root: Path = REPO_ROOT,
    *,
    gate_records: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    ledger_path = repo_root / "governance" / "relo-work-packages.yaml"
    try:
        document = yaml.safe_load(ledger_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:
        raise ValueError(
            f"Unable to read governance/relo-work-packages.yaml: {error}"
        ) from error
    cards = document.get("work_items") if isinstance(document, dict) else None
    if not isinstance(cards, list) or any(not isinstance(card, dict) for card in cards):
        raise ValueError("relo-work-packages.yaml must contain a work_items list")

    gate_drift = _prd_gate_drift(repo_root)
    if gate_drift:
        raise ValueError("RVX gate drift: " + "; ".join(gate_drift))

    gate_drift = _prd_gate_drift(repo_root)
    if gate_drift:
        raise ValueError("RVX gate drift: " + "; ".join(gate_drift))

    gate_cards = {
        card["id"]: card
        for card in cards
        if isinstance(card.get("id"), str) and _RVX_GATE_ID.fullmatch(card["id"])
    }
    rows = [
        card
        for card in cards
        if isinstance(card.get("id"), str)
        and not _RVX_GATE_ID.fullmatch(card["id"])
    ]
    gate_records = gate_records or {}
    rvx_gate_rows = []
    for gate in RVX_GATE_ROWS:
        gate_id = gate["id"]
        ledger_card = gate_cards.get(gate_id)
        record = gate_records.get(gate_id)
        source = record if isinstance(record, dict) else ledger_card
        status = source.get("status") if isinstance(source, dict) else None
        status = status if isinstance(status, str) else "missing"
        status = status.strip().lower()
        if status not in _RVX_GATE_STATUSES:
            raise ValueError(f"{gate_id}: invalid gate status {status!r}")
        evidence_pointer = (
            source.get("evidence")
            or source.get("evidence_pointer")
            or source.get("evidence_ref")
            if isinstance(source, dict)
            else None
        )
        applicable = (
            source.get("applicable")
            if isinstance(source, dict) and isinstance(source.get("applicable"), bool)
            else False
        )
        if status in {"completed", "passed"} and (
            not isinstance(evidence_pointer, str) or not evidence_pointer.strip()
        ):
            raise ValueError(f"{gate_id}: evidence pointer required for status {status}")
        rvx_gate_rows.append(
            {
                "id": gate_id,
                "status": status,
                "applicable": applicable,
                "evidence_pointer": evidence_pointer,
                "pass_condition": gate["pass_condition"],
                "blocking_result": gate["blocking_result"],
            }
        )
    parents = [card for card in rows if _PARENT_ID.fullmatch(card["id"])]
    children = [card for card in rows if not _PARENT_ID.fullmatch(card["id"])]
    by_id = {card["id"]: card for card in rows}

    open_parents = [card for card in parents if card.get("status") != "completed"]
    class_counts = Counter(
        str(card.get("class"))
        for card in open_parents
        if isinstance(card.get("class"), str)
    )
    unresolved_dependents: dict[str, list[str]] = defaultdict(list)
    for card in open_parents:
        dependencies = card.get("depends_on", [])
        if not isinstance(dependencies, list):
            continue
        for dependency in dependencies:
            if (
                isinstance(dependency, str)
                and dependency in by_id
                and by_id[dependency].get("status") != "completed"
            ):
                unresolved_dependents[dependency].append(card["id"])

    shared_dependencies = [
        {
            "id": identifier,
            "open_parent_blockers": len(dependents),
            "status": by_id[identifier].get("status"),
            "class": by_id[identifier].get("class"),
        }
        for identifier, dependents in unresolved_dependents.items()
    ]
    shared_dependencies.sort(
        key=lambda row: (-int(row["open_parent_blockers"]), str(row["id"]))
    )

    return {
        "all_rows": _summary(rows),
        "implementation_children": _summary(children),
        "acceptance_parents": _summary(parents),
        "acceptance_parent_by_status": dict(
            sorted(Counter(str(card.get("status")) for card in parents).items())
        ),
        "open_parent_by_class": dict(sorted(class_counts.items())),
        "shared_unresolved_dependencies": shared_dependencies,
        "open_children": sorted(
            card["id"] for card in children if card.get("status") != "completed"
        ),
        "rvx_gate_rows": rvx_gate_rows,
    }


def _show(label: str, summary: dict[str, int | float]) -> str:
    percentage = float(summary["ratio"]) * 100
    return (
        f"{label}: {summary['completed']}/{summary['total']} "
        f"({percentage:.1f}%), {summary['open']} open"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Derive non-overlapping RELO implementation and acceptance progress."
    )
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--format", choices=("human", "json"), default="human")
    args = parser.parse_args(argv)

    try:
        result = derive(args.repo_root.resolve())
    except (OSError, ValueError, yaml.YAMLError) as error:
        print(f"ERROR: {error}")
        return 1

    if args.format == "json":
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0

    print(_show("Implementation children", result["implementation_children"]))
    print(_show("Acceptance parents", result["acceptance_parents"]))
    print(
        _show(
            "All ledger rows (diagnostic only)",
            result["all_rows"],
        )
    )
    print("RVX gate rows: " + ", ".join(
        f"{row['id']}={row['status']}" for row in result["rvx_gate_rows"]
    ))
    classes = result["open_parent_by_class"]
    states = result["acceptance_parent_by_status"]
    print(
        "Acceptance parent states: "
        + ", ".join(f"{name}={count}" for name, count in states.items())
    )
    print(
        "Open parent classes: "
        + ", ".join(f"{name}={count}" for name, count in classes.items())
    )
    if result["open_children"]:
        print("Open implementation children: " + ", ".join(result["open_children"]))
    if result["shared_unresolved_dependencies"]:
        print("Shared unresolved gates:")
        for gate in result["shared_unresolved_dependencies"]:
            print(
                f"  {gate['id']}: {gate['open_parent_blockers']} dependent "
                f"parent(s), {gate['status']}/{gate['class']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
