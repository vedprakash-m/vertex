from datetime import datetime, timezone
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

from src.commands import brief
from src.core.gather_unfinished import begin_gather_mark, gather_mark_path
from src.core.intervention_ranker import InterventionProposal


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _proposal(command: str = "vertex readiness fetch --program acme") -> InterventionProposal:
    return InterventionProposal("proposal", "Synthetic", "Synthetic evidence", "Synthetic action",
                                command, "Synthetic rollback", "hash", 1)


def _setup(monkeypatch: pytest.MonkeyPatch, root: Path, proposal: InterventionProposal | None = None) -> typer.Typer:
    monkeypatch.setattr(brief, "PROGRAMS_ROOT", root)
    monkeypatch.setattr(brief, "build_brief", lambda *args, **kwargs: brief.BriefReport(
        "acme", NOW, ("Synthetic brief.",), (), (), staged_interventions=(proposal,) if proposal else ()))
    monkeypatch.setattr(brief, "render_brief", lambda *args, **kwargs: "Synthetic brief.")
    app = typer.Typer()
    app.command()(brief.brief_command)
    return app


def test_unfinished_brief_stays_readable_but_approval_is_blocked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _setup(monkeypatch, tmp_path, _proposal())
    begin_gather_mark("acme", tmp_path, "unfinished", NOW)
    result = CliRunner().invoke(app, ["--program", "acme"])
    assert result.exit_code == 0
    assert "Unfinished gather" in result.output and "Synthetic brief." in result.output
    assert not (tmp_path / "acme" / "publications").exists()
    result = CliRunner().invoke(app, ["--program", "acme", "--approve", "proposal"])
    assert result.exit_code == 2
    assert "until then do not draft" in result.output


def test_dismissal_remains_usable_while_gather_unfinished(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _setup(monkeypatch, tmp_path, _proposal())
    begin_gather_mark("acme", tmp_path, "unfinished", NOW)
    result = CliRunner().invoke(app, ["--program", "acme", "--dismiss", "proposal"])
    assert result.exit_code == 0, result.output
    assert "Recorded dismissed" in result.output
    assert "Synthetic brief." in result.output
    assert gather_mark_path("acme", tmp_path).exists()


def test_gather_change_after_brief_read_warns_without_writing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _setup(monkeypatch, tmp_path)

    def render(*args, **kwargs):
        begin_gather_mark("acme", tmp_path, "new-run", NOW)
        return "Synthetic brief."

    monkeypatch.setattr(brief, "render_brief", render)
    monkeypatch.setattr(brief, "write_brief_artifact", lambda *a, **k: pytest.fail("changed gather wrote an artifact"))
    result = CliRunner().invoke(app, ["--program", "acme"])
    assert result.exit_code == 0
    assert "Unfinished gather" in result.output and "Synthetic brief." in result.output
