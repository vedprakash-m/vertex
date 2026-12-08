from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
FR_ROW_RE = re.compile(r"^RVX-FR-\d+$")
T_ROW_RE = re.compile(r"^RVX-T\d+$")
_SCENARIO_MARKER_RE = re.compile(
    r"(?:pytest\.mark\.rvx_scenario\s*\(\s*[\"'](RVX-T\d+)[\"']"
    r"|rvx_scenario\s*=\s*[\"'](RVX-T\d+)[\"']"
    r"|RVX_SCENARIO\s*=\s*[\"'](RVX-T\d+)[\"'])",
    re.IGNORECASE,
)


def _table_rows(content: str, header_marker: str) -> list[list[str]]:
    lines = content.splitlines()
    header_index = next(
        (
            index
            for index, line in enumerate(lines)
            if header_marker in line and "|" in line
        ),
        None,
    )
    if header_index is None:
        return []

    rows: list[list[str]] = []
    for line in lines[header_index + 1 :]:
        stripped = line.strip()
        if not stripped:
            if rows:
                break
            continue
        if not stripped.startswith("|"):
            if rows:
                break
            continue
        if set(stripped.replace("|", "").replace("-", "").strip()) <= {""}:
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if cells and (cells[0].upper().startswith("RVX-") or header_marker.startswith("| Requirement")):
            rows.append(cells)
    return rows


def _parse_evidence_records(
    path: Path | None,
) -> dict[str, dict[str, str]]:
    if path is None:
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Unable to read evidence records: {error}") from error
    if not isinstance(data, dict):
        raise ValueError("Evidence records must be a JSON object keyed by RVX-T ID")
    records: dict[str, dict[str, str]] = {}
    for identifier, value in data.items():
        if isinstance(identifier, str) and isinstance(value, dict):
            record = {
                str(key): str(entry)
                for key, entry in value.items()
                if entry is not None
            }
            status = record.get("status")
            if status not in {"passed", "failed", "deferred", "advisory", "missing"}:
                raise ValueError(f"{identifier}: invalid evidence status {status!r}")
            if status != "missing" and not record.get("evidence"):
                raise ValueError(f"{identifier}: evidence pointer required for status {status}")
            records[identifier] = record
    return records


def _parse_scenario_references(value: str) -> list[str]:
    references: list[str] = []
    compact = value.replace("–", "-").replace("—", "-")
    for match in re.finditer(r"\bT(\d+)(?:-T(\d+))?", compact):
        start = int(match.group(1))
        end = int(match.group(2) or match.group(1))
        if start > end:
            start, end = end, start
        references.extend(f"RVX-T{number:02d}" for number in range(start, end + 1))
    return list(dict.fromkeys(references))


def _repo_test_mappings(repo_root: Path) -> dict[str, list[str]]:
    mappings: dict[str, list[str]] = {}
    tests_root = repo_root / "tests"
    if not tests_root.is_dir():
        return mappings
    for path in tests_root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {".py", ".json", ".yaml", ".md"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for marker in _SCENARIO_MARKER_RE.finditer(text):
            identifier = next((group for group in marker.groups() if group), None)
            if identifier:
                mappings.setdefault(identifier.upper(), []).append(
                    path.relative_to(repo_root).as_posix()
                )
    return mappings


def derive(
    spec_path: Path,
    *,
    repo_root: Path = REPO_ROOT,
    evidence_records: Path | None = None,
) -> dict[str, Any]:
    content = spec_path.read_text(encoding="utf-8")
    records = _parse_evidence_records(evidence_records)
    test_mappings = _repo_test_mappings(repo_root)

    fr_rows = _table_rows(content, "| Requirement | Acceptance scenarios | Gates |")
    requirements: list[dict[str, Any]] = []
    scenario_ids_by_requirement: dict[str, list[str]] = {}
    for cells in fr_rows:
        if not cells:
            continue
        requirement_match = re.search(r"RVX-FR-\d+", cells[0])
        if requirement_match is None:
            continue
        requirement = requirement_match.group(0)
        scenario_ids = re.findall(r"T\d+", cells[1])
        scenario_ids = _parse_scenario_references(cells[1])
        gates = re.findall(r"G\d+", cells[2])
        gates = [f"RVX-{gate}" for gate in gates]
        scenario_ids_by_requirement[requirement] = scenario_ids
        requirements.append(
            {
                "id": requirement,
                "acceptance_scenarios": scenario_ids,
                "gates": gates,
                "coverage": bool(scenario_ids),
                "pass_condition": "All mapped acceptance scenarios pass",
                "mapped_scenarios": len(scenario_ids),
                "result": "missing",
            }
        )

    scenario_rows = _table_rows(content, "| ID | Scenario and required assertion |")
    scenarios: list[dict[str, Any]] = []
    scenario_status: dict[str, str] = {}
    for cells in scenario_rows:
        if len(cells) < 2:
            continue
        identifier = cells[0].strip()
        if not T_ROW_RE.fullmatch(identifier):
            continue
        evidence = records.get(identifier)
        status = evidence.get("status") if evidence else None
        if status not in {"passed", "failed", "deferred", "advisory"}:
            status = "missing"
        mappings = test_mappings.get(identifier, [])
        if evidence and evidence.get("evidence"):
            mappings = [*mappings, evidence["evidence"]]
        scenarios.append(
            {
                "id": identifier,
                "pass_condition": cells[1].strip(),
                "coverage": bool(mappings),
                "mappings": sorted(set(mappings)),
                "result": status,
            }
        )
        scenario_status[identifier] = status

    for requirement in requirements:
        statuses = [
            scenario_status.get(identifier, "missing")
            for identifier in requirement["acceptance_scenarios"]
        ]
        if any(status == "failed" for status in statuses):
            requirement["result"] = "failed"
        elif any(status == "deferred" for status in statuses):
            requirement["result"] = "deferred"
        elif any(status == "advisory" for status in statuses):
            requirement["result"] = "advisory"
        elif statuses and all(status == "passed" for status in statuses):
            requirement["result"] = "passed"
        else:
            requirement["result"] = "missing"

    result_counts = {"passed": 0, "failed": 0, "deferred": 0, "advisory": 0, "missing": 0}
    for scenario in scenarios:
        result_counts[scenario["result"]] += 1

    scenario_mapped = sum(bool(scenario["coverage"]) for scenario in scenarios)
    requirement_mapped = sum(bool(requirement["coverage"]) for requirement in requirements)
    return {
        "coverage": {
            "requirements": {
                "total": len(requirements),
                "mapped": requirement_mapped,
            },
            "scenarios": {
                "total": len(scenarios),
                "mapped": scenario_mapped,
            },
        },
        "results": result_counts,
        "requirements": requirements,
        "scenarios": scenarios,
    }


def derive_launch_manifest(
    spec_path: Path,
    *,
    repo_root: Path = REPO_ROOT,
    evidence_records: Path | None = None,
) -> dict[str, Any]:
    traceability = derive(
        spec_path,
        repo_root=repo_root,
        evidence_records=evidence_records,
    )
    rows: list[dict[str, Any]] = []
    for requirement in traceability["requirements"]:
        rows.append(
            {
                "id": f"LV-M-{requirement['id']}",
                "class": "launch_requirement",
                "authority": requirement["id"],
                "snapshot_binding": "immutable run evidence snapshot",
                "assessment_binding": "RVX-D09 launch manifest",
                "metric_binding": "none",
                "test": sorted(set(
                    mapping
                    for scenario in requirement["acceptance_scenarios"]
                    for mapping in next(
                        (
                            row["mappings"]
                            for row in traceability["scenarios"]
                            if row["id"] == scenario
                        ),
                        [],
                    )
                )),
                "owner": "named owner",
                "status": requirement["result"],
            }
        )
    return {
        "schema_version": "1",
        "operating_mode": "t2",
        "coverage": traceability["coverage"],
        "rows": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Derive the RVX traceability matrix from the PRD."
    )
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--spec", type=Path, default=REPO_ROOT / "specs" / "vertex-prd.md")
    parser.add_argument("--evidence-records", type=Path)
    parser.add_argument(
        "--launch-manifest",
        type=Path,
        help="Optional output path for the PR-L9 launch manifest JSON.",
    )
    parser.add_argument("--format", choices=("human", "json"), default="human")
    args = parser.parse_args(argv)

    try:
        result = derive(
            args.spec.resolve(),
            repo_root=args.repo_root.resolve(),
            evidence_records=args.evidence_records.resolve() if args.evidence_records else None,
        )
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}")
        return 1

    if args.launch_manifest:
        manifest = derive_launch_manifest(
            args.spec.resolve(),
            repo_root=args.repo_root.resolve(),
            evidence_records=args.evidence_records.resolve() if args.evidence_records else None,
        )
        args.launch_manifest.parent.mkdir(parents=True, exist_ok=True)
        args.launch_manifest.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    if args.format == "json":
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0

    coverage = result["coverage"]
    print(
        "Requirements: "
        f"{coverage['requirements']['mapped']}/{coverage['requirements']['total']} mapped"
    )
    print(
        "Scenarios: "
        f"{coverage['scenarios']['mapped']}/{coverage['scenarios']['total']} mapped"
    )
    print(
        "Results: "
        + ", ".join(f"{status}={count}" for status, count in result["results"].items())
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
