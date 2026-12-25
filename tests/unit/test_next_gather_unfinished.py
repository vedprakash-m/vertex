import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
import typer

from src.core.exceptions import ConfigError
from src.core.gather_unfinished import (
    begin_gather_mark, check_gather_before_write, fenced_call, gather_mark_path,
    gather_marker_fence, guard_edition, guarded_gather_entry, internal_gather_service,
    is_internal_gather_service, require_finished_gather, run_facts_only, step_gather_mark,
    warn_edition, warn_finished_gather,
)


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _advance_pointer(root: Path) -> None:
    pointer = root / "acme" / "runtime" / "gather_runs" / "latest.json"
    pointer.parent.mkdir(parents=True, exist_ok=True)
    pointer.write_text('{"run_id":"different"}', encoding="utf-8")


@pytest.mark.parametrize("payload", [
    [], {"program": "other", "state": "complete"}, {"program": "acme", "state": "unknown"},
    {"program": "acme", "state": "unfinished", "run_id": 7},
    {"program": "acme", "state": "unfinished", "run_id": "one", "start": None, "step": "signals"},
    {"program": "acme", "state": "unfinished", "run_id": "one", "start": "invalid", "step": "signals"},
    {"program": "acme", "state": "complete", "facts_only": {"state": "unfinished", "run_id": "facts"}},
    {"program": "acme", "state": "complete", "facts_only": {"state": "unfinished", "run_id": "facts", "start": "invalid", "step": "facts"}},
])
def test_invalid_marker_fields_refuse_without_hiding_the_recovery_message(tmp_path: Path, payload: object) -> None:
    path = gather_mark_path("acme", tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ConfigError, match="unreadable; run the gather again"):
        require_finished_gather("acme", tmp_path)
    assert "unreadable" in warn_finished_gather("acme", tmp_path)
    begin_gather_mark("acme", tmp_path, "replacement", NOW)
    with pytest.raises(ConfigError, match="replacement"):
        require_finished_gather("acme", tmp_path)


def test_unreadable_latest_pointer_refuses_even_when_marker_is_complete(tmp_path: Path) -> None:
    pointer = tmp_path / "acme" / "runtime" / "gather_runs" / "latest.json"
    pointer.parent.mkdir(parents=True)
    pointer.write_bytes(b"\xff")
    with pytest.raises(ConfigError, match="latest run pointer.*unreadable"):
        require_finished_gather("acme", tmp_path)
    assert "latest run pointer" in warn_finished_gather("acme", tmp_path)


def test_facts_only_service_fences_each_write_and_releases_lease(tmp_path: Path) -> None:
    from src.core.gather_run_manifest import GATHER_MUTATION_DOMAIN
    from src.core.workspace_lease import read_lease_state

    observed = []

    def compute(program: str, root: Path, now: datetime) -> None:
        assert program == "acme" and root == tmp_path and now == NOW
        assert read_lease_state(program, mutation_domain=GATHER_MUTATION_DOMAIN, programs_root=root) is not None
        assert is_internal_gather_service(program, root) is False
        with internal_gather_service(program, root):
            assert is_internal_gather_service(program, root)
            assert fenced_call("facts", lambda: "result") == "result"
        observed.append(json.loads(gather_mark_path(program, root).read_text())["facts_only"]["step"])

    with pytest.raises(ConfigError, match="No active gather fence"):
        with internal_gather_service("acme", tmp_path):
            pass
    run_facts_only("acme", tmp_path, NOW, compute)
    assert observed == ["facts"]
    assert require_finished_gather("acme", tmp_path).facts_only["state"] == "complete"
    assert read_lease_state("acme", mutation_domain=GATHER_MUTATION_DOMAIN, programs_root=tmp_path) is None
    assert warn_finished_gather("acme", tmp_path) is None


def test_facts_only_failure_keeps_its_marker_and_releases_lease(tmp_path: Path) -> None:
    from src.core.gather_run_manifest import GATHER_MUTATION_DOMAIN
    from src.core.workspace_lease import read_lease_state

    def compute(program: str, root: Path, now: datetime) -> None:
        fenced_call("facts_failed", lambda: None)
        raise RuntimeError("synthetic facts failure")

    with pytest.raises(RuntimeError, match="synthetic facts failure"):
        run_facts_only("acme", tmp_path, NOW, compute)
    with pytest.raises(ConfigError, match="facts_failed"):
        require_finished_gather("acme", tmp_path)
    assert read_lease_state("acme", mutation_domain=GATHER_MUTATION_DOMAIN, programs_root=tmp_path) is None


def test_guard_decorator_rechecks_nested_entries_and_cli_errors(tmp_path: Path) -> None:
    @guarded_gather_entry(program="program")
    def outer(program: str, programs_root: Path) -> str:
        _advance_pointer(programs_root)
        return inner(program=program, programs_root=programs_root)

    @guarded_gather_entry(program="program")
    def inner(program: str, programs_root: Path) -> str:
        return "done"

    @guarded_gather_entry(program="program", cli=True)
    def command(program: str, programs_root: Path) -> None:
        pytest.fail("unfinished command ran")

    @guarded_gather_entry(edition="edition", cli=True)
    def edition_command(edition: str, programs_root: Path) -> None:
        pytest.fail("unknown edition ran")

    assert warn_edition("missing", tmp_path) is None
    with pytest.raises(typer.BadParameter, match="Unknown edition"):
        guard_edition("missing", tmp_path, required=True)
    with pytest.raises(typer.BadParameter, match="Unknown edition"):
        edition_command("missing", tmp_path)
    with pytest.raises(ConfigError, match="changed"):
        outer("acme", tmp_path)
    begin_gather_mark("acme", tmp_path, "nested", NOW)
    with pytest.raises(typer.Exit) as unfinished:
        command("acme", tmp_path)
    assert unfinished.value.exit_code == 2


def test_guarded_call_checks_before_output_and_restores_context(tmp_path: Path) -> None:
    @guarded_gather_entry(program="program")
    def service(program: str, programs_root: Path) -> str:
        check_gather_before_write()
        _advance_pointer(programs_root)
        check_gather_before_write()
        return "done"

    with pytest.raises(ConfigError, match="changed"):
        service("acme", tmp_path)
    check_gather_before_write()
    assert warn_edition("missing", tmp_path) is None
    begin_gather_mark("acme", tmp_path, "later", NOW)
    assert step_gather_mark("acme", tmp_path, "later", "signals") is None
    with gather_marker_fence("acme", tmp_path, "later"):
        assert fenced_call("next", lambda: "ok") == "ok"


def test_facts_only_step_rejects_another_run_and_guard_rejects_missing_scope(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core import gather_unfinished

    begin_gather_mark("acme", tmp_path, "facts", NOW, facts_only=True)
    with pytest.raises(ConfigError, match="does not match facts-only run"):
        step_gather_mark("acme", tmp_path, "other", "signals", facts_only=True)
    with pytest.raises(TypeError, match="explicit program or edition"):
        guarded_gather_entry()

    @guarded_gather_entry(program="program")
    def service(program: str | None, programs_root: Path) -> None:
        pytest.fail("missing scope ran")

    with pytest.raises(ConfigError, match="Cannot resolve a program"):
        service(None, tmp_path)

    def invalid(*args, **kwargs):
        raise ConfigError("synthetic edition resolution failure")

    monkeypatch.setattr("src.core.edition_resolver.resolve_edition_paths", invalid)
    assert warn_edition("acme_weekly", tmp_path) is None


def test_edition_guard_propagates_unfinished_error_to_service(tmp_path: Path) -> None:
    edition = tmp_path / "acme" / "editions" / "acme_weekly.yaml"
    edition.parent.mkdir(parents=True)
    edition.write_text("program_id: acme\n", encoding="utf-8")
    begin_gather_mark("acme", tmp_path, "unfinished", NOW)

    @guarded_gather_entry(edition="edition")
    def service(edition: str, programs_root: Path) -> None:
        pytest.fail("unfinished edition ran")

    with pytest.raises(ConfigError, match="unfinished"):
        service("acme_weekly", tmp_path)
