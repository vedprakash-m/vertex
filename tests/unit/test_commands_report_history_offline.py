from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.commands import report_history
from src.commands.report_output import _write_output_json
from src.core.exceptions import QueryError, SnapshotCorruptionError
from src.core.models import EditionType, Snapshot

EDITION = "acme_weekly"
_AS_OF = datetime(2026, 5, 1, 18, 0, tzinfo=timezone.utc)


def _snapshot(issue_number: int) -> Snapshot:
    return Snapshot(
        issue_number=issue_number,
        generated_at=_AS_OF,
        ado_data_as_of=_AS_OF,
        edition_type=EditionType.DETAILED,
        items=(),
        scorecards=(),
    )


def _write_archive_index(archive_root: Path, entries: list[dict[str, object]]) -> None:
    edition_root = archive_root / EDITION
    edition_root.mkdir(parents=True, exist_ok=True)
    (edition_root / "index.json").write_text(
        json.dumps({"edition": EDITION, "issues": entries}), encoding="utf-8",
    )


def _confirmed_entry(issue_number: int, snapshot_path: Path) -> dict[str, object]:
    return {
        "issue_number": issue_number,
        "generated_at": _AS_OF.isoformat(),
        "kind": "confirmed",
        "snapshot_path": str(snapshot_path),
    }


def _use_output_dir(monkeypatch: pytest.MonkeyPatch, output_dir: Path) -> None:
    monkeypatch.setattr(
        report_history, "get_program_output_dir", lambda edition_name, *, programs_root: output_dir,
    )


def test_trusted_baseline_with_corrupt_snapshot_falls_back_to_previous_confirmed(tmp_path: Path) -> None:
    archive_root = tmp_path / "archive"
    snapshots = archive_root / EDITION / "snapshots"
    corrupt_path = snapshots / "issue_001.snapshot.json"
    corrupt_path.parent.mkdir(parents=True)
    corrupt_path.write_text("{not json", encoding="utf-8")
    valid_path = snapshots / "issue_002.snapshot.json"
    _write_output_json(valid_path, _snapshot(2))
    _write_archive_index(archive_root, [_confirmed_entry(1, corrupt_path), _confirmed_entry(2, valid_path)])

    snapshot, previous_issue = report_history._load_previous_snapshot(
        EDITION, 3, archive_root, trusted_issue_number=1,
    )

    assert previous_issue == 2
    assert snapshot is not None
    assert snapshot.issue_number == 2


def test_offline_cache_skips_corrupt_draft_snapshot_for_next_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_dir = tmp_path / "output"
    _use_output_dir(monkeypatch, output_dir)
    corrupt_path = output_dir / "issue_002" / "issue_002.snapshot.json"
    corrupt_path.parent.mkdir(parents=True)
    corrupt_path.write_text("{not json", encoding="utf-8")
    _write_output_json(output_dir / "issue_001" / "issue_001.snapshot.json", _snapshot(1))

    cache = report_history._find_offline_snapshot_cache(
        edition_name=EDITION,
        issue_number=3,
        programs_root=tmp_path,
        archive_root=tmp_path / "archive",
    )

    assert cache is not None
    assert cache.source_label == "cached draft Issue 001"
    assert cache.snapshot.issue_number == 1


def test_offline_cache_uses_latest_confirmed_snapshot_when_no_draft_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _use_output_dir(monkeypatch, tmp_path / "output")
    archive_root = tmp_path / "archive"
    confirmed_path = archive_root / EDITION / "snapshots" / "issue_002.snapshot.json"
    _write_output_json(confirmed_path, _snapshot(2))
    _write_archive_index(archive_root, [_confirmed_entry(2, confirmed_path)])

    cache = report_history._find_offline_snapshot_cache(
        edition_name=EDITION,
        issue_number=3,
        programs_root=tmp_path,
        archive_root=archive_root,
    )

    assert cache is not None
    assert cache.source_label == "confirmed snapshot Issue 002"
    assert cache.snapshot_path == confirmed_path
    assert cache.snapshot.issue_number == 2


def test_offline_mode_without_any_cached_snapshot_fails_with_guidance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _use_output_dir(monkeypatch, tmp_path / "output")

    with pytest.raises(QueryError, match="Offline mode requires a cached snapshot"):
        report_history._load_offline_snapshot_cache(
            edition_name=EDITION,
            issue_number=3,
            programs_root=tmp_path,
            archive_root=tmp_path / "archive",
        )


def test_offline_cache_rejects_confirmed_snapshot_absent_from_archive_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _use_output_dir(monkeypatch, tmp_path / "output")
    _write_archive_index(tmp_path / "archive", [])
    monkeypatch.setattr(
        report_history,
        "load_previous_confirmed_snapshot",
        lambda edition, issue_number, archive_root: (_snapshot(2), 2),
    )

    with pytest.raises(SnapshotCorruptionError, match="missing from the archive index"):
        report_history._find_offline_snapshot_cache(
            edition_name=EDITION,
            issue_number=3,
            programs_root=tmp_path,
            archive_root=tmp_path / "archive",
        )
