from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from cli import app
from src.commands import hints
from src.core.gather_unfinished import begin_gather_mark
from src.core.section_proposal_store import load_hint_proposals
from tests.support.synthetic_report_source import synthetic_report_root as repo_root
from tests.unit.test_commands_report import _seed_v2_report_layout


def _setup(repo_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    reports, archive = _seed_v2_report_layout(repo_root, tmp_path)
    monkeypatch.setattr(hints, "REPORTS_ROOT", reports)
    monkeypatch.setattr(hints, "ARCHIVE_ROOT", archive)
    monkeypatch.setattr(hints.report_command_helpers, "_load_live_work_items", lambda *_: ((), 0))
    monkeypatch.setattr(hints.report_command_helpers, "_load_eta_forecasts", lambda **_: {})
    monkeypatch.setattr(hints, "generate_delta_hints", lambda **_: [SimpleNamespace(
        hint_id="selected-hint", workstream_id="networking", hint_kind=SimpleNamespace(value="ado"),
        confidence=SimpleNamespace(value="high"), suggested_sentence="Synthetic hint.")])
    return tmp_path / "programs"


def test_modified_hint_refuses_when_gather_starts_before_write(repo_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import datetime, timezone

    programs = _setup(repo_root, tmp_path, monkeypatch)

    def prompt(*args, **kwargs):
        if "Decision?" in args[0]:
            begin_gather_mark("acme", programs, "started", datetime(2026, 1, 1, tzinfo=timezone.utc))
            return "m"
        return "Synthetic modified hint."

    monkeypatch.setattr(hints.typer, "prompt", prompt)
    result = CliRunner().invoke(app, ["hints", "--edition", "acme_weekly", "--issue", "1"])
    assert result.exit_code != 0, (result.output, result.exception)
    assert "started" in str(result.exception)
    assert load_hint_proposals("acme", 1, programs_root=programs) == ()
