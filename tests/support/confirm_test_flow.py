from __future__ import annotations

from pathlib import Path

import pytest


def cli_choice(args: list[str], edition: str, issue: int, reports: Path, archive: Path, programs: Path) -> list[str]:
    import json
    from datetime import datetime, timezone

    from tests.unit.test_commands_confirm import _confirm_issue

    named = tuple(args[index + 1] for index, value in enumerate(args) if value == "--force-gate")
    result = _confirm_issue(edition, issue, dry_run=True, candidate=True, reports_root=reports,
                            archive_root=archive, programs_root=programs, legacy_regex_extractor=True, force_gate=named)
    assert result.candidate is not None
    if "--force" in args and not named:
        selected = next((f"{row['gate']}:{row['reasons'][0]}" for row in result.candidate["blockers"]
                         if row.get("gate") in {"QG-1", "QG-9", "QG-2", "QG-18", "QG-15"} and row.get("reasons")), None)
        if selected:
            args += ["--force-gate", selected]
            named = (selected,)
            result = _confirm_issue(edition, issue, dry_run=True, candidate=True, reports_root=reports,
                                    archive_root=archive, programs_root=programs, legacy_regex_extractor=True, force_gate=named)
            assert result.candidate is not None
    version = result.candidate["version"]
    choice = {"who": "Ved", "when": datetime.now(timezone.utc).isoformat(), "question": f"Confirm issue {issue}?",  # noqa: UP017
              "option": "Confirm issue", "edition": edition, "issue": issue, "version": version}
    args = [*args, "--version", version, "--choice", json.dumps(choice)]
    return args


@pytest.fixture(autouse=True)
def confirm_test_flow(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.commands import confirm
    from tests.unit.test_commands_confirm import confirm_issue

    monkeypatch.setattr(confirm, "confirm_issue", confirm_issue)
