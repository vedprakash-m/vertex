from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from src.core.action_tracker import append_action, get_actions_path
from src.core.models_v2 import ActionItem, ActionSourceType, ActionStatus
from src.commands.doctor_checks.action_checks import run_action_doctor


def test_run_action_doctor_fails_when_edition_is_missing(tmp_path) -> None:
    report = run_action_doctor(
        edition_name="missing_weekly",
        editions_root=tmp_path / "editions",
        programs_root=tmp_path / "programs",
        load_milestone_owner_aliases_fn=lambda program_id: (),
    )

    assert report.checks[0].label == "Actions"
    assert report.checks[0].status == "fail"


def _write_action_program_layout(
    tmp_path: Path,
    *,
    program_id: str,
) -> tuple[Path, Path]:
    editions_root = tmp_path / "editions"
    programs_root = tmp_path / "programs"
    program_root = programs_root / program_id
    editions_root.mkdir(parents=True)
    program_root.mkdir(parents=True)
    edition = {
        "schema_version": "2.0",
        "id": f"{program_id}_weekly",
        "program_id": program_id,
        "name": f"{program_id.title()} Issue {{issue_number}}",
        "type": "detailed",
        "altitude": "helicopter",
        "cadence": "weekly",
        "author": {"display_name": "Acme Author", "email": "acme@example.com"},
        "distribution": {"to": ["acme@example.com"]},
    }
    program = {
        "schema_version": "2.0",
        "id": program_id,
        "name": program_id.title(),
        "ado": {
            "organization": "example",
            "project": "One",
            "area_paths": [],
            "work_item_types": ["Feature"],
            "excluded_states": ["Removed"],
            "date_window_days": 14,
            "api_timeout_seconds": 30,
        },
    }
    (editions_root / f"{program_id}_weekly.yaml").write_text(
        yaml.safe_dump(edition, sort_keys=False),
        encoding="utf-8",
    )
    (program_root / "program.yaml").write_text(
        yaml.safe_dump(program, sort_keys=False),
        encoding="utf-8",
    )
    (program_root / "workstreams.yaml").write_text(
        'schema_version: "2.0"\nworkstreams: []\n',
        encoding="utf-8",
    )
    (program_root / "scorecards.yaml").write_text(
        'schema_version: "2.0"\nscorecards: []\n',
        encoding="utf-8",
    )
    return editions_root, programs_root


def _append_action(
    programs_root: Path,
    *,
    program_id: str,
    action_id: str,
    status: ActionStatus,
) -> None:
    append_action(
        program_id,
        ActionItem(
            id=action_id,
            program_id=program_id,
            text="Follow up on a synthetic item.",
            owner_alias="unknown",
            due_date=date.today() + timedelta(days=7),
            status=status,
            source_signal_id=f"signal-{action_id}",
            source_type=ActionSourceType.SIGNAL,
            linked_work_item_ids=(),
            linked_claim_id=None,
            linked_risk_id=None,
            workstream_id=None,
            created_at=datetime(2026, 12, 1, 9, tzinfo=timezone.utc),
            resolved_at=(
                datetime(2026, 12, 2, 9, tzinfo=timezone.utc)
                if status in {ActionStatus.DONE, ActionStatus.CANCELLED}
                else None
            ),
            resolution_note=(
                "Terminal synthetic action."
                if status in {ActionStatus.DONE, ActionStatus.CANCELLED}
                else None
            ),
        ),
        programs_root=programs_root,
    )


@pytest.mark.parametrize("program_id", ["acme", "program_b"])
def test_action_doctor_skips_terminal_unknown_owners_without_rewriting_history(
    tmp_path: Path,
    program_id: str,
) -> None:
    editions_root, programs_root = _write_action_program_layout(
        tmp_path,
        program_id=program_id,
    )
    _append_action(
        programs_root,
        program_id=program_id,
        action_id="action-done",
        status=ActionStatus.DONE,
    )
    _append_action(
        programs_root,
        program_id=program_id,
        action_id="action-cancelled",
        status=ActionStatus.CANCELLED,
    )
    actions_path = get_actions_path(program_id, programs_root=programs_root)
    before = actions_path.read_bytes()

    report = run_action_doctor(
        edition_name=f"{program_id}_weekly",
        editions_root=editions_root,
        programs_root=programs_root,
        load_milestone_owner_aliases_fn=lambda program_id: ("known",),
    )

    assert report.checks[0].status == "ok"
    assert "Unknown owner_alias" not in report.checks[0].detail
    assert actions_path.read_bytes() == before


def test_action_doctor_still_rejects_open_unknown_owner(tmp_path: Path) -> None:
    editions_root, programs_root = _write_action_program_layout(
        tmp_path,
        program_id="acme",
    )
    _append_action(
        programs_root,
        program_id="acme",
        action_id="action-open",
        status=ActionStatus.OPEN,
    )

    report = run_action_doctor(
        edition_name="acme_weekly",
        editions_root=editions_root,
        programs_root=programs_root,
        load_milestone_owner_aliases_fn=lambda program_id: ("known",),
    )

    assert report.checks[0].status == "fail"
    assert "Unknown owner_alias 'unknown'" in report.checks[0].detail
