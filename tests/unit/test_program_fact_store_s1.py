from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.core.program_fact_store import (
    ProgramFactInput,
    ProgramFactStore,
    load_program_facts,
)


def _action_fact(*, gather_run_id: str | None = None) -> ProgramFactInput:
    return ProgramFactInput(
        fact_type="action.item",
        entity_refs=("ACTION:s1-case",),
        payload={"id": "s1-case", "title": "Verify uncommitted restamp guard"},
        gather_run_id=gather_run_id,
    )


def test_append_fact_does_not_restamp_unstamped_fact_to_uncommitted_run(
    tmp_path: Path,
) -> None:
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    programs_root = tmp_path / "programs"
    programs_root.mkdir()
    db_root = tmp_path / "vertex-db"
    store = ProgramFactStore("acme", db_root=db_root)
    store.append_fact(_action_fact(gather_run_id=None), recorded_at=recorded_at)

    result = store.append_fact(
        _action_fact(gather_run_id="gather-uncommitted"),
        recorded_at=recorded_at + timedelta(seconds=1),
        committed_gather_run_ids=frozenset({"gather-committed"}),
    )

    assert result.action == "noop"
    assert result.revision.gather_run_id is None

    snapshot = load_program_facts(
        "acme",
        db_root=db_root,
        programs_root=programs_root,
        require_committed_gather_run=True,
    )
    assert [fact.gather_run_id for fact in snapshot.facts] == [None]


def test_append_fact_does_not_restamp_unstamped_fact_when_committed_runs_empty(
    tmp_path: Path,
) -> None:
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    store = ProgramFactStore("acme", db_root=tmp_path)
    store.append_fact(_action_fact(gather_run_id=None), recorded_at=recorded_at)

    result = store.append_fact(
        _action_fact(gather_run_id="gather-uncommitted"),
        recorded_at=recorded_at + timedelta(seconds=1),
        committed_gather_run_ids=frozenset(),
    )

    assert result.action == "noop"
    assert result.revision.gather_run_id is None


def test_append_fact_does_not_restamp_uncommitted_fact_to_another_uncommitted_run(
    tmp_path: Path,
) -> None:
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    store = ProgramFactStore("acme", db_root=tmp_path)
    store.append_fact(
        _action_fact(gather_run_id="gather-uncommitted-1"),
        recorded_at=recorded_at,
    )

    result = store.append_fact(
        _action_fact(gather_run_id="gather-uncommitted-2"),
        recorded_at=recorded_at + timedelta(seconds=1),
        committed_gather_run_ids=frozenset({"gather-committed"}),
    )

    assert result.action == "noop"
    assert result.revision.gather_run_id == "gather-uncommitted-1"


def test_append_fact_does_not_restamp_committed_fact_to_uncommitted_run(
    tmp_path: Path,
) -> None:
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    programs_root = tmp_path / "programs"
    programs_root.mkdir()
    db_root = tmp_path / "vertex-db"
    store = ProgramFactStore("acme", db_root=db_root)
    store.append_fact(
        _action_fact(gather_run_id="gather-committed"),
        recorded_at=recorded_at,
    )

    result = store.append_fact(
        _action_fact(gather_run_id="gather-uncommitted"),
        recorded_at=recorded_at + timedelta(seconds=1),
        committed_gather_run_ids=frozenset({"gather-committed"}),
    )

    assert result.action == "noop"
    assert result.revision.gather_run_id == "gather-committed"


def test_append_fact_restamps_uncommitted_fact_when_incoming_run_is_committed(
    tmp_path: Path,
) -> None:
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    store = ProgramFactStore("acme", db_root=tmp_path)
    store.append_fact(
        _action_fact(gather_run_id="gather-uncommitted"),
        recorded_at=recorded_at,
    )

    result = store.append_fact(
        _action_fact(gather_run_id="gather-committed"),
        recorded_at=recorded_at + timedelta(seconds=1),
        committed_gather_run_ids=frozenset({"gather-committed"}),
    )

    assert result.action == "superseded"
    assert result.revision.gather_run_id == "gather-committed"
