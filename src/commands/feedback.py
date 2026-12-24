"""Human-reviewed governed correction proposals."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import typer

# ruff: noqa: B008, UP017
from src.core.governed_feedback_lifecycle import (
    EvaluationKind,
    FeedbackSliceResult,
    GovernedFeedbackProposal,
    approve_feedback_proposal,
    load_feedback_proposal,
    load_feedback_proposals,
    promote_feedback_proposal,
    record_feedback_evaluation,
    record_shadow_result,
)
from src.core.workspace_paths import PROGRAMS_ROOT

app = typer.Typer(help="Review governed correction proposals without changing runtime behavior.")


@app.command("review")
def review(
    program: str = typer.Option(..., "--program"),
    proposal: str | None = typer.Option(None, "--proposal", "--proposal-id"),
    format: str = typer.Option("text", "--format"),
    programs_root: Path = typer.Option(PROGRAMS_ROOT, "--programs-root", hidden=True),
) -> None:
    if format not in {"text", "json"}:
        raise typer.BadParameter("--format must be text or json.")
    try:
        records: tuple[GovernedFeedbackProposal, ...]
        if proposal is not None:
            records = (load_feedback_proposal(program, proposal, programs_root=programs_root),)
        else:
            records = load_feedback_proposals(program, programs_root=programs_root)
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    if format == "json":
        payload = _payload(records[0]) if proposal is not None else [_payload(record) for record in records]
        typer.echo(json.dumps(payload, indent=2, default=str))
        return
    if not records:
        typer.echo("No governed feedback proposals.")
    for record in records:
        evaluations = ",".join(f"{item.kind.value}={'passed' if item.passed else 'failed'}" for item in record.evaluations)
        typer.echo(f"{record.proposal_id} subject={record.subject} status={record.status.value} version={record.version} owner={record.owner} evaluations={evaluations or '-'}")
        if any(item.evidence_verification for item in record.evaluations):
            typer.echo("Evidence hash: supplied, not independently verified.")


@app.command("evaluate")
def evaluate(
    program: str = typer.Option(..., "--program"),
    proposal: str = typer.Option(..., "--proposal", "--proposal-id"),
    kind: EvaluationKind = typer.Option(..., "--kind"),
    evidence: Path = typer.Option(..., "--evidence"),
    evidence_hash: str = typer.Option(..., "--evidence-hash"),
    programs_root: Path = typer.Option(PROGRAMS_ROOT, "--programs-root", hidden=True),
) -> None:
    try:
        result = record_feedback_evaluation(
            program, proposal_id=proposal, kind=kind, programs_root=programs_root,
            **_evidence(evidence, evidence_hash, kind, proposal=load_feedback_proposal(program, proposal, programs_root=programs_root)),
        )
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    _show_transition(result)
    typer.echo("Evidence hash: supplied, not independently verified.")


@app.command("approve")
def approve(
    program: str = typer.Option(..., "--program"),
    proposal: str = typer.Option(..., "--proposal", "--proposal-id"),
    approved_by: str = typer.Option(..., "--approved-by"),
    actor_role: str | None = typer.Option(None, "--actor-role", hidden=True),
    expires_at: str = typer.Option(..., "--expires-at"),
    kill_switch: str = typer.Option(..., "--kill-switch"),
    rollback_plan: str = typer.Option(..., "--rollback-plan"),
    rollback_to_version: int | None = typer.Option(None, "--rollback-to-version", min=1),
    question: str = typer.Option(..., "--question"),
    owner_choice: str = typer.Option(..., "--owner-choice"),
    proposal_hash: str = typer.Option(..., "--proposal-hash"),
    programs_root: Path = typer.Option(PROGRAMS_ROOT, "--programs-root", hidden=True),
) -> None:
    try:
        if not question.strip() or owner_choice != "approved":
            raise ValueError("An exact question and owner choice 'approved' are required.")
        expiry = datetime.fromisoformat(expires_at)
        if expiry.tzinfo is None:
            raise ValueError("Approval expiry must include a timezone.")
        result = approve_feedback_proposal(
            program, proposal_id=proposal, approved_by=approved_by, actor_role="owner choice recorded by agent",
            approved_at=datetime.now(timezone.utc), expires_at=expiry, kill_switch=kill_switch,
            rollback_to_version=rollback_to_version, rollback_plan=rollback_plan, programs_root=programs_root,
            proposal_hash=proposal_hash, question_shown=question, owner_choice=owner_choice, recorded_by="agent",
        )
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    _show_transition(result)


@app.command("shadow")
def shadow(
    program: str = typer.Option(..., "--program"),
    proposal: str = typer.Option(..., "--proposal", "--proposal-id"),
    evidence: Path = typer.Option(..., "--evidence"),
    evidence_hash: str = typer.Option(..., "--evidence-hash"),
    programs_root: Path = typer.Option(PROGRAMS_ROOT, "--programs-root", hidden=True),
) -> None:
    try:
        result = record_shadow_result(
            program, proposal_id=proposal, programs_root=programs_root,
            **_evidence(evidence, evidence_hash, EvaluationKind.SHADOW, proposal=load_feedback_proposal(program, proposal, programs_root=programs_root)),
        )
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    _show_transition(result)
    typer.echo("Evidence hash: supplied, not independently verified.")


@app.command("promote")
def promote(
    program: str = typer.Option(..., "--program"),
    proposal: str = typer.Option(..., "--proposal", "--proposal-id"),
    actor: str = typer.Option(..., "--actor"),
    programs_root: Path = typer.Option(PROGRAMS_ROOT, "--programs-root", hidden=True),
) -> None:
    if os.getenv("VERTEX_FEEDBACK_PROMOTION_ENABLED", "").lower() not in {"1", "true", "yes"}:
        raise typer.BadParameter("Feedback promotion is disabled; VERTEX_FEEDBACK_PROMOTION_ENABLED must be enabled.")
    try:
        result = promote_feedback_proposal(
            program, proposal_id=proposal, promoted_by=actor,
            promoted_at=datetime.now(timezone.utc), programs_root=programs_root,
        )
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    _show_transition(result)


def _evidence(path: Path, expected: str, kind: EvaluationKind, *, proposal: GovernedFeedbackProposal) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("Feedback evidence hash mismatch.")
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("kind") != kind.value:
            raise ValueError("Feedback evidence kind does not match.")
        if data.get("proposal_id") != proposal.proposal_id or data.get("proposal_hash") != proposal.payload_digest():
            raise ValueError("Feedback evidence must name the exact proposal ID and version hash it evaluated.")
        if not isinstance(data.get("passed"), bool) or not isinstance(data.get("evaluator"), str):
            raise TypeError("Feedback evidence requires passed and evaluator.")
        if not isinstance(data.get("frozen", False), bool) or not isinstance(data.get("excluded_from_runtime_examples", False), bool):
            raise TypeError("Feedback evidence flags must be boolean.")
        slices = data.get("slice_results")
        if not isinstance(slices, list) or not slices:
            raise ValueError("Feedback evidence requires slice results.")
        for item in slices:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not isinstance(item.get("metric"), str) or not isinstance(item.get("passed"), bool):
                raise TypeError("Feedback evidence slices require a name, metric and boolean passed.")
            if not isinstance(item.get("sample_count"), int) or isinstance(item.get("sample_count"), bool):
                raise TypeError("Feedback evidence slices require an integer sample count.")
            if not isinstance(item.get("value"), (int, float)) or isinstance(item.get("value"), bool):
                raise TypeError("Feedback evidence slices require a numeric value.")
        if kind is EvaluationKind.SHADOW and not isinstance(data.get("review_burden_reduction"), (int, float)):
            raise ValueError("Shadow evidence requires review burden reduction.")
        if kind is EvaluationKind.SHADOW and not isinstance(data.get("dataset_hash"), str):
            raise ValueError("Shadow evidence requires a dataset hash.")
        evaluated_at = datetime.now(timezone.utc)
        if data.get("evaluated_at") is not None:
            if not isinstance(data["evaluated_at"], str):
                raise TypeError("Feedback evidence evaluated_at must be an ISO timestamp.")
            evaluated_at = datetime.fromisoformat(data["evaluated_at"])
            if evaluated_at.tzinfo is None:
                raise ValueError("Feedback evidence evaluated_at must include a timezone.")
        result = {"passed": data["passed"], "dataset_hash": data.get("dataset_hash"),
            "slice_results": tuple(FeedbackSliceResult(**item) for item in slices),
            "review_burden_reduction": data.get("review_burden_reduction"), "evaluator": data["evaluator"],
            "evaluated_at": evaluated_at, "evidence_path": str(path), "evidence_sha256": expected,
            "evidence_verification": "supplied, not independently verified"}
        if kind is not EvaluationKind.SHADOW:
            result.update(frozen=data.get("frozen", False), excluded_from_runtime_examples=data.get("excluded_from_runtime_examples", False))
        return result
    except (OSError, json.JSONDecodeError, TypeError) as error:
        raise ValueError(f"Invalid feedback evidence: {error}") from error


def _payload(record: GovernedFeedbackProposal) -> dict[str, Any]:
    return asdict(record)


def _show_transition(record: GovernedFeedbackProposal) -> None:
    typer.echo(f"{record.proposal_id} status={record.status.value}")
