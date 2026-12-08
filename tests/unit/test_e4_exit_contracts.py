from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from cli import app
from src.commands import doctor as doctor_command
from src.commands import report as report_command
from src.commands.doctor_checks.models import DoctorCheck, DoctorReport
from src.core.archive_store import load_previous_confirmed_snapshot
from src.core.exceptions import (
    AuthError,
    ConfigError,
    QueryError,
    QueryTimeoutError,
    SnapshotCorruptionError,
    StateError,
)


@pytest.mark.parametrize(
    "error",
    (
        AuthError("auth failed"),
        ConfigError("config failed"),
        QueryError("query failed"),
        QueryTimeoutError("query timed out"),
        StateError("state failed"),
    ),
)
def test_report_runtime_errors_are_blocks_not_warnings(
    error: Exception,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle = SimpleNamespace(
        config=SimpleNamespace(edition=SimpleNamespace(type="detailed")),
    )
    monkeypatch.setattr(
        report_command,
        "_preflight_report_workspace",
        lambda **_kwargs: (Path("programs"), Path("reports"), Path("archive")),
    )
    monkeypatch.setattr(
        report_command,
        "load_bundle_with_mode",
        lambda *_args, **_kwargs: SimpleNamespace(bundle=bundle),
    )
    monkeypatch.setattr(report_command, "archive_integrity_waived", lambda: True)
    monkeypatch.setattr(report_command, "_maybe_auto_run_workiq_enrich", lambda **_kwargs: None)
    monkeypatch.setattr(report_command, "generate_report_draft", Mock(side_effect=error))

    result = CliRunner().invoke(app, ["report", "--edition", "demo_weekly", "--dry-run"])

    assert result.exit_code == 3
    assert str(error) in result.output


def test_report_reserves_exit_four_for_snapshot_corruption(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle = SimpleNamespace(
        config=SimpleNamespace(edition=SimpleNamespace(type="detailed")),
    )
    monkeypatch.setattr(
        report_command,
        "_preflight_report_workspace",
        lambda **_kwargs: (Path("programs"), Path("reports"), Path("archive")),
    )
    monkeypatch.setattr(
        report_command,
        "load_bundle_with_mode",
        lambda *_args, **_kwargs: SimpleNamespace(bundle=bundle),
    )
    monkeypatch.setattr(report_command, "archive_integrity_waived", lambda: True)
    monkeypatch.setattr(report_command, "_maybe_auto_run_workiq_enrich", lambda **_kwargs: None)
    monkeypatch.setattr(
        report_command,
        "generate_report_draft",
        Mock(side_effect=SnapshotCorruptionError("all confirmed snapshots are corrupt")),
    )

    result = CliRunner().invoke(app, ["report", "--edition", "demo_weekly", "--dry-run"])

    assert result.exit_code == 4
    assert "all confirmed snapshots are corrupt" in result.output


def test_previous_snapshot_walks_back_from_corrupt_latest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    newest = tmp_path / "issue_003.snapshot.json"
    older = tmp_path / "issue_002.snapshot.json"
    oldest = tmp_path / "issue_001.snapshot.json"
    for path in (newest, older, oldest):
        path.write_text("{}", encoding="utf-8")
    entries = (
        SimpleNamespace(kind="confirmed", issue_number=1, snapshot_path=str(oldest)),
        SimpleNamespace(kind="confirmed", issue_number=2, snapshot_path=str(older)),
        SimpleNamespace(kind="confirmed", issue_number=3, snapshot_path=str(newest)),
    )
    monkeypatch.setattr(
        "src.core.archive_store.read_archive_index",
        lambda *_args, **_kwargs: SimpleNamespace(issues=entries),
    )
    valid = SimpleNamespace(issue_number=1)
    reader = Mock(
        side_effect=lambda path: (
            valid if path == oldest else (_ for _ in ()).throw(ValueError("corrupt"))
        )
    )
    monkeypatch.setattr("src.core.archive_store.read_snapshot", reader)

    snapshot, issue_number = load_previous_confirmed_snapshot(
        "demo_weekly",
        4,
        archive_root=tmp_path,
    )

    assert snapshot is valid
    assert issue_number == 1
    assert reader.call_args_list[-1].args[0] == oldest


def test_previous_snapshot_fails_loud_when_every_candidate_is_corrupt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths = (tmp_path / "issue_001.snapshot.json", tmp_path / "issue_002.snapshot.json")
    for path in paths:
        path.write_text("{}", encoding="utf-8")
    entries = tuple(
        SimpleNamespace(kind="confirmed", issue_number=index, snapshot_path=str(path))
        for index, path in enumerate(paths, start=1)
    )
    monkeypatch.setattr(
        "src.core.archive_store.read_archive_index",
        lambda *_args, **_kwargs: SimpleNamespace(issues=entries),
    )
    monkeypatch.setattr(
        "src.core.archive_store.read_snapshot",
        Mock(side_effect=ValueError("corrupt")),
    )

    with pytest.raises(SnapshotCorruptionError, match="No valid confirmed snapshot"):
        load_previous_confirmed_snapshot(
            "demo_weekly",
            3,
            archive_root=tmp_path,
        )


@pytest.mark.parametrize(
    ("status", "expected"),
    (
        ("ok", 0),
        ("warn", 2),
        ("fail", 3),
    ),
)
def test_doctor_context_uses_canonical_exit_taxonomy(
    status: str,
    expected: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        doctor_command,
        "_resolve_edition_paths",
        lambda *_args, **_kwargs: SimpleNamespace(program_id="demo"),
    )
    monkeypatch.setattr(doctor_command, "_surface_alert_banner", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        doctor_command,
        "run_doctor",
        lambda **_kwargs: DoctorReport(
            edition="demo_weekly",
            checks=(DoctorCheck("Context", status, "synthetic result"),),
        ),
    )

    result = CliRunner().invoke(app, ["doctor", "--edition", "demo_weekly", "--context"])

    assert result.exit_code == expected
