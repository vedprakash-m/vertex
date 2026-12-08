from __future__ import annotations

import ast
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from src.ai._pipeline import AIPipelineError, process_generated_text
from src.core.models import Revision, RiskLevel, WorkItem


_REPO_ROOT = Path(__file__).resolve().parents[2]

_NARRATIVE_CALLER_PATHS: tuple[str, ...] = (
    "src/ai/anticipation_engine.py",
    "src/ai/blurb_generator.py",
    "src/ai/context_synthesizer.py",
    "src/ai/decision_brief_advisor.py",
    "src/ai/dependency_blast_radius_generator.py",
    "src/ai/draft_reviewer.py",
    "src/ai/exec_summary_drafter.py",
    "src/ai/governance_decision_brief_generator.py",
    "src/ai/program_synthesizer.py",
    "src/ai/risk_proposal_generator.py",
    "src/ai/summary_generator.py",
    "src/ai/synthesizer.py",
    "src/ai/top_three_candidate_generator.py",
    "src/commands/report_lookback.py",
)


def test_every_narrative_caller_passes_allowed_items_to_process_generated_text() -> None:
    violations: list[str] = []

    for rel_path in _NARRATIVE_CALLER_PATHS:
        file_path = _REPO_ROOT / rel_path
        tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=rel_path)
        calls = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "process_generated_text"
        ]
        assert calls, f"Expected process_generated_text call in narrative module {rel_path}"
        for call in calls:
            has_allowed_items_kw = any(kw.arg == "allowed_items" for kw in call.keywords)
            has_positional_allowed = len(call.args) >= 2
            if not (has_allowed_items_kw or has_positional_allowed):
                violations.append(f"{rel_path}:{call.lineno}")

    assert violations == [], (
        "TSD-G01: narrative callers of process_generated_text must pass allowed_items "
        "(grounding stage skipped otherwise): " + ", ".join(violations)
    )


def test_process_generated_text_enforces_grounding_when_allowed_items_supplied() -> None:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    allowed = (
        WorkItem(
            id=101,
            type="Feature",
            title="Deployment readiness",
            state="Active",
            assigned_to="Owner One",
            assigned_to_email="owner1@example.test",
            area_path="ExampleProject\\Acme\\Deployment",
            iteration_path="ExampleProject\\Sprint 1",
            target_date=date(2026, 6, 15),
            risk_level=RiskLevel.MEDIUM,
            tags=["acme"],
            custom_fields={},
            revisions=[
                Revision(
                    work_item_id=101,
                    rev_number=1,
                    changed_by="Owner One",
                    changed_by_email="owner1@example.test",
                    changed_date=now,
                    fields_changed={"State": ("Proposed", "Active")},
                )
            ],
            comments=[],
            fetched_at=now,
        ),
    )

    grounded = process_generated_text(
        "Deployment readiness is on track [#101]. Uncited speculation without evidence.",
        allowed_items=allowed,
    )
    assert "[#101]" in grounded.text
    assert "Uncited speculation" not in grounded.text
    assert grounded.cited_work_item_ids == (101,)

    with pytest.raises(AIPipelineError, match="invalid work item citations"):
        process_generated_text("Fabricated claim [#999999].", allowed_items=allowed)
