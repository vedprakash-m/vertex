from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from typer.testing import CliRunner

from cli import app
from src.commands import config
from src.core.edition_resolver import _parse_ado, _parse_ai
from src.core.exceptions import ConfigError
from src.core.schema_evolution import PROGRAM_YAML_EVOLUTION, run_evolution


def test_migrate_preserves_compatible_slice_contract_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root = tmp_path / "programs"
    contract = programs_root / "acme" / "slice_contracts.yaml"
    contract.parent.mkdir(parents=True)
    contract.write_text("schema_version: '1.1'\nslices: []\n", encoding="utf-8")
    target = SimpleNamespace(
        name="slice_contracts",
        path=contract,
        expected_major=1,
        expected_minor=0,
    )
    monkeypatch.setattr(config, "PROGRAMS_ROOT", programs_root)
    monkeypatch.setattr(config, "_resolve_schema_targets", lambda **_kwargs: [target])
    monkeypatch.setattr(
        config,
        "_resolve_program_schema_migration_edition",
        lambda **_kwargs: "acme_weekly",
    )

    result = CliRunner().invoke(
        app,
        ["config", "migrate", "--program", "acme"],
    )

    assert result.exit_code == 0, result.output
    assert contract.read_text(encoding="utf-8") == "schema_version: '1.1'\nslices: []\n"


def test_upgrade_state_without_apply_is_dry_run(tmp_path: Path) -> None:
    programs_root = tmp_path / "programs"
    program_path = programs_root / "acme" / "program.yaml"
    program_path.parent.mkdir(parents=True)
    program_path.write_text("schema_version: '2.0'\nprogram_id: acme\n", encoding="utf-8")

    result = CliRunner().invoke(
        app,
        [
            "admin",
            "upgrade-state",
            "--program",
            "acme",
            "--programs-root",
            str(programs_root),
        ],
    )

    assert result.exit_code == 0, result.output
    assert "dry-run" in result.stdout
    assert yaml.safe_load(program_path.read_text(encoding="utf-8"))["schema_version"] == "2.0"
    assert not (program_path.parent / "migration_log.jsonl").exists()


def test_program_evolution_never_applies_3_to_4() -> None:
    document = {"schema_version": "3.0"}

    result = run_evolution(
        document,
        artifact="program_yaml",
        evolution=PROGRAM_YAML_EVOLUTION,
        apply=False,
    )

    assert result.starting_version == "3.0"
    assert result.ending_version == "3.0"
    assert result.steps_applied == ()


@pytest.mark.parametrize(
    "value",
    [
        [],
        {},
        {"organization": "org"},
    ],
)
def test_parse_ado_rejects_present_malformed_or_incomplete_blocks(value: object) -> None:
    with pytest.raises(ConfigError, match="ado"):
        _parse_ado(value)


@pytest.mark.parametrize(
    "value",
    [
        [],
        {},
        {"enabled": True, "unknown_setting": "surprise"},
    ],
)
def test_parse_ai_rejects_present_malformed_or_unknown_blocks(value: object) -> None:
    with pytest.raises(ConfigError, match="ai"):
        _parse_ai(value)


def test_parse_ado_and_ai_keep_absent_blocks_optional() -> None:
    assert _parse_ado(None) is None
    assert _parse_ai(None) is None
