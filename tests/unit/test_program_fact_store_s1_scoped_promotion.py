from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.core.gather_run_manifest import (
    GatherRunManifest,
    GatherRunStatus,
    RequiredScopeStatus,
    commit_staging_run,
    create_staging_manifest,
    write_staging_fact_promotion_candidates,
)
from src.core.program_fact_store import (
    ProgramFactInput,
    ProgramFactStore,
    build_natural_key,
    load_program_facts,
    persist_program_fact_snapshot,
)


def _action_fact(action_id: str, *, gather_run_id: str) -> ProgramFactInput:
    return ProgramFactInput(
        fact_type="action.item",
        entity_refs=(f"ACTION:{action_id}",),
        payload={"id": action_id},
        gather_run_id=gather_run_id,
    )


def test_commit_promotes_only_candidates_recorded_by_the_committing_run(
    tmp_path: Path,
    monkeypatch,
) -> None:
    programs_root = tmp_path / "programs"
    db_root = tmp_path / "vertex-db"
    monkeypatch.setenv("VERTEX_DB_PATH", str(db_root))
    store = ProgramFactStore("acme", db_root=db_root)
    at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    store.append_fact(
        _action_fact("retry", gather_run_id="gather-failed"),
        recorded_at=at,
    )
    store.append_fact(
        _action_fact("orphan", gather_run_id="gather-unrelated"),
        recorded_at=at,
    )
    manifest = GatherRunManifest(
        run_id="gather-current",
        status=GatherRunStatus.RUNNING,
        program_id="acme",
        actor_identity_type="interactive",
        lease_owner="test",
        lease_fencing_token=1,
        started_at=at,
        scope_as_of=at,
        required_scope_status=RequiredScopeStatus.FULL,
    )
    create_staging_manifest(manifest, programs_root=programs_root)
    retry_key = build_natural_key(
        "action.item",
        entity_refs=("ACTION:retry",),
        scope="program",
    )
    write_staging_fact_promotion_candidates(
        "acme",
        manifest.run_id,
        (("action.item", retry_key),),
        programs_root=programs_root,
    )

    commit_staging_run(
        manifest,
        finished_at=at + timedelta(seconds=1),
        programs_root=programs_root,
    )

    visible = load_program_facts(
        "acme",
        db_root=db_root,
        programs_root=programs_root,
        require_committed_gather_run=True,
    )
    assert [(fact.payload["id"], fact.gather_run_id) for fact in visible.facts] == [
        ("retry", "gather-current")
    ]


def test_persist_snapshot_limits_promotion_to_facts_from_committing_run(
    tmp_path: Path,
) -> None:
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    programs_root = tmp_path / "programs"
    committed = GatherRunManifest(
        "gather-current",
        GatherRunStatus.RUNNING,
        "acme",
        "interactive",
        "test",
        1,
        recorded_at,
        recorded_at,
        RequiredScopeStatus.FULL,
    )
    create_staging_manifest(committed, programs_root=programs_root)
    commit_staging_run(committed, finished_at=recorded_at, programs_root=programs_root)

    source = ProgramFactStore("acme", db_root=tmp_path / "source")
    for fact_type, entity_ref, payload_id, gather_run_id in (
        ("action.item", "ACTION:current", "current", committed.run_id),
        ("action.item", "ACTION:prior-action", "prior-action", "gather-prior-action"),
        ("decision.entry", "DECISION:prior-decision", "prior-decision", "gather-prior-decision"),
    ):
        source.append_fact(
            ProgramFactInput(
                fact_type=fact_type,
                entity_refs=(entity_ref,),
                payload={"id": payload_id},
                gather_run_id=gather_run_id,
            ),
            recorded_at=recorded_at,
        )

    destination = tmp_path / "destination"
    results = persist_program_fact_snapshot(
        source.snapshot(as_of=recorded_at),
        recorded_at=recorded_at + timedelta(seconds=1),
        db_root=destination,
        gather_run_id=committed.run_id,
    )

    assert {
        result.revision.entity_refs[0]: result.revision.gather_run_id
        for result in results
    } == {
        "ACTION:current": committed.run_id,
        "ACTION:prior-action": "gather-prior-action",
        "DECISION:prior-decision": "gather-prior-decision",
    }

    visible = load_program_facts(
        "acme",
        as_of=recorded_at + timedelta(seconds=1),
        db_root=destination,
        programs_root=programs_root,
        require_committed_gather_run=True,
    )
    assert [fact.entity_refs for fact in visible.facts] == [
        ("ACTION:current",),
    ]
