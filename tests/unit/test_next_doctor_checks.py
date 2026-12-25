from pathlib import Path

import pytest

from src.commands import doctor
from src.commands.doctor_checks import doctor_command_roots


def test_doctor_selects_roots_from_explicit_report_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "install"
    selected = tmp_path / "selected"
    monkeypatch.setattr(doctor, "REPO_ROOT", repo)
    monkeypatch.setattr(doctor, "PROGRAMS_ROOT", repo / "programs")
    monkeypatch.setattr(doctor, "REPORTS_ROOT", selected / "reports")
    monkeypatch.setattr(doctor, "ARCHIVE_ROOT", repo / "archive")
    monkeypatch.setattr(doctor, "EDITIONS_ROOT", repo / "editions")
    assert doctor_command_roots() == (selected / "programs", selected / "reports",
                                       selected / "archive", selected / "editions")


def test_doctor_keeps_explicit_roots_and_derives_only_missing_ones(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "install"
    selected = tmp_path / "selected"
    monkeypatch.setattr(doctor, "REPO_ROOT", repo)
    monkeypatch.setattr(doctor, "PROGRAMS_ROOT", selected / "programs")
    monkeypatch.setattr(doctor, "REPORTS_ROOT", repo / "reports")
    monkeypatch.setattr(doctor, "ARCHIVE_ROOT", selected / "archive-explicit")
    monkeypatch.setattr(doctor, "EDITIONS_ROOT", selected / "editions-explicit")
    assert doctor_command_roots() == (selected / "programs", selected / "reports",
                                       selected / "archive-explicit", selected / "editions-explicit")
