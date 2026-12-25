from pathlib import Path

import pytest

from src.core import workspace_paths
from src.core.exceptions import ConfigError


def test_explicit_report_or_archive_selects_sibling_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(workspace_paths, "_PROGRAMS_ROOT_CONFIGURED", False)
    base = tmp_path / "selected"
    reports, archive = base / "reports", base / "archive"
    assert workspace_paths.resolve_command_report_workspace_roots(reports_root=reports) == (base / "programs", reports, archive)
    assert workspace_paths.resolve_command_report_workspace_roots(archive_root=archive) == (base / "programs", reports, archive)
    with pytest.raises(ConfigError, match="Conflicting report workspace roots"):
        workspace_paths.resolve_command_report_workspace_roots(reports_root=reports, archive_root=tmp_path / "other" / "archive")


def test_default_explicit_roots_remain_usable_when_a_program_root_is_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(workspace_paths, "_PROGRAMS_ROOT_CONFIGURED", True)
    repo = workspace_paths.REPO_ROOT
    assert workspace_paths.resolve_command_report_workspace_roots(reports_root=repo / "reports") == (
        repo / "programs", repo / "reports", repo / "archive",
    )
    assert workspace_paths.resolve_command_report_workspace_roots(archive_root=repo / "archive") == (
        repo / "programs", repo / "reports", repo / "archive",
    )
