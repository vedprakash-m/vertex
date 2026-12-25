from __future__ import annotations

from datetime import datetime, timezone
from functools import partial
from pathlib import Path

import pytest

from src.commands.gather_pipeline.finalization_stage import compute_and_persist_plane1_changes
from src.core import plane1_changelog, program_fact_store


def test_gather_finalization_batch_inputs_have_unique_natural_keys(tmp_path: Path, monkeypatch) -> None:
    programs_root = tmp_path / "programs"
    gathered_at = datetime(2026, 5, 10, 8, 0, tzinfo=timezone.utc)
    store = program_fact_store.ProgramFactStore("acme", db_root=tmp_path / "vertex-db")
    for name in ("Original release", "Updated release"):
        store.append_fact(program_fact_store.ProgramFactInput(
            "milestone.entry", ("MILESTONE:release",),
            {"id": "release", "program_id": "acme", "name": name, "target_date": "2030-01-01",
             "owner_alias": "casey", "status": "on_track"},
        ), recorded_at=gathered_at)

    batches: list[list[tuple[str, str]]] = []
    original = type(store).append_facts

    def capture(self, facts, **kwargs):
        facts = tuple(facts)
        batches.append([(fact.fact_type, self._input_natural_key(fact)) for fact in facts])
        return original(self, facts, **kwargs)

    monkeypatch.setattr(type(store), "append_facts", capture)
    compute_and_persist_plane1_changes(
        "acme", programs_root, gathered_at,
        load_program_facts=partial(program_fact_store.load_program_facts, as_of=gathered_at),
        project_milestones=program_fact_store.project_milestones,
        project_risk_entries=program_fact_store.project_risk_entries,
        project_decision_entries=program_fact_store.project_decision_entries,
        project_assumptions=program_fact_store.project_assumptions,
        project_workstreams=program_fact_store.project_workstreams,
        load_plane1_last_seen=lambda *args, **kwargs: {},
        compute_plane1_changes=plane1_changelog.compute_plane1_changes,
        append_plane1_changes=lambda *args, **kwargs: None,
        build_plane1_snapshot=plane1_changelog.build_plane1_snapshot,
        shadow_write_plane1_snapshot=plane1_changelog.shadow_write_plane1_snapshot,
        persist_program_fact_snapshot=program_fact_store.persist_program_fact_snapshot,
        write_plane1_last_seen=lambda *args, **kwargs: None,
    )
    assert len(batches) == 2
    plane1, snapshot = batches
    assert plane1 and all(kind.startswith("plane1.milestone.") for kind, _ in plane1)
    assert [kind for kind, _ in snapshot] == ["milestone.entry"]
    keys = [key for _, key in plane1 + snapshot]
    assert len(keys) == len(set(keys))


@pytest.mark.parametrize("gather_run_id", (None, "gather-current"))
@pytest.mark.parametrize("empty_current", (False, True))
def test_compute_and_persist_plane1_changes_passes_db_root_to_snapshot_writers(
    tmp_path: Path, gather_run_id: str | None, empty_current: bool,
) -> None:
    programs_root = tmp_path / "programs"
    gathered_at = datetime(2026, 5, 10, 8, 0, tzinfo=timezone.utc)
    sentinel_snapshot = object()
    current_snapshot = {} if empty_current else object()
    captured: dict[str, object] = {}

    compute_and_persist_plane1_changes(
        "demo",
        programs_root,
        gathered_at,
        load_program_facts=lambda *args, **kwargs: sentinel_snapshot,
        project_milestones=lambda snapshot: (),
        project_risk_entries=lambda snapshot: (),
        project_decision_entries=lambda snapshot: (),
        project_assumptions=lambda snapshot: (),
        project_workstreams=lambda snapshot: (),
        load_plane1_last_seen=lambda *args, **kwargs: {"prior": {}},
        compute_plane1_changes=lambda *args, **kwargs: (),
        append_plane1_changes=lambda *args, **kwargs: None,
        build_plane1_snapshot=lambda *args, **kwargs: current_snapshot,
        shadow_write_plane1_snapshot=lambda program_id, snapshot, *, recorded_at, db_root=None, **_kwargs: captured.setdefault(
            "shadow_args",
            {
                "program_id": program_id,
                "snapshot": snapshot,
                "recorded_at": recorded_at,
                "db_root": db_root,
            },
        ),
        persist_program_fact_snapshot=lambda snapshot, *, recorded_at, db_root=None, gather_run_id=None, batch=False: captured.setdefault(
            "persist_args",
            {
                "snapshot": snapshot,
                "recorded_at": recorded_at,
                "db_root": db_root,
                "gather_run_id": gather_run_id,
                "batch": batch,
            },
        ),
        write_plane1_last_seen=lambda *args, **kwargs: None,
        gather_run_id=gather_run_id,
    )

    assert captured == {
        "shadow_args": {
            "program_id": "demo",
            "snapshot": current_snapshot,
            "recorded_at": gathered_at,
            "db_root": programs_root.parent / "vertex-db",
        },
        "persist_args": {
            "snapshot": sentinel_snapshot,
            "recorded_at": gathered_at,
            "db_root": programs_root.parent / "vertex-db",
            "gather_run_id": gather_run_id,
            "batch": True,
        },
    }


def test_finalization_batch_failure_propagates(tmp_path: Path) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        assert kwargs["batch"] is True
        raise RuntimeError("synthetic batch failure")

    with pytest.raises(RuntimeError, match="synthetic batch failure"):
        compute_and_persist_plane1_changes(
            "demo", tmp_path, datetime(2026, 5, 10, tzinfo=timezone.utc),
            load_program_facts=lambda *args, **kwargs: object(),
            project_milestones=lambda snapshot: (),
            project_risk_entries=lambda snapshot: (),
            project_decision_entries=lambda snapshot: (),
            project_assumptions=lambda snapshot: (),
            project_workstreams=lambda snapshot: (),
            load_plane1_last_seen=lambda *args, **kwargs: {},
            compute_plane1_changes=lambda *args, **kwargs: (),
            append_plane1_changes=lambda *args, **kwargs: None,
            build_plane1_snapshot=lambda *args, **kwargs: {},
            shadow_write_plane1_snapshot=lambda *args, **kwargs: None,
            persist_program_fact_snapshot=fail,
            write_plane1_last_seen=lambda *args, **kwargs: None,
        )
