from __future__ import annotations

import argparse
import ast
from dataclasses import asdict, dataclass, replace
import json
from pathlib import Path
import re
import sys
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.core.magazine.normalize import compare_projection
from src.core.magazine.normalize import normalize_canvas_json
from src.core.magazine.renderer import render_reference_fixture
from src.core.magazine.store import load_edition, load_plan, resolve_issue


@dataclass(frozen=True, slots=True)
class FidelityComparison:
    name: str
    expected_differences: tuple[str, ...]
    unexpected_differences: tuple[str, ...]

    @property
    def matches(self) -> bool:
        return not self.unexpected_differences


@dataclass(frozen=True, slots=True)
class FidelityReport:
    render_digest: str
    comparisons: tuple[FidelityComparison, ...]

    @property
    def matches(self) -> bool:
        return all(comparison.matches for comparison in self.comparisons)


def _read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _oracle_controls(path: Path) -> list[object]:
    raw = _read_json(path)
    if isinstance(raw, list):
        return raw
    if isinstance(raw, Mapping):
        controls = raw.get("canvas", raw.get("controls"))
        if isinstance(controls, list):
            return controls
    raise ValueError("Builder oracle must contain a canvas control list.")


def _baseline_payload(path: Path) -> tuple[dict[str, object], str]:
    raw = _read_json(path)
    if isinstance(raw, str):
        raw = json.loads(raw)
    if not isinstance(raw, Mapping):
        raise ValueError("Baseline capture must be an object.")
    baseline = raw.get("baseline")
    if not isinstance(baseline, Mapping):
        raise ValueError("Baseline capture is missing its baseline object.")
    canvas = baseline.get("CanvasContent1")
    layout = baseline.get("LayoutWebpartsContent")
    if not isinstance(canvas, str):
        raise ValueError("Baseline CanvasContent1 must be HTML or JSON.")
    site = raw.get("site")
    if not isinstance(site, str) or not site:
        raise ValueError("Baseline capture site must be a non-empty string.")
    payload: dict[str, object] = {
        "title": str(baseline.get("Title", "")),
        "description": str(baseline.get("Description", "")),
        "canvas": canvas,
    }
    if isinstance(layout, str) and layout.strip():
        payload["layout"] = layout
    return payload, site


def compare_fidelity(
    *,
    program_root: Path,
    edition_id: str,
    issue: int,
    oracle_path: Path,
    baseline_path: Path,
) -> FidelityReport:
    edition = load_edition(program_root, edition_id)
    plan = load_plan(program_root, edition_id, issue)
    artifacts = render_reference_fixture(
        resolve_issue(program_root, edition, plan),
        "fidelity-harness-1",
    )
    canvas = json.loads(artifacts.canvas_json)
    canvas_without_title = [
        control
        for control in canvas
        if control.get("webPartId")
        != "cbe7b0a9-3504-44dd-a3a3-0e5cacd07788"
    ]
    rendered_without_title = normalize_canvas_json(
        {
            "title": edition.page.title,
            "topic": _payload_topic(artifacts),
            "description": edition.page.description,
            "banner": {
                "url": edition.page.banner.url,
                "alt": edition.page.banner.alt,
            },
            "canvas": canvas_without_title,
        },
        edition.sharepoint.site,
    )
    oracle = normalize_canvas_json(
        {
            "title": edition.page.title,
            "topic": _payload_topic(artifacts),
            "description": edition.page.description,
            "banner": {
                "url": edition.page.banner.url,
                "alt": edition.page.banner.alt,
            },
            "canvas": _oracle_controls(oracle_path),
        },
        edition.sharepoint.site,
    )
    baseline_payload, baseline_site = _baseline_payload(baseline_path)
    baseline = normalize_canvas_json(baseline_payload, baseline_site)
    if (
        baseline.sections
        and baseline.sections[0].web_parts
        and baseline.sections[0].web_parts[0].heading_level == 1
    ):
        baseline = replace(baseline, sections=baseline.sections[1:])
    return FidelityReport(
        artifacts.manifest.render_digest,
        (
            _comparison("builder-oracle", rendered_without_title, oracle),
            _comparison("active-baseline", rendered_without_title, baseline),
        ),
    )


def _payload_topic(artifacts: object) -> str:
    raw = getattr(artifacts, "payload_json")
    payload = json.loads(raw)
    topic = payload.get("topic")
    return str(topic) if isinstance(topic, str) else ""


def _comparison(
    name: str,
    expected: object,
    observed: object,
) -> FidelityComparison:
    result = compare_projection(expected, observed)  # type: ignore[arg-type]
    expected_differences: list[str] = []
    unexpected_differences: list[str] = []
    for difference in result.differences:
        target = (
            expected_differences
            if _is_expected_difference(name, difference)
            else unexpected_differences
        )
        target.append(difference)
    return FidelityComparison(
        name,
        tuple(expected_differences),
        tuple(unexpected_differences),
    )


def _is_expected_difference(name: str, difference: str) -> bool:
    path = difference.split(":", 1)[0]
    expected, observed = _difference_values(difference)
    if (
        ".elements" in path
        and ".classes" in path
        and "fontSize" in difference
    ):
        return True
    if (
        isinstance(expected, str)
        and isinstance(observed, str)
        and expected.startswith("https://")
        and observed.startswith("http://")
        and expected.removeprefix("https://") == observed.removeprefix("http://")
    ):
        return True
    if path.endswith(".text"):
        if isinstance(expected, str) and isinstance(observed, str):
            qualifier = re.compile(r" \([^()]+\)")
            if qualifier.sub("", expected) == qualifier.sub("", observed):
                return True
            evidence = re.compile(r" \u00b7 (?:measured|reported|estimated)")
            if evidence.sub("", expected) == observed:
                return True
            if name == "active-baseline" and _one_token_change(
                expected,
                observed,
            ):
                return True
    if (
        name == "active-baseline"
        and path.endswith(".styles.length")
        and isinstance(expected, int)
        and isinstance(observed, int)
        and abs(expected - observed) == 1
    ):
        return True
    return (
        name == "active-baseline"
        and path in {"title", "description"}
    )


def _one_token_change(expected: str, observed: str) -> bool:
    left = [token.strip(",:;.!?") for token in expected.split()]
    right = [token.strip(",:;.!?") for token in observed.split()]
    if abs(len(left) - len(right)) != 1:
        return False
    short, long = (left, right) if len(left) < len(right) else (right, left)
    return any(long[:index] + long[index + 1:] == short for index in range(len(long)))


def _difference_values(difference: str) -> tuple[object, object]:
    values = re.search(
        r": expected (.+), observed (.+)$",
        difference,
    )
    if values is None:
        return None, None
    try:
        return ast.literal_eval(values.group(1)), ast.literal_eval(values.group(2))
    except (SyntaxError, ValueError):
        return None, None


def report_payload(report: FidelityReport) -> dict[str, Any]:
    payload = asdict(report)
    payload["comparisons"] = [
        {
            **asdict(comparison),
            "matches": comparison.matches,
        }
        for comparison in report.comparisons
    ]
    payload["matches"] = report.matches
    return payload


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--program-root", required=True, type=Path)
    parser.add_argument("--edition", required=True)
    parser.add_argument("--issue", required=True, type=int)
    parser.add_argument("--oracle", required=True, type=Path)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    report = compare_fidelity(
        program_root=args.program_root,
        edition_id=args.edition,
        issue=args.issue,
        oracle_path=args.oracle,
        baseline_path=args.baseline,
    )
    payload = report_payload(report)
    rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    print(json.dumps(payload, ensure_ascii=True, indent=2))
    if args.output is not None:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    return 0 if report.matches else 1


if __name__ == "__main__":
    raise SystemExit(main())
