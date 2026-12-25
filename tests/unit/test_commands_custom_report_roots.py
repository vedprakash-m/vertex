from __future__ import annotations

import builtins
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from types import SimpleNamespace

import pytest
import typer
from click import Command
from typer.testing import CliRunner

import cli
from cli import app
from src.commands import apply_proposals, deck_companion, hints, review_proposals
from src.commands.propose import generate_section_revision_proposals
from src.core import workspace_paths
from src.core.edition_resolver import resolve_edition_paths
from src.core.models_v2 import SectionRevisionStatus
from src.core.section_proposal_store import load_hint_proposals, load_proposals
from tests.support.synthetic_report_source import synthetic_report_root as repo_root
from tests.unit.test_commands_propose import _empty_work_item_loader
from tests.unit.test_commands_report import _seed_v2_report_layout


def _decoy(monkeypatch: pytest.MonkeyPatch) -> Path:
    root = workspace_paths.REPO_ROOT
    decoys = tuple(root / name for name in ("programs", "reports", "archive", "editions"))

    def check(value: object) -> None:
        if not isinstance(value, (str, bytes, os.PathLike)):
            return
        path = Path(os.fsdecode(value))
        if any(path == decoy or decoy in path.parents for decoy in decoys):
            raise AssertionError(f"decoy workspace accessed: {path}")

    for module, names in ((builtins, ("open",)), (os, ("open", "stat", "scandir")), (sqlite3, ("connect",))):
        for name in names:
            original = getattr(module, name)

            def guarded(value, *args, _original=original, **kwargs):
                check(value)
                return _original(value, *args, **kwargs)

            monkeypatch.setattr(module, name, guarded)
    for decoy in decoys:
        for method in ("open", "read_text", "write_text", "exists", "is_dir", "is_file", "glob", "iterdir", "mkdir", "stat"):
            original = getattr(Path, method)

            def guarded(path, *args, _original=original, _decoy=decoy, **kwargs):
                if path == _decoy or _decoy in path.parents:
                    raise AssertionError(f"decoy workspace accessed: {path}")
                return _original(path, *args, **kwargs)

            monkeypatch.setattr(Path, method, guarded)
    return root


def _workspace(repo_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    reports, archive = _seed_v2_report_layout(repo_root, tmp_path)
    programs = tmp_path / "programs"
    monkeypatch.setattr(workspace_paths, "PROGRAMS_ROOT", programs)
    monkeypatch.setattr(workspace_paths, "_PROGRAMS_ROOT_CONFIGURED", True)
    monkeypatch.setattr(cli, "PROGRAMS_ROOT", programs)
    assert workspace_paths.resolve_report_workspace_roots()[0] == programs
    for module in (hints, deck_companion, review_proposals, apply_proposals):
        if hasattr(module, "PROGRAMS_ROOT"):
            monkeypatch.setattr(module, "PROGRAMS_ROOT", programs)
    return programs, reports, archive


def _seed_proposals(programs: Path, reports: Path, archive: Path) -> int:
    artifacts = generate_section_revision_proposals(
        edition_name="acme_weekly", reports_root=reports,
        archive_root=archive, programs_root=programs, work_item_loader=_empty_work_item_loader,
    )
    proposals = load_proposals("acme", artifacts.issue_number, programs_root=programs)
    proposal = next(item for item in proposals if item.section_id == "exec_summary")
    from src.core.section_proposal_store import append_proposal

    append_proposal(replace(proposal, proposed_text="Selected custom proposal."), "acme", artifacts.issue_number, programs_root=programs)
    return artifacts.issue_number


def _hint_inputs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hints.report_command_helpers, "_load_live_work_items", lambda *_args: ((), 0))
    monkeypatch.setattr(hints.report_command_helpers, "_load_eta_forecasts", lambda **_kwargs: {})
    monkeypatch.setattr(hints, "generate_delta_hints", lambda **_kwargs: [
        SimpleNamespace(hint_id="selected-hint", workstream_id="networking",
                        hint_kind=SimpleNamespace(value="ado"), confidence=SimpleNamespace(value="high"),
                        suggested_sentence="Selected custom hint."),
    ])


@pytest.mark.parametrize("entry", ["cli", "service"])
def test_hints_custom_workspace(repo_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entry: str) -> None:
    programs, _, _ = _workspace(repo_root, tmp_path, monkeypatch)
    _hint_inputs(monkeypatch)
    _decoy(monkeypatch)
    if entry == "cli":
        result = CliRunner().invoke(app, ["hints", "--edition", "acme_weekly", "--issue", "1"], input="a\n")
        assert result.exit_code == 0, (result.output, result.exception)
    else:
        monkeypatch.setattr(hints.typer, "prompt", lambda *_args, **_kwargs: "a")
        with pytest.raises(typer.Exit) as result:
            hints.hints_command(typer.Context(Command("hints")), "acme_weekly", 1, True)
        assert result.value.exit_code == 0
    assert load_hint_proposals("acme", 1, programs_root=programs)[0].accepted_text == "Selected custom hint."


@pytest.mark.parametrize("entry", ["cli", "service"])
def test_review_custom_workspace(repo_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entry: str) -> None:
    programs, reports, archive = _workspace(repo_root, tmp_path, monkeypatch)
    issue = _seed_proposals(programs, reports, archive)
    _decoy(monkeypatch)
    if entry == "cli":
        result = CliRunner().invoke(app, ["review-proposals", "--edition", "acme_weekly", "--issue", str(issue), "--no-open"])
        assert result.exit_code == 0, (result.output, result.exception)
        output = resolve_edition_paths("acme_weekly", programs_root=programs).publications_dir / "review" / "proposals_review.html"
    else:
        output = review_proposals.generate_review_proposals(edition_name="acme_weekly", issue_number=issue).html_path
    assert "Selected custom proposal." in output.read_text(encoding="utf-8")


@pytest.mark.parametrize("entry", ["cli", "service"])
def test_deck_custom_workspace(repo_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entry: str) -> None:
    from src.commands.report import generate_report_draft
    from tests.unit.test_commands_report import _sample_items

    programs, reports, archive = _workspace(repo_root, tmp_path, monkeypatch)
    from datetime import datetime, timezone

    as_of = datetime(2026, 5, 5, 18, tzinfo=timezone.utc)
    generate_report_draft(
        edition_name="acme_weekly", issue_number=1, reports_root=reports, archive_root=archive,
        programs_root=programs, as_of=as_of, work_item_loader=lambda _bundle, timestamp: (_sample_items(timestamp), 0),
        open_browser=False,
    )
    _decoy(monkeypatch)
    if entry == "cli":
        result = CliRunner().invoke(app, ["deck-companion", "--edition", "acme_weekly", "--issue", "1"])
        assert result.exit_code == 0, (result.output, result.exception)
        output = resolve_edition_paths("acme_weekly", programs_root=programs).publications_dir / "issue_001" / "issue_001.deck.md"
    else:
        output = deck_companion.generate_deck_companion("acme_weekly", 1).markdown_path
        original = output.read_bytes()
        monkeypatch.setattr(workspace_paths, "PROGRAMS_ROOT", tmp_path / "decoy" / "programs")
        explicit = deck_companion.generate_deck_companion("acme_weekly", 1, reports_root=reports, archive_root=archive)
        assert explicit.markdown_path.read_bytes() == original
    assert "Acme" in output.read_text(encoding="utf-8")


@pytest.mark.parametrize("entry", ["cli", "service"])
def test_apply_derivations_custom_workspace(repo_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entry: str) -> None:
    programs, reports, archive = _workspace(repo_root, tmp_path, monkeypatch)
    issue = _seed_proposals(programs, reports, archive)
    _decoy(monkeypatch)
    if entry == "cli":
        runner = CliRunner()
        result = runner.invoke(app, ["apply-proposals", "--edition", "acme_weekly", "--interactive"], input="s\n" * 20)
        assert result.exit_code == 0, (result.output, result.exception)
        result = runner.invoke(app, ["apply-proposals", "--edition", "acme_weekly", "--accept-all"], input="y\n")
        assert result.exit_code == 0, (result.output, result.exception)
        assert (programs / "acme" / "narratives" / "issue_001" / "exec_summary.md").read_text().strip() == "Selected custom proposal."
        result = runner.invoke(app, ["apply-proposals", "--edition", "acme_weekly", "--undo"], input="y\n")
        assert result.exit_code == 0, (result.output, result.exception)
    else:
        preview = apply_proposals.preview_accept_all_proposals(edition_name="acme_weekly")
        assert preview.accepted_count > 0
        decisions = apply_proposals.prompt_for_section_revision_actions(
            edition_name="acme_weekly", prompt_fn=lambda *_args, **_kwargs: "a", echo_fn=lambda *_args: None,
        )
        assert "exec_summary" in decisions.accept
        applied = apply_proposals.apply_section_revision_proposals(
            edition_name="acme_weekly", accept=("exec_summary",), dry_run=True,
        )
        assert applied.backup_path is None
        applied = apply_proposals.apply_section_revision_proposals(edition_name="acme_weekly", accept=("exec_summary",))
        assert applied.backup_path is not None and applied.backup_path.is_relative_to(programs)
        assert (programs / "acme" / "narratives" / "issue_001" / "exec_summary.md").read_text().strip() == "Selected custom proposal."
        assert apply_proposals.preview_section_revision_proposals_undo(edition_name="acme_weekly").issue_number == issue
        apply_proposals.undo_section_revision_proposals(edition_name="acme_weekly")
    assert (programs / "acme" / "narratives" / "issue_001" / "exec_summary.md").read_text().strip() != "Selected custom proposal."


def test_writing_routes_guard_the_configured_programs_root(repo_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core.gather_unfinished import begin_gather_mark

    _seed_v2_report_layout(repo_root, tmp_path)
    programs = tmp_path / "programs"
    monkeypatch.setattr(workspace_paths, "PROGRAMS_ROOT", programs)
    monkeypatch.setattr(workspace_paths, "_PROGRAMS_ROOT_CONFIGURED", True)
    monkeypatch.setattr(cli, "PROGRAMS_ROOT", programs)
    _hint_inputs(monkeypatch)
    begin_gather_mark("acme", programs, "custom-run", datetime.now(timezone.utc))
    _decoy(monkeypatch)

    runner = CliRunner()
    for command, extra in (
        ("deck-companion", []),
        ("hints", []),
        ("apply-proposals", ["--accept", "exec_summary"]),
        ("review-proposals", ["--no-open"]),
    ):
        result = runner.invoke(app, [command, "--edition", "acme_weekly", "--issue", "1", *extra], input="a\n")
        assert result.exit_code != 0, (command, result.output)
        assert "Unfinished gather for acme: run custom-run" in (result.output + str(result.exception)), command
    assert not load_hint_proposals("acme", 1, programs_root=programs)


def test_explicit_roots_win_and_split_roots_refuse(repo_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    programs, reports, archive = _workspace(repo_root, tmp_path, monkeypatch)
    _seed_proposals(programs, reports, archive)
    monkeypatch.setattr(workspace_paths, "PROGRAMS_ROOT", tmp_path / "decoy" / "programs")
    for module in (hints, deck_companion, review_proposals, apply_proposals):
        if hasattr(module, "PROGRAMS_ROOT"):
            monkeypatch.setattr(module, "PROGRAMS_ROOT", tmp_path / "decoy" / "programs")
    assert review_proposals.generate_review_proposals(edition_name="acme_weekly", reports_root=reports, archive_root=archive).proposal_count
    assert apply_proposals.preview_accept_all_proposals(edition_name="acme_weekly", reports_root=reports, archive_root=archive).accepted_count
    with pytest.raises(Exception, match="Conflicting report workspace roots"):
        apply_proposals.preview_accept_all_proposals(edition_name="acme_weekly", reports_root=reports, archive_root=tmp_path / "other" / "archive")


def test_unconfigured_root_values_are_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    root = workspace_paths.REPO_ROOT
    monkeypatch.setattr(workspace_paths, "PROGRAMS_ROOT", root / "programs")
    monkeypatch.setattr(workspace_paths, "_PROGRAMS_ROOT_CONFIGURED", False)
    assert workspace_paths.resolve_report_workspace_roots() == (root / "programs", root / "reports", root / "archive")
    assert workspace_paths.resolve_report_workspace_roots(reports_root=root / "reports", archive_root=root / "archive") == (
        root / "programs", root / "reports", root / "archive",
    )
    assert workspace_paths.resolve_command_report_workspace_roots(reports_root=root / "reports") == (
        root / "programs", root / "reports", root / "archive",
    )


def test_sibling_only_edition_applies_and_undoes(
    repo_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs, reports, archive = _workspace(repo_root, tmp_path, monkeypatch)
    issue = _seed_proposals(programs, reports, archive)
    narrative = programs / "acme" / "narratives" / f"issue_{issue:03d}" / "exec_summary.md"
    if not narrative.exists():
        narrative.parent.mkdir(parents=True, exist_ok=True)
        proposal = next(item for item in load_proposals("acme", issue, programs_root=programs) if item.section_id == "exec_summary")
        narrative.write_text(proposal.current_text, encoding="utf-8")
    before = narrative.read_bytes()
    editions = tmp_path / "editions"
    editions.mkdir()
    shutil.move(programs / "acme" / "editions" / "acme_weekly.yaml", editions / "acme_weekly.yaml")
    assert resolve_edition_paths("acme_weekly", programs_root=programs).edition_path == editions / "acme_weekly.yaml"
    _decoy(monkeypatch)
    applied = apply_proposals.apply_section_revision_proposals(
        edition_name="acme_weekly", issue_number=issue, accept=("exec_summary",),
    )
    assert applied.backup_path is not None
    assert (applied.backup_path / "exec_summary.md").read_bytes() == before
    assert narrative.read_text().strip() == "Selected custom proposal."
    undone = apply_proposals.undo_section_revision_proposals(edition_name="acme_weekly", issue_number=issue)
    assert undone.restored_backup_path == applied.backup_path
    assert narrative.read_bytes() == before


@pytest.mark.parametrize("operation", ("apply", "undo", "backup"))
def test_linked_program_folder_is_refused_before_io(
    repo_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str,
) -> None:
    programs, reports, archive = _workspace(repo_root, tmp_path, monkeypatch)
    issue = _seed_proposals(programs, reports, archive)
    program = programs / "acme"
    outside = tmp_path / "outside"
    shutil.move(program, outside)
    try:
        program.symlink_to(outside, target_is_directory=True)
    except OSError:
        result = subprocess.run(["cmd", "/c", "mklink", "/J", str(program), str(outside)], capture_output=True)
        if result.returncode:
            pytest.skip("Directory links are unavailable.")
    marker = outside / "sentinel.txt"
    marker.write_text("unchanged", encoding="utf-8")
    from src.core.exceptions import ConfigError

    with pytest.raises(ConfigError, match="escapes|outside|contained"):
        if operation == "undo":
            apply_proposals.undo_section_revision_proposals(edition_name="acme_weekly", issue_number=issue)
        elif operation == "apply":
            apply_proposals.apply_section_revision_proposals(
                edition_name="acme_weekly", issue_number=issue, accept=("exec_summary",),
            )
        else:
            apply_proposals._backup_narratives_dir(
                edition_name="acme_weekly", issue_number=issue, program_id="acme",
                reports_root=reports, programs_root=programs, proposals=(),
            )
    assert marker.read_text(encoding="utf-8") == "unchanged"


def test_linked_edition_is_refused_before_io(
    repo_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs, reports, archive = _workspace(repo_root, tmp_path, monkeypatch)
    issue = _seed_proposals(programs, reports, archive)
    edition = programs / "acme" / "editions" / "acme_weekly.yaml"
    outside = tmp_path / "outside.yaml"
    shutil.move(edition, outside)
    try:
        edition.symlink_to(outside)
    except OSError:
        result = subprocess.run(["cmd", "/c", "mklink", str(edition), str(outside)], capture_output=True)
        if result.returncode:
            pytest.skip("File links are unavailable.")
    from src.core.exceptions import ConfigError

    with pytest.raises(ConfigError, match="escapes|outside|contained"):
        apply_proposals.apply_section_revision_proposals(
            edition_name="acme_weekly", issue_number=issue, accept=("exec_summary",),
        )


def _directory_link(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
        if result.returncode:
            pytest.skip("Directory links are unavailable.")


@pytest.mark.parametrize("operation", ("apply", "undo"))
def test_copy_refuses_linked_directories_even_inside_program(
    repo_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str,
) -> None:
    programs, reports, archive = _workspace(repo_root, tmp_path, monkeypatch)
    issue = _seed_proposals(programs, reports, archive)
    program = programs / "acme"
    target = program / "linked-target"
    target.mkdir()
    (target / "marker.txt").write_text("marker", encoding="utf-8")
    narratives = program / "narratives" / f"issue_{issue:03d}"
    if operation == "apply":
        (narratives / "nested").mkdir()
        _directory_link(narratives / "nested" / "linked", target)
    else:
        backup = program / "runtime" / "backups" / "narratives" / f"issue_{issue:03d}" / "20260505T180000Z"
        (backup / "nested").mkdir(parents=True)
        _directory_link(backup / "nested" / "linked", target)
        (backup / "exec_summary.md").write_text("backup", encoding="utf-8")
    from src.core.exceptions import ConfigError

    with pytest.raises(ConfigError, match="linked directory|junction"):
        if operation == "apply":
            apply_proposals.apply_section_revision_proposals(
                edition_name="acme_weekly", issue_number=issue, accept=("exec_summary",),
            )
        else:
            apply_proposals.undo_section_revision_proposals(edition_name="acme_weekly", issue_number=issue)
    assert (target / "marker.txt").read_text(encoding="utf-8") == "marker"
    if operation == "apply":
        assert not (program / "runtime" / "backups").exists()


def test_unrelated_linked_program_does_not_block_requested_edition(
    repo_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs, reports, archive = _workspace(repo_root, tmp_path, monkeypatch)
    issue = _seed_proposals(programs, reports, archive)
    outside = tmp_path / "outside"
    (outside / "editions").mkdir(parents=True)
    (outside / "editions" / "other_weekly.yaml").write_text("program_id: other\n", encoding="utf-8")
    _directory_link(programs / "other", outside)
    artifacts = apply_proposals.apply_section_revision_proposals(
        edition_name="acme_weekly", issue_number=issue, accept=("exec_summary",),
    )
    assert artifacts.accepted_count == 1
    assert artifacts.backup_path is not None


def test_shared_resolver_keeps_configured_root_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    selected = tmp_path / "selected" / "programs"
    selected.mkdir(parents=True)
    monkeypatch.setattr(workspace_paths, "PROGRAMS_ROOT", selected)
    monkeypatch.setattr(workspace_paths, "_PROGRAMS_ROOT_CONFIGURED", True)
    with pytest.raises(Exception, match="Conflicting report workspace roots"):
        workspace_paths.resolve_report_workspace_roots(reports_root=tmp_path / "other" / "reports")
    assert workspace_paths.resolve_report_workspace_roots(reports_root=selected.parent / "reports") == (
        selected, selected.parent / "reports", selected.parent / "archive",
    )
    helper = workspace_paths.resolve_command_report_workspace_roots
    assert helper(reports_root=tmp_path / "other" / "reports") == (
        tmp_path / "other" / "programs", tmp_path / "other" / "reports", tmp_path / "other" / "archive",
    )


_ORIGIN_PARITY = {
    # Captured from origin/main (1a52e2ec) with the synthetic report fixture, using LF line endings.
    "hints": "d5698cb6fb3869e12f7e423202f4e0dfd4e53e286e4bd083fcafe78dd8d41452",
    "deck_companion": "296c6a47c2e162e590532ff33a817c0e8636527ab27e6a38394f4d6bf7a2e15b",
    "review_proposals": "cef95f8f4db36062de28da75cbf0b3b2c9bf64cf7769cb7015f28ac270fa296e",
    "apply_proposals": "a450b094b4b79bb353be549081f4a583354a0952d80306765452ef369fdddbc1",
}


def _parity_output(
    name: str, module, repo_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> bytes:
    reports, archive = _seed_v2_report_layout(repo_root, tmp_path)
    programs = tmp_path / "programs"
    monkeypatch.setattr(module, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(module, "REPORTS_ROOT", reports)
    monkeypatch.setattr(module, "ARCHIVE_ROOT", archive)
    monkeypatch.setattr(workspace_paths, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(workspace_paths, "PROGRAMS_ROOT", programs)
    monkeypatch.setattr(workspace_paths, "_PROGRAMS_ROOT_CONFIGURED", False)
    if name == "hints":
        _hint_inputs(monkeypatch)
        with pytest.raises(typer.Exit) as result:
            module.hints_command(typer.Context(Command("hints")), "acme_weekly", 1, False)
        assert result.value.exit_code == 0
        return capsys.readouterr().out.encode()
    if name == "deck_companion":
        from src.commands.report import generate_report_draft
        from tests.unit.test_commands_report import _sample_items

        as_of = datetime(2026, 5, 5, 18, tzinfo=timezone.utc)
        generate_report_draft(
            edition_name="acme_weekly", issue_number=1, reports_root=reports, archive_root=archive,
            programs_root=programs, as_of=as_of, work_item_loader=lambda _bundle, timestamp: (_sample_items(timestamp), 0),
            open_browser=False,
        )
        draft = programs / "acme" / "publications" / "acme_weekly" / "issue_001" / "issue_001.draft.json"
        state = json.loads(draft.read_text())
        state["generated_at"] = "2026-05-05T18:00:00+00:00"
        draft.write_text(json.dumps(state), encoding="utf-8")
        manifest = draft.with_name("issue_001.manifest.json")
        payload = json.loads(manifest.read_text())
        payload["manifest_id"] = "parity-manifest"
        manifest.write_text(json.dumps(payload), encoding="utf-8")
        return module.generate_deck_companion("acme_weekly", 1).markdown_path.read_bytes()
    issue = _seed_proposals(programs, reports, archive)
    if name == "review_proposals":
        from src.core.section_proposal_store import append_proposal, get_proposals_path

        proposals = load_proposals("acme", issue, programs_root=programs)
        get_proposals_path("acme", issue, programs_root=programs).unlink()
        for proposal in proposals:
            append_proposal(replace(proposal, proposal_id=f"parity-{proposal.section_id}",
                                    generated_at=datetime(2026, 5, 5, 18, tzinfo=timezone.utc)),
                            "acme", issue, programs_root=programs)
        class FixedDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 5, 5, 18, 0, tzinfo=tz)
        monkeypatch.setattr(module, "datetime", FixedDateTime)
        return module.generate_review_proposals(edition_name="acme_weekly", issue_number=issue).html_path.read_bytes()
    narrative = programs / "acme" / "narratives" / f"issue_{issue:03d}" / "exec_summary.md"
    if not narrative.exists():
        narrative.parent.mkdir(parents=True, exist_ok=True)
        proposal = next(item for item in load_proposals("acme", issue, programs_root=programs) if item.section_id == "exec_summary")
        narrative.write_text(proposal.current_text, encoding="utf-8")
    module.apply_section_revision_proposals(edition_name="acme_weekly", issue_number=issue, accept=("exec_summary",))
    return narrative.read_bytes()


@pytest.mark.parametrize("name", ("hints", "deck_companion", "review_proposals", "apply_proposals"))
def test_default_output_matches_origin_bytes(
    name: str, repo_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    module = getattr(sys.modules[__name__], name)
    output = _parity_output(name, module, repo_root, tmp_path, monkeypatch, capsys)
    digest = hashlib.sha256(output.replace(b"\r\n", b"\n")).hexdigest()
    assert digest == _ORIGIN_PARITY[name], (name, digest)
