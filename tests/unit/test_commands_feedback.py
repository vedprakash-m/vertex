# ruff: noqa: UP017
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from typer.testing import CliRunner

from cli import app
from src.core.governed_feedback_lifecycle import (
    EvaluationKind,
    FeedbackKind,
    FeedbackPrivacyClass,
    FeedbackRetentionClass,
    FeedbackTelemetry,
    FeedbackValue,
    ProposalKind,
    ProposalStatus,
    load_feedback_proposal,
    propose_feedback_change,
    record_feedback_observation,
)

runner = CliRunner()
NOW = datetime.now(timezone.utc)


def _setup(root: Path) -> str:
    record_feedback_observation(FeedbackTelemetry(
        observation_id="obs", program_id="synthetic", kind=FeedbackKind.OWNER_CORRECTION,
        target_type="workstream", target_id="ws:synthetic", evidence_refs=("source:synthetic",),
        before_value=FeedbackValue.text_hash("old"), after_value=FeedbackValue.text_hash("new"),
        reason="synthetic correction", actor_role="operator", snapshot_ref="snapshot:synthetic",
        privacy_class=FeedbackPrivacyClass.RESTRICTED, retention_class=FeedbackRetentionClass.ISSUE_CYCLE,
        approved_by="human", approved_at=NOW, approval_ref="review:synthetic", observed_at=NOW,
    ), programs_root=root)
    return propose_feedback_change(
        "synthetic", subject="owner", kind=ProposalKind.RULE, target="policy.owner",
        proposed_value=FeedbackValue.enum("replacement"), observation_ids=("obs",), owner="human",
        evidence_refs=("source:synthetic",), reason="synthetic proposal",
        privacy_class=FeedbackPrivacyClass.RESTRICTED, retention_class=FeedbackRetentionClass.ISSUE_CYCLE,
        created_at=NOW, programs_root=root,
    ).proposal_id


def _invoke(root: Path, *args: str):
    return runner.invoke(app, ["--no-catchup", "feedback", *args, "--programs-root", str(root)])


def _evidence(root: Path, kind: str, evaluator: str = "human") -> tuple[str, str]:
    path = root / f"{kind}.json"
    proposal = load_feedback_proposal("synthetic", _proposal_id(root), programs_root=root)
    data = {"kind": kind, "proposal_id": proposal.proposal_id, "proposal_hash": proposal.payload_digest(),
            "passed": True, "dataset_hash": "synthetic", "frozen": kind in {"frozen_holdout", "shadow"},
            "excluded_from_runtime_examples": kind in {"frozen_holdout", "shadow"},
            "slice_results": [{"name": "overall", "sample_count": 10, "passed": True, "metric": "review_burden", "value": 0.1}],
            "review_burden_reduction": 0.1, "evaluator": evaluator}
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path), hashlib.sha256(path.read_bytes()).hexdigest()


def _proposal_id(root: Path) -> str:
    from src.core.governed_feedback_lifecycle import load_feedback_proposals
    return load_feedback_proposals("synthetic", programs_root=root)[0].proposal_id


def test_feedback_review_is_read_only_and_reports_proposals(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("cli.maybe_run_scheduled_compaction", lambda *_args, **_kwargs: None)
    proposal = _setup(tmp_path)
    path = tmp_path / "synthetic" / "_feedback" / "feedback_proposals.jsonl"
    before = path.read_bytes()
    result = _invoke(tmp_path, "review", "--program", "synthetic", "--proposal", proposal, "--format", "json")
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["status"] == "proposed"
    assert json.loads(result.stdout)["evaluations"] == []
    assert path.read_bytes() == before
    listing = _invoke(tmp_path, "review", "--program", "synthetic")
    assert listing.exit_code == 0, listing.output
    assert proposal in listing.stdout


def test_feedback_cli_requires_gates_and_human_approval_before_promotion(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("cli.maybe_run_scheduled_compaction", lambda *_args, **_kwargs: None)
    proposal = _setup(tmp_path)
    prefix = ("--program", "synthetic", "--proposal", proposal)
    approval = ("approve", *prefix, "--approved-by", "human", "--actor-role", "release_owner",
                "--expires-at", (NOW + timedelta(days=1)).isoformat(), "--kill-switch", "kill:synthetic",
                "--rollback-plan", "disable", "--question", "Approve this exact proposal?", "--owner-choice", "approved")
    assert _invoke(tmp_path, *approval).exit_code != 0
    assert _invoke(tmp_path, "promote", *prefix, "--actor", "human").exit_code != 0
    for kind in (EvaluationKind.PRIVACY, EvaluationKind.CONTAMINATION, EvaluationKind.DEVELOPMENT, EvaluationKind.FROZEN_HOLDOUT):
        path, digest = _evidence(tmp_path, kind.value)
        result = _invoke(tmp_path, "evaluate", *prefix, "--kind", kind.value, "--evidence", path, "--evidence-hash", digest)
        assert result.exit_code == 0, result.output
        assert "supplied, not independently verified" in result.output
    proposal_hash = load_feedback_proposal("synthetic", proposal, programs_root=tmp_path).payload_digest()
    assert _invoke(tmp_path, *approval, "--proposal-hash", "bad").exit_code != 0
    path, digest = _evidence(tmp_path, EvaluationKind.PRIVACY.value, evaluator="changed")
    changed = _invoke(tmp_path, "evaluate", *prefix, "--kind", EvaluationKind.PRIVACY.value, "--evidence", path, "--evidence-hash", digest)
    assert changed.exit_code == 0, changed.output
    assert load_feedback_proposal("synthetic", proposal, programs_root=tmp_path).payload_digest() != proposal_hash
    stale = _invoke(tmp_path, *approval, "--proposal-hash", proposal_hash)
    assert stale.exit_code != 0 and "Proposal changed" in stale.output
    proposal_hash = load_feedback_proposal("synthetic", proposal, programs_root=tmp_path).payload_digest()
    approved = _invoke(tmp_path, *approval, "--proposal-hash", proposal_hash)
    assert approved.exit_code == 0, approved.output
    stored = load_feedback_proposal("synthetic", proposal, programs_root=tmp_path)
    assert stored.status is ProposalStatus.APPROVED
    assert stored.approval.actor_role == "owner choice recorded by agent"
    assert stored.approval.question_shown == "Approve this exact proposal?"
    assert stored.approval.proposal_digest == proposal_hash
    assert stored.approval.owner_choice == "approved"
    assert stored.approval.recorded_by == "agent"
    assert stored.transition_reason == "owner choice recorded by agent"
    assert stored.evaluations[0].evidence_path is not None
    assert stored.evaluations[0].evidence_sha256 is not None
    assert stored.evaluations[0].evidence_verification == "supplied, not independently verified"
    assert _invoke(tmp_path, "promote", *prefix, "--actor", "human").exit_code != 0
    path, digest = _evidence(tmp_path, "shadow")
    assert _invoke(tmp_path, "shadow", *prefix, "--evidence", path, "--evidence-hash", "bad").exit_code != 0
    shadow = _invoke(tmp_path, "shadow", *prefix, "--evidence", path, "--evidence-hash", digest)
    assert shadow.exit_code == 0, shadow.output
    assert "supplied, not independently verified" in shadow.output
    assert load_feedback_proposal("synthetic", proposal, programs_root=tmp_path).evaluations[-1].evidence_sha256 == digest
    assert _invoke(tmp_path, "promote", *prefix, "--actor", "human").exit_code != 0
    monkeypatch.setenv("VERTEX_FEEDBACK_PROMOTION_ENABLED", "true")
    promoted = _invoke(tmp_path, "promote", *prefix, "--actor", "human")
    assert promoted.exit_code != 0 and "supplied, not independently verified" in promoted.output, promoted.output
    assert load_feedback_proposal("synthetic", proposal, programs_root=tmp_path).status is ProposalStatus.SHADOW


def test_feedback_review_skips_startup_when_compaction_is_due(monkeypatch, tmp_path: Path) -> None:
    import sqlite3

    from src.core.reality_store import get_program_reality_db_path
    root = tmp_path / "programs"
    root.mkdir()
    path = get_program_reality_db_path("synthetic", programs_root=root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE reality_marker (id TEXT)")
    monkeypatch.setattr("cli.PROGRAMS_ROOT", root)
    monkeypatch.setattr("cli._effective_startup_programs_root", lambda: root)
    monkeypatch.setattr("cli._program_for_startup", lambda ctx: "synthetic")
    calls = []
    monkeypatch.setattr("cli.maybe_run_scheduled_compaction", lambda *args, **kwargs: calls.append(args))
    result = runner.invoke(app, ["feedback", "review", "--program", "synthetic", "--programs-root", str(root)])
    assert result.exit_code == 0, result.output
    assert calls == []


def test_evidence_rejects_other_proposal_or_version_hash(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("cli.maybe_run_scheduled_compaction", lambda *_args, **_kwargs: None)
    proposal = _setup(tmp_path)
    path, digest = _evidence(tmp_path, EvaluationKind.PRIVACY.value)
    args = ("evaluate", "--program", "synthetic", "--proposal", proposal, "--kind", EvaluationKind.PRIVACY.value)
    original = json.loads(Path(path).read_text())
    for key, value in (("proposal_id", "wrong"), ("proposal_hash", "wrong")):
        data = dict(original)
        data[key] = value
        Path(path).write_text(json.dumps(data))
        result = _invoke(tmp_path, *args, "--evidence", path, "--evidence-hash", hashlib.sha256(Path(path).read_bytes()).hexdigest())
        assert result.exit_code != 0 and "proposal" in result.output.lower(), result.output
    Path(path).write_text(json.dumps(original))
    assert _invoke(tmp_path, *args, "--evidence", path, "--evidence-hash", digest).exit_code == 0


@pytest.mark.parametrize(("case", "message"), [
    ("wrong-hash", "hash mismatch"), ("wrong-kind", "kind does not match"),
    ("other-proposal", "exact proposal"), ("wrong-proposal-hash", "exact proposal"),
    ("no-slices", "requires slice results"), ("invalid-slices", "name, metric and boolean passed"),
    ("bad-passed", "requires passed and evaluator"), ("bad-evaluator", "requires passed and evaluator"),
    ("bad-flag", "flags must be boolean"), ("bad-slice-name", "name, metric and boolean passed"),
    ("bad-slice-metric", "name, metric and boolean passed"), ("bad-slice-passed", "name, metric and boolean passed"),
    ("bad-slice-count", "integer sample count"), ("bad-slice-value", "numeric value"),
    ("shadow-burden", "review burden reduction"), ("shadow-dataset", "dataset hash"),
    ("bad-time-type", "must be an ISO timestamp"), ("time-no-zone", "must include a timezone"),
    ("approval-no-zone", "must include a timezone"), ("approval-no-choice", "owner choice 'approved'"),
    ("approval-empty-question", "exact question"), ("bad-format", "--format must be text or json"),
    ("missing-proposal", "Unknown governed feedback proposal"), ("empty-list", "No governed feedback proposals"),
])
def test_feedback_cli_refuses_invalid_evidence_without_mutation(
    case: str, message: str, monkeypatch, tmp_path: Path,
) -> None:
    monkeypatch.setattr("cli.maybe_run_scheduled_compaction", lambda *_args, **_kwargs: None)
    proposal = _setup(tmp_path)
    stored_path = tmp_path / "synthetic" / "_feedback" / "feedback_proposals.jsonl"
    before = stored_path.read_bytes()
    prefix = ("--program", "synthetic", "--proposal", proposal)
    if case == "empty-list":
        empty = tmp_path / "empty"
        empty.mkdir()
        result = _invoke(empty, "review", "--program", "synthetic")
        assert not (empty / "synthetic").exists()
    elif case == "bad-format":
        result = _invoke(tmp_path, "review", "--program", "synthetic", "--format", "yaml")
    elif case == "missing-proposal":
        result = _invoke(tmp_path, "review", "--program", "synthetic", "--proposal", "missing")
    elif case.startswith("approval-"):
        approval = ("approve", *prefix, "--approved-by", "human", "--actor-role", "release_owner",
                    "--expires-at", "2099-01-01T00:00:00" if case == "approval-no-zone" else "2099-01-01T00:00:00+00:00",
                    "--kill-switch", "kill:synthetic", "--rollback-plan", "disable",
                    "--question", "" if case == "approval-empty-question" else "Approve?",
                    "--owner-choice", "declined" if case == "approval-no-choice" else "approved",
                    "--proposal-hash", load_feedback_proposal("synthetic", proposal, programs_root=tmp_path).payload_digest())
        result = _invoke(tmp_path, *approval)
    else:
        kind = "shadow" if case.startswith("shadow-") else "privacy"
        path, digest = _evidence(tmp_path, kind)
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if case == "wrong-hash":
            digest = "0" * 64
        elif case == "wrong-kind":
            data["kind"] = "wrong"
        elif case == "other-proposal":
            data["proposal_id"] = "different"
        elif case == "wrong-proposal-hash":
            data["proposal_hash"] = "different"
        elif case == "no-slices":
            data["slice_results"] = []
        elif case == "invalid-slices":
            data["slice_results"] = ["invalid"]
        elif case == "bad-passed":
            data["passed"] = "yes"
        elif case == "bad-evaluator":
            data["evaluator"] = 1
        elif case == "bad-flag":
            data["frozen"] = "yes"
        elif case.startswith("bad-slice-"):
            field, value = {
                "bad-slice-name": ("name", 1), "bad-slice-metric": ("metric", 1),
                "bad-slice-passed": ("passed", "yes"), "bad-slice-count": ("sample_count", True),
                "bad-slice-value": ("value", True),
            }[case]
            data["slice_results"][0][field] = value
        elif case == "shadow-burden":
            del data["review_burden_reduction"]
        elif case == "shadow-dataset":
            del data["dataset_hash"]
        elif case == "bad-time-type":
            data["evaluated_at"] = 1
        elif case == "time-no-zone":
            data["evaluated_at"] = "2026-01-01T00:00:00"
        Path(path).write_text(json.dumps(data), encoding="utf-8")
        if case != "wrong-hash":
            digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        if kind == "shadow":
            command = ("shadow", *prefix)
        else:
            command = ("evaluate", *prefix, "--kind", kind)
        result = _invoke(tmp_path, *command, "--evidence", path, "--evidence-hash", digest)
    assert result.exit_code == (0 if case == "empty-list" else 2), result.output
    assert message in result.output, result.output
    assert stored_path.read_bytes() == before
