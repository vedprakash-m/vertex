from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner
import yaml

from cli import app
from src.commands import config as config_cmd
from src.commands.admin_upgrade_state import run_upgrade_state
from src.core import edition_resolver
from src.core.exceptions import ConfigError
from src.core.slice_contract_loader import load_slice_contract
from tests.support.report_test_setup import disable_kusto_in_report_copy, stage_v2_report_workspace
from tests.support.synthetic_report_source import EDITION_NAME, build_synthetic_report_source


def test_config_migrate_does_not_downgrade_compatible_slice_contract_version(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    slice_path = programs_root / "acme" / "slice_contracts.yaml"
    before_text = slice_path.read_text(encoding="utf-8")
    before_doc = yaml.safe_load(before_text)
    assert str(before_doc["schema_version"]) == "1.1"

    monkeypatch.setattr(config_cmd, "PROGRAMS_ROOT", programs_root)
    result = CliRunner().invoke(app, ["config", "migrate", "--edition", EDITION_NAME])

    assert result.exit_code == 0, result.output
    after_doc = yaml.safe_load(slice_path.read_text(encoding="utf-8"))
    assert str(after_doc["schema_version"]) == "1.1"
    loaded = load_slice_contract(slice_path)
    assert loaded


def test_admin_upgrade_state_is_dry_run_by_default_and_stays_in_3x(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    program_path = programs_root / "acme" / "program.yaml"
    milestones_path = programs_root / "acme" / "milestones.yaml"
    ms_doc = yaml.safe_load(milestones_path.read_text(encoding="utf-8"))
    for ms in ms_doc.get("milestones", []):
        ms["owner_alias"] = "demo"
    milestones_path.write_text(yaml.safe_dump(ms_doc, sort_keys=False), encoding="utf-8")

    doc = yaml.safe_load(program_path.read_text(encoding="utf-8"))
    doc["schema_version"] = "2.0"
    program_path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    before_bytes = program_path.read_bytes()

    from src.commands import admin_upgrade_state as upgrade_mod

    monkeypatch.setattr(upgrade_mod, "PROGRAMS_ROOT", programs_root)
    preview = CliRunner().invoke(
        app,
        ["admin", "upgrade-state", "--program", "acme", "--programs-root", str(programs_root)],
    )
    assert preview.exit_code == 0, preview.output
    assert program_path.read_bytes() == before_bytes, "admin upgrade-state without --apply must not write program.yaml"

    applied = run_upgrade_state(program_id="acme", programs_root=programs_root, apply=True)
    assert applied.ending_version.startswith("3."), f"Expected 3.x canonical version, got {applied.ending_version!r}"
    upgraded_doc = yaml.safe_load(program_path.read_text(encoding="utf-8"))
    assert str(upgraded_doc["schema_version"]).startswith("3.")

    monkeypatch.setattr(config_cmd, "PROGRAMS_ROOT", programs_root)
    val = CliRunner().invoke(app, ["config", "validate", "--edition", EDITION_NAME])
    assert val.exit_code == 0, val.output


@pytest.mark.parametrize(
    ("section", "payload"),
    [
        ("ado", {"organization": "your-org"}),
        ("ado", {"organization": "your-org", "project": "One", "area_paths": ["One\\Acme"], "work_item_types": ["Feature"], "date_window_days": 14, "unknown_ado_key": True}),
        ("ai", {"temperature": 0.2}),
        ("ai", {"enabled": True, "unknown_ai_key": "bad"}),
    ],
)
def test_incomplete_or_unknown_ado_or_ai_block_raises_config_error(
    tmp_path: Path,
    section: str,
    payload: dict[str, object],
) -> None:
    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    program_path = programs_root / "acme" / "program.yaml"

    doc = yaml.safe_load(program_path.read_text(encoding="utf-8"))
    doc[section] = payload
    program_path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")

    with pytest.raises(ConfigError):
        edition_resolver.resolve_edition(EDITION_NAME, programs_root=programs_root)
