from __future__ import annotations

import json
from pathlib import Path
import shutil

import yaml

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


def test_about_only_latest_item_does_not_render_as_update_row(tmp_path: Path) -> None:
    program_root = tmp_path / "acme"
    shutil.copytree(FIXTURE_ROOT, program_root)
    plan_path = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "plan.yaml"
    )
    plan_payload = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    plan_payload["slots"]["adoption"] = []
    plan_payload["about_latest"]["team-a"] = "itm-update"
    plan_path.write_text(
        yaml.safe_dump(plan_payload, sort_keys=False),
        encoding="utf-8",
    )
    edition = load_edition(program_root, "acme_wins")
    plan = load_plan(program_root, "acme_wins", 1)

    artifacts = render_issue(
        resolve_issue(program_root, edition, plan),
        (GateResult(gate_id="MG-1", passed=True),),
        "1.0.0",
    )
    canvas_html = "".join(
        str(control.get("innerHTML", ""))
        for control in json.loads(artifacts.canvas_json)
    )

    assert "<strong>Reused:</strong>" not in canvas_html
    assert "The review loop was reused in a second workflow." in canvas_html
