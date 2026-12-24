import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from cli import app


def _manifest(root: Path, health: str = "low") -> Path:
    folder = root / "synthetic" / "publications" / "weekly" / "issue_001"
    folder.mkdir(parents=True)
    path = folder / "issue_001.manifest.json"
    path.write_text(json.dumps({
        "started_at": "2026-11-05T20:00:00+00:00",
        "metadata": {"program_verdict_observation": {"mode": "observe", "verdict": {
            "schema_version": "program-verdict.v1", "program_id": "synthetic", "snapshot_id": "capture-1",
            "as_of": "2026-11-05T20:00:00+00:00", "health": health, "schedule_risk": "unknown",
            "confidence": "none", "completion_phase": "unknown", "reasons": [], "evidence_gaps": [],
            "leadership_asks": [], "source_refs": [],
        }}},
    }), encoding="utf-8")
    return path


def test_health_explain_missing_database_warns_and_creates_nothing(tmp_path: Path, monkeypatch) -> None:
    from src.commands import health

    root = tmp_path / "programs"
    _manifest(root)
    monkeypatch.setattr(health, "PROGRAMS_ROOT", root)
    before = sorted(path.relative_to(tmp_path) for path in tmp_path.rglob("*"))
    result = CliRunner().invoke(app, ["health", "explain", "--program", "synthetic"])
    assert result.exit_code == 0, result.output
    assert "today: low" in result.output.lower()
    assert "proposed: low" in result.output.lower()
    assert "unknown" in result.output.lower() and "warning" in result.output.lower()
    assert sorted(path.relative_to(tmp_path) for path in tmp_path.rglob("*")) == before


def test_health_explain_malformed_history_and_disputed_dependency_warn(tmp_path: Path, monkeypatch) -> None:
    import sqlite3

    from src.commands import health

    root = tmp_path / "programs"
    _manifest(root)
    db = tmp_path / "vertex-db" / "synthetic" / "vertex.sqlite3"
    db.parent.mkdir(parents=True)
    with sqlite3.connect(db) as connection:
        connection.execute("CREATE TABLE program_fact_revisions (program_id TEXT, fact_type TEXT, payload_json TEXT, entity_refs_json TEXT, review_state TEXT)")
        connection.execute("INSERT INTO program_fact_revisions VALUES (?, ?, ?, ?, ?)", (
            "synthetic", "decision.lifecycle", "not-json", "[]", "accepted",
        ))
        connection.execute("INSERT INTO program_fact_revisions VALUES (?, ?, ?, ?, ?)", (
            "synthetic", "fact.conflict", json.dumps({"target_natural_key": "dependency:dep-1", "resolved": False}), '["DEPENDENCY:dep-1"]', "accepted",
        ))
    dependency = root / "synthetic" / "dependencies.yaml"
    dependency.write_text("schema_version: '1.0'\ndependencies:\n  - id: dep-1\n    from_program_id: synthetic\n    from_workstream_id: one\n    to_program_id: other\n    to_workstream_id: two\n    dependency_type: blocks\n    risk_if_broken: Synthetic\n    status: broken\n", encoding="utf-8")
    monkeypatch.setattr(health, "PROGRAMS_ROOT", root)
    result = CliRunner().invoke(app, ["health", "explain", "--program", "synthetic", "--format", "json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["proposed"] == "unknown"
    assert "history_unreadable" in payload["detail"]["codes"]
    assert "dependency_disputed" in payload["detail"]["codes"]
    assert "not-json" not in result.output


def test_health_surfaces_report_same_issue_and_plain_disagreements(tmp_path: Path, monkeypatch) -> None:
    from src.commands import health

    root = tmp_path / "programs"
    path = _manifest(root, "high")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["metadata"]["program_verdict_comparison"] = {"report_risk": "medium", "verdict_risk": "high", "risk_values_equal": False}
    path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(health, "PROGRAMS_ROOT", root)
    result = CliRunner().invoke(app, ["health", "explain", "--program", "synthetic", "--issue", "1", "--surfaces"])
    assert result.exit_code == 0, result.output
    for name in ("report", "status", "cockpit", "brief", "escalate", "review"):
        assert name in result.output.lower()
    assert "medium" in result.output.lower() and "high" in result.output.lower()
    assert "not shown" in result.output.lower()
    assert "report_risk" not in result.output
    payload = json.loads(CliRunner().invoke(app, ["health", "explain", "--program", "synthetic", "--issue", "1", "--surfaces", "--format", "json"]).output)
    assert payload["surfaces"]["report"] == "medium"
    assert payload["surfaces"]["status"] == "not shown"
    assert payload["surfaces"]["cockpit"] == "red (expected, from the shared saved rating)"
    assert payload["detail"]["surface_codes"]


def test_health_surfaces_archive_filter_and_different_issue(tmp_path: Path, monkeypatch) -> None:
    from src.commands import health

    root = tmp_path / "programs"
    _manifest(root, "high")
    archive = root / "synthetic" / "archive" / "weekly" / "manifests"
    archive.mkdir(parents=True)
    (archive / "issue_002.json").write_text("not-json", encoding="utf-8")
    (archive / "issue_003.json").write_text("[]", encoding="utf-8")
    (archive / "issue_004.json").write_text(json.dumps({"metadata": {"program_verdict_comparison": {"report_risk": "medium"}}}), encoding="utf-8")
    monkeypatch.setattr(health, "PROGRAMS_ROOT", root)
    result = CliRunner().invoke(app, ["health", "explain", "--program", "synthetic", "--issue", "4", "--edition", "weekly", "--surfaces", "--format", "json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["today"] == "unknown"
    assert payload["surfaces"]["report"] == "medium"
    assert "different_issue" in payload["detail"]["surface_codes"]
    assert "not shown" in CliRunner().invoke(app, ["health", "explain", "--program", "synthetic", "--surfaces"]).output.lower()
    assert "report_differs" in json.loads(CliRunner().invoke(app, ["health", "explain", "--program", "synthetic", "--issue", "4", "--edition", "other", "--surfaces", "--format", "json"]).output)["detail"]["surface_codes"]
    assert CliRunner().invoke(app, ["health", "explain", "--program", "synthetic", "--format", "invalid"]).exit_code != 0


def test_health_explain_known_dependencies_completion_and_overrides(tmp_path: Path, monkeypatch) -> None:
    from types import SimpleNamespace

    from src.commands import health
    from src.core import health_explanation as core
    from src.core.exceptions import ConfigError
    from src.core.models import RiskLevel
    from src.core.models_v2 import DependencyScheduleStatus, DependencyStatus

    root = tmp_path / "programs"
    path = _manifest(root)
    saved = core.load_latest_program_verdict("synthetic", programs_root=root)
    assert saved is not None
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["metadata"]["program_verdict_observation"]["inputs"] = {
        "milestone_assessments": [None, {"milestone_id": "m", "computed_health": "completed", "blocked_criteria": []}],
        "risk_assessments": [None, {"truth_level": "raw_observed", "disputed": True}, {"truth_level": "source_validated", "disputed": False}],
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(health, "PROGRAMS_ROOT", root)
    monkeypatch.setattr(core, "load_latest_program_verdict", lambda *args, **kwargs: saved)
    def dependency(identifier, status, schedule):
        return SimpleNamespace(id=identifier, status=status, schedule_status=schedule)
    dependencies = [
        dependency("resolved", DependencyStatus.RESOLVED, None),
        dependency("broken", DependencyStatus.BROKEN, None),
        dependency("blocked", DependencyStatus.ACTIVE, DependencyScheduleStatus.BLOCKED),
        dependency("risk", DependencyStatus.ACTIVE, DependencyScheduleStatus.AT_RISK),
        dependency("slipped", DependencyStatus.ACTIVE, DependencyScheduleStatus.SLIPPED),
        dependency("ok", DependencyStatus.ACTIVE, DependencyScheduleStatus.OK),
    ]
    monkeypatch.setattr(core, "load_dependencies", lambda *args, **kwargs: dependencies)
    monkeypatch.setattr(core, "load_milestones", lambda *args, **kwargs: (SimpleNamespace(id="m", exit_criteria=("done",)),))
    def run():
        result = CliRunner().invoke(app, ["health", "explain", "--program", "synthetic", "--format", "json"])
        assert result.exit_code == 0, result.output
        return json.loads(result.output)
    assert {"dependency_blocked", "dependency_at_risk", "completion_unknown", "trust_unreadable", "lower_trust_risk", "risk_disputed"} <= set(run()["detail"]["codes"])
    from datetime import date
    from src.core.overrides_store import DimensionOverride, OverridesDocument, ScorecardOverrides
    def override(risk, expiry=None, hidden=False):
        return DimensionOverride(name="private name", note="private note", reason="private reason", risk=risk, expiry_date=expiry, hide_from_scorecard=hidden)
    document = OverridesDocument(issue_number=1, top_3_now=(), scorecards=(ScorecardOverrides(name="private scorecard", dimensions=(
        override(None), override(RiskLevel.HIGH, hidden=True), override(RiskLevel.HIGH, date(2020, 1, 1)), override(RiskLevel.BLOCKED),
    )),))
    monkeypatch.setattr(core, "load_latest_program_overrides", lambda *args, **kwargs: document)
    result = run()
    assert result["proposed"] == "blocked"
    assert {"override_expired", "human_override_active"} <= set(result["detail"]["codes"])
    assert "private" not in json.dumps(result)
    monkeypatch.setattr(core, "load_dependencies", lambda *args, **kwargs: (_ for _ in ()).throw(ConfigError("bad")))
    monkeypatch.setattr(core, "load_milestones", lambda *args, **kwargs: (_ for _ in ()).throw(ConfigError("bad")))
    monkeypatch.setattr(core, "load_latest_program_overrides", lambda *args, **kwargs: (_ for _ in ()).throw(ConfigError("bad")))
    assert {"dependencies_unreadable", "completion_unreadable", "overrides_unreadable"} <= set(run()["detail"]["codes"])
    from dataclasses import replace
    monkeypatch.setattr(core, "load_latest_program_verdict", lambda *args, **kwargs: replace(saved, evidence_gap_codes=("trust_disputed", "ordinary")))
    assert "trust_disputed" in run()["detail"]["codes"]
    payload["metadata"] = {}
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert "trust_disputed" in run()["detail"]["codes"]


def test_health_explain_history_and_unreadable_saved_verdict(tmp_path: Path, monkeypatch) -> None:
    import sqlite3

    from src.commands import health
    from src.core import health_explanation as core

    root = tmp_path / "programs"
    db = tmp_path / "vertex-db" / "synthetic" / "vertex.sqlite3"
    db.parent.mkdir(parents=True)
    with sqlite3.connect(db) as connection:
        connection.execute("CREATE TABLE bad_schema (id TEXT)")
    monkeypatch.setattr(health, "PROGRAMS_ROOT", root)
    def run(issue=None):
        args = ["health", "explain", "--program", "synthetic", "--format", "json", "--surfaces"]
        if issue is not None:
            args.extend(("--issue", str(issue)))
        result = CliRunner().invoke(app, args)
        assert result.exit_code == 0, result.output
        return json.loads(result.output)
    assert run()["today"] == "unknown"
    assert "history_unavailable" in run()["detail"]["codes"]
    with sqlite3.connect(db) as connection:
        connection.execute("DROP TABLE bad_schema")
        connection.execute("CREATE TABLE program_fact_revisions (program_id TEXT, fact_type TEXT, payload_json TEXT, entity_refs_json TEXT, review_state TEXT)")
        connection.executemany("INSERT INTO program_fact_revisions VALUES (?, ?, ?, ?, ?)", [
            ("synthetic", "ignored", "bad", "[]", "accepted"),
            ("synthetic", "decision.lifecycle", "[]", "[]", "accepted"),
            ("synthetic", "decision.lifecycle", "{}", "{}", "accepted"),
            ("synthetic", "decision.lifecycle", '{"status":"failed"}', "[]", "accepted"),
            ("synthetic", "fact.conflict", '{"resolved":true}', "[]", "accepted"),
        ])
    assert {"history_unreadable", "horizon_outcome_adverse"} <= set(run()["detail"]["codes"])
    path = _manifest(root)
    path.write_text("not-json", encoding="utf-8")
    assert run(1)["today"] == "unknown"
    path.write_text(json.dumps({"metadata": {"program_verdict_observation": {"mode": "observe", "verdict": {"health": "invalid", "program_id": "synthetic"}}}}), encoding="utf-8")
    assert run(1)["today"] == "unknown"
    monkeypatch.setattr(core, "load_latest_program_verdict", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("bad")))
    assert "saved_unreadable" in run()["detail"]["codes"]


@pytest.mark.parametrize("reverse", [False, True])
def test_health_unknown_never_erases_known_high_in_either_order(tmp_path: Path, monkeypatch, reverse: bool) -> None:
    from types import SimpleNamespace

    from src.commands import health
    from src.core import health_explanation as core
    from src.core.models_v2 import DependencyStatus

    root = tmp_path / "programs"
    _manifest(root, "low")
    monkeypatch.setattr(health, "PROGRAMS_ROOT", root)
    disputed = SimpleNamespace(id="disputed", status=DependencyStatus.BROKEN, schedule_status=None)
    broken = SimpleNamespace(id="broken", status=DependencyStatus.BROKEN, schedule_status=None)
    dependencies = [disputed, broken] if not reverse else [broken, disputed]
    monkeypatch.setattr(core, "load_dependencies", lambda *args, **kwargs: dependencies)
    monkeypatch.setattr(core, "_history", lambda *args, **kwargs: ([{"target": "dependency:disputed", "refs": []}], [], None))
    monkeypatch.setattr(core, "load_milestones", lambda *args, **kwargs: (SimpleNamespace(id="m", exit_criteria=()),))
    result = CliRunner().invoke(app, ["health", "explain", "--program", "synthetic", "--format", "json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["proposed"] == "high"
    assert {"dependency_disputed", "completion_unknown", "dependency_blocked"} <= set(payload["detail"]["codes"])


def test_health_active_low_override_never_erases_high_and_counts_areas(tmp_path: Path, monkeypatch) -> None:
    from src.commands import health
    from src.core import health_explanation as core
    from src.core.models import RiskLevel
    from src.core.overrides_store import DimensionOverride, OverridesDocument, ScorecardOverrides

    root = tmp_path / "programs"
    _manifest(root, "high")
    monkeypatch.setattr(health, "PROGRAMS_ROOT", root)
    dimensions = tuple(DimensionOverride(name=name, risk=RiskLevel.LOW) for name in ("one", "two"))
    document = OverridesDocument(issue_number=1, top_3_now=(), scorecards=(ScorecardOverrides(name="synthetic", dimensions=dimensions),))
    monkeypatch.setattr(core, "load_latest_program_overrides", lambda *args, **kwargs: document)
    result = CliRunner().invoke(app, ["health", "explain", "--program", "synthetic"])
    assert result.exit_code == 0, result.output
    assert "Today: high; proposed: high" in result.output
    assert "A recorded human override is active for 2 areas." in result.output
    assert "one" not in result.output and "two" not in result.output


def test_health_surfaces_label_expected_values_and_status_note(tmp_path: Path, monkeypatch) -> None:
    from src.commands import health

    root = tmp_path / "programs"
    path = _manifest(root, "high")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["metadata"]["program_verdict_comparison"] = {"report_risk": "high"}
    path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(health, "PROGRAMS_ROOT", root)
    args = ["health", "explain", "--program", "synthetic", "--surfaces"]
    result = CliRunner().invoke(app, [*args, "--format", "json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["differences"] == []
    assert "Status does not show a program rating." in data["notes"]
    assert "Surface comparison is partial." in data["notes"]
    assert "status_not_shown" not in data["detail"]["surface_codes"]
    for name in ("cockpit", "brief", "escalate", "review"):
        assert data["surfaces"][name].endswith("(expected, from the shared saved rating)")
    assert "Status does not show a program rating." in CliRunner().invoke(app, args).output


def test_health_explain_skips_startup_with_real_compaction_due(tmp_path: Path, monkeypatch) -> None:
    import sqlite3
    from datetime import datetime, timezone
    from unittest.mock import Mock

    import cli
    from src.commands import db, health

    root = tmp_path / "programs"
    _manifest(root)
    db_root = tmp_path / "vertex-db"
    database = db_root / "synthetic" / "vertex.sqlite3"
    database.parent.mkdir(parents=True)
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE reality_marker (id TEXT)")
        connection.execute("CREATE TABLE program_fact_revisions (program_id TEXT, fact_type TEXT, payload_json TEXT, entity_refs_json TEXT, review_state TEXT)")
    sentinel = database.parent / ".compact_last_run"
    assert db._scheduled_compaction_due(sentinel, now=datetime.now(timezone.utc))
    monkeypatch.setenv("VERTEX_PROGRAMS_ROOT", str(root))
    monkeypatch.setenv("VERTEX_DB_PATH", str(db_root))
    monkeypatch.setattr(cli, "PROGRAMS_ROOT", root)
    monkeypatch.setattr(health, "PROGRAMS_ROOT", root)
    compact = Mock(wraps=db.maybe_run_scheduled_compaction)
    compaction_write = Mock(side_effect=lambda *args, **kwargs: sentinel.write_text("compacted", encoding="utf-8"))
    sink = Mock()
    catchup = Mock()
    monkeypatch.setattr(cli, "maybe_run_scheduled_compaction", compact)
    monkeypatch.setattr(db, "_compact_database", compaction_write)
    monkeypatch.setattr(cli, "_maybe_register_tier_decision_sink", sink)
    monkeypatch.setattr(cli, "_maybe_run_session_catchup", catchup)
    before = sorted(path.relative_to(tmp_path) for path in tmp_path.rglob("*"))
    result = CliRunner().invoke(app, ["health", "explain", "--program", "synthetic"])
    assert result.exit_code == 0, result.output
    compact.assert_not_called()
    compaction_write.assert_not_called()
    sink.assert_not_called()
    catchup.assert_not_called()
    assert not sentinel.exists()
    assert sorted(path.relative_to(tmp_path) for path in tmp_path.rglob("*")) == before
