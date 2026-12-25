from datetime import datetime, timezone
from pathlib import Path

import pytest
from dataclasses import replace

from src.core.exceptions import ConfigError
from src.core.gather_unfinished import (
    begin_gather_mark, clear_gather_mark, gather_mark_path, require_finished_gather,
    step_gather_mark,
)
from tests.support.gather_config_fixture import seed_gather_program


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _clear_with_lease(root: Path, run: str, *, facts_only: bool = False) -> None:
    from src.core.gather_run_manifest import GATHER_MUTATION_DOMAIN
    from src.core.workspace_lease import acquire_lease, release_lease

    lease = acquire_lease("acme", "casey", mutation_domain=GATHER_MUTATION_DOMAIN, programs_root=root)
    try:
        clear_gather_mark("acme", root, run, facts_only=facts_only, lease_owner=lease.owner, fencing_token=lease.fencing_token)
    finally:
        release_lease(lease, programs_root=root)


def test_missing_marker_and_atomic_replacement(tmp_path: Path) -> None:
    assert require_finished_gather("acme", tmp_path).run_id is None
    begin_gather_mark("acme", tmp_path, "one", NOW, facts_only=False)
    with pytest.raises(ConfigError, match="one.*run the gather again"):
        require_finished_gather("acme", tmp_path)
    begin_gather_mark("acme", tmp_path, "two", NOW, facts_only=False)
    with pytest.raises(ConfigError, match="one.*two"):
        _clear_with_lease(tmp_path, "one")
    with pytest.raises(ConfigError, match="two"):
        require_finished_gather("acme", tmp_path)
    _clear_with_lease(tmp_path, "two")
    assert require_finished_gather("acme", tmp_path).state == "complete"
    assert gather_mark_path("acme", tmp_path).exists()


def test_facts_only_and_second_check(tmp_path: Path) -> None:
    begin_gather_mark("acme", tmp_path, "full", NOW, facts_only=False)
    begin_gather_mark("acme", tmp_path, "facts", NOW, facts_only=True)
    _clear_with_lease(tmp_path, "facts", facts_only=True)
    with pytest.raises(ConfigError, match="full"):
        require_finished_gather("acme", tmp_path)
    _clear_with_lease(tmp_path, "full")
    mark = require_finished_gather("acme", tmp_path)
    begin_gather_mark("acme", tmp_path, "facts2", NOW, facts_only=True)
    _clear_with_lease(tmp_path, "facts2", facts_only=True)
    with pytest.raises(ConfigError, match="changed"):
        require_finished_gather("acme", tmp_path, since=mark)


def test_unreadable_marker_refuses_and_replacement_recovers(tmp_path: Path) -> None:
    path = gather_mark_path("acme", tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text("{invalid", encoding="utf-8")
    with pytest.raises(ConfigError, match="unreadable"):
        require_finished_gather("acme", tmp_path)
    with pytest.raises(ConfigError, match="unreadable"):
        begin_gather_mark("acme", tmp_path, "facts", NOW, facts_only=True)
    begin_gather_mark("acme", tmp_path, "one", NOW, facts_only=False)
    step_gather_mark("acme", tmp_path, "one", "signals", facts_only=False)
    with pytest.raises(ConfigError, match="signals"):
        require_finished_gather("acme", tmp_path)


def test_pointer_change_refuses_even_when_complete(tmp_path: Path) -> None:
    begin_gather_mark("acme", tmp_path, "one", NOW, facts_only=False)
    _clear_with_lease(tmp_path, "one")
    mark = require_finished_gather("acme", tmp_path)
    pointer = tmp_path / "acme" / "runtime" / "gather_runs" / "latest.json"
    pointer.parent.mkdir(parents=True, exist_ok=True)
    pointer.write_text('{"run_id":"different"}', encoding="utf-8")
    with pytest.raises(ConfigError, match="changed"):
        require_finished_gather("acme", tmp_path, since=mark)


def test_gather_fence_stops_at_lost_lease(tmp_path: Path) -> None:
    from src.core.gather_unfinished import fence_gather_write, gather_marker_fence
    begin_gather_mark("acme", tmp_path, "one", NOW)
    def lost() -> None:
        raise RuntimeError("lease lost")
    with gather_marker_fence("acme", tmp_path, "one", lease=lost):
        with pytest.raises(RuntimeError, match="lease lost"):
            fence_gather_write("signals")
    with pytest.raises(ConfigError, match="start"):
        require_finished_gather("acme", tmp_path)


def test_incident_duplicate_is_skipped_under_same_program(tmp_path: Path) -> None:
    from src.core.incident_journal_store import append_incident_entry, read_incident_entries
    from src.core.models import Confidence
    from src.core.models_v2 import IncidentEntry
    entry = IncidentEntry(program_id="acme", incident_id="i", signal_id="s", observed_at=NOW, recorded_at=NOW, belief_change_summary="first", workstream_id=None, confidence=Confidence.HIGH)
    append_incident_entry(entry, programs_root=tmp_path)
    append_incident_entry(replace(entry, belief_change_summary="retry"), programs_root=tmp_path)
    append_incident_entry(replace(entry, signal_id="different"), programs_root=tmp_path)
    assert len(read_incident_entries("acme", programs_root=tmp_path)) == 2


def test_plane1_fact_load_failure_propagates(tmp_path: Path) -> None:
    from src.commands.gather_pipeline.finalization_stage import compute_and_persist_plane1_changes
    def fail(*args: object, **kwargs: object) -> None:
        raise ValueError("facts unavailable")
    with pytest.raises(ValueError, match="facts unavailable"):
        compute_and_persist_plane1_changes("acme", tmp_path, NOW, load_program_facts=fail, project_milestones=fail, project_risk_entries=fail, project_decision_entries=fail, project_assumptions=fail, project_workstreams=fail, load_plane1_last_seen=fail, compute_plane1_changes=fail, append_plane1_changes=fail, build_plane1_snapshot=fail, shadow_write_plane1_snapshot=fail, persist_program_fact_snapshot=fail, write_plane1_last_seen=fail)


def test_off_gather_lease_failure_and_rerun(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.commands import gather
    from src.commands.gather_pipeline.lifecycle_policy import GatherRuntimePolicy
    from src.commands.gather_pipeline.models import GatherArtifacts
    from src.core.workspace_lease import read_lease_state
    seed_gather_program(tmp_path)
    monkeypatch.setattr(gather, "load_gather_runtime_policy", lambda *a, **k: GatherRuntimePolicy(run_manifest_mode="off"))
    def fail(*args: object, **kwargs: object) -> GatherArtifacts:
        assert read_lease_state("acme", mutation_domain=gather.GATHER_MUTATION_DOMAIN, programs_root=tmp_path) is not None
        raise RuntimeError("failed")
    monkeypatch.setattr(gather, "_gather_program_impl", fail)
    with pytest.raises(RuntimeError, match="failed"):
        gather.gather_program("acme", programs_root=tmp_path)
    with pytest.raises(ConfigError, match="Unfinished"):
        require_finished_gather("acme", tmp_path)
    monkeypatch.setattr(gather, "_gather_program_impl", lambda *a, **k: GatherArtifacts(program_id="acme", scanned_items=0, discovered_signals=0, new_signals=0, pending_review=0, trajectory_updates=0, auto_reviews_written=0, ado_calls=0))
    gather.gather_program("acme", programs_root=tmp_path)
    assert require_finished_gather("acme", tmp_path).state == "complete"


@pytest.mark.parametrize("mode", ["off", "facts"])
def test_real_process_kill_retains_marker(tmp_path: Path, mode: str) -> None:
    import os
    import subprocess
    import sys
    seed_gather_program(tmp_path)
    code = """
import os, sys
from datetime import datetime, timezone
from pathlib import Path
from src.commands import gather
from src.commands.gather_pipeline.lifecycle_policy import GatherRuntimePolicy
from src.core.gather_unfinished import fence_gather_write
root = Path(sys.argv[1])
mode = sys.argv[2]
def stop(*args, **kwargs):
    fence_gather_write('signals' if mode == 'off' else 'plane1_changelog')
    os._exit(23)
if mode == 'off':
    gather.load_gather_runtime_policy = lambda *a, **k: GatherRuntimePolicy(run_manifest_mode='off')
    gather._gather_program_impl = stop
    gather.gather_program('acme', programs_root=root)
else:
    gather._compute_and_persist_plane1_changes = stop
    gather._run_facts_only('acme', root, datetime.now(timezone.utc))
"""
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[2]))
    result = subprocess.run([sys.executable, "-c", code, str(tmp_path), mode], env=env, check=False)
    assert result.returncode == 23
    with pytest.raises(ConfigError, match="signals|plane1_changelog"):
        require_finished_gather("acme", tmp_path)


@pytest.mark.parametrize(("module", "function", "arguments"), [
    ("propose", "generate_section_revision_proposals", {"edition_name": "acme_weekly"}),
    ("prep", "generate_prep_brief", {"edition_name": "acme_weekly"}),
    ("decision_brief", "generate_decision_brief", {"edition_name": "acme_weekly"}),
    ("review_full", "generate_review_full", {"edition_name": "acme_weekly"}),
    ("review_full", "prepare_review_full_context", {"edition_name": "acme_weekly"}),
    ("review_sections", "export_review_section", {"edition_name": "acme_weekly", "section_id": "exec_summary"}),
    ("synthesize", "synthesize_workstream", {"program_id": "acme", "workstream_id": "acme"}),
    ("owner_pack", "generate_owner_pack", {"program_id": "acme", "owner_alias": "owner_one"}),
    ("nudge", "generate_full_hygiene_nudges", {"program_id": "acme", "dry_run": False}),
    ("deck_companion", "generate_deck_companion", {"edition_name": "acme_weekly"}),
    ("review_proposals", "generate_review_proposals", {"edition_name": "acme_weekly"}),
])
def test_guarded_services_refuse_before_reading(tmp_path: Path, module: str, function: str, arguments: dict[str, str]) -> None:
    import importlib
    import inspect
    root = tmp_path / "programs"
    edition = root / "acme" / "editions" / "acme_weekly.yaml"
    edition.parent.mkdir(parents=True)
    edition.write_text("program_id: acme\n", encoding="utf-8")
    begin_gather_mark("acme", root, "unfinished", NOW)
    target = getattr(importlib.import_module(f"src.commands.{module}"), function)
    kwargs = {**arguments}
    if "reports_root" in inspect.signature(target).parameters:
        kwargs["reports_root"] = tmp_path / "reports"
    if module not in {"deck_companion", "review_proposals"}:
        kwargs["programs_root"] = root
    with pytest.raises(ConfigError, match="unfinished"):
        target(**kwargs)


@pytest.mark.parametrize(("module", "function", "arguments"), [
    ("propose", "propose_command", ["--edition", "acme_weekly"]),
    ("escalate", "escalate_command", ["--edition", "acme_weekly"]),
    ("publish_gate", "publish_gate_command", ["--edition", "acme_weekly"]),
    ("synthesize", "synthesize_command", ["--program", "acme", "--workstream", "acme"]),
])
def test_guarded_cli_refuses_unfinished(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, module: str, function: str, arguments: list[str]) -> None:
    import importlib
    import typer
    from typer.testing import CliRunner
    root = tmp_path / "programs"
    edition = root / "acme" / "editions" / "acme_weekly.yaml"
    edition.parent.mkdir(parents=True)
    edition.write_text("program_id: acme\n", encoding="utf-8")
    begin_gather_mark("acme", root, "unfinished", NOW)
    mod = importlib.import_module(f"src.commands.{module}")
    monkeypatch.setattr(mod, "PROGRAMS_ROOT", root, raising=False)
    app = typer.Typer()
    app.command()(getattr(mod, function))
    result = CliRunner().invoke(app, arguments)
    assert result.exit_code != 0
    assert "unfinished" in result.output


@pytest.mark.parametrize(("module", "function", "arguments"), [
    ("prep", "prep_command", ["--edition", "acme_weekly"]),
    ("decision_brief", "decision_brief_command", ["--edition", "acme_weekly"]),
    ("owner_pack", "owner_pack_command", ["--program", "acme", "--owner", "owner_one"]),
])
def test_artifact_cli_prints_full_recovery_message(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, module: str, function: str, arguments: list[str]) -> None:
    import importlib
    import typer
    from typer.testing import CliRunner
    root = tmp_path / "programs"
    edition = root / "acme" / "editions" / "acme_weekly.yaml"
    edition.parent.mkdir(parents=True)
    edition.write_text("program_id: acme\n", encoding="utf-8")
    begin_gather_mark("acme", root, "unfinished", NOW)
    mod = importlib.import_module(f"src.commands.{module}")
    monkeypatch.setattr(mod, "PROGRAMS_ROOT", root)
    if module == "prep":
        monkeypatch.setattr(mod, "_preflight_prep_workspace", lambda: None)
    if module == "decision_brief":
        monkeypatch.setattr(mod, "_preflight_decision_brief_workspace", lambda: None)
    app = typer.Typer()
    app.command()(getattr(mod, function))
    result = CliRunner().invoke(app, arguments)
    assert result.exit_code == 2
    assert "run the gather again until it completes; until then do not draft" in result.output


def test_invalid_utf8_marker_refuses_and_full_replaces(tmp_path: Path) -> None:
    path = gather_mark_path("acme", tmp_path)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"\xff")
    with pytest.raises(ConfigError, match="unreadable"):
        require_finished_gather("acme", tmp_path)
    begin_gather_mark("acme", tmp_path, "full", NOW)
    assert path.read_text(encoding="utf-8")


def test_full_completion_retires_failed_facts_only(tmp_path: Path) -> None:
    begin_gather_mark("acme", tmp_path, "facts", NOW, facts_only=True)
    begin_gather_mark("acme", tmp_path, "full", NOW)
    _clear_with_lease(tmp_path, "full")
    assert require_finished_gather("acme", tmp_path).facts_only is None


def test_clear_checks_current_lease_inside_marker_lock(tmp_path: Path) -> None:
    from src.core.gather_run_manifest import GATHER_MUTATION_DOMAIN
    from src.core.workspace_lease import acquire_lease, release_lease
    first = acquire_lease("acme", "first", mutation_domain=GATHER_MUTATION_DOMAIN, programs_root=tmp_path)
    begin_gather_mark("acme", tmp_path, "one", NOW)
    release_lease(first, programs_root=tmp_path)
    second = acquire_lease("acme", "second", mutation_domain=GATHER_MUTATION_DOMAIN, programs_root=tmp_path)
    with pytest.raises(ConfigError, match="lease"):
        clear_gather_mark("acme", tmp_path, "one", lease_owner="first", fencing_token=first.fencing_token)
    assert second.owner == "second"


def test_torn_incident_last_line_is_preserved_and_skipped(tmp_path: Path) -> None:
    from src.core.incident_journal_store import append_incident_entry, get_incident_journal_path, read_incident_entries
    from src.core.models import Confidence
    from src.core.models_v2 import IncidentEntry
    path = get_incident_journal_path("acme", tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text('{"torn":', encoding="utf-8")
    entry = IncidentEntry(program_id="acme", incident_id="i", signal_id="s", observed_at=NOW, recorded_at=NOW, belief_change_summary="ok", workstream_id=None, confidence=Confidence.HIGH)
    append_incident_entry(entry, tmp_path)
    assert '{"torn":' in path.read_text(encoding="utf-8")
    assert read_incident_entries("acme", programs_root=tmp_path) == (entry,)


def test_guard_decorator_requires_explicit_scope_and_unknown_edition(tmp_path: Path) -> None:
    from src.core.gather_unfinished import guarded_gather_entry
    @guarded_gather_entry(edition="edition")
    def service(*, edition: str, programs_root: Path) -> str:
        return "ran"
    with pytest.raises(Exception, match="Unknown edition"):
        service(edition="missing", programs_root=tmp_path)
    with pytest.raises(TypeError):
        guarded_gather_entry(service)


def test_background_synthesis_uses_internal_fence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.commands import synthesize
    from src.commands.gather_pipeline import projection_stage
    from src.core.gather_unfinished import gather_marker_fence, is_internal_gather_service
    monkeypatch.setattr(projection_stage, "load_ai_proposals", lambda *a, **k: ())
    def fake(**kwargs):
        assert is_internal_gather_service("acme", tmp_path)
        return object()
    monkeypatch.setattr(synthesize, "synthesize_workstream", fake)
    begin_gather_mark("acme", tmp_path, "full", NOW)
    with gather_marker_fence("acme", tmp_path, "full"):
        assert projection_stage.run_background_synthesis("acme", "ws", tmp_path, NOW)


@pytest.mark.parametrize("boundary", ["signals", "gather_state", "latest_pointer"])
def test_shadow_real_process_kill_at_write_boundaries(tmp_path: Path, boundary: str) -> None:
    import os
    import subprocess
    import sys
    seed_gather_program(tmp_path)
    code = """
import os, sys
from datetime import datetime, timezone
from pathlib import Path
from src.commands import gather
from src.commands.gather_pipeline.lifecycle_policy import GatherRuntimePolicy
from src.commands.gather_pipeline.models import GatherArtifacts
from src.core import gather_run_manifest as manifest
from src.core.gather_unfinished import fence_gather_write
from src.core.journal import append_signal
from src.core.gather_state_store import write_gather_state
from src.core.models import Confidence
from src.core.models_v2 import Signal
root=Path(sys.argv[1]); boundary=sys.argv[2]; now=datetime.now(timezone.utc)
gather.load_gather_runtime_policy=lambda *a,**k: GatherRuntimePolicy(run_manifest_mode='shadow')
def implementation(*args,**kwargs):
    if boundary == 'signals':
        fence_gather_write('signals')
        append_signal(Signal(id='s',timestamp=now,source='ado',program_id='acme',workstream_id=None,entity_refs=(),text='signal',raw_ref=None,confidence=Confidence.HIGH),programs_root=root)
        os._exit(23)
    if boundary == 'gather_state':
        fence_gather_write('gather_state')
        write_gather_state('acme',gathered_at=now,scanned_items=0,discovered_signals=0,new_signals=0,pending_review=0,trajectory_updates=0,auto_reviews_written=0,ado_calls=0,archived_journal_files=0,background_proposals=0,programs_root=root)
        os._exit(23)
    return GatherArtifacts(program_id='acme',scanned_items=0,discovered_signals=0,new_signals=0,pending_review=0,trajectory_updates=0,auto_reviews_written=0,ado_calls=0)
gather._gather_program_impl=implementation
original=manifest._write_pointer
def pointer(path,**kwargs):
    original(path,**kwargs)
    if boundary == 'latest_pointer' and path.name == 'latest.json':
        os._exit(23)
manifest._write_pointer=pointer
gather.gather_program('acme',programs_root=root)
"""
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[2]))
    result = subprocess.run([sys.executable, "-c", code, str(tmp_path), boundary], env=env, check=False)
    assert result.returncode == 23
    with pytest.raises(ConfigError, match=boundary):
        require_finished_gather("acme", tmp_path)
    if boundary == "latest_pointer":
        assert (tmp_path / "acme" / "runtime" / "gather_runs" / "latest.json").exists()


def test_real_lease_takeover_stops_next_write(tmp_path: Path) -> None:
    import time
    from src.core.gather_run_manifest import GATHER_MUTATION_DOMAIN
    from src.core.gather_unfinished import gather_marker_fence
    from src.core.workspace_lease import LeaseFencingTokenStale, acquire_lease, renew_lease
    old = acquire_lease("acme", "old", mutation_domain=GATHER_MUTATION_DOMAIN, ttl_seconds=1, programs_root=tmp_path)
    begin_gather_mark("acme", tmp_path, "old", NOW)
    time.sleep(1.1)
    newer = acquire_lease("acme", "new", mutation_domain=GATHER_MUTATION_DOMAIN, programs_root=tmp_path)
    assert newer.fencing_token > old.fencing_token
    with gather_marker_fence("acme", tmp_path, "old", lease=lambda: renew_lease(old, programs_root=tmp_path)) as fence:
        with pytest.raises(LeaseFencingTokenStale):
            fence("signals")
    with pytest.raises(ConfigError, match="start"):
        require_finished_gather("acme", tmp_path)


def test_interactive_ai_rejection_stays_usable_but_accept_refuses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace
    from src.commands import ai_proposals
    proposal = SimpleNamespace(id="p")
    monkeypatch.setattr(ai_proposals, "load_proposals", lambda *a, **k: (proposal,))
    monkeypatch.setattr(ai_proposals, "_format_proposal", lambda *_: "proposal")
    monkeypatch.setattr(ai_proposals, "_REJECTORS", {"risk": lambda p, **k: p})
    monkeypatch.setattr(ai_proposals, "stage_proposal", lambda *a, **k: None)
    begin_gather_mark("acme", tmp_path, "unfinished", NOW)
    assert ai_proposals.run_proposal_review_session("acme", "risk", programs_root=tmp_path, confirm_fn=lambda *_: False, prompt_fn=lambda *_: "reason", echo_fn=lambda *_: None) == 1
    with pytest.raises(ConfigError, match="unfinished"):
        ai_proposals.run_proposal_review_session("acme", "risk", programs_root=tmp_path, confirm_fn=lambda *_: True, echo_fn=lambda *_: None)


def test_direct_decision_nudge_apply_refuses(tmp_path: Path) -> None:
    from types import SimpleNamespace
    from src.commands.decisions import apply_decision_ask_nudge
    begin_gather_mark("acme", tmp_path, "unfinished", NOW)
    with pytest.raises(ConfigError, match="unfinished"):
        apply_decision_ask_nudge(SimpleNamespace(ask=SimpleNamespace(program_id="acme")), programs_root=tmp_path)


def test_confirm_recovery_reuses_first_token(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.commands import confirm
    root = tmp_path / "programs"
    mark = require_finished_gather("acme", root)
    monkeypatch.setattr(confirm, "validate_choice", lambda *a, **k: None)
    monkeypatch.setattr(confirm, "resume_confirmation", lambda *a, **k: k["gather_guard_mark"])
    assert confirm.confirm_issue("missing", 1, version="v", programs_root=root, gather_guard_mark=mark) is mark


def test_verbose_trace_starts_after_marker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json
    import typer
    from typer.testing import CliRunner
    from src.commands import gather
    from src.commands.gather_pipeline.lifecycle_policy import GatherRuntimePolicy
    from src.commands.gather_pipeline.models import GatherArtifacts
    root = tmp_path / "programs"
    seed_gather_program(root)
    monkeypatch.setattr(gather, "PROGRAMS_ROOT", root)
    monkeypatch.setattr(gather, "get_command_trace_path", lambda *a, **k: tmp_path / "trace.log")
    monkeypatch.setattr(gather, "load_gather_runtime_policy", lambda *a, **k: GatherRuntimePolicy(run_manifest_mode="off"))
    steps = {}

    def log(message, **_):
        mark = json.loads(gather_mark_path("acme", root).read_text(encoding="utf-8"))
        steps[message] = mark["step"]

    def configure(*args, **kwargs):
        assert gather_mark_path("acme", root).exists()
        return type("Logger", (), {"info": staticmethod(log)})()
    monkeypatch.setattr(gather, "configure_file_logging", configure)
    def fake(program_id, **kwargs):
        kwargs["progress_callback"](gather.GatherProgressEvent(step_index=1, step_count=1, step_name="prepare", elapsed_seconds=0, detail="ok"))
        return GatherArtifacts(program_id=program_id, scanned_items=0, discovered_signals=0, new_signals=0, pending_review=0, trajectory_updates=0, auto_reviews_written=0, ado_calls=0)
    monkeypatch.setattr(gather, "_gather_program_impl", fake)
    app = typer.Typer()
    app.command()(gather.gather_command)
    result = CliRunner().invoke(app, ["--program", "acme", "--verbose"])
    assert result.exit_code == 0, result.exception
    assert steps["gather command completed"] == "verbose_trace"


def test_missing_ado_preflight_does_not_write_marker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import typer
    from types import SimpleNamespace
    from src.commands import gather
    path = tmp_path / "acme" / "program.yaml"
    path.parent.mkdir(parents=True)
    path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(gather, "load_yaml_mapping", lambda *_: {})
    monkeypatch.setattr(gather, "_parse_program", lambda *_: SimpleNamespace(ado=None))
    monkeypatch.setattr(gather, "load_current_workstreams", lambda *_a, **_k: pytest.fail("opened facts in preflight"))
    with pytest.raises(typer.BadParameter, match="missing ado"):
        gather.gather_program("acme", programs_root=tmp_path)
    assert not gather_mark_path("acme", tmp_path).exists()


def test_unknown_program_preflight_never_takes_lease(tmp_path: Path) -> None:
    import typer
    from src.commands import gather

    (tmp_path / "acme").mkdir()
    with pytest.raises(typer.BadParameter, match="Unknown program"):
        gather.gather_program("acme", programs_root=tmp_path)
    with pytest.raises(typer.BadParameter, match="Unknown program"):
        gather._run_facts_only("acme", tmp_path, NOW)
    assert not list((tmp_path / "acme").iterdir())


def test_clear_without_lease_refuses(tmp_path: Path) -> None:
    begin_gather_mark("acme", tmp_path, "one", NOW)
    with pytest.raises(ConfigError, match="lease"):
        clear_gather_mark("acme", tmp_path, "one")
    with pytest.raises(ConfigError, match="Unfinished gather"):
        require_finished_gather("acme", tmp_path)


@pytest.mark.parametrize(("winerror", "failures", "expected_attempts"), [(32, 1, 2), (32, 5, 5), (5, 1, 2), (19, 1, 1)])
def test_clear_retries_windows_sharing_violation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, winerror: int, failures: int, expected_attempts: int,
) -> None:
    from src.core import gather_unfinished
    from src.core.gather_run_manifest import GATHER_MUTATION_DOMAIN
    from src.core.workspace_lease import acquire_lease

    begin_gather_mark("acme", tmp_path, "one", NOW)
    lease = acquire_lease("acme", "casey", mutation_domain=GATHER_MUTATION_DOMAIN, programs_root=tmp_path)
    original = gather_unfinished.os.replace
    attempts = 0

    def replace_after_failures(source, target):
        nonlocal attempts
        attempts += 1
        if attempts <= failures:
            error = PermissionError("replace blocked")
            error.winerror = winerror
            raise error
        original(source, target)

    monkeypatch.setattr(gather_unfinished.os, "replace", replace_after_failures)
    credentials = {"lease_owner": lease.owner, "fencing_token": lease.fencing_token}
    if expected_attempts > failures:
        clear_gather_mark("acme", tmp_path, "one", **credentials)
        assert require_finished_gather("acme", tmp_path).state == "complete"
    else:
        with pytest.raises(ConfigError, match="Cannot write gather marker"):
            clear_gather_mark("acme", tmp_path, "one", **credentials)
        with pytest.raises(ConfigError, match="Unfinished gather"):
            require_finished_gather("acme", tmp_path)
    assert attempts == expected_attempts


def test_cli_recovery_rechecks_inside_archive_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from contextlib import contextmanager
    from types import SimpleNamespace
    import typer
    from typer.testing import CliRunner
    from src.commands import confirm
    from src.commands.confirm_stages import facade_support

    root = tmp_path / "programs"
    mark = require_finished_gather("acme", root)
    (tmp_path / "staging").mkdir()
    monkeypatch.setattr(confirm, "_preflight_confirm_workspace", lambda: (root, tmp_path, tmp_path))
    monkeypatch.setattr(confirm, "guard_edition", lambda *_: mark)
    monkeypatch.setattr(confirm, "read_archive_index", lambda *_a, **_k: SimpleNamespace(issues=[]))
    monkeypatch.setattr(confirm, "validate_choice", lambda *_a, **_k: None)
    monkeypatch.setattr(facade_support, "get_archive_root", lambda *_a, **_k: tmp_path)
    monkeypatch.setattr(facade_support, "recover_staging", lambda *_a, **_k: pytest.fail("recovery wrote during gather"))

    @contextmanager
    def acquire(_):
        begin_gather_mark("acme", root, "one", NOW)
        _clear_with_lease(root, "one")
        yield

    monkeypatch.setattr(facade_support, "ArchiveLock", acquire)
    app = typer.Typer()
    app.command()(confirm.confirm_command)
    result = CliRunner().invoke(app, ["--edition", "acme_weekly", "--issue", "1"])
    assert result.exit_code == 2
    assert "Gather changed" in result.output
