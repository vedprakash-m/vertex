from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from src.commands.confirm import confirm_issue
from src.core.exceptions import ConfirmError
from tests.support.report_test_setup import (
    disable_kusto_in_report_copy,
    stage_v2_report_workspace,
)
from tests.support.synthetic_report_source import synthetic_report_root
from tests.unit.test_commands_confirm import (
    _ack_decision_strip,
    _freshness_blocking_items,
    _write_authored_exec_summary,
    _write_authored_workstream_narratives,
)

NOW = datetime(2026, 12, 23, 20, tzinfo=timezone.utc)  # noqa: UP017
repo_root = synthetic_report_root


def choice(now=NOW):
    return {
        "who": "Ved", "when": now.isoformat(), "question": "Confirm issue 1?",
        "option": "Confirm issue", "edition": "synthetic", "issue": 1, "version": "sha256:" + "a" * 64,
    }


def _cli_workspace(repo_root, tmp_path, monkeypatch, *, issue=1):
    import yaml

    from src.commands import confirm
    from src.commands.report import generate_report_draft
    from src.core.overrides_store import get_overrides_path
    from src.core.quality_gates import GateEvaluation, QualityGateReport

    monkeypatch.setattr(confirm, "evaluate_context_integrity_gates", lambda **kwargs: QualityGateReport(()))
    monkeypatch.setattr("src.core.quality_gates._evaluate_milestone_risk_linkage_gate", lambda **kwargs: GateEvaluation("QG-16", True, "Synthetic fixture", 2, True))
    monkeypatch.setattr("src.core.quality_gates._evaluate_hardlock_immutability_gate", lambda **kwargs: GateEvaluation("QG-DM-4", True, "Synthetic fixture", 3, False))
    reports = stage_v2_report_workspace(repo_root, tmp_path)
    archive = tmp_path / "archive"
    programs = reports.parent / "programs"
    disable_kusto_in_report_copy(reports)
    as_of = datetime(2026, 5, 5, 18, tzinfo=timezone.utc)  # noqa: UP017
    generate_report_draft("acme_weekly", issue_number=issue, reports_root=reports, archive_root=archive, programs_root=programs,
                          as_of=as_of, work_item_loader=lambda bundle, timestamp: (_freshness_blocking_items(timestamp), 0), open_browser=False)
    path = get_overrides_path("acme_weekly", reports, issue_number=issue)
    overrides = yaml.safe_load(path.read_text(encoding="utf-8"))
    for scorecard in overrides["scorecards"].values():
        for dimension in scorecard.values():
            dimension["risk"] = "low"
    _ack_decision_strip(overrides)
    path.write_text(yaml.safe_dump(overrides), encoding="utf-8")
    _write_authored_exec_summary(reports, issue)
    _write_authored_workstream_narratives(reports, issue)
    monkeypatch.setattr(confirm, "REPORTS_ROOT", reports)
    monkeypatch.setattr(confirm, "ARCHIVE_ROOT", archive)
    monkeypatch.setattr(confirm, "_CONFIRM_PROGRAMS_ROOT", programs)
    monkeypatch.setattr(confirm, "_CONFIRM_EDITIONS_ROOT", programs.parent / "editions")
    monkeypatch.delenv("VERTEX_DB_PATH", raising=False)
    return reports, archive, programs


def _cli_args(issue=1):
    return ["--edition", "acme_weekly", "--issue", str(issue)]


def _cli(command, args=()):
    from typer.testing import CliRunner

    from cli import app
    return CliRunner().invoke(app, [command, *args])


def _real_choice(version, issue=1):
    return {**choice(datetime.now(timezone.utc)), "edition": "acme_weekly", "issue": issue, "version": version}  # noqa: UP017


def _approve_cli_sections(reports, programs, issue=1):
    from dataclasses import replace

    from src.core.models import ReviewState
    from src.core.review_status_store import load_review_status, save_review_status

    review = load_review_status("acme_weekly", reports_root=reports, programs_root=programs)
    record = {**_real_choice("sha256:" + "a" * 64, issue), "option": "Approve section", "question": "Approve section?"}
    save_review_status("acme_weekly", replace(review, sections=tuple(replace(section, state=ReviewState.APPROVED, reviewer="Ved",
        owner_choice=record) for section in review.sections)), reports_root=reports, programs_root=programs)


def _cli_preview(issue=1):
    import json
    result = _cli("confirm-preview", [*_cli_args(issue), "--format", "json", "--force-gate", "QG-1:FRESHNESS_DEFERRED", "--force-gate", "QG-9:ADO_DATE_UNVERIFIED"])
    assert result.exit_code in (0, 2), (result.output, result.exception)
    data = json.loads(result.output)
    return data


def test_real_cli_preview_link_and_disk_must_match_candidate(repo_root, tmp_path, monkeypatch):
    import json

    reports, _, programs = _cli_workspace(repo_root, tmp_path, monkeypatch)
    _approve_cli_sections(reports, programs)
    ready = _cli("confirm-ready", [*_cli_args(), "--format", "json"])
    assert ready.exit_code in (0, 2), (ready.output, ready.exception)
    data = json.loads(ready.output)
    assert data["issue_path"] is None
    assert "A new preview is needed" in _cli("confirm-ready", _cli_args()).output
    data = _cli_preview()
    assert data["issue_path"] == data["html_path"]
    plain = _cli("confirm-preview", [*_cli_args(), "--force-gate", "QG-1:FRESHNESS_DEFERRED", "--force-gate", "QG-9:ADO_DATE_UNVERIFIED"]).output
    assert "1 item will go out marked as past due." in plain
    assert "Freshness checks were deferred" not in plain and "Target dates were not verified" not in plain
    assert _cli("confirm-ready", [*_cli_args(), "--format", "json", "--force-gate", "QG-1:FRESHNESS_DEFERRED", "--force-gate", "QG-9:ADO_DATE_UNVERIFIED"]).exit_code in (0, 2)
    path = Path(data["html_path"])
    original = path.read_bytes()
    path.write_bytes(b"changed preview")
    assert "A new preview is needed" in _cli("confirm-ready", [*_cli_args(), "--force-gate", "QG-1:FRESHNESS_DEFERRED", "--force-gate", "QG-9:ADO_DATE_UNVERIFIED"]).output
    result = _cli("confirm", [*_cli_args(), "--version", data["version"], "--choice", json.dumps(_real_choice(data["version"])), "--force-gate", "QG-1:FRESHNESS_DEFERRED", "--force-gate", "QG-9:ADO_DATE_UNVERIFIED", "--legacy-regex-extractor"])
    assert result.exit_code == 2 and "changed" in result.output
    path.write_bytes(original)
    assert Path(json.loads(_cli("confirm-ready", [*_cli_args(), "--format", "json", "--force-gate", "QG-1:FRESHNESS_DEFERRED", "--force-gate", "QG-9:ADO_DATE_UNVERIFIED"]).output)["issue_path"]).read_bytes() == original


def test_preview_blocker_ids_match_real_confirm_refusal(repo_root, tmp_path, monkeypatch):
    import json

    _, archive, programs = _cli_workspace(repo_root, tmp_path, monkeypatch)
    args = [*_cli_args(), "--force-gate", "QG-1:FRESHNESS_DEFERRED"]
    preview = _cli("confirm-preview", [*args, "--format", "json"])
    assert preview.exit_code in (2, 3), (preview.output, preview.exception)
    candidate = json.loads(preview.output)
    blockers = {row["gate"]: row for row in candidate["blockers"] if row["gate"] is not None}
    assert {"QG-3", "QG-9"} <= blockers.keys()
    assert {row["gate"] for row in candidate["exceptions"]} == {"QG-1"}
    assert all(not row["selected"] for row in blockers.values())

    def assert_blocker_mapping(rows, failures):
        for gate, prefix in {
            "QG-3": "Review gate failed for:",
            "QG-9": "Overdue target dates on non-terminal items:",
        }.items():
            matching = [failure for failure in failures if failure.startswith(prefix)]
            assert len(matching) == 1, gate
            assert rows[gate]["gate"] == gate
            assert rows[gate]["message"] == matching[0], gate
        assert set(failures) == {row["message"] for row in rows.values()}

    version = candidate["version"]
    choice = {**_real_choice(version), "who": "casey"}
    result = _cli("confirm", [*args, "--format", "json", "--version", version, "--choice", json.dumps(choice), "--legacy-regex-extractor"])
    assert result.exit_code == 2, (result.output, result.exception)
    refusal = json.loads(result.output)
    assert refusal["paths"] is None
    assert_blocker_mapping(blockers, refusal["failures"])
    swapped = {
        **blockers,
        "QG-3": {**blockers["QG-9"], "gate": "QG-3"},
        "QG-9": {**blockers["QG-3"], "gate": "QG-9"},
    }
    with pytest.raises(AssertionError, match="QG-3"):
        assert_blocker_mapping(swapped, refusal["failures"])
    assert not any("QG-1" in failure for failure in refusal["failures"])
    from src.core.archive_store import read_archive_index

    assert not read_archive_index("acme_weekly", archive, programs_root=programs).issues


def test_real_cli_readiness_never_calls_ai_or_writes_records(repo_root, tmp_path, monkeypatch):
    import json

    reports, _, programs = _cli_workspace(repo_root, tmp_path, monkeypatch)
    _approve_cli_sections(reports, programs)
    preview = _cli_preview()
    from src.commands import confirm
    from src.core import _db

    def refuse(*args, **kwargs):
        pytest.fail("readiness ran claim extraction")

    temporary_directory = _db.TemporaryDirectory
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(scratch))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(scratch))

    def outside_os_temp(*args, **kwargs):
        assert kwargs.get("dir") is not None, "readiness used the OS temporary directory"
        return temporary_directory(*args, **kwargs)

    monkeypatch.setattr(_db, "TemporaryDirectory", outside_os_temp)
    monkeypatch.setattr(confirm, "_prepare_confirm_claim_extraction_for_v2", refuse)
    before = {path: path.read_bytes() if path.is_file() else None for path in tmp_path.rglob("*")}
    args = [*_cli_args(), "--force-gate", "QG-1:FRESHNESS_DEFERRED", "--force-gate", "QG-9:ADO_DATE_UNVERIFIED"]
    result = _cli("confirm-ready", args)
    assert result.exit_code in (0, 2), (result.output, result.exception)
    assert "Claim check: not checked yet." in result.output
    assert "Yes, this is final" not in result.output
    data = json.loads(_cli("confirm-ready", [*args, "--format", "json"]).output)
    assert data["issue_path"] == preview["issue_path"]
    assert data["claim_check"] == "not checked yet" and not data["passed"]
    assert before == {path: path.read_bytes() if path.is_file() else None for path in tmp_path.rglob("*")}


def test_real_cli_old_preview_stays_readable_but_cannot_be_confirmed(repo_root, tmp_path, monkeypatch):
    import json

    from src.commands import confirm

    reports, archive, programs = _cli_workspace(repo_root, tmp_path, monkeypatch)
    _approve_cli_sections(reports, programs)
    prepare_claims = confirm._prepare_confirm_claim_extraction_for_v2

    def deterministic_claims(**kwargs):
        assert kwargs["legacy_regex_extractor"] and not kwargs["use_structured_runner"]
        return prepare_claims(**kwargs)

    monkeypatch.setattr(confirm, "_prepare_confirm_claim_extraction_for_v2", deterministic_claims)
    args = [*_cli_args(), "--force-gate", "QG-1:FRESHNESS_DEFERRED", "--force-gate", "QG-9:ADO_DATE_UNVERIFIED"]
    human = _cli("confirm-preview", args)
    a = _cli_preview()
    original = {name: Path(a[f"{name}_path"]).read_bytes() for name in ("html", "md", "eml")}
    times = {name: Path(a[f"{name}_path"]).stat().st_mtime_ns for name in original}
    assert _cli_preview()["version"] == a["version"]
    assert {name: Path(a[f"{name}_path"]).stat().st_mtime_ns for name in original} == times
    link_a = Path(a["issue_path"])
    assert f"({link_a.as_uri()})" in human.output
    assert link_a.parent.name == a["version"].removeprefix("sha256:")
    from src.core.narrative_store import get_narratives_dir

    narratives = get_narratives_dir("acme_weekly", 1, reports_root=reports, programs_root=programs)
    narrative = narratives / "exec_summary.md"
    narrative.write_text(narrative.read_text(encoding="utf-8") + "\nThe synthetic report now includes a second paragraph.\n", encoding="utf-8")
    b = _cli_preview()
    assert a["version"] != b["version"]
    assert link_a != Path(b["issue_path"])
    assert Path(b["issue_path"]).read_bytes() != original["html"]
    assert {name: Path(a[f"{name}_path"]).read_bytes() for name in original} == original
    old = _cli("confirm", [*args, "--version", a["version"], "--choice", json.dumps(_real_choice(a["version"])), "--legacy-regex-extractor"])
    assert old.exit_code == 2 and "version changed" in old.output
    new = _cli("confirm", [*args, "--version", b["version"], "--choice", json.dumps(_real_choice(b["version"])), "--legacy-regex-extractor"])
    assert new.exit_code == 0, (new.output, new.exception)
    from src.core.archive_store import read_archive_index

    entry, = read_archive_index("acme_weekly", archive, programs_root=programs).issues
    for name in original:
        assert Path(getattr(entry, f"{name}_path")).read_bytes() == Path(b[f"{name}_path"]).read_bytes()
    manifest = json.loads(Path(entry.manifest_path).read_text(encoding="utf-8"))
    assert manifest["metadata"]["owner_choice"]["preview_directory"] == Path(b["issue_path"]).parent.name


def test_real_cli_qg8_force_is_never_dropped(repo_root, tmp_path, monkeypatch):
    import yaml

    reports, _, _ = _cli_workspace(repo_root, tmp_path, monkeypatch)
    from src.core.overrides_store import get_overrides_path
    path = get_overrides_path("acme_weekly", reports, issue_number=1)
    overrides = yaml.safe_load(path.read_text(encoding="utf-8"))
    dimension = next(iter(next(iter(overrides["scorecards"].values())).values()))
    dimension.pop("risk")
    path.write_text(yaml.safe_dump(overrides), encoding="utf-8")
    result = _cli("confirm", [*_cli_args(), "--dry-run", "--force"])
    assert result.exit_code == 3 and "risk" in result.output.lower(), (result.output, result.exception)
    result = _cli("confirm", [*_cli_args(), "--force"])
    assert result.exit_code == 2 and "owner choice" in result.output
    data = _cli("confirm-preview", [*_cli_args(), "--format", "json"])
    assert data.exit_code == 3
    import json
    version = json.loads(data.output)["version"]
    result = _cli("confirm", [*_cli_args(), "--force", "--force-gate", "QG-8:ADO_DATE_UNVERIFIED", "--version", version, "--choice", json.dumps(_real_choice(version))])
    assert result.exit_code == 2 and "hard" in result.output.lower()


def test_real_cli_duplicate_item_only_hidden_when_other_blocker_shown(repo_root, tmp_path, monkeypatch, capsys):
    import json

    _cli_workspace(repo_root, tmp_path, monkeypatch)
    ready = _cli("confirm-ready", [*_cli_args(), "--format", "json"])
    data = json.loads(ready.output)
    assert any(row["gate"] == "QG-1" for row in data["blockers"])
    text = _cli("confirm-ready", _cli_args()).output
    gates = {row["gate"]: row for row in data["blockers"]}
    if "QG-9" in gates:
        assert "past and is still open" in text
        assert "current check" not in text
        selected = _cli("confirm-ready", [*_cli_args(), "--force-gate", "QG-9:ADO_DATE_UNVERIFIED"]).output
        assert "current check" in selected
    else:
        assert "current check" in text
    from types import SimpleNamespace

    from src.commands.confirm_stages.confirmation_candidate import render_ready_result
    candidate = {"issue_path": "preview.html", "blockers": [{"gate": "QG-1", "items": [], "message": "A current check is missing."}, {"gate": "QG-9", "items": [{"id": 1}], "message": "Past due"}], "exceptions": []}
    render_ready_result(SimpleNamespace(issue_number=1, candidate=candidate), edition="synthetic")
    assert "A current check is missing." in capsys.readouterr().out
    candidate = {"issue_path": "preview.html", "blockers": [], "exceptions": [{"gate": "QG-1", "selected_reason": "FRESHNESS_DEFERRED", "items": [{"id": 2}, {"id": 3}]}]}
    render_ready_result(SimpleNamespace(issue_number=1, candidate=candidate), edition="synthetic")
    assert "2 items will go out without a current check." in capsys.readouterr().out


def test_real_cli_review_is_read_once_and_archived_from_same_object(repo_root, tmp_path, monkeypatch):
    import json

    from src.core import review_status_store
    reports, _, programs = _cli_workspace(repo_root, tmp_path, monkeypatch)
    _approve_cli_sections(reports, programs)
    load = review_status_store.load_review_status
    reads = []
    def counted(*args, **kwargs):
        reads.append(args)
        return load(*args, **kwargs)
    monkeypatch.setattr(review_status_store, "load_review_status", counted)
    monkeypatch.setattr("src.commands.confirm_stages.draft_loaders.load_review_status", counted)
    ready = _cli("confirm-ready", [*_cli_args(), "--format", "json"])
    assert ready.exit_code in (0, 2), (ready.output, ready.exception)
    assert len(reads) == 1
    data = _cli_preview()
    from src.core.review_status_store import get_review_status_path
    source = get_review_status_path("acme_weekly", reports, programs_root=programs)
    original = source.read_bytes()
    original_ready = data["review_hash"]
    source.write_bytes(original + b"\n# live changed\n")
    assert json.loads(_cli("confirm-ready", [*_cli_args(), "--format", "json"]).output)["review_hash"] != original_ready
    source.write_bytes(original)
    assert data["version"]
    from src.commands import confirm
    write = confirm.write_confirmed_issue
    def mutate_live(**kwargs):
        source.write_bytes(original + b"\n# changed after recheck\n")
        return write(**kwargs)
    monkeypatch.setattr(confirm, "write_confirmed_issue", mutate_live)
    result = _cli("confirm", [*_cli_args(), "--version", data["version"], "--choice", json.dumps(_real_choice(data["version"])), "--force-gate", "QG-1:FRESHNESS_DEFERRED", "--force-gate", "QG-9:ADO_DATE_UNVERIFIED", "--legacy-regex-extractor"])
    assert result.exit_code == 0, (result.output, result.exception)
    from src.core.snapshot_store import get_archive_root
    archive = get_archive_root("acme_weekly", tmp_path / "archive", programs_root=programs)
    assert (archive / "review" / "issue_001.review.yaml").read_bytes() == original


@pytest.mark.parametrize("point", ["first", "before_index", "after_index", "after_index_unknown", "after_hardlock", "after_override", "after_review_reset"])
def test_real_cli_killed_confirmation_recovery_and_next_issue(repo_root, tmp_path, monkeypatch, point):
    import json
    import subprocess
    import sys

    reports, archive, programs = _cli_workspace(repo_root, tmp_path, monkeypatch)
    _approve_cli_sections(reports, programs)
    if point == "after_index_unknown":
        from src.core.draft_artifact_store import load_draft_state
        from src.core.edition_resolver import get_program_output_dir

        draft_path = get_program_output_dir("acme_weekly", programs_root=programs) / "issue_001" / "issue_001.draft.json"
        draft = load_draft_state("acme_weekly", 1, programs_root=programs)
        assert draft is not None
        draft["source_completeness"] = {"base": 1.0, "value": None, "downgraded": True, "reasons": ["population_unknown:ado"]}
        draft_path.write_text(json.dumps(draft), encoding="utf-8")
    data = _cli_preview()
    version = data["version"]
    notice = "Some ADO items may be missing, because we could not confirm that all of them were read."
    if point == "after_index_unknown":
        import re

        assert notice in Path(data["html_path"]).read_text(encoding="utf-8")
        assert re.search(r">[^<>]*\b100%", Path(data["html_path"]).read_text(encoding="utf-8")) is None
    args = [*_cli_args(), "--version", version, "--choice", json.dumps(_real_choice(version)), "--force-gate", "QG-1:FRESHNESS_DEFERRED", "--force-gate", "QG-9:ADO_DATE_UNVERIFIED", "--legacy-regex-extractor"]
    script = """
import os, sys
from pathlib import Path
from src.commands import confirm
from src.commands.confirm_stages import archive_transaction
from src.core import archive_store
from src.core import quality_gates
reports, archive, programs = map(Path, sys.argv[1:4]); point=sys.argv[4]
confirm.REPORTS_ROOT=reports; confirm.ARCHIVE_ROOT=archive; confirm._CONFIRM_PROGRAMS_ROOT=programs; confirm._CONFIRM_EDITIONS_ROOT=programs.parent/'editions'
confirm.evaluate_context_integrity_gates=lambda **kwargs: quality_gates.QualityGateReport(())
quality_gates._evaluate_milestone_risk_linkage_gate=lambda **kwargs: quality_gates.GateEvaluation("QG-16", True, "Synthetic fixture", 2, True)
promote=archive_store._promote_file
def crash(staged, final):
    if point == 'before_index' and final.name == 'index.json':
        os._exit(23)
    result=promote(staged, final)
    if (point == 'first' and final.name == 'issue_001.snapshot.json') or (point in {'after_index', 'after_index_unknown'} and final.name == 'index.json'):
        os._exit(23)
    return result
archive_store._promote_file=crash
reset = confirm.reset_review_status
def crash_after_reset(*args, **kwargs):
    review = reset(*args, **kwargs)
    if point == 'after_review_reset':
        os._exit(23)
    return review
confirm.reset_review_status = crash_after_reset
ledger = archive_transaction._write_ledger_baseline_artifacts
def crash_after_hardlock(**kwargs):
    write_event = kwargs['write_event_fn']
    def write_then_crash(event, **options):
        result = write_event(event, **options)
        if event.event_type == 'operator.baseline_hardlock.v1':
            os._exit(23)
        return result
    if point == 'after_hardlock':
        kwargs['write_event_fn'] = write_then_crash
    return ledger(**kwargs)
archive_transaction._write_ledger_baseline_artifacts = crash_after_hardlock
override = archive_transaction.record_override
def crash_after_override(*args, **kwargs):
    override(*args, **kwargs)
    if point == 'after_override':
        os._exit(23)
archive_transaction.record_override = crash_after_override
from cli import app
sys.argv = ["vertex", *sys.argv[5:]]
app()
"""
    result = subprocess.run([sys.executable, "-c", script, str(reports), str(archive), str(programs), point, "confirm", *args], capture_output=True, text=True, check=False)
    assert result.returncode == 23, (result.stdout, result.stderr)
    from src.core.archive_store import read_archive_index
    from src.core.snapshot_store import get_archive_root
    edition_root = get_archive_root("acme_weekly", archive, programs_root=programs)
    indexed = bool(read_archive_index("acme_weekly", archive, programs_root=programs).issues)
    assert indexed == (point not in {"first", "before_index"})
    assert (edition_root / "snapshots" / "issue_001.snapshot.json").exists()
    retry = _cli("confirm", args)
    assert retry.exit_code == 0, (retry.output, retry.exception)
    if point == "after_index_unknown":
        assert notice in retry.output
        assert notice in (edition_root / "html" / "issue_001.html").read_text(encoding="utf-8")
        snapshot = json.loads((edition_root / "snapshots" / "issue_001.snapshot.json").read_text(encoding="utf-8"))
        assert snapshot["source_completeness"] == draft["source_completeness"]
    assert not (edition_root / "staging").exists()
    if not indexed:
        assert (edition_root / "snapshots" / "issue_001.snapshot.json").exists()
    assert len(read_archive_index("acme_weekly", archive, programs_root=programs).issues) == 1
    from src.core.trusted_baseline_store import load_trusted_baseline_issue

    assert load_trusted_baseline_issue("acme_weekly", editions_root=programs.parent / "editions", programs_root=programs) == 1
    from src.core.analytics_store import get_override_streaks
    from src.core.ledger.event_log import read_events
    from src.core.overrides_store import get_overrides_path
    from src.core.review_status_store import load_review_status

    events = read_events("acme", programs_root=programs)
    assert sum(event.event_type == "operator.baseline_hardlock.v1" for event in events) == 1
    assert sum(event.event_type == "artifact.published.v1" for event in events) == 1
    overrides = get_override_streaks("acme", min_streak=1, programs_root=programs)
    assert overrides and all(row.streak_count == 1 for row in overrides)
    assert get_overrides_path("acme_weekly", reports, issue_number=2, programs_root=programs).is_file()
    assert load_review_status("acme_weekly", reports_root=reports, programs_root=programs).issue_number == 2
    from src.commands.report import generate_report_draft
    generate_report_draft("acme_weekly", issue_number=2, reports_root=reports, archive_root=archive, programs_root=programs,
                          as_of=datetime(2026, 5, 12, 18, tzinfo=timezone.utc), work_item_loader=lambda bundle, timestamp: (_freshness_blocking_items(timestamp), 0), open_browser=False)  # noqa: UP017
    _approve_cli_sections(reports, programs, 2)
    from src.commands import confirm

    load_previous_snapshot = confirm._load_previous_snapshot
    baselines = []

    def observe_baseline(*args, **kwargs):
        snapshot, previous_issue = load_previous_snapshot(*args, **kwargs)
        baselines.append((kwargs["trusted_issue_number"], previous_issue, snapshot.issue_number if snapshot else None))
        return snapshot, previous_issue

    monkeypatch.setattr(confirm, "_load_previous_snapshot", observe_baseline)
    data = _cli_preview(2)
    assert baselines and all(baseline == (1, 1, 1) for baseline in baselines)
    retry = _cli("confirm", [*_cli_args(2), "--version", data["version"], "--choice", json.dumps(_real_choice(data["version"], 2)), "--force-gate", "QG-1:FRESHNESS_DEFERRED", "--force-gate", "QG-9:ADO_DATE_UNVERIFIED", "--legacy-regex-extractor"])
    assert retry.exit_code == 0, (retry.output, retry.exception)
    assert len(read_archive_index("acme_weekly", archive, programs_root=programs).issues) == 2


def test_missing_choice_refuses_real_confirm():
    with pytest.raises(ConfirmError, match="owner choice"):
        confirm_issue("synthetic", 1, force=True)
    with pytest.raises(ConfirmError, match="never posts"):
        confirm_issue("synthetic", 1, choice=choice(), version=choice()["version"], post_weekly_summary_card=True)


@pytest.mark.parametrize(("gate", "reason", "message"), [
    ("QG-1", "ADO_DATE_UNVERIFIED", "same overdue IDs"),
    ("QG-15", "ACTION_DATE_MISSING", "named action owner"),
])
def test_real_confirm_refuses_mismatched_overdue_or_unknown_action_owner(repo_root, tmp_path, monkeypatch, gate, reason, message):
    from src.commands import confirm
    from src.core import confirmation_policy
    from src.core.quality_gates import GateEvaluation, QualityGateReport

    reports, archive, programs = _cli_workspace(repo_root, tmp_path, monkeypatch)
    original = confirm._build_confirm_artifacts

    def artifacts(**kwargs):
        result = original(**kwargs)
        return (QualityGateReport((GateEvaluation(gate, False, "synthetic", 2, True),)), *result[1:])

    monkeypatch.setattr(confirm, "_build_confirm_artifacts", artifacts)
    monkeypatch.setattr(confirmation_policy, "gate_details", lambda *args, **kwargs: [{"id": 1, "owner": "unknown"}])
    with pytest.raises(ConfirmError, match=message):
        confirm_issue("acme_weekly", 1, dry_run=True, force_gate=(f"{gate}:{reason}",),
                      reports_root=reports, archive_root=archive, programs_root=programs)


def test_recovery_keeps_backups_after_each_interrupted_restore(tmp_path):
    import subprocess
    import sys

    from src.core.snapshot_store import mark_staging, record_promotion, recover_staging

    edition = tmp_path / "synthetic"
    staging = edition / "staging"
    mark_staging("synthetic", 1, staging)
    originals = {}
    for name in ("html", "md", "snapshot"):
        final = edition / name
        backup = staging / name
        originals[final] = f"old {name}".encode()
        backup.write_bytes(originals[final])
        final.write_bytes(f"new {name}".encode())
        record_promotion(staging, final, backup, is_dir=False)
    folder = edition / "narratives"
    folder.mkdir()
    (folder / "summary").write_bytes(b"new")
    backup_dir = staging / "old-narratives"
    backup_dir.mkdir()
    (backup_dir / "summary").write_bytes(b"old")
    record_promotion(staging, folder, backup_dir, is_dir=True)
    script = """
import os
import sys
from pathlib import Path
from src.core import snapshot_store
root, stop = Path(sys.argv[1]), int(sys.argv[2])
replaced = os.replace
moved = snapshot_store.shutil.move
count = 0
def crash_after_restore(action, source, target):
    global count
    result = action(source, target)
    if Path(target).parent == root / 'synthetic':
        count += 1
        if count == stop:
            os._exit(23)
    return result
os.replace = lambda source, target: crash_after_restore(replaced, source, target)
snapshot_store.shutil.move = lambda source, target: crash_after_restore(moved, source, target)
snapshot_store.recover_staging('synthetic', 1, root)
"""
    for stop in range(1, len(originals) + 2):
        run = subprocess.run([sys.executable, "-c", script, str(tmp_path), str(stop)], check=False, capture_output=True)
        assert run.returncode == 23, run.stderr
        assert all((staging / final.name).read_bytes() == payload for final, payload in originals.items())
        assert (backup_dir / "summary").read_bytes() == b"old"
    recover_staging("synthetic", 1, tmp_path)
    assert {path: path.read_bytes() for path in originals} == originals
    assert (folder / "summary").read_bytes() == b"old"
    assert not staging.exists()


@pytest.mark.parametrize("change", [{"edition": "other"}, {"issue": 2}, {"version": "sha256:" + "b" * 64}, {"edition": None}])
def test_choice_is_bound_to_edition_issue_and_version(change):
    from src.core.confirmation_policy import validate_choice
    record = {**choice(), "edition": "synthetic", "issue": 1, "version": "sha256:" + "a" * 64, **change}
    with pytest.raises(ConfirmError, match="choice|version|edition|issue"):
        validate_choice(record, edition="synthetic", issue=1, version="sha256:" + "a" * 64)


def test_readiness_is_nonmutating_and_plain(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace

    from src.commands.confirm_stages.confirmation_candidate import confirm_ready_command
    candidate = {"version": "hash", "html_path": "private/path", "blockers": [
        {"gate": "QG-9", "message": "private", "items": [{"id": 1, "date": "2026-01-01"}], "can_publish_openly": True},
        {"gate": "QG-1", "message": "private", "items": [{"id": 1, "date": "2026-01-01"}, {"id": 2, "date": None}], "can_publish_openly": True},
        {"gate": "QG-3", "message": "private", "items": [], "can_publish_openly": False, "sections": ["Executive summary", "Network delivery checks"]},
    ], "exceptions": []}
    result = SimpleNamespace(issue_number=2, candidate=candidate, failures=("block",), exit_code=2)
    monkeypatch.setattr("src.commands.confirm._preflight_confirm_workspace", lambda: (tmp_path, tmp_path, tmp_path))
    def ready(*args, **kwargs):
        assert kwargs.get("candidate") is False
        assert kwargs.get("write_preview") is not True
        return result
    monkeypatch.setattr("src.commands.confirm.confirm_issue", ready)
    import typer
    with pytest.raises(typer.Exit):
        confirm_ready_command("synthetic", 2, "human", None)
    text = capsys.readouterr().out
    assert "1 item has a target date in the past and is still open." in text
    assert "1 item needs a current check before this goes out." in text
    assert "These sections still need your review: Executive summary, Network delivery checks." in text
    assert "private" not in text and "QG-" not in text and "hash" not in text
    assert not list(tmp_path.rglob("*.html"))


def test_changed_version_refuses_confirm():
    from src.core.confirmation_policy import require_version

    with pytest.raises(ConfirmError, match="changed"):
        require_version("sha256:" + "a" * 64, "sha256:" + "b" * 64)


def test_expired_force_and_unknown_reason():
    from src.core.confirmation_policy import parse_forces, validate_forces
    from src.core.quality_gates import GateEvaluation

    gate = GateEvaluation("QG-9", False, "Past due", 2, forceable=True)
    with pytest.raises(ConfirmError, match="expired"):
        validate_forces(parse_forces(("QG-9:ADO_DATE_UNVERIFIED",)), (gate,), now=NOW + timedelta(hours=24), decided_at=NOW)
    with pytest.raises(ConfirmError, match="reason"):
        parse_forces(("QG-9:UNKNOWN",))
    with pytest.raises(ConfirmError, match="gate"):
        validate_forces(parse_forces(("QG-9:ADO_DATE_UNVERIFIED",)), (GateEvaluation("QG-1", False, "Freshness", 2, True),), now=NOW, decided_at=NOW)


def test_unnamed_gate_and_hard_gate_stay_blocked():
    from src.core.confirmation_policy import force_results, parse_forces
    from src.core.quality_gates import GateEvaluation

    gates = (
        GateEvaluation("QG-9", False, "Past due", 2, True),
        GateEvaluation("QG-1", False, "Freshness", 2, True),
        GateEvaluation("QG-8", False, "Risk missing", 3, False),
    )
    selected, blocked = force_results(gates, parse_forces(("QG-9:ADO_DATE_UNVERIFIED",)))
    assert [gate.gate_id for gate in selected] == ["QG-9"]
    assert [gate.gate_id for gate in blocked] == ["QG-1", "QG-8"]
    with pytest.raises(ConfirmError, match="hard|forceable"):
        force_results(gates, parse_forces(("QG-8:ADO_DATE_UNVERIFIED",)))
    with pytest.raises(ConfirmError, match="QG-3"):
        force_results((GateEvaluation("QG-3", False, "Review", 2, True),), parse_forces(("QG-3:EDITORIAL_WARNING",)))


def test_section_choice_requires_explicit_owner_record():
    from src.core.confirmation_policy import validate_choice

    with pytest.raises(ConfirmError, match="owner choice"):
        validate_choice(None, option="Approve section")
    with pytest.raises(ConfirmError, match="option|must be"):
        validate_choice(choice(), option="Approve section")


def test_policy_validation_and_details(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from src.core.confirmation_policy import (
        blockers,
        force_record,
        force_results,
        gate_details,
        notice,
        parse_forces,
        require_version,
        timestamp,
        validate_choice,
    )
    from src.core.models import FreshnessItem
    from src.core.models_v2 import ActionStatus
    from src.core.quality_gates import GateEvaluation

    for invalid in (None, "invalid", "2026-12-23T20:00:00"):
        with pytest.raises(ConfirmError, match="timestamp"):
            timestamp(invalid)
    for invalid in ({}, {**choice(), "when": "2999-01-01T00:00:00Z"}):
        with pytest.raises(ConfirmError, match="owner choice|future|Invalid"):
            validate_choice(invalid)
    for invalid in (("QG-9",), ("QG-9:ADO_DATE_UNVERIFIED", "QG-9:ADO_DATE_UNVERIFIED")):
        with pytest.raises(ConfirmError, match="gate|Duplicate"):
            parse_forces(invalid)
    with pytest.raises(ConfirmError, match="not allowed"):
        force_results((GateEvaluation("QG-9", False, "Past due", 2, True),), {"QG-9": "EDITORIAL_WARNING"})
    with pytest.raises(ConfirmError, match="valid approved"):
        require_version(None, "sha256:" + "b" * 64)
    overdue = GateEvaluation("QG-9", False, "Past due", 2, True)
    fresh = GateEvaluation("QG-1", False, "Freshness", 2, True)
    action = GateEvaluation("QG-15", False, "Open action", 2, True)
    warning = GateEvaluation("QG-2", False, "Editorial", 2, True)
    from tests.unit.test_commands_confirm import _confirmable_items
    work = _confirmable_items(NOW)[0]
    from dataclasses import replace
    work = replace(work, target_date=NOW.date() - timedelta(days=1), custom_fields={"changed_date": NOW})
    report = SimpleNamespace(items=(work,), ado_data_as_of=NOW, program=SimpleNamespace(id="synthetic"),
        freshness=SimpleNamespace(items=(FreshnessItem(work.id, "FR-21", "block", "Past due", None),
            FreshnessItem(999, "FR-99", "warn", "Advisory", None), FreshnessItem(998, "FR-46", "block", "No owner", None))))
    assert gate_details(overdue, report)[0]["date"] == work.target_date.isoformat()
    assert gate_details(fresh, report)[0]["date"] == work.target_date.isoformat()
    assert gate_details(action, report) == []
    monkeypatch.setattr("src.core.quality_gates.current_state.load_current_actions", lambda *args, **kwargs: (
        SimpleNamespace(id="A1", due_date=None, owner_alias="Ved", status=ActionStatus.OPEN),
        SimpleNamespace(id="A2", due_date=NOW.date(), owner_alias="Ved", status=ActionStatus.OPEN),
    ))
    assert gate_details(action, report, tmp_path)[0] == {"id": "A1", "date": None, "owner": "Ved"}
    assert gate_details(warning, report) == []
    rows = blockers((warning, overdue, GateEvaluation("QG-4", True, "Passed", 1, False), GateEvaluation("QG-5", False, "Advisory", 1, False)), report, ("Other failure", "Editorial"), {"QG-2": "EDITORIAL_WARNING"})
    assert rows[-1]["gate"] is None
    assert rows[0]["selected_reason"] == "EDITORIAL_WARNING"
    assert force_record({"QG-9": "ADO_DATE_UNVERIFIED"}, (overdue,), report, actor="Ved", decided_at=NOW, version="hash")["gates"][0]["affected_items"][0]["id"] == work.id
    assert "1 target date is past due" in notice((overdue,), report, {"QG-9": "ADO_DATE_UNVERIFIED"})
    overlapping = SimpleNamespace(items=(work,), ado_data_as_of=NOW, freshness=SimpleNamespace(items=(FreshnessItem(work.id, "FR-21", "block", "Past due", None),)))
    assert "freshness" not in notice((fresh, overdue), overlapping, {"QG-1": "FRESHNESS_DEFERRED", "QG-9": "ADO_DATE_UNVERIFIED"})
    assert "An open action has no due date" in notice((action,), report, {"QG-15": "ACTION_DATE_MISSING"}, tmp_path)
    assert "Editorial" in notice((warning, overdue), report, {"QG-2": "EDITORIAL_WARNING"})


def test_ready_cli_and_candidate_branches(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace

    import typer

    from src.commands.confirm_stages.confirmation_candidate import (
        confirm_preview_command,
        confirm_ready_command,
        decode_choice,
        prepare_confirmation_candidate,
        render_ready_result,
    )
    from src.core.quality_gates import GateEvaluation

    assert decode_choice(None) is None
    assert decode_choice('{"who":"Ved"}') == {"who": "Ved"}
    for invalid in ("invalid", "[]"):
        with pytest.raises(typer.BadParameter):
            decode_choice(invalid)
    render_ready_result(SimpleNamespace(candidate=None), edition="synthetic")
    candidate = {"version": "hash", "html_path": "html", "blockers": [], "exceptions": []}
    result = SimpleNamespace(issue_number=1, candidate=candidate, failures=(), exit_code=0, warnings=(), archive_paths=None, manifest=SimpleNamespace(metadata={}))
    monkeypatch.setattr("src.commands.confirm._preflight_confirm_workspace", lambda: (tmp_path, tmp_path, tmp_path))
    monkeypatch.setattr("src.commands.confirm._next_issue_number_impl", lambda index: 1)
    monkeypatch.setattr("src.commands.confirm.confirm_issue", lambda *args, **kwargs: result)
    monkeypatch.setattr("src.core.archive_store.read_archive_index", lambda *args, **kwargs: None)
    for format in ("json", "human"):
        with pytest.raises(typer.Exit) as exit_info:
            confirm_ready_command("synthetic", None, format, None)
        assert exit_info.value.exit_code == 0
    with pytest.raises(typer.Exit) as exit_info:
        confirm_preview_command("synthetic", 1, "human", None)
    assert exit_info.value.exit_code == 0
    monkeypatch.setattr("src.core.archive_store.read_archive_index", lambda *args, **kwargs: SimpleNamespace(issues=()))
    monkeypatch.setattr("src.commands.confirm.read_archive_index", lambda *args, **kwargs: SimpleNamespace(issues=()))
    monkeypatch.setattr("src.commands.confirm.verify_archive_integrity", lambda *args, **kwargs: SimpleNamespace(ok=True))
    from typer.testing import CliRunner

    from cli import app
    output = CliRunner().invoke(app, ["confirm", "--edition", "synthetic", "--issue", "1", "--dry-run", "--format", "json"])
    assert output.exit_code == 0 and '"issue": 1' in output.output
    with pytest.raises(typer.BadParameter):
        confirm_ready_command("synthetic", 1, "invalid", None)
    result.candidate = None
    with pytest.raises(typer.Exit):
        confirm_ready_command("synthetic", 1, "human", None)
    def refuse(*args, **kwargs):
        raise ConfirmError("refused")
    monkeypatch.setattr("src.commands.confirm.confirm_issue", refuse)
    with pytest.raises(typer.Exit):
        confirm_ready_command("synthetic", 1, "human", None)
    capsys.readouterr()
    report = SimpleNamespace(generated_at=NOW, ado_data_as_of=NOW, review_status=None, items=())
    gate = GateEvaluation("QG-2", False, "Editorial", 2, True)
    monkeypatch.setattr("src.commands.confirm._build_confirmed_eml_bytes", lambda *args, **kwargs: b"eml")
    monkeypatch.setattr("src.commands.confirm_stages.confirmation_candidate.load_draft_manifest", lambda *args, **kwargs: {})
    monkeypatch.setattr("src.commands.confirm_stages.confirmation_candidate.get_program_output_dir", lambda *args, **kwargs: tmp_path)
    artifacts = (None, None, {}, SimpleNamespace(metadata={}), "<html>text</html>", "text", report)
    prepared = prepare_confirmation_candidate("synthetic", 1, SimpleNamespace(config={}), {}, None, artifacts, (gate,), {"QG-2": "EDITORIAL_WARNING"}, (), tmp_path, write=False)
    assert prepared["html_bytes"].startswith(b"<p")
    assert b"Publication exception:" in prepared["md_bytes"]
    assert "version" in prepared


def test_plain_unlisted_blocker_and_final_warnings(capsys):
    from types import SimpleNamespace

    import typer

    from src.commands.confirm_stages.confirmation_candidate import render_ready_result
    from src.commands.confirm_stages.post_confirm_support import render_confirm_result

    candidate = {"blockers": [{"gate": "QG-3", "message": "Review gate failed", "items": [], "sections": []},
                              {"gate": "QG-4", "message": "QG-4: Reader wording needs attention.", "items": []}], "exceptions": []}
    render_ready_result(SimpleNamespace(issue_number=1, candidate=candidate), edition="synthetic")
    text = capsys.readouterr().out
    assert "Some sections still need your review." in text
    assert "Reader wording needs attention." in text and "QG-4" not in text
    with pytest.raises(typer.Exit) as exit_info:
        render_confirm_result(SimpleNamespace(issue_number=1, failures=("QG-4: Reader wording needs attention.",), exit_code=3), edition="synthetic", dry_run=False)
    assert exit_info.value.exit_code == 3
    assert "Reader wording needs attention." in capsys.readouterr().out
    with pytest.raises(typer.Exit):
        render_confirm_result(SimpleNamespace(issue_number=1, failures=(), warnings=("Next-issue overrides need review.",), exit_code=0), edition="synthetic", dry_run=False)
    assert "Some next-issue information needs your review." in capsys.readouterr().out


def test_preflight_refuses_config_changes_and_preserves_dry_run(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from src.commands.confirm_stages.confirmation_candidate import (
        load_confirm_preflight,
    )
    from src.core.exceptions import ConfigError
    from src.core.manifest_writer import hash_jsonable

    bundle = SimpleNamespace(program=SimpleNamespace(id="synthetic"), config={}, program_context=None)
    state = {}
    manifest = SimpleNamespace(config_hash=hash_jsonable({}))
    monkeypatch.setattr("src.commands.confirm.resolve_report_workspace_roots", lambda *args: (tmp_path, tmp_path, tmp_path))
    monkeypatch.setattr("src.commands.confirm.load_bundle", lambda *args, **kwargs: bundle)
    monkeypatch.setattr("src.commands.confirm._load_draft_state", lambda *args, **kwargs: state)
    monkeypatch.setattr("src.commands.confirm._load_confirm_draft_manifest", lambda *args, **kwargs: manifest)
    monkeypatch.setattr("src.commands.confirm._load_confirm_overrides", lambda *args, **kwargs: "overrides")
    calls = []
    monkeypatch.setattr("src.commands.confirm._validate_weekly_summary_card_request", lambda **kwargs: calls.append(kwargs))
    assert load_confirm_preflight("synthetic", 1, reports_root=None, archive_root=None, programs_root=tmp_path,
                                  post_weekly_summary_card=True, dry_run=True)[-1] == "overrides"
    assert calls
    manifest.config_hash = "wrong"
    with pytest.raises(ConfigError, match="configuration changed"):
        load_confirm_preflight("synthetic", 1, reports_root=None, archive_root=None, programs_root=tmp_path,
                               post_weekly_summary_card=False, dry_run=True)
    manifest.config_hash = hash_jsonable({})
    state["program_context_sha256"] = "wrong"
    with pytest.raises(ConfigError, match="Program context changed"):
        load_confirm_preflight("synthetic", 1, reports_root=None, archive_root=None, programs_root=tmp_path,
                               post_weekly_summary_card=False, dry_run=True)
    with pytest.raises(ConfirmError, match="never posts"):
        confirm_issue("synthetic", 1, choice=choice(datetime.now(timezone.utc)), post_weekly_summary_card=True)  # noqa: UP017


def test_preview_equals_archive_and_old_archive_loads(tmp_path: Path):
    from src.core.confirmation_policy import candidate_hash, read_candidate

    paths = {name: tmp_path / name for name in ("html", "md", "eml")}
    for name, path in paths.items():
        path.write_bytes(name.encode())
    snapshot = {"id": "synthetic"}
    version = candidate_hash(paths["html"].read_bytes(), paths["md"].read_bytes(), paths["eml"].read_bytes(), snapshot)
    assert version == candidate_hash(b"html", b"md", b"eml", snapshot)
    assert read_candidate(paths["html"], paths["md"], paths["eml"], snapshot) == version
    assert candidate_hash(b"html", b"md", b"eml", {"id": "changed"}) != version
    import json

    from src.core.archive_store import read_archive_index

    index = tmp_path / "synthetic" / "index.json"
    index.parent.mkdir()
    index.write_text(json.dumps({"edition": "synthetic", "issues": [{
        "issue_number": 1, "generated_at": NOW.isoformat(), "kind": "confirmed",
        "html_path": "old.html", "md_path": "old.md", "snapshot_path": "old.snapshot.json",
        "manifest_path": "old.json",
    }]}), encoding="utf-8")
    entry = read_archive_index("synthetic", tmp_path).issues[0]
    assert entry.kind == "confirmed" and entry.metadata == {}


def test_weekly_path_ready_blockers_choices_confirm_eml(repo_root, tmp_path, monkeypatch, capsys):
    import json
    import os

    import yaml

    from src.commands.confirm import render_ready_result
    from src.commands.confirm_stages.post_confirm_support import render_confirm_result
    from src.commands.report import generate_report_draft
    from src.core.archive_store import read_archive_index
    from src.core.overrides_store import get_overrides_path
    from src.core.quality_gates import GateEvaluation, QualityGateReport

    walkthrough = os.environ.get("CONFIRM_WALKTHROUGH")
    transcript = []

    def capture() -> None:
        transcript.append(capsys.readouterr().out)

    monkeypatch.setattr("src.commands.confirm.evaluate_context_integrity_gates", lambda **kwargs: QualityGateReport(()))
    monkeypatch.setattr("src.core.quality_gates._evaluate_milestone_risk_linkage_gate", lambda **kwargs: GateEvaluation("QG-16", True, "Synthetic fixture", 2, True))

    reports = stage_v2_report_workspace(repo_root, tmp_path)
    archive = tmp_path / "archive"
    programs = reports.parent / "programs"
    disable_kusto_in_report_copy(reports)
    as_of = datetime(2026, 5, 5, 18, tzinfo=timezone.utc)  # noqa: UP017
    generate_report_draft("acme_weekly", reports_root=reports, archive_root=archive, programs_root=programs,
                          as_of=as_of, work_item_loader=lambda bundle, timestamp: (_freshness_blocking_items(timestamp), 0),
                          open_browser=False)
    path = get_overrides_path("acme_weekly", reports, issue_number=1)
    overrides = yaml.safe_load(path.read_text(encoding="utf-8"))
    for scorecard in overrides["scorecards"].values():
        for dimension in scorecard.values():
            dimension["risk"] = "low"
    _ack_decision_strip(overrides)
    path.write_text(yaml.safe_dump(overrides), encoding="utf-8")
    _write_authored_exec_summary(reports, 1)
    _write_authored_workstream_narratives(reports, 1)
    kwargs = {"reports_root": reports, "archive_root": archive, "programs_root": programs}
    from unittest.mock import Mock
    alerts = Mock()
    monkeypatch.setattr("src.commands.confirm._emit_source_health_alerts_best_effort", alerts)
    read_only = confirm_issue("acme_weekly", 1, dry_run=True, readiness=True, **kwargs)
    assert read_only.candidate is not None and not alerts.called
    assert not Path(read_only.candidate["html_path"]).exists()
    render_ready_result(read_only, edition="acme_weekly")
    capture()
    ready = confirm_issue("acme_weekly", 1, dry_run=True, candidate=True, **kwargs)
    assert ready.candidate is not None
    assert ready.candidate["blockers"]
    assert ready.candidate["html_path"]
    render_ready_result(ready, edition="acme_weekly")
    capture()
    gates = {row["gate"]: row for row in ready.candidate["blockers"]}
    assert "QG-1" in gates
    assert gates["QG-1"]["items"]
    assert gates["QG-3"]["can_publish_openly"] is False
    assert gates["QG-3"]["forceable"] is False
    from dataclasses import replace

    from src.core.models import ReviewState
    from src.core.review_status_store import load_review_status, save_review_status
    review = load_review_status("acme_weekly", reports_root=reports, programs_root=programs)
    assert review is not None
    approved = replace(review, sections=tuple(replace(section, state=ReviewState.APPROVED, reviewer="Ved",
                       owner_choice={"who": "Ved", "when": datetime.now(timezone.utc).isoformat(), "question": "Approve section?", "option": "Approve section", "edition": "acme_weekly", "issue": 1, "version": ready.candidate["version"], "label": "owner choice recorded by agent in chat"})  # noqa: UP017
                       for section in review.sections))
    save_review_status("acme_weekly", approved, reports_root=reports, programs_root=programs)
    choices = ("QG-1:FRESHNESS_DEFERRED",)
    if "QG-9" in gates:
        choices += ("QG-9:ADO_DATE_UNVERIFIED",)
    selected = confirm_issue("acme_weekly", 1, dry_run=True, candidate=True, force_gate=choices, **kwargs)
    assert selected.candidate is not None
    assert not selected.failures, selected.failures
    render_ready_result(selected, edition="acme_weekly")
    capture()
    version = selected.candidate["version"]
    preview = {name: Path(selected.candidate[f"{name}_path"]).read_bytes() for name in ("html", "md", "eml")}
    assert b"Publication exception:" in preview["html"]
    current_choice = choice(datetime.now(timezone.utc))  # noqa: UP017
    current_choice = {**current_choice, "edition": "acme_weekly", "version": version}
    with pytest.raises(ConfirmError, match="changed"):
        confirm_issue("acme_weekly", 1, version="sha256:" + "a" * 64, choice={**current_choice, "version": "sha256:" + "a" * 64}, force_gate=choices, **kwargs)
    result = confirm_issue("acme_weekly", 1, version=version, choice=current_choice, force_gate=choices, **kwargs)
    assert not result.failures, result.failures
    assert result.archive_paths is not None and result.archive_paths.eml_path is not None
    assert result.archive_paths.eml_path.read_bytes() == preview["eml"]
    assert result.archive_paths.html_path.read_bytes() == preview["html"]
    assert result.archive_paths.md_path.read_bytes() == preview["md"]
    import typer
    with pytest.raises(typer.Exit):
        render_confirm_result(result, edition="acme_weekly", dry_run=False)
    capture()
    transcript.append("JSON detail: " + json.dumps({"eml_path": str(result.archive_paths.eml_path)}))
    if walkthrough:
        Path(walkthrough).write_text("\n".join(transcript), encoding="utf-8")
    manifest = json.loads(result.archive_paths.manifest_path.read_text(encoding="utf-8"))
    assert manifest["metadata"]["owner_choice"]["label"] == "owner choice recorded by agent in chat"
    assert manifest["metadata"]["operator_force"]["gates"][0]["gate"] == "QG-1"
    assert manifest["qg_results"]["QG-1"] is False
    assert read_archive_index("acme_weekly", archive).issues[0].kind == "confirmed"
