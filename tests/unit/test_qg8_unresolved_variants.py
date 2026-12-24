from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from tests.support.confirm_test_flow import cli_choice, confirm_test_flow  # noqa: F401
import yaml

from src.commands.confirm import _has_unresolved_override_risks
from src.core.models import RiskLevel
from src.core.overrides_store import DimensionOverride, OverridesDocument, ScorecardOverrides, get_overrides_path
from scripts.safety_sandbox import SandboxCopySpec, run_sandbox
from tests.support.synthetic_report_source import EDITION_NAME
from tests.unit.test_qg8_real_path_a2 import _REPO_ROOT, _stage_qg8_sandbox_source


@pytest.mark.parametrize("command", ("confirm", "publish-gate"))
def test_gate_entry_skips_scheduled_db_maintenance(command: str) -> None:
    import cli

    ctx = SimpleNamespace(invoked_subcommand=command)

    assert cli._should_skip_scheduled_db_maintenance(ctx, [command])


@pytest.mark.parametrize(
    ("risk", "hide_from_scorecard"),
    ((RiskLevel.LOW, False), (None, True)),
)
def test_resolved_or_hidden_dimension_does_not_trigger_qg8_preflight(
    risk: RiskLevel | None,
    hide_from_scorecard: bool,
) -> None:
    document = OverridesDocument(
        issue_number=1,
        top_3_now=(),
        scorecards=(
            ScorecardOverrides(
                name="Weekly",
                dimensions=(
                    DimensionOverride(
                        name="Deployment",
                        risk=risk,
                        hide_from_scorecard=hide_from_scorecard,
                    ),
                ),
            ),
        ),
    )

    assert not _has_unresolved_override_risks(document)


@pytest.mark.parametrize("unresolved_risk", (None, "", "needs_input", "❓ Needs input", "unknown"))
def test_confirm_force_blocks_every_unresolved_risk_representation_without_writes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    unresolved_risk: str | None,
) -> None:
    _workspace, program_home, fact_db, knowledge_root = _stage_qg8_sandbox_source(
        tmp_path, monkeypatch,
    )
    overrides_path = get_overrides_path(
        EDITION_NAME,
        program_home.parent.parent / "reports",
        issue_number=1,
        programs_root=program_home.parent,
    )
    payload = yaml.safe_load(overrides_path.read_text(encoding="utf-8"))
    next_dimension = next(
        dimension
        for scorecard in payload["scorecards"].values()
        for dimension in scorecard.values()
    )
    next_dimension["risk"] = unresolved_risk
    overrides_path.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )

    run_root = tmp_path / "sandbox"
    result = run_sandbox(
        SandboxCopySpec(
            run_root=run_root,
            repo_root=_REPO_ROOT,
            program_id="acme",
            program_home=program_home,
            fact_db=fact_db,
            knowledge_root=knowledge_root,
            edition_id=EDITION_NAME,
            issue_number=1,
        ),
        command=[
            sys.executable,
            "-c",
            (
                "import json,sys\n"
                "from typer.testing import CliRunner\n"
                "import cli\n"
                "r=CliRunner().invoke(cli.app,json.loads(sys.argv[1]))\n"
                "sys.stdout.write(r.stdout or '')\n"
                "sys.stderr.write(r.stderr or '')\n"
                "raise SystemExit(r.exit_code)\n"
            ),
            json.dumps(cli_choice(
                ["confirm", "--edition", EDITION_NAME, "--issue", "1", "--force"],
                EDITION_NAME, 1, _workspace / "reports", _workspace / "archive", program_home.parent,
            )),
        ],
        cwd=_REPO_ROOT,
    )

    assert result.returncode != 0
    assert "Missing risk levels" in result.stdout + result.stderr or "QG-8" in result.stdout + result.stderr
    assert result.protected_changes == ()
    assert result.path_escapes == ()
    assert not (run_root / "programs" / "acme" / "archive").exists()
