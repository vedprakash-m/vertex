from pathlib import Path

import pytest
import typer

from src.commands.apply_proposals import (
    apply_section_revision_proposals,
    preview_accept_all_proposals,
    preview_section_revision_proposals_undo,
    prompt_for_section_revision_actions,
)
from src.core.exceptions import ConfigError


@pytest.mark.parametrize("entry", [
    apply_section_revision_proposals, preview_accept_all_proposals,
    preview_section_revision_proposals_undo, prompt_for_section_revision_actions,
])
def test_unknown_edition_reports_actionable_error(entry, tmp_path: Path) -> None:
    programs = tmp_path / "programs"
    programs.mkdir()
    with pytest.raises(typer.BadParameter, match="Unknown edition 'missing_weekly'"):
        entry(edition_name="missing_weekly", reports_root=tmp_path / "reports")


@pytest.mark.parametrize("edition", ["../outside", "bad/name", "bad?name", "."])
def test_invalid_edition_identifier_is_rejected_before_access(edition: str, tmp_path: Path) -> None:
    programs = tmp_path / "programs"
    programs.mkdir()
    with pytest.raises(ConfigError, match="Invalid edition identifier"):
        apply_section_revision_proposals(edition_name=edition, reports_root=tmp_path / "reports")
