from __future__ import annotations

import json
from pathlib import Path

from src.core.magazine.models import GateResult
from src.core.magazine.renderer import render_issue
from src.core.magazine.store import load_edition, load_plan, resolve_issue


FIXTURE_ROOT = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "magazine"
    / "acme"
)


def test_renderer_consumes_resolved_store_fixture() -> None:
    edition = load_edition(FIXTURE_ROOT, "acme_wins")
    plan = load_plan(FIXTURE_ROOT, "acme_wins", 1)
    issue = resolve_issue(FIXTURE_ROOT, edition, plan)

    artifacts = render_issue(
        issue,
        (GateResult(gate_id="MG-1", passed=True),),
        "1.0.0",
    )

    canvas = json.loads(artifacts.canvas_json)
    assert artifacts.edition_id == "acme_wins"
    assert artifacts.render_mode.value == "issue"
    assert len(artifacts.manifest.render_digest) == 64
    assert any(
        control.get("innerHTML", "").startswith("<h2>Featured win</h2>")
        for control in canvas
    )
    assert any(
        control.get("position", {}).get("sectionFactor") == 12
        and "A clearer handoff" in control.get("innerHTML", "")
        for control in canvas
    )
