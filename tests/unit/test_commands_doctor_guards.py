from __future__ import annotations

from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

from cli import app
from src.commands.doctor import run_doctor

runner = CliRunner()


def _roots(tmp_path: Path) -> dict[str, Path]:
    return {
        "programs_root": tmp_path / "programs",
        "reports_root": tmp_path / "reports",
        "archive_root": tmp_path / "archive",
        "editions_root": tmp_path / "editions",
    }


def test_doctor_cli_rejects_record_without_context() -> None:
    result = runner.invoke(app, ["doctor", "--record"])

    assert result.exit_code == 2
    assert "--record requires --context." in result.stderr


def test_doctor_cli_rejects_issue_without_readiness_mode() -> None:
    result = runner.invoke(app, ["doctor", "--issue", "3"])

    assert result.exit_code == 2
    assert "--issue requires --flip-parity or --confirm-readiness." in result.stderr


def test_run_doctor_rejects_record_without_context(tmp_path: Path) -> None:
    with pytest.raises(typer.BadParameter, match="--record requires --context."):
        run_doctor(record=True, **_roots(tmp_path))


def test_run_doctor_ai_proposals_rejects_unknown_edition(tmp_path: Path) -> None:
    with pytest.raises(typer.BadParameter, match="Unknown edition 'ghost_weekly'"):
        run_doctor(edition_name="ghost_weekly", ai_proposals=True, **_roots(tmp_path))
