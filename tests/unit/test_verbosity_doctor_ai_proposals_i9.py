from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from typer.testing import CliRunner

from cli import app
from src.commands import doctor as doctor_cmd
from src.commands.confirm_stages import post_confirm_artifacts
from src.core.models import Confidence, RiskLevel
from src.core.models_v2 import AIProposal, AIProposalStatus, WorkstreamSynthesis
from src.core.ai_proposal_store import (
    AI_PROPOSAL_TTL_DAYS,
    append_ai_proposal,
    load_ai_proposals,
)
from src.core.config_loader import VerbositySettings
from src.core.verbosity_enforcer import enforce_verbosity
from tests.support.synthetic_report_source import build_synthetic_report_source


def _setup_doctor_workspace(tmp_path: Path, monkeypatch) -> tuple[Path, Path]:
    workspace = tmp_path / "ws"
    build_synthetic_report_source(workspace)
    programs_root = workspace / "programs"
    editions_root = workspace / "editions"
    reports_root = workspace / "reports"
    archive_root = workspace / "archive"
    monkeypatch.setattr(doctor_cmd, "PROGRAMS_ROOT", programs_root)
    monkeypatch.setattr(doctor_cmd, "EDITIONS_ROOT", editions_root)
    monkeypatch.setattr(doctor_cmd, "REPORTS_ROOT", reports_root)
    monkeypatch.setattr(doctor_cmd, "ARCHIVE_ROOT", archive_root)
    return workspace, programs_root


def test_enforce_verbosity_flags_exec_bullet_over_max_words() -> None:
    verbosity = VerbositySettings(
        workstream_blurb_max_sentences=None,
        workstream_blurb_max_words=90,
        workstream_blurb_max_paragraphs=None,
        scorecard_summary_max_sentences=None,
        exec_summary_max_words=150,
        exec_bullet_max_words=25,
        exec_max_bullets=3,
    )
    long_bullet = "- " + " ".join(f"word{i}" for i in range(1, 32)) + "."
    ok_bullets = "- Short crisp status update [#101].\n- Second short bullet [#102]."

    ok_violations = enforce_verbosity(
        workstream_blurbs={},
        exec_summary_text=ok_bullets,
        scorecard_summaries={},
        subject_line="Weekly status",
        verbosity=verbosity,
    )
    assert ok_violations == ()

    violations = enforce_verbosity(
        workstream_blurbs={},
        exec_summary_text=long_bullet,
        scorecard_summaries={},
        subject_line="Weekly status",
        verbosity=verbosity,
    )
    assert violations, "Exec bullet exceeding exec_bullet_max_words (25) must produce a VerbosityViolation"


def test_doctor_ai_proposals_surfaces_and_fix_prunes_expired(tmp_path: Path, monkeypatch) -> None:
    _workspace, programs_root = _setup_doctor_workspace(tmp_path, monkeypatch)
    expired_ts = datetime.now(timezone.utc) - timedelta(days=AI_PROPOSAL_TTL_DAYS + 3)
    fresh_ts = datetime.now(timezone.utc) - timedelta(days=1)

    def _proposal(proposal_id: str, created_at: datetime, summary: str) -> AIProposal:
        return AIProposal(
            id=proposal_id,
            workstream_id="ws_1",
            synthesis=WorkstreamSynthesis(
                workstream_id="ws_1",
                overall_assessment=summary,
                proposed_risk=RiskLevel.MEDIUM,
                confidence=Confidence.MEDIUM,
                key_findings=(summary,),
                evidence_refs=("WI#101",),
                open_questions=(),
                recommended_actions=(),
            ),
            status=AIProposalStatus.PENDING,
            created_at=created_at,
            resolved_at=None,
            resolved_by=None,
            edition_id="acme_weekly",
            issue_number=1,
        )

    append_ai_proposal("acme", _proposal("prop-expired-i9", expired_ts, "Old stale proposal"), programs_root=programs_root)
    append_ai_proposal("acme", _proposal("prop-fresh-i9", fresh_ts, "Recent proposal"), programs_root=programs_root)

    runner = CliRunner()
    inspect_res = runner.invoke(
        app,
        ["doctor", "--edition", "acme_weekly", "--ai-proposals", "--format", "json"],
    )
    assert inspect_res.exit_code == 0, inspect_res.output
    payload = json.loads(inspect_res.output)
    assert "prop-expired-i9" in json.dumps(payload) or any(
        check.get("status") == "warn" for check in payload.get("checks", [])
    )
    # Inspect alone must not mutate pending proposals.
    pending_before = load_ai_proposals("acme", status=AIProposalStatus.PENDING, programs_root=programs_root)
    assert {p.id for p in pending_before} == {"prop-expired-i9", "prop-fresh-i9"}

    fix_res = runner.invoke(
        app,
        ["doctor", "--edition", "acme_weekly", "--ai-proposals", "--fix", "--format", "json"],
    )
    assert fix_res.exit_code == 0, fix_res.output
    pending_after = load_ai_proposals("acme", status=AIProposalStatus.PENDING, programs_root=programs_root)
    assert [p.id for p in pending_after] == ["prop-fresh-i9"]
    all_after = {p.id: p for p in load_ai_proposals("acme", programs_root=programs_root)}
    assert all_after["prop-expired-i9"].status == AIProposalStatus.EXPIRED


def test_confirm_stages_disposes_dead_learning_distillation_helper() -> None:
    assert not hasattr(post_confirm_artifacts, "record_learning_distillation"), (
        "TSD-G26: dead confirm-stage record_learning_distillation helper must be removed"
    )
    confirm_stages_dir = Path("src/commands/confirm_stages")
    assert not (confirm_stages_dir / "learning_distiller.py").exists(), (
        "TSD-G26: dead confirm_stages/learning_distiller.py module must be removed"
    )
