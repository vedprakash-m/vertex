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


def derive(repo_root: Path = REPO_ROOT) -> dict[str, Any]:
    ledger_path = repo_root / "governance" / "relo-work-packages.yaml"
    document = yaml.safe_load(ledger_path.read_text(encoding="utf-8"))
    cards = document.get("work_items") if isinstance(document, dict) else None
    if not isinstance(cards, list) or any(not isinstance(card, dict) for card in cards):
        raise ValueError("relo-work-packages.yaml must contain a work_items list")

    rows = [card for card in cards if isinstance(card.get("id"), str)]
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
