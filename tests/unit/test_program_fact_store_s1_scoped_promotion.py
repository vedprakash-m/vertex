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
