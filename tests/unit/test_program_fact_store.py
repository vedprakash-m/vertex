from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3

import pytest

from src.core import _db
from src.core.action_tracker import append_action, load_actions
from src.core.assumption_tracker import load_assumptions, save_assumptions
from src.core.archive_store import write_skipped_issue
from src.core.claim_tracker import append_claim_entry, append_claim_status_update, append_decision_ask, load_claim_status_updates, load_open_claims, load_open_decision_asks
from src.core.decision_register import load_decisions, save_decisions
from src.core.dependency_graph import load_dependencies, save_dependencies
from src.core.exceptions import ConfigError, StateError
from src.core.milestone_engine import load_milestones, save_milestones
from src.core.models_v2 import (
    ActionItem,
    ActionSourceType,
    ActionStatus,
    ADOCoverageRequirement,
    Assumption,
    AssumptionStatus,
    ClaimEntry,
    ClaimStatusUpdate,
    DecisionAsk,
    DecisionEntry,
    DecisionStatus,
    ResurfacingPolicy,
    Dependency,
    DependencyADOQuery,
    DependencyStatus,
    DependencyType,
    EmailThreadSource,
    Milestone,
    MilestoneStatus,
    RiskCategory,
    RiskEntry,
    RiskImpact,
    RiskProbability,
    RiskStatus,
    TeamsChat,
    TeamsMeetingSeries,
    Workstream,
    WorkstreamSignalSources,
)
from src.core.program_fact_store import (
    FactLifecycleState,
    FactPrecedence,
    ProgramFactInput,
    ProgramFactStore,
    build_fact_id,
    build_legacy_program_fact_snapshot,
    build_natural_key,
    load_program_facts,
    persist_program_fact_snapshot,
    project_action_items,
    project_assumptions,
    project_baseline_trust_events,
    project_claim_entries,
    project_claim_status_updates,
    project_decision_asks,
    project_decision_entries,
    project_dependencies,
    project_milestones,
    project_risk_entries,
    project_skip_issues,
    project_workstreams,
    resolve_fact_sor_mode,
)
from src.core.fact_sor_state import save_fact_sor_state
from src.core.risk_register_engine import load_risk_register, save_risk_register
from src.core.trusted_baseline_store import advance_trusted_baseline, load_trusted_baseline_for_program, record_untrusted_issue
from src.core.workstream_documents import save_workstreams_document


def test_accepted_milestone_revisions_retain_attribution_and_cutoff(tmp_path: Path) -> None:
    store = ProgramFactStore("demo", db_root=tmp_path)
    key = build_natural_key("milestone.entry", entity_refs=("MILESTONE:launch",), scope="program")
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    fact = ProgramFactInput(
        fact_type="milestone.entry", entity_refs=("MILESTONE:launch",),
        payload={"id": "launch", "target_date": "2024-11-01"},
        precedence=FactPrecedence.ACTIVE_PM_JUDGMENT, created_by="synthetic-owner",
    )
    first = store.append_fact(fact, recorded_at=start).revision
    second = store.append_fact(
        replace(fact, payload={**fact.payload, "target_date": "2025-11-01"}),
        recorded_at=start + timedelta(days=1),
    ).revision
    repeated = store.append_fact(
        replace(fact, payload={**fact.payload, "target_date": "2025-11-01", "notes": "Reviewed"}),
        recorded_at=start + timedelta(days=2),
    ).revision
    store.append_fact(
        replace(fact, payload={**fact.payload, "target_date": "2029-11-01"}),
        recorded_at=start + timedelta(days=3),
    )
    store.append_fact(
        replace(fact, payload={"target_date": "2030-11-01"}, precedence=FactPrecedence.RAW_TELEMETRY),
        recorded_at=start + timedelta(days=2),
    )
    store.append_fact(
        replace(fact, entity_refs=("MILESTONE:other",), payload={"id": "other"}),
        recorded_at=start,
    )
    store.append_fact(
        replace(fact, fact_type="dependency.link", natural_key=key + "-dependency"),
        recorded_at=start,
    )
    ProgramFactStore("foreign", db_root=store.db_path).append_fact(fact, recorded_at=start)
    before = store.db_path.read_bytes()
    history = store.list_accepted_milestone_revisions((key,), as_of=start + timedelta(days=2))
    assert tuple(row.revision_id for row in history) == (
        first.revision_id, second.revision_id, repeated.revision_id,
    )
    assert tuple(row.payload["target_date"] for row in history) == (
        "2024-11-01", "2025-11-01", "2025-11-01",
    )
    assert all(row.program_id == "demo" and row.natural_key == key for row in history)
    assert all(row.created_by == "synthetic-owner" for row in history)
    assert history[0].recorded_at == start
    assert history[0].superseded_at == start + timedelta(days=1)
    assert history[-1].superseded_at == start + timedelta(days=3)
    assert store.db_path.read_bytes() == before
    assert store.list_accepted_milestone_revisions((), as_of=start) == ()


def test_accepted_milestone_revisions_order_tied_observations_by_revision_id(tmp_path: Path) -> None:
    store = ProgramFactStore("demo", db_root=tmp_path)
    time = datetime(2026, 1, 1, tzinfo=timezone.utc)
    fact = ProgramFactInput(
        fact_type="milestone.entry", entity_refs=("MILESTONE:launch",),
        payload={"target_date": "2026-01-01"},
        precedence=FactPrecedence.ACTIVE_PM_JUDGMENT, created_by="synthetic",
    )
    first = store.append_fact(fact, recorded_at=time).revision
    second = store.append_fact(
        replace(fact, payload={"target_date": "2026-02-01"}), recorded_at=time,
    ).revision
    rows = store.list_accepted_milestone_revisions((first.natural_key,), as_of=time)
    assert tuple(row.revision_id for row in rows) == tuple(sorted((first.revision_id, second.revision_id)))
    assert rows[0].recorded_at == rows[1].recorded_at == time


def test_accepted_milestone_revisions_do_not_initialize_absent_storage(tmp_path: Path) -> None:
    store = ProgramFactStore("demo", db_root=tmp_path / "missing")
    time = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert store.list_accepted_milestone_revisions(("key",), as_of=time) == ()
    assert not store.db_path.parent.exists()
    store.db_path.parent.mkdir(parents=True)
    with sqlite3.connect(store.db_path) as connection:
        connection.execute("CREATE TABLE unrelated (id INTEGER)")
    before = store.db_path.read_bytes()
    assert store.list_accepted_milestone_revisions(("key",), as_of=time) == ()
    assert store.db_path.read_bytes() == before


@pytest.mark.parametrize("damage", ("invalid_database", "malformed_table", "access_denied", "unexpected"))
def test_accepted_milestone_revision_read_errors_are_visible(monkeypatch, tmp_path: Path, damage: str) -> None:
    store = ProgramFactStore("demo", db_root=tmp_path)
    store.db_path.parent.mkdir(parents=True)
    error: type[Exception] = sqlite3.DatabaseError
    if damage == "invalid_database":
        store.db_path.write_bytes(b"not sqlite")
    else:
        with sqlite3.connect(store.db_path) as connection:
            connection.execute("CREATE TABLE program_fact_revisions (revision_id TEXT)")
        if damage in {"access_denied", "unexpected"}:
            error = PermissionError if damage == "access_denied" else RuntimeError

            def fail_open(*args: object, **kwargs: object) -> None:
                raise error("Synthetic read failure")

            monkeypatch.setattr("src.core.program_fact_store.open_program_db", fail_open)
    before = store.db_path.read_bytes()
    with pytest.raises(error):
        store.list_accepted_milestone_revisions(("key",), as_of=datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert store.db_path.read_bytes() == before


def test_date_margin_fact_precedence_and_history(tmp_path: Path) -> None:
    from tests.unit.test_milestone_engine import _date_margin_dependency
    from src.core.dependency_graph import _dependency_fact_payload
    from src.core.milestone_engine import assess_dependency_date_margin

    programs_root = tmp_path / "programs"
    dependency = replace(_date_margin_dependency(), from_program_id="acme", to_program_id="acme")
    save_dependencies("acme", (dependency,), programs_root=programs_root)
    store = ProgramFactStore("acme", db_root=programs_root.parent / "vertex-db")
    first = store.snapshot()
    later = first.as_of + timedelta(seconds=1)
    accepted = ProgramFactInput(
        fact_type="dependency.link", scope="program", entity_refs=("DEPENDENCY:margin",),
        payload=_dependency_fact_payload(replace(dependency, consumer_required_by_date=date(2026, 10, 22))),
        precedence=FactPrecedence.ACTIVE_PM_JUDGMENT, created_by="test",
    )
    store.append_fact(accepted, recorded_at=later)
    assert assess_dependency_date_margin(project_dependencies(store.snapshot(as_of=later))[0]).margin_days == -1
    assert assess_dependency_date_margin(project_dependencies(store.snapshot(as_of=first.as_of))[0]).margin_days == 3
    proposed = replace(accepted, payload=_dependency_fact_payload(dependency), precedence=FactPrecedence.RAW_TELEMETRY)
    result = store.append_fact(proposed, recorded_at=later + timedelta(seconds=1))
    assert result.action == "proposed_revision"
    assert assess_dependency_date_margin(project_dependencies(store.snapshot(as_of=later + timedelta(seconds=2)))[0]).margin_days == -1


@pytest.mark.parametrize("field,value", [
    ("provider_forecast_ready_date", "bad-date"),
    ("consumer_required_by_date", 123),
    ("date_margin_calendar", []),
    ("date_margin_lag", False),
])
def test_malformed_date_margin_fact_payload_fails_admission(tmp_path: Path, field: str, value: object) -> None:
    from tests.unit.test_milestone_engine import _date_margin_dependency
    from src.core.dependency_graph import _dependency_fact_payload

    payload = _dependency_fact_payload(_date_margin_dependency())
    payload[field] = value
    store = ProgramFactStore("demo", db_root=tmp_path)
    store.append_fact(ProgramFactInput(
        fact_type="dependency.link", scope="program", entity_refs=("DEPENDENCY:margin",),
        payload=payload, precedence=FactPrecedence.ACTIVE_PM_JUDGMENT, created_by="test",
    ))
    with pytest.raises(ConfigError, match=field):
        project_dependencies(store.snapshot())


def _programs_root(tmp_path: Path) -> Path:
    root = tmp_path / "programs"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _strip_action_meta(items: tuple) -> tuple:
    return tuple(replace(a, fact_id=None, last_validated_at=None) for a in items)


def _strip_claim_meta(items: tuple) -> tuple:
    return tuple(items)


def _strip_decision_ask_meta(items: tuple) -> tuple:
    return tuple(items)


def _strip_risk_meta(items: tuple) -> tuple:
    return tuple(replace(r, fact_id=None, last_validated_at=None) for r in items)


def _strip_decision_meta(items: tuple) -> tuple:
    return tuple(replace(d, fact_id=None, last_validated_at=None) for d in items)


def test_connect_uses_strict_local_shared_db_policy(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(_db, "_is_network_filesystem_path", lambda _path: False)
    store = ProgramFactStore("acme", db_root=tmp_path)

    with store._connect() as connection:
        journal_mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
        busy_timeout = connection.execute("PRAGMA busy_timeout").fetchone()[0]
        synchronous = connection.execute("PRAGMA synchronous").fetchone()[0]

    assert str(journal_mode).lower() == "wal"
    assert busy_timeout == 5000
    assert synchronous == 2  # SQLite FULL


def test_connect_uses_network_safe_delete_journal(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(_db, "_is_network_filesystem_path", lambda _path: True)
    store = ProgramFactStore("acme", db_root=tmp_path)

    with store._connect() as connection:
        journal_mode = connection.execute("PRAGMA journal_mode").fetchone()[0]

    assert str(journal_mode).lower() == "delete"


def test_connect_rolls_back_failed_transaction_and_recovers(tmp_path) -> None:
    store = ProgramFactStore("acme", db_root=tmp_path)

    with pytest.raises(RuntimeError, match="simulate interruption"):
        with store._connect() as connection:
            connection.execute(
                """
                INSERT INTO program_fact_revisions (
                    revision_id, fact_id, program_id, natural_key, fact_type, scope,
                    entity_refs_json, payload_json, source_signal_ids_json, confidence,
                    precedence, review_state, lifecycle_state, valid_from, valid_until,
                    recorded_at, superseded_at, projection_history_json,
                    proposed_against_revision_id, created_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "rev-interrupted", "fact-1", "acme", "nk-1", "milestone.entry", "program",
                    "[]", "{}", "[]", "high",
                    "confirmed", "approved", "active", None, None,
                    "2026-07-22T00:00:00+00:00", None, "[]",
                    None, "test",
                ),
            )
            raise RuntimeError("simulate interruption")

    with store._connect() as connection:
        rows = connection.execute("SELECT revision_id FROM program_fact_revisions").fetchall()

    assert rows == []


def test_append_fact_creates_program_scoped_revision_and_snapshot(tmp_path) -> None:
    store = ProgramFactStore("acme", db_root=tmp_path)
    created_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)

    result = store.append_fact(
        ProgramFactInput(
            fact_type="risk",
            scope="workstream:deployment",
            entity_refs=("WS:deployment",),
            payload={"risk": "high", "summary": "Launch gate still blocked."},
            source_signal_ids=("signal-1",),
        ),
        recorded_at=created_at,
    )

    snapshot = store.snapshot(as_of=created_at)

    assert result.action == "created"
    assert len(snapshot.facts) == 1
    assert snapshot.facts[0].fact_id == result.revision.fact_id
    assert snapshot.facts[0].natural_key == build_natural_key(
        "risk",
        entity_refs=("WS:deployment",),
        scope="workstream:deployment",
    )
    assert snapshot.facts[0].write_authority == "human"


def test_first_fact_id_is_deterministic_and_program_scoped(tmp_path: Path) -> None:
    fact = ProgramFactInput(
        fact_type="risk",
        scope="workstream:deployment",
        entity_refs=("WS:deployment",),
        payload={"risk": "high"},
    )
    natural_key = build_natural_key(
        fact.fact_type,
        entity_refs=fact.entity_refs,
        scope=fact.scope,
    )
    first = ProgramFactStore("acme", db_root=tmp_path / "first").append_fact(fact)
    replay = ProgramFactStore("acme", db_root=tmp_path / "replay").append_fact(fact)
    other_program = ProgramFactStore("other", db_root=tmp_path / "other").append_fact(fact)

    assert first.revision.fact_id == build_fact_id("acme", natural_key)
    assert replay.revision.fact_id == first.revision.fact_id
    assert other_program.revision.fact_id != first.revision.fact_id


def test_append_fact_persists_write_authority_round_trip(tmp_path: Path) -> None:
    store = ProgramFactStore("acme", db_root=tmp_path)

    result = store.append_fact(
        ProgramFactInput(
            fact_type="action.item",
            entity_refs=("WI:123",),
            payload={"source": "ado", "title": "Backfilled action"},
            write_authority="bridge",
        ),
        recorded_at=datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc),
    )

    snapshot = store.snapshot()

    assert result.revision.write_authority == "bridge"
    assert snapshot.facts[0].write_authority == "bridge"


def test_append_fact_persists_gather_run_id_round_trip(tmp_path: Path) -> None:
    store = ProgramFactStore("acme", db_root=tmp_path)

    result = store.append_fact(
        ProgramFactInput(
            fact_type="action.item",
            entity_refs=("WI:456",),
            payload={"source": "ado", "title": "Gather-stamped action"},
            gather_run_id="gather-01ARZ3NDEKTSV4RRFFQ69G5FAV",
        ),
        recorded_at=datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc),
    )

    snapshot = store.snapshot()

    assert result.revision.gather_run_id == "gather-01ARZ3NDEKTSV4RRFFQ69G5FAV"
    assert snapshot.facts[0].gather_run_id == "gather-01ARZ3NDEKTSV4RRFFQ69G5FAV"


def test_load_program_facts_can_exclude_non_committed_gather_runs(tmp_path: Path) -> None:
    from src.core.gather_run_manifest import (
        GatherRunManifest,
        GatherRunStatus,
        RequiredScopeStatus,
        commit_staging_run,
        create_staging_manifest,
    )

    programs_root = _programs_root(tmp_path)
    started = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    running = GatherRunManifest(
        "gather-running",
        GatherRunStatus.RUNNING,
        "acme",
        "interactive",
        "test",
        1,
        started,
        started,
        RequiredScopeStatus.FULL,
    )
    committed = GatherRunManifest(
        "gather-committed",
        GatherRunStatus.RUNNING,
        "acme",
        "interactive",
        "test",
        2,
        started,
        started,
        RequiredScopeStatus.FULL,
    )
    create_staging_manifest(running, programs_root=programs_root)
    create_staging_manifest(committed, programs_root=programs_root)
    commit_staging_run(committed, finished_at=started, programs_root=programs_root)

    store = ProgramFactStore("acme", db_root=tmp_path / "vertex-db")
    for entity_ref, gather_run_id in (
        ("WI:1", running.run_id),
        ("WI:2", committed.run_id),
        ("WI:3", None),
    ):
        store.append_fact(
            ProgramFactInput(
                fact_type="action.item",
                entity_refs=(entity_ref,),
                payload={"source": "ado", "title": entity_ref},
                gather_run_id=gather_run_id,
            ),
            recorded_at=started,
        )

    snapshot = load_program_facts(
        "acme",
        programs_root=programs_root,
        require_committed_gather_run=True,
    )

    assert {fact.gather_run_id for fact in snapshot.facts} == {committed.run_id, None}


def test_load_program_facts_fails_closed_when_uncommitted_run_supersedes_committed_fact(tmp_path: Path) -> None:
    """C.145/C.161 containment: a non-committed run that supersedes a committed
    revision must not silently remove the fact from a committed-only read."""
    from src.core.gather_run_manifest import (
        GatherRunManifest,
        GatherRunStatus,
        RequiredScopeStatus,
        commit_staging_run,
        create_staging_manifest,
    )

    programs_root = _programs_root(tmp_path)
    started = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    committed = GatherRunManifest(
        "gather-committed", GatherRunStatus.RUNNING, "acme", "interactive", "test", 1,
        started, started, RequiredScopeStatus.FULL,
    )
    running = GatherRunManifest(
        "gather-running", GatherRunStatus.RUNNING, "acme", "interactive", "test", 2,
        started, started, RequiredScopeStatus.FULL,
    )
    create_staging_manifest(committed, programs_root=programs_root)
    create_staging_manifest(running, programs_root=programs_root)
    commit_staging_run(committed, finished_at=started, programs_root=programs_root)

    store = ProgramFactStore("acme", db_root=tmp_path / "vertex-db")
    for title, gather_run_id, recorded_at in (
        ("committed", committed.run_id, started),
        ("uncommitted successor", running.run_id, started + timedelta(minutes=1)),
    ):
        store.append_fact(
            ProgramFactInput(
                fact_type="action.item",
                entity_refs=("WI:1",),
                payload={"source": "ado", "title": title},
                gather_run_id=gather_run_id,
            ),
            recorded_at=recorded_at,
        )

    with pytest.raises(ValueError, match="non-committed gather run"):
        load_program_facts("acme", programs_root=programs_root, require_committed_gather_run=True)


def test_load_program_facts_recovers_committed_predecessor_during_gather_retry(tmp_path: Path) -> None:
    from src.core.gather_run_manifest import (
        GatherRunManifest,
        GatherRunStatus,
        RequiredScopeStatus,
        commit_staging_run,
        create_staging_manifest,
    )

    programs_root = _programs_root(tmp_path)
    started = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    committed = GatherRunManifest(
        "gather-committed", GatherRunStatus.RUNNING, "acme", "interactive", "test", 1,
        started, started, RequiredScopeStatus.FULL,
    )
    running = GatherRunManifest(
        "gather-running", GatherRunStatus.RUNNING, "acme", "interactive", "test", 2,
        started, started, RequiredScopeStatus.FULL,
    )
    create_staging_manifest(committed, programs_root=programs_root)
    create_staging_manifest(running, programs_root=programs_root)
    commit_staging_run(committed, finished_at=started, programs_root=programs_root)

    store = ProgramFactStore("acme", db_root=tmp_path / "vertex-db")
    for title, gather_run_id, recorded_at in (
        ("committed", committed.run_id, started),
        ("uncommitted successor", running.run_id, started + timedelta(minutes=1)),
    ):
        store.append_fact(
            ProgramFactInput(
                fact_type="action.item",
                entity_refs=("WI:1",),
                payload={"source": "ado", "title": title},
                gather_run_id=gather_run_id,
            ),
            recorded_at=recorded_at,
        )

    snapshot = load_program_facts(
        "acme",
        programs_root=programs_root,
        require_committed_gather_run=True,
        _recover_uncommitted_supersessions=True,
    )

    assert len(snapshot.facts) == 1
    assert snapshot.facts[0].payload["title"] == "committed"
    assert snapshot.facts[0].gather_run_id == committed.run_id


def test_load_program_facts_bounds_unstamped_facts_by_legacy_cutoff(tmp_path: Path) -> None:
    """§4.17 step 5: once a legacy-cutoff manifest exists, an unstamped fact
    is grandfathered only up to the cutoff; unstamped facts recorded after
    the cutoff are excluded under enforcement."""
    from src.core.gather_run_manifest import create_legacy_cutoff_manifest

    programs_root = _programs_root(tmp_path)
    cutoff = datetime(2026, 1, 1, tzinfo=timezone.utc)
    create_legacy_cutoff_manifest("acme", legacy_cutoff_at=cutoff, programs_root=programs_root)

    store = ProgramFactStore("acme", db_root=tmp_path / "vertex-db")
    for entity_ref, recorded_at in (
        ("WI:1", datetime(2025, 6, 1, tzinfo=timezone.utc)),  # unstamped, pre-cutoff -> visible
        ("WI:2", datetime(2026, 6, 1, tzinfo=timezone.utc)),  # unstamped, post-cutoff -> excluded
    ):
        store.append_fact(
            ProgramFactInput(
                fact_type="action.item",
                entity_refs=(entity_ref,),
                payload={"source": "ado", "title": entity_ref},
                gather_run_id=None,
            ),
            recorded_at=recorded_at,
        )

    snapshot = load_program_facts(
        "acme",
        programs_root=programs_root,
        require_committed_gather_run=True,
    )

    assert {fact.entity_refs for fact in snapshot.facts} == {("WI:1",)}


def test_load_program_facts_keeps_unstamped_facts_when_no_legacy_cutoff_exists(tmp_path: Path) -> None:
    """Backward compatibility: programs that haven't bootstrapped a
    legacy-cutoff manifest keep today's behavior — unstamped facts remain
    visible unconditionally, regardless of when they were recorded."""
    programs_root = _programs_root(tmp_path)

    store = ProgramFactStore("acme", db_root=tmp_path / "vertex-db")
    for entity_ref, recorded_at in (
        ("WI:1", datetime(2025, 6, 1, tzinfo=timezone.utc)),
        ("WI:2", datetime(2026, 6, 1, tzinfo=timezone.utc)),
    ):
        store.append_fact(
            ProgramFactInput(
                fact_type="action.item",
                entity_refs=(entity_ref,),
                payload={"source": "ado", "title": entity_ref},
                gather_run_id=None,
            ),
            recorded_at=recorded_at,
        )

    snapshot = load_program_facts(
        "acme",
        programs_root=programs_root,
        require_committed_gather_run=True,
    )

    assert {fact.entity_refs for fact in snapshot.facts} == {("WI:1",), ("WI:2",)}


def test_load_program_facts_primary_mode_disables_shim_merge(tmp_path: Path, monkeypatch) -> None:
    programs_root = _programs_root(tmp_path)
    actions_path = programs_root / "acme" / "journal" / "actions.jsonl"
    actions_path.parent.mkdir(parents=True, exist_ok=True)
    actions_path.write_text(
        "{\"record_type\":\"action\",\"id\":\"action-1\",\"program_id\":\"acme\",\"text\":\"Follow up\",\"owner_alias\":\"alex\",\"due_date\":\"2026-05-20\",\"status\":\"open\",\"source_signal_id\":\"signal-1\",\"source_type\":\"manual\",\"linked_work_item_ids\":[],\"linked_claim_id\":null,\"linked_risk_id\":null,\"workstream_id\":null,\"created_at\":\"2026-05-01T09:00:00+00:00\",\"resolved_at\":null,\"resolution_note\":null}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("VERTEX_FACT_SOR", "primary")

    snapshot = load_program_facts("acme", programs_root=programs_root)

    assert snapshot.facts == ()


def test_load_program_facts_shadow_mode_keeps_shim_merge(tmp_path: Path, monkeypatch) -> None:
    programs_root = _programs_root(tmp_path)
    append_action(
        "acme",
        ActionItem(
            id="action-1",
            program_id="acme",
            text="Follow up",
            owner_alias="alex",
            due_date=date(2026, 5, 20),
            status=ActionStatus.OPEN,
            source_signal_id="signal-1",
            source_type=ActionSourceType.MANUAL,
            linked_work_item_ids=(),
            linked_claim_id=None,
            linked_risk_id=None,
            workstream_id=None,
            created_at=datetime(2026, 5, 1, 9, 0, tzinfo=timezone.utc),
            resolved_at=None,
            resolution_note=None,
        ),
        programs_root=programs_root,
    )
    monkeypatch.setenv("VERTEX_FACT_SOR", "shadow")

    snapshot = load_program_facts("acme", programs_root=programs_root)

    assert len(project_action_items(snapshot)) == 1


_MAPPED_SHIM_BUILDERS = (
    ("workitem.state", "action.item", "_build_action_item_facts"),
    ("workitem.state", "dependency.link", "_build_dependency_facts"),
    ("workitem.state", "milestone.entry", "_build_milestone_entry_facts"),
    ("workitem.state", "workstream.entry", "_build_workstream_entry_facts"),
    ("judgment", "risk.entry", "_build_risk_entry_facts"),
    ("judgment", "decision.entry", "_build_decision_entry_facts"),
    ("judgment", "assumption.entry", "_build_assumption_facts"),
    ("narrative", "claim.entry", "_build_claim_entry_facts"),
)


@pytest.mark.parametrize("builder", ["current", "legacy"])
@pytest.mark.parametrize("bad_row", [b'{"synthetic-private"\n', b'["synthetic-private"]\n', b"\xff\n"])
def test_action_fact_projection_refuses_corrupt_history_without_repair(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, builder: str, bad_row: bytes,
) -> None:
    monkeypatch.setenv("VERTEX_FACT_SOR", "legacy")
    programs_root = _programs_root(tmp_path)
    path = programs_root / "acme" / "journal" / "actions.jsonl"
    path.parent.mkdir(parents=True)
    path.write_bytes(bad_row)

    with pytest.raises(StateError, match="Action journal") as error:
        if builder == "current":
            load_program_facts("acme", programs_root=programs_root, fact_types=("action.item",))
        else:
            build_legacy_program_fact_snapshot("acme", programs_root=programs_root, fact_types=("action.item",))

    assert "synthetic-private" not in str(error.value)
    assert path.read_bytes() == bad_row
    assert not (path.parent / "quarantine").exists()
    assert not path.with_suffix(".sha256").exists()


@pytest.mark.parametrize("builder", ["current", "legacy"])
def test_action_fact_projection_does_not_hide_configuration_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, builder: str,
) -> None:
    monkeypatch.setenv("VERTEX_FACT_SOR", "legacy")
    programs_root = _programs_root(tmp_path)

    def fail(*args: object, **kwargs: object) -> None:
        raise ConfigError("synthetic configuration failure")

    monkeypatch.setattr("src.core.action_tracker.load_actions", fail)
    with pytest.raises(ConfigError, match="synthetic configuration failure"):
        if builder == "current":
            load_program_facts("acme", programs_root=programs_root, fact_types=("action.item",))
        else:
            build_legacy_program_fact_snapshot("acme", programs_root=programs_root, fact_types=("action.item",))


@pytest.mark.parametrize("mode", ["primary", "historical"])
def test_unused_action_history_is_not_read_in_primary_or_historical_snapshot(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, mode: str,
) -> None:
    monkeypatch.setenv("VERTEX_FACT_SOR", "primary" if mode == "primary" else "legacy")
    programs_root = _programs_root(tmp_path)
    path = programs_root / "acme" / "journal" / "actions.jsonl"
    path.parent.mkdir(parents=True)
    original = b'["synthetic-private"]\n'
    path.write_bytes(original)
    as_of = datetime(2026, 1, 1, tzinfo=timezone.utc) if mode == "historical" else None

    assert project_action_items(load_program_facts(
        "acme", as_of=as_of, programs_root=programs_root, fact_types=("action.item",),
    )) == ()
    assert path.read_bytes() == original
    assert not (path.parent / "quarantine").exists()


@pytest.mark.parametrize("program_mode", ("legacy", "shadow"))
@pytest.mark.parametrize(("family", "fact_type", "builder"), _MAPPED_SHIM_BUILDERS)
def test_mixed_primary_family_does_not_run_its_legacy_builder(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    program_mode: str,
    family: str,
    fact_type: str,
    builder: str,
) -> None:
    monkeypatch.delenv("VERTEX_FACT_SOR", raising=False)
    programs_root = _programs_root(tmp_path)
    state = save_fact_sor_state(
        "acme", mode=program_mode, family_modes={family: "primary"},
        recorded_at=datetime(2020, 1, 1, tzinfo=timezone.utc), programs_root=programs_root,
    )

    def forbidden(*args: object, **kwargs: object) -> tuple:
        raise AssertionError("primary family read its legacy builder")

    monkeypatch.setattr(f"src.core.program_fact_store.{builder}", forbidden)
    snapshot = load_program_facts(
        "acme", programs_root=programs_root, db_root=tmp_path / "database",
        fact_types=(f" {fact_type.upper()} ",), sor_state=state,
    )

    assert snapshot.facts == ()
    assert snapshot.source_diagnostics == ()


@pytest.mark.parametrize("program_mode", ("legacy", "shadow"))
@pytest.mark.parametrize(("family", "fact_type", "builder"), _MAPPED_SHIM_BUILDERS)
def test_mixed_nonprimary_family_still_runs_its_legacy_builder(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    program_mode: str,
    family: str,
    fact_type: str,
    builder: str,
) -> None:
    monkeypatch.delenv("VERTEX_FACT_SOR", raising=False)
    programs_root = _programs_root(tmp_path)
    state = save_fact_sor_state(
        "acme", mode=program_mode, family_modes={family: program_mode},
        recorded_at=datetime(2020, 1, 1, tzinfo=timezone.utc), programs_root=programs_root,
    )

    def observed(*args: object, **kwargs: object) -> tuple:
        raise AssertionError("nonprimary family read its legacy builder")

    monkeypatch.setattr(f"src.core.program_fact_store.{builder}", observed)
    with pytest.raises(AssertionError, match="nonprimary family"):
        load_program_facts(
            "acme", programs_root=programs_root, db_root=tmp_path / "database",
            fact_types=(fact_type,), sor_state=state,
        )


def _synthetic_action_fact() -> ProgramFactInput:
    return ProgramFactInput(
        fact_type="action.item",
        entity_refs=("ACTION:primary-action",),
        payload={
            "id": "primary-action", "program_id": "acme", "text": "Primary action",
            "owner_alias": "operator", "status": "open", "source_type": "manual",
            "created_at": "2020-01-01T00:00:00+00:00",
        },
    )


@pytest.mark.parametrize("program_mode", ("legacy", "shadow"))
@pytest.mark.parametrize("fact_types", (None, ("action.item",)))
def test_mixed_primary_action_does_not_repair_unused_corrupt_log(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    program_mode: str,
    fact_types: tuple[str, ...] | None,
) -> None:
    monkeypatch.delenv("VERTEX_FACT_SOR", raising=False)
    programs_root = _programs_root(tmp_path)
    state = save_fact_sor_state(
        "acme", mode=program_mode, family_modes={"workitem.state": "primary"},
        recorded_at=datetime(2020, 1, 1, tzinfo=timezone.utc), programs_root=programs_root,
    )
    actions_path = programs_root / "acme" / "journal" / "actions.jsonl"
    actions_path.parent.mkdir(parents=True)
    original = b'["synthetic malformed row"]\n'
    actions_path.write_bytes(original)
    store = ProgramFactStore("acme", db_root=tmp_path / "database")
    store.append_fact(_synthetic_action_fact(), recorded_at=datetime(2020, 1, 1, tzinfo=timezone.utc))

    snapshot = load_program_facts(
        "acme", programs_root=programs_root, db_root=tmp_path / "database",
        fact_types=fact_types, sor_state=state,
    )

    assert tuple(item.id for item in project_action_items(snapshot)) == ("primary-action",)
    assert snapshot.source_diagnostics == ()
    assert actions_path.read_bytes() == original
    assert not (actions_path.parent / "quarantine").exists()
    assert not actions_path.with_suffix(".sha256").exists()


@pytest.mark.parametrize("program_mode", ("legacy", "shadow"))
def test_reality_mixed_primary_uses_stored_action_and_milestone_with_legacy_risk(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, program_mode: str,
) -> None:
    from src.core.program_reality import ProgramReality

    monkeypatch.delenv("VERTEX_FACT_SOR", raising=False)
    monkeypatch.setenv("VERTEX_DB_PATH", str(tmp_path / "database"))
    programs_root = _programs_root(tmp_path)
    save_fact_sor_state(
        "acme", mode=program_mode, family_modes={"workitem.state": "primary"},
        recorded_at=datetime(2020, 1, 1, tzinfo=timezone.utc), programs_root=programs_root,
    )
    program = programs_root / "acme"
    actions_path = program / "journal" / "actions.jsonl"
    actions_path.parent.mkdir(parents=True)
    action_bytes = b'["synthetic malformed row"]\n'
    actions_path.write_bytes(action_bytes)
    milestone_path = program / "milestones.yaml"
    milestone_bytes = b"schema_version: '2.0'\nmilestones: []\n"
    milestone_path.write_bytes(milestone_bytes)
    (program / "risk_register.yaml").write_text(
        "schema_version: '1.0'\nrisks:\n"
        "  - id: legacy-risk\n    title: Legacy risk\n    description: Synthetic risk\n"
        "    probability: likely\n    impact: high\n    category: dependency\n"
        "    owner_alias: operator\n    status: open\n    identified_date: '2020-01-01'\n",
        encoding="utf-8",
    )
    store = ProgramFactStore("acme", db_root=tmp_path / "database")
    store.append_fact(_synthetic_action_fact(), recorded_at=datetime(2020, 1, 1, tzinfo=timezone.utc))
    store.append_fact(
        ProgramFactInput(
            "milestone.entry", ("MILESTONE:primary-milestone",),
            {
                "id": "primary-milestone", "program_id": "acme", "name": "Primary milestone",
                "target_date": "2030-01-01", "owner_alias": "operator", "status": "on_track",
            },
        ),
        recorded_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
    )

    reality = ProgramReality.load(
        "acme", programs_root=programs_root, archive_root=tmp_path / "archive",
        require_committed_gather_run=False,
    )

    assert tuple(item.record.id for item in reality.actions()) == ("primary-action",)
    assert tuple(item.record.id for item in reality.milestones()) == ("primary-milestone",)
    assert tuple(item.record.id for item in reality.risks()) == ("legacy-risk",)
    assert reality.to_dict()["source_diagnostics"] == []
    assert actions_path.read_bytes() == action_bytes
    assert milestone_path.read_bytes() == milestone_bytes
    assert not (actions_path.parent / "quarantine").exists()


@pytest.mark.parametrize("program_mode", ("legacy", "shadow"))
def test_reality_mixed_primary_risk_preserves_nonprimary_actions(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, program_mode: str,
) -> None:
    from src.core.program_reality import ProgramReality

    monkeypatch.delenv("VERTEX_FACT_SOR", raising=False)
    monkeypatch.setenv("VERTEX_DB_PATH", str(tmp_path / "database"))
    programs_root = _programs_root(tmp_path)
    save_fact_sor_state(
        "acme", mode=program_mode, family_modes={"judgment": "primary"},
        recorded_at=datetime(2020, 1, 1, tzinfo=timezone.utc), programs_root=programs_root,
    )
    program = programs_root / "acme"
    risk_path = program / "risk_register.yaml"
    risk_bytes = b"schema_version: '2.0'\nrisks: []\n"
    risk_path.write_bytes(risk_bytes)
    actions_path = program / "journal" / "actions.jsonl"
    actions_path.parent.mkdir(parents=True)
    payload = dict(_synthetic_action_fact().payload, record_type="action", id="legacy-action")
    actions_path.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    action_bytes = actions_path.read_bytes()
    store = ProgramFactStore("acme", db_root=tmp_path / "database")
    store.append_fact(
        ProgramFactInput(
            "risk.entry", ("RISK:primary-risk",),
            {
                "id": "primary-risk", "program_id": "acme", "title": "Primary risk",
                "description": "Synthetic risk", "probability": "likely", "impact": "high",
                "category": "dependency", "owner_alias": "operator", "status": "open",
                "identified_date": "2020-01-01",
            },
        ),
        recorded_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
    )

    reality = ProgramReality.load(
        "acme", programs_root=programs_root, archive_root=tmp_path / "archive",
        require_committed_gather_run=False,
    )

    assert tuple(item.record.id for item in reality.risks()) == ("primary-risk",)
    assert tuple(item.record.id for item in reality.actions()) == ("legacy-action",)
    assert reality.to_dict()["source_diagnostics"] == []
    assert risk_path.read_bytes() == risk_bytes
    assert actions_path.read_bytes() == action_bytes


def test_primary_empty_risk_cross_check_can_still_read_legacy_source(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    from src.core.program_reality import ProgramReality
    from src.core.stages.risk_stage import _load_current_risks
    from src.core.stages.sor_gated_load import sor_gated_family_load

    monkeypatch.delenv("VERTEX_FACT_SOR", raising=False)
    monkeypatch.setenv("VERTEX_DB_PATH", str(tmp_path / "database"))
    programs_root = _programs_root(tmp_path)
    save_fact_sor_state(
        "acme", mode="legacy", family_modes={"judgment": "primary"},
        recorded_at=datetime(2020, 1, 1, tzinfo=timezone.utc), programs_root=programs_root,
    )
    (programs_root / "acme" / "risk_register.yaml").write_text(
        "schema_version: '1.0'\nrisks:\n"
        "  - id: legacy-risk\n    title: Legacy risk\n    description: Synthetic risk\n"
        "    probability: likely\n    impact: high\n    category: dependency\n"
        "    owner_alias: operator\n    status: open\n    identified_date: '2020-01-01'\n",
        encoding="utf-8",
    )
    reality = ProgramReality.load(
        "acme", programs_root=programs_root, archive_root=tmp_path / "archive",
        require_committed_gather_run=False,
    )
    records, assessments, warnings, _ = sor_gated_family_load(
        program_id="acme", family="judgment", programs_root=programs_root,
        reality_accessor=lambda value: value.risks(),
        legacy_loader=lambda: _load_current_risks("acme", programs_root=programs_root),
        allow_legacy_rollback_env="VERTEX_REPORT_ALLOW_LEGACY_RISK_ROLLBACK",
        cross_check_label="risk", reality=reality,
    )

    assert records == ()
    assert assessments == ()
    assert len(warnings) == 1
    assert "legacy source has 1" in warnings[0]


@pytest.mark.parametrize("program_mode", ("legacy", "shadow"))
def test_mixed_primary_milestone_ignores_invalid_unused_file_for_targeted_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, program_mode: str,
) -> None:
    monkeypatch.delenv("VERTEX_FACT_SOR", raising=False)
    programs_root = _programs_root(tmp_path)
    state = save_fact_sor_state(
        "acme", mode=program_mode, family_modes={"workitem.state": "primary"},
        recorded_at=datetime(2020, 1, 1, tzinfo=timezone.utc), programs_root=programs_root,
    )
    milestone_path = programs_root / "acme" / "milestones.yaml"
    original = b"schema_version: '2.0'\nmilestones: []\n"
    milestone_path.write_bytes(original)

    snapshot = load_program_facts(
        "acme", programs_root=programs_root, db_root=tmp_path / "database",
        fact_types=("milestone.entry",), sor_state=state,
    )

    assert snapshot.facts == ()
    assert snapshot.source_diagnostics == ()
    assert milestone_path.read_bytes() == original


@pytest.mark.parametrize("family_mode", ("legacy", "shadow"))
def test_nonprimary_milestone_errors_remain_visible(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, family_mode: str,
) -> None:
    monkeypatch.delenv("VERTEX_FACT_SOR", raising=False)
    programs_root = _programs_root(tmp_path)
    state = save_fact_sor_state(
        "acme", mode="legacy", family_modes={"workitem.state": family_mode},
        recorded_at=datetime(2020, 1, 1, tzinfo=timezone.utc), programs_root=programs_root,
    )
    milestone_path = programs_root / "acme" / "milestones.yaml"
    milestone_path.write_text("schema_version: '2.0'\nmilestones: []\n", encoding="utf-8")

    snapshot = load_program_facts(
        "acme", programs_root=programs_root, db_root=tmp_path / "database", sor_state=state,
    )

    assert [(item.source, item.status) for item in snapshot.source_diagnostics] == [
        ("milestones.yaml", "invalid"),
    ]
    with pytest.raises(ConfigError, match="Unsupported milestones schema_version"):
        load_program_facts(
            "acme", programs_root=programs_root, db_root=tmp_path / "database",
            fact_types=("milestone.entry",), sor_state=state,
        )


@pytest.mark.parametrize(("fact_type", "builder"), (
    ("event.issue.skip", "_build_skip_issue_facts"),
    ("workstream.association", "_build_workstream_association_facts"),
))
def test_unmapped_legacy_event_builders_remain_enabled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fact_type: str, builder: str,
) -> None:
    monkeypatch.delenv("VERTEX_FACT_SOR", raising=False)
    programs_root = _programs_root(tmp_path)
    state = save_fact_sor_state(
        "acme", mode="legacy",
        family_modes={"workitem.state": "primary", "judgment": "primary", "narrative": "primary"},
        recorded_at=datetime(2020, 1, 1, tzinfo=timezone.utc), programs_root=programs_root,
    )
    observed: list[bool] = []

    def build(*args: object, **kwargs: object) -> tuple:
        observed.append(True)
        return ()

    monkeypatch.setattr(f"src.core.program_fact_store.{builder}", build)
    load_program_facts(
        "acme", programs_root=programs_root, db_root=tmp_path / "database",
        fact_types=(fact_type,), sor_state=state,
    )
    assert observed == [True]


def test_legacy_comparison_snapshot_still_reads_primary_family_source(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    monkeypatch.delenv("VERTEX_FACT_SOR", raising=False)
    programs_root = _programs_root(tmp_path)
    save_fact_sor_state(
        "acme", mode="legacy", family_modes={"workitem.state": "primary"},
        recorded_at=datetime(2020, 1, 1, tzinfo=timezone.utc), programs_root=programs_root,
    )
    actions_path = programs_root / "acme" / "journal" / "actions.jsonl"
    actions_path.parent.mkdir(parents=True)
    payload = dict(_synthetic_action_fact().payload, record_type="action", id="legacy-action")
    actions_path.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    snapshot = build_legacy_program_fact_snapshot(
        "acme", programs_root=programs_root, fact_types=("action.item",),
    )
    assert tuple(item.id for item in project_action_items(snapshot)) == ("legacy-action",)


def test_claim_entry_projection_tracks_current_open_claims_only(tmp_path: Path) -> None:
    programs_root = _programs_root(tmp_path)
    open_claim = ClaimEntry(
        id="claim-open",
        program_id="acme",
        edition_id="acme_weekly",
        issue_number=12,
        workstream_id=None,
        text="Launch gate remains blocked on partner signoff.",
        entity_refs=("WI:123",),
        claim_date=date(2026, 5, 29),
        owner_alias="alex",
        due_date=date(2026, 6, 3),
    )
    closed_claim = ClaimEntry(
        id="claim-closed",
        program_id="acme",
        edition_id="acme_weekly",
        issue_number=12,
        workstream_id="core",
        text="Mitigation plan is drafted.",
        entity_refs=(),
        claim_date=date(2026, 5, 29),
        owner_alias="operator",
        due_date=None,
    )
    append_claim_entry(open_claim, programs_root=programs_root)
    append_claim_entry(closed_claim, programs_root=programs_root)
    append_claim_status_update(
        "acme",
        ClaimStatusUpdate(
            claim_id="claim-closed",
            new_status="resolved",
            updated_at=datetime(2026, 5, 30, 9, 0, tzinfo=timezone.utc),
            updated_by="operator",
            note="Closed after mitigation review.",
        ),
        programs_root=programs_root,
    )

    snapshot = load_program_facts("acme", programs_root=programs_root)

    assert _strip_claim_meta(project_claim_entries(snapshot)) == load_open_claims("acme", programs_root=programs_root)
    assert {claim.id for claim in project_claim_entries(snapshot)} == {"claim-open"}


def test_decision_ask_projection_tracks_current_open_asks_only(tmp_path: Path) -> None:
    programs_root = _programs_root(tmp_path)
    open_ask = DecisionAsk(
        id="ask-open",
        program_id="acme",
        edition_id="acme_weekly",
        issue_number=12,
        text="Need LT decision on launch sequence.",
        entity_refs=("WI:124",),
        ask_date=date(2026, 5, 29),
        owner_alias="alex",
        expiry_date=date(2026, 6, 6),
        resurfacing_policy=ResurfacingPolicy(watch_days=3, nudge_days=6, escalate_days=9),
    )
    closed_ask = DecisionAsk(
        id="ask-closed",
        program_id="acme",
        edition_id="acme_weekly",
        issue_number=12,
        text="Need approval for mitigation option.",
        entity_refs=(),
        ask_date=date(2026, 5, 29),
        owner_alias="operator",
    )
    append_decision_ask(open_ask, programs_root=programs_root)
    append_decision_ask(closed_ask, programs_root=programs_root)
    append_claim_status_update(
        "acme",
        ClaimStatusUpdate(
            claim_id="ask-open",
            new_status="open",
            updated_at=datetime(2026, 5, 30, 9, 0, tzinfo=timezone.utc),
            updated_by="operator",
            note="Ask refreshed after LT follow-up.",
        ),
        programs_root=programs_root,
    )
    append_claim_status_update(
        "acme",
        ClaimStatusUpdate(
            claim_id="ask-closed",
            new_status="resolved",
            updated_at=datetime(2026, 5, 30, 10, 0, tzinfo=timezone.utc),
            updated_by="operator",
            note="Ask resolved.",
        ),
        programs_root=programs_root,
    )

    snapshot = load_program_facts("acme", programs_root=programs_root)

    assert _strip_decision_ask_meta(project_decision_asks(snapshot)) == load_open_decision_asks("acme", programs_root=programs_root)
    assert {ask.id for ask in project_decision_asks(snapshot)} == {"ask-open"}
    assert project_decision_asks(snapshot)[0].last_touched_at == datetime(2026, 5, 30, 9, 0, tzinfo=timezone.utc)


def test_claim_status_update_projection_tracks_raw_claim_and_ask_history(tmp_path: Path) -> None:
    programs_root = _programs_root(tmp_path)
    append_claim_entry(
        ClaimEntry(
            id="claim-1",
            program_id="acme",
            edition_id="acme_weekly",
            issue_number=12,
            workstream_id=None,
            text="Launch gate depends on partner readiness.",
            entity_refs=("WI:123",),
            claim_date=date(2026, 5, 29),
            owner_alias="alex",
            due_date=date(2026, 6, 4),
        ),
        programs_root=programs_root,
    )
    append_decision_ask(
        DecisionAsk(
            id="ask-1",
            program_id="acme",
            edition_id="acme_weekly",
            issue_number=12,
            text="Need LT decision on launch sequencing.",
            entity_refs=("WI:124",),
            ask_date=date(2026, 5, 29),
            owner_alias="alex",
        ),
        programs_root=programs_root,
    )
    append_claim_status_update(
        "acme",
        ClaimStatusUpdate(
            claim_id="claim-1",
            new_status="stale",
            updated_at=datetime(2026, 5, 30, 9, 0, tzinfo=timezone.utc),
            updated_by="alex",
            note="Need refreshed evidence.",
        ),
        programs_root=programs_root,
    )
    append_claim_status_update(
        "acme",
        ClaimStatusUpdate(
            claim_id="ask-1",
            new_status="resolved",
            updated_at=datetime(2026, 5, 30, 10, 0, tzinfo=timezone.utc),
            updated_by="operator",
            note="LT approved the mitigation.",
        ),
        programs_root=programs_root,
    )

    snapshot = load_program_facts("acme", programs_root=programs_root)

    assert project_claim_status_updates(snapshot) == load_claim_status_updates("acme", programs_root=programs_root)
    assert [update.claim_id for update in project_claim_status_updates(snapshot)] == ["claim-1", "ask-1"]


def test_claim_and_decision_ask_projections_primary_mode_follow_fact_store_status_updates(tmp_path: Path, monkeypatch) -> None:
    programs_root = _programs_root(tmp_path)
    append_claim_entry(
        ClaimEntry(
            id="claim-open",
            program_id="acme",
            edition_id="acme_weekly",
            issue_number=12,
            workstream_id=None,
            text="Open claim remains active.",
            entity_refs=("WI:125",),
            claim_date=date(2026, 5, 29),
            owner_alias="alex",
            due_date=date(2026, 6, 4),
        ),
        programs_root=programs_root,
    )
    append_claim_entry(
        ClaimEntry(
            id="claim-stale",
            program_id="acme",
            edition_id="acme_weekly",
            issue_number=12,
            workstream_id=None,
            text="Claim needs refreshed evidence.",
            entity_refs=("WI:126",),
            claim_date=date(2026, 5, 29),
            owner_alias="operator",
            due_date=date(2026, 6, 4),
        ),
        programs_root=programs_root,
    )
    append_decision_ask(
        DecisionAsk(
            id="ask-open",
            program_id="acme",
            edition_id="acme_weekly",
            issue_number=12,
            text="Need LT decision on launch sequencing.",
            entity_refs=("WI:124",),
            ask_date=date(2026, 5, 29),
            owner_alias="alex",
        ),
        programs_root=programs_root,
    )
    append_decision_ask(
        DecisionAsk(
            id="ask-resolved",
            program_id="acme",
            edition_id="acme_weekly",
            issue_number=12,
            text="Need approval for mitigation option.",
            entity_refs=(),
            ask_date=date(2026, 5, 29),
            owner_alias="operator",
        ),
        programs_root=programs_root,
    )
    append_claim_status_update(
        "acme",
        ClaimStatusUpdate(
            claim_id="claim-stale",
            new_status="stale",
            updated_at=datetime(2026, 5, 30, 9, 0, tzinfo=timezone.utc),
            updated_by="operator",
            note="Need refreshed evidence.",
        ),
        programs_root=programs_root,
    )
    append_claim_status_update(
        "acme",
        ClaimStatusUpdate(
            claim_id="ask-open",
            new_status="open",
            updated_at=datetime(2026, 5, 30, 9, 30, tzinfo=timezone.utc),
            updated_by="operator",
            note="Ask refreshed after follow-up.",
        ),
        programs_root=programs_root,
    )
    append_claim_status_update(
        "acme",
        ClaimStatusUpdate(
            claim_id="ask-resolved",
            new_status="resolved",
            updated_at=datetime(2026, 5, 30, 10, 0, tzinfo=timezone.utc),
            updated_by="operator",
            note="Ask resolved.",
        ),
        programs_root=programs_root,
    )
    monkeypatch.setenv("VERTEX_FACT_SOR", "primary")

    snapshot = load_program_facts("acme", programs_root=programs_root)

    assert {claim.id for claim in project_claim_entries(snapshot)} == {"claim-open"}
    assert {ask.id for ask in project_decision_asks(snapshot)} == {"ask-open"}
    assert project_decision_asks(snapshot)[0].last_touched_at == datetime(2026, 5, 30, 9, 30, tzinfo=timezone.utc)


def test_baseline_trust_event_projection_tracks_history_entries(tmp_path: Path) -> None:
    programs_root = _programs_root(tmp_path)
    editions_root = tmp_path / "editions"
    editions_root.mkdir(parents=True, exist_ok=True)
    (editions_root / "acme_weekly.yaml").write_text("program_id: acme\n", encoding="utf-8")
    advance_trusted_baseline(
        "acme_weekly",
        12,
        established_at=datetime(2026, 5, 29, 9, 0, tzinfo=timezone.utc),
        established_by="alex",
        editions_root=editions_root,
        programs_root=programs_root,
    )
    record_untrusted_issue(
        "acme_weekly",
        13,
        recorded_at=datetime(2026, 5, 30, 9, 0, tzinfo=timezone.utc),
        recorded_by="operator",
        reason="Issue 013 should not advance the trusted baseline.",
        editions_root=editions_root,
        programs_root=programs_root,
    )

    snapshot = load_program_facts("acme", programs_root=programs_root)
    baseline = load_trusted_baseline_for_program("acme", programs_root=programs_root)

    assert baseline is not None
    assert project_baseline_trust_events(snapshot) == baseline.history
    assert [entry.action for entry in project_baseline_trust_events(snapshot)] == ["established", "untrusted"]


def test_skip_issue_projection_tracks_archive_skip_entries(tmp_path: Path) -> None:
    programs_root = _programs_root(tmp_path)
    archive_root = tmp_path / "archive"
    edition_dir = programs_root / "acme" / "editions"
    edition_dir.mkdir(parents=True, exist_ok=True)
    (edition_dir / "acme_weekly.yaml").write_text("program_id: acme\n", encoding="utf-8")
    write_skipped_issue(
        "acme_weekly",
        7,
        "Holiday week",
        archive_root=archive_root,
        acquire_lock=False,
    )

    snapshot = load_program_facts(
        "acme",
        programs_root=programs_root,
        archive_root=archive_root,
    )

    assert len(project_skip_issues(snapshot)) == 1
    assert project_skip_issues(snapshot)[0].edition_id == "acme_weekly"
    assert project_skip_issues(snapshot)[0].issue_number == 7
    assert project_skip_issues(snapshot)[0].reason == "Holiday week"


def test_program_event_skip_issue_round_trip(tmp_path: Path) -> None:
    """Phase 6 §22 Step 7: a `ProgramEvent(fact_type="event.issue.skip")`
    written via `append_program_event` is round-trippable through the
    projection — `project_skip_issues` returns the skip entry, the
    payload (metadata) is preserved, and a legacy `skip.issue` fact
    for the same edition+issue is deduped.
    """
    from src.core.program_fact_store import ProgramEvent, append_program_event

    programs_root = _programs_root(tmp_path)
    archive_root = tmp_path / "archive"
    edition_dir = programs_root / "acme" / "editions"
    edition_dir.mkdir(parents=True, exist_ok=True)
    (edition_dir / "acme_weekly.yaml").write_text("program_id: acme\n", encoding="utf-8")
    # Write a `event.issue.skip` event (the new write path).
    append_program_event(
        "acme",
        ProgramEvent(
            fact_type="event.issue.skip",
            natural_key="skip:acme_weekly:42",
            metadata={
                "edition_id": "acme_weekly",
                "issue_number": 42,
                "generated_at": "2026-06-08T00:00:00+00:00",
                "reason": "Operator unavailable",
            },
        ),
        recorded_at=datetime(2026, 6, 8, tzinfo=timezone.utc),
        db_root=programs_root.parent,
    )
    # Also seed a legacy `skip.issue` fact for the SAME skip to
    # exercise the dedupe in `project_skip_issues`.
    write_skipped_issue(
        "acme_weekly",
        42,
        "Operator unavailable",
        archive_root=archive_root,
        acquire_lock=False,
    )

    snapshot = load_program_facts(
        "acme",
        programs_root=programs_root,
        archive_root=archive_root,
    )

    skip_entries = project_skip_issues(snapshot)
    # Exactly one entry — the dedupe kicked in.
    assert len(skip_entries) == 1, (
        f"Phase 6 §22 Step 7: expected 1 skip entry after dedupe, "
        f"got {len(skip_entries)}: {skip_entries!r}"
    )
    assert skip_entries[0].edition_id == "acme_weekly"
    assert skip_entries[0].issue_number == 42
    assert skip_entries[0].reason == "Operator unavailable"


def test_resolve_fact_sor_mode_rejects_unknown_value(monkeypatch) -> None:
    monkeypatch.setenv("VERTEX_FACT_SOR", "unexpected")

    with pytest.raises(ConfigError, match="VERTEX_FACT_SOR"):
        resolve_fact_sor_mode()


def test_resolve_fact_sor_mode_uses_persisted_program_state_when_env_is_unset(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("VERTEX_FACT_SOR", raising=False)
    programs_root = _programs_root(tmp_path)
    save_fact_sor_state(
        "acme",
        mode="primary",
        recorded_at=datetime(2026, 6, 7, 9, 0, tzinfo=timezone.utc),
        recorded_by="operator",
        programs_root=programs_root,
    )

    assert resolve_fact_sor_mode(program_id="acme", programs_root=programs_root) == "primary"


def test_lower_precedence_write_becomes_proposed_revision(tmp_path) -> None:
    store = ProgramFactStore("acme", db_root=tmp_path)
    initial_time = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    later_time = datetime(2026, 6, 2, 12, 0, tzinfo=timezone.utc)

    accepted = store.append_fact(
        ProgramFactInput(
            fact_type="risk",
            scope="workstream:deployment",
            entity_refs=("WS:deployment",),
            payload={"risk": "high"},
            precedence=FactPrecedence.ACTIVE_PM_JUDGMENT,
            source_signal_ids=("pm-judgment",),
        ),
        recorded_at=initial_time,
    )
    proposed = store.append_fact(
        ProgramFactInput(
            fact_type="risk",
            scope="workstream:deployment",
            entity_refs=("WS:deployment",),
            payload={"risk": "low"},
            precedence=FactPrecedence.RAW_TELEMETRY,
            source_signal_ids=("telemetry-1",),
        ),
        recorded_at=later_time,
    )

    current_snapshot = store.snapshot(as_of=later_time)
    proposed_revisions = store.list_proposed_revisions()

    assert accepted.action == "created"
    assert proposed.action == "proposed_revision"
    assert len(current_snapshot.facts) == 1
    assert current_snapshot.facts[0].payload["risk"] == "high"
    assert len(proposed_revisions) == 1
    assert proposed_revisions[0].payload["risk"] == "low"
    assert proposed_revisions[0].proposed_against_revision_id == accepted.revision.revision_id


def test_higher_precedence_write_supersedes_prior_revision_and_supports_as_of(tmp_path) -> None:
    store = ProgramFactStore("acme", db_root=tmp_path)
    t1 = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 6, 2, 12, 0, tzinfo=timezone.utc)

    first = store.append_fact(
        ProgramFactInput(
            fact_type="decision",
            scope="program",
            entity_refs=("PROGRAM:acme",),
            payload={"decision": "Gate remains closed"},
            precedence=FactPrecedence.VERIFIED_SYSTEM_SIGNAL,
        ),
        recorded_at=t1,
    )
    second = store.append_fact(
        ProgramFactInput(
            fact_type="decision",
            scope="program",
            entity_refs=("PROGRAM:acme",),
            payload={"decision": "Gate approved"},
            precedence=FactPrecedence.CONFIRMED_GOVERNANCE_DECISION,
        ),
        recorded_at=t2,
    )

    snapshot_before = store.snapshot(as_of=t1)
    snapshot_after = store.snapshot(as_of=t2)

    assert first.action == "created"
    assert second.action == "superseded"
    assert snapshot_before.facts[0].payload["decision"] == "Gate remains closed"
    assert snapshot_after.facts[0].payload["decision"] == "Gate approved"
    assert snapshot_before.facts[0].fact_id == snapshot_after.facts[0].fact_id


def test_snapshot_pin_detects_later_accepted_drift(tmp_path) -> None:
    store = ProgramFactStore("acme", db_root=tmp_path)
    t1 = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 6, 2, 12, 0, tzinfo=timezone.utc)

    store.append_fact(
        ProgramFactInput(
            fact_type="action",
            scope="workitem:123",
            entity_refs=("WI:123",),
            payload={"status": "open"},
        ),
        recorded_at=t1,
    )
    pin = store.pin_snapshot(
        created_at=t1,
        metadata={"edition_name": "acme_weekly", "issue_number": 78},
    )
    store.append_fact(
        ProgramFactInput(
            fact_type="action",
            scope="workitem:123",
            entity_refs=("WI:123",),
            payload={"status": "closed"},
            precedence=FactPrecedence.CONFIRMED_GOVERNANCE_DECISION,
        ),
        recorded_at=t2,
    )

    drift = store.detect_drift(pin.snapshot_id)

    assert pin.pinned_revision_count == 1
    assert len(drift) == 1
    assert drift[0].payload["status"] == "closed"


def test_load_program_facts_includes_current_state_shim_for_live_reads(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("VERTEX_FACT_SOR", "legacy")
    programs_root = _programs_root(tmp_path)
    (programs_root / "acme").mkdir(parents=True, exist_ok=True)
    (programs_root / "acme" / "program.yaml").write_text("schema_version: '1.0'\nid: acme\nname: Acme\n", encoding="utf-8")

    action = ActionItem(
        id="act-1",
        program_id="acme",
        text="Follow up on launch blocker",
        owner_alias="operator",
        due_date=date(2026, 6, 5),
        status=ActionStatus.OPEN,
        source_signal_id="signal-1",
        source_type=ActionSourceType.MANUAL,
        linked_work_item_ids=(12345,),
        linked_claim_id="claim-1",
        linked_risk_id="risk-1",
        workstream_id="ws-launch",
        created_at=datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc),
        resolved_at=None,
        resolution_note=None,
    )
    append_action("acme", action, programs_root=programs_root)

    risk = RiskEntry(
        id="risk-1",
        program_id="acme",
        title="Launch gate remains blocked",
        description="Critical dependency remains unresolved.",
        probability=RiskProbability.LIKELY,
        impact=RiskImpact.HIGH,
        category=RiskCategory.DEPENDENCY,
        owner_alias="operator",
        mitigation_plan="Escalate daily until resolved.",
        mitigation_due_date=date(2026, 6, 7),
        linked_workstream_ids=("ws-launch",),
        linked_work_item_ids=(12345,),
        linked_milestone_ids=("m1",),
        linked_claim_ids=("claim-1",),
        linked_action_ids=("act-1",),
        status=RiskStatus.OPEN,
        identified_date=date(2026, 6, 1),
        identified_in_vertex_issue=78,
        last_reviewed_date=date(2026, 6, 2),
        entity_refs=("WI:12345",),
    )
    save_risk_register("acme", (risk,), programs_root=programs_root)

    decision = DecisionEntry(
        id="decision-1",
        program_id="acme",
        title="Approve launch exception",
        context="Partner dependency remains open.",
        decision="Proceed with mitigation plan.",
        rationale="Leadership accepted the temporary risk.",
        alternatives_considered=("Delay by one week",),
        decided_by="lt",
        decision_date=date(2026, 6, 3),
        status=DecisionStatus.DECIDED,
        superseded_by=None,
        linked_claim_id="claim-1",
        linked_risk_id="risk-1",
        linked_action_ids=("act-1",),
        workstream_id="ws-launch",
        entity_refs=("WI:12345",),
        review_by=date(2026, 6, 17),
        linked_milestone_ids=("m1",),
        last_reviewed_date=date(2026, 6, 4),
    )
    save_decisions("acme", (decision,), programs_root=programs_root)

    assumption = Assumption(
        id="assumption-1",
        program_id="acme",
        text="Partner schema lands before launch cutoff.",
        validation_method="Review partner schedule",
        validation_due=date(2026, 6, 8),
        status=AssumptionStatus.UNVALIDATED,
        category="schedule",
        linked_risk_id="risk-1",
        linked_workstream_ids=("ws-launch",),
        linked_milestone_id="m1",
        owner_alias="operator",
        identified_date=date(2026, 6, 1),
        entity_refs=("WI:12345",),
        linked_milestone_ids=("m1",),
        last_reviewed_date=date(2026, 6, 5),
    )
    save_assumptions("acme", (assumption,), programs_root=programs_root)

    dependency = Dependency(
        id="dep-1",
        from_program_id="acme",
        from_workstream_id="ws-launch",
        from_item_id=12345,
        from_milestone_id=None,
        to_program_id="shared",
        to_workstream_id="ws-partner",
        to_item_id=67890,
        to_milestone_id=None,
        dependency_type=DependencyType.BLOCKS,
        risk_if_broken="Launch slips by two weeks.",
        mitigation="Escalate through partner PMs.",
        status=DependencyStatus.ACTIVE,
        owner_alias="operator",
        resolution_path="Partner milestone",
        planned_resolution_date=date(2026, 6, 10),
        schedule_status=None,
        linked_risk_ids=("risk-1",),
    )
    save_dependencies("acme", (dependency,), programs_root=programs_root)

    milestone = Milestone(
        id="m1",
        program_id="acme",
        name="Launch readiness",
        target_date=date(2026, 6, 10),
        owner_alias="operator",
        status=MilestoneStatus.ON_TRACK,
        exit_criteria=("Dry run complete",),
        linked_workstream_ids=("ws-launch",),
        linked_work_item_ids=(12345,),
        notes="Awaiting final rehearsal.",
        last_reviewed_date=date(2026, 6, 6),
    )
    save_milestones("acme", (milestone,), programs_root=programs_root)

    snapshot = load_program_facts("acme", db_root=tmp_path, programs_root=programs_root)

    assert _strip_action_meta(project_action_items(snapshot)) == load_actions("acme", programs_root=programs_root)
    assert project_assumptions(snapshot) == load_assumptions("acme", programs_root=programs_root)
    assert _strip_decision_meta(project_decision_entries(snapshot)) == load_decisions("acme", programs_root=programs_root)
    assert _strip_risk_meta(project_risk_entries(snapshot)) == load_risk_register("acme", programs_root=programs_root)
    assert project_dependencies(snapshot) == load_dependencies("acme", programs_root=programs_root)
    assert project_milestones(snapshot) == load_milestones("acme", programs_root=programs_root)


def test_decision_entry_projection_ignores_closed_fact_revisions(tmp_path: Path) -> None:
    store = ProgramFactStore("acme", db_root=tmp_path)
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    payload = {
        "id": "decision-1",
        "program_id": "acme",
        "title": "Approve launch exception",
        "context": "Partner dependency remains open.",
        "decision": "Proceed with mitigation plan.",
        "rationale": None,
        "alternatives_considered": [],
        "decided_by": "lt",
        "decision_date": "2026-06-03",
        "status": "decided",
        "superseded_by": None,
        "linked_claim_id": None,
        "linked_risk_id": None,
        "linked_action_ids": [],
        "workstream_id": None,
        "entity_refs": [],
        "review_by": None,
        "linked_milestone_ids": [],
        "last_reviewed_date": None,
    }

    store.append_fact(
        ProgramFactInput(
            fact_type="decision.entry",
            scope="program",
            entity_refs=("DECISION:decision-1",),
            payload=payload,
            natural_key="decision.entry|decision-1|DECISION:decision-1",
        ),
        recorded_at=recorded_at,
    )
    store.append_fact(
        ProgramFactInput(
            fact_type="decision.entry",
            scope="program",
            entity_refs=("DECISION:decision-1",),
            payload=payload,
            natural_key="decision.entry|decision-1|DECISION:decision-1",
            lifecycle_state=FactLifecycleState.CLOSED,
            valid_until=recorded_at,
        ),
        recorded_at=recorded_at,
    )

    snapshot = store.snapshot(as_of=recorded_at)

    assert project_decision_entries(snapshot) == ()


def test_dependency_projection_ignores_closed_fact_revisions(tmp_path: Path) -> None:
    store = ProgramFactStore("acme", db_root=tmp_path)
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    payload = {
        "id": "dep-1",
        "from_program_id": "acme",
        "from_workstream_id": "ws-launch",
        "from_item_id": 12345,
        "from_milestone_id": None,
        "to_program_id": "fabrikam",
        "to_workstream_id": "ws-buildouts",
        "to_item_id": 67890,
        "to_milestone_id": None,
        "dependency_type": "blocks",
        "risk_if_broken": "Launch slips.",
        "mitigation": "Escalate through partner PMs.",
        "status": "active",
        "owner_alias": "operator",
        "resolution_path": "Weekly sync",
        "planned_resolution_date": "2026-06-10",
        "schedule_status": "at_risk",
        "linked_risk_ids": ["risk-1"],
    }

    store.append_fact(
        ProgramFactInput(
            fact_type="dependency.link",
            scope="program",
            entity_refs=("DEPENDENCY:dep-1",),
            payload=payload,
            natural_key=build_natural_key("dependency.link", entity_refs=("DEPENDENCY:dep-1",), scope="program"),
        ),
        recorded_at=recorded_at,
    )
    store.append_fact(
        ProgramFactInput(
            fact_type="dependency.link",
            scope="program",
            entity_refs=("DEPENDENCY:dep-1",),
            payload=payload,
            natural_key=build_natural_key("dependency.link", entity_refs=("DEPENDENCY:dep-1",), scope="program"),
            lifecycle_state=FactLifecycleState.CLOSED,
            valid_until=recorded_at,
        ),
        recorded_at=recorded_at,
    )

    snapshot = store.snapshot(as_of=recorded_at)

    assert project_dependencies(snapshot) == ()


def test_snapshot_valid_at_defaults_to_as_of_unchanged_behavior(tmp_path: Path) -> None:
    """GAP-36d: not passing valid_at must be byte-for-byte the prior
    single-axis behavior -- a fact whose valid_from is after as_of stays
    invisible, exactly as before this change."""
    store = ProgramFactStore("acme", db_root=tmp_path)
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    future_valid_from = datetime(2026, 7, 1, tzinfo=timezone.utc)
    payload = {
        "id": "m-future",
        "program_id": "acme",
        "name": "Future-valid milestone",
        "target_date": "2026-07-10",
        "owner_alias": "operator",
        "status": "on_track",
        "exit_criteria": [],
        "linked_workstream_ids": [],
        "linked_work_item_ids": [],
        "notes": None,
        "last_reviewed_date": None,
    }
    store.append_fact(
        ProgramFactInput(
            fact_type="milestone.entry",
            scope="program",
            entity_refs=("MILESTONE:m-future",),
            payload=payload,
            natural_key=build_natural_key("milestone.entry", entity_refs=("MILESTONE:m-future",), scope="program"),
            valid_from=future_valid_from,
        ),
        recorded_at=recorded_at,
    )

    snapshot = store.snapshot(as_of=recorded_at)

    assert snapshot.valid_at == recorded_at
    assert project_milestones(snapshot) == ()


def test_snapshot_valid_at_independently_controls_the_valid_time_axis(tmp_path: Path) -> None:
    """GAP-36d's actual point: transaction time (as_of) and valid time
    (valid_at) can now diverge. A fact recorded on 2026-06-01 describing a
    state that only becomes valid on 2026-07-01 is invisible when asked
    "what do we know, as of 2026-06-01, about the world as of 2026-06-01"
    but visible when asked "what did we know, as of 2026-06-01, about the
    world as of 2026-07-15" -- a genuine second, independent axis, not the
    same recorded_at value reused twice."""
    store = ProgramFactStore("acme", db_root=tmp_path)
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    future_valid_from = datetime(2026, 7, 1, tzinfo=timezone.utc)
    payload = {
        "id": "m-future",
        "program_id": "acme",
        "name": "Future-valid milestone",
        "target_date": "2026-07-10",
        "owner_alias": "operator",
        "status": "on_track",
        "exit_criteria": [],
        "linked_workstream_ids": [],
        "linked_work_item_ids": [],
        "notes": None,
        "last_reviewed_date": None,
    }
    store.append_fact(
        ProgramFactInput(
            fact_type="milestone.entry",
            scope="program",
            entity_refs=("MILESTONE:m-future",),
            payload=payload,
            natural_key=build_natural_key("milestone.entry", entity_refs=("MILESTONE:m-future",), scope="program"),
            valid_from=future_valid_from,
        ),
        recorded_at=recorded_at,
    )

    same_axis_snapshot = store.snapshot(as_of=recorded_at)
    diverged_snapshot = store.snapshot(as_of=recorded_at, valid_at=datetime(2026, 7, 15, tzinfo=timezone.utc))

    assert project_milestones(same_axis_snapshot) == ()
    assert len(project_milestones(diverged_snapshot)) == 1
    assert diverged_snapshot.as_of == recorded_at  # transaction time unchanged
    assert diverged_snapshot.valid_at == datetime(2026, 7, 15, tzinfo=timezone.utc)


def test_load_program_facts_threads_valid_at_through(tmp_path: Path) -> None:
    store = ProgramFactStore("acme", db_root=tmp_path)
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    future_valid_from = datetime(2026, 7, 1, tzinfo=timezone.utc)
    payload = {
        "id": "m-future2",
        "program_id": "acme",
        "name": "Future-valid milestone 2",
        "target_date": "2026-07-10",
        "owner_alias": "operator",
        "status": "on_track",
        "exit_criteria": [],
        "linked_workstream_ids": [],
        "linked_work_item_ids": [],
        "notes": None,
        "last_reviewed_date": None,
    }
    store.append_fact(
        ProgramFactInput(
            fact_type="milestone.entry",
            scope="program",
            entity_refs=("MILESTONE:m-future2",),
            payload=payload,
            natural_key=build_natural_key("milestone.entry", entity_refs=("MILESTONE:m-future2",), scope="program"),
            valid_from=future_valid_from,
        ),
        recorded_at=recorded_at,
    )

    snapshot = load_program_facts(
        "acme", as_of=recorded_at, valid_at=datetime(2026, 7, 15, tzinfo=timezone.utc), db_root=tmp_path,
    )

    assert len(project_milestones(snapshot)) == 1


def test_milestone_projection_ignores_closed_fact_revisions(tmp_path: Path) -> None:
    store = ProgramFactStore("acme", db_root=tmp_path)
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    payload = {
        "id": "m1",
        "program_id": "acme",
        "name": "Launch readiness",
        "target_date": "2026-06-10",
        "owner_alias": "operator",
        "status": "on_track",
        "exit_criteria": ["Dry run complete"],
        "linked_workstream_ids": ["ws-launch"],
        "linked_work_item_ids": [12345],
        "notes": "Awaiting final rehearsal.",
        "last_reviewed_date": "2026-06-06",
    }

    store.append_fact(
        ProgramFactInput(
            fact_type="milestone.entry",
            scope="program",
            entity_refs=("MILESTONE:m1",),
            payload=payload,
            natural_key=build_natural_key("milestone.entry", entity_refs=("MILESTONE:m1",), scope="program"),
        ),
        recorded_at=recorded_at,
    )
    store.append_fact(
        ProgramFactInput(
            fact_type="milestone.entry",
            scope="program",
            entity_refs=("MILESTONE:m1",),
            payload=payload,
            natural_key=build_natural_key("milestone.entry", entity_refs=("MILESTONE:m1",), scope="program"),
            lifecycle_state=FactLifecycleState.CLOSED,
            valid_until=recorded_at,
        ),
        recorded_at=recorded_at,
    )

    snapshot = store.snapshot(as_of=recorded_at)

    assert project_milestones(snapshot) == ()


def test_risk_projection_ignores_closed_fact_revisions(tmp_path: Path) -> None:
    store = ProgramFactStore("acme", db_root=tmp_path)
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    payload = {
        "id": "risk-1",
        "program_id": "acme",
        "title": "Launch gate remains blocked",
        "description": "Critical dependency remains unresolved.",
        "probability": "likely",
        "impact": "high",
        "category": "dependency",
        "owner_alias": "operator",
        "mitigation_plan": "Escalate daily until resolved.",
        "mitigation_due_date": "2026-06-07",
        "linked_workstream_ids": ["ws-launch"],
        "linked_work_item_ids": [12345],
        "linked_milestone_ids": ["m1"],
        "linked_claim_ids": ["claim-1"],
        "linked_action_ids": ["act-1"],
        "status": "open",
        "identified_date": "2026-06-01",
        "identified_in_vertex_issue": 78,
        "last_reviewed_date": "2026-06-02",
        "entity_refs": ["WI:12345"],
        "source_signal_ids": [],
    }

    store.append_fact(
        ProgramFactInput(
            fact_type="risk.entry",
            scope="program",
            entity_refs=("RISK:risk-1",),
            payload=payload,
            natural_key=build_natural_key("risk.entry", entity_refs=("RISK:risk-1",), scope="program"),
        ),
        recorded_at=recorded_at,
    )
    store.append_fact(
        ProgramFactInput(
            fact_type="risk.entry",
            scope="program",
            entity_refs=("RISK:risk-1",),
            payload=payload,
            natural_key=build_natural_key("risk.entry", entity_refs=("RISK:risk-1",), scope="program"),
            lifecycle_state=FactLifecycleState.CLOSED,
            valid_until=recorded_at,
        ),
        recorded_at=recorded_at,
    )

    snapshot = store.snapshot(as_of=recorded_at)

    assert project_risk_entries(snapshot) == ()


def test_workstream_projection_ignores_closed_fact_revisions(tmp_path: Path) -> None:
    store = ProgramFactStore("acme", db_root=tmp_path)
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    payload = {
        "id": "ws-launch",
        "name": "Launch",
        "owner_person_id": "person:operator",
        "status": "active",
        "aliases": ["launch"],
        "area_paths": ["One\\Acme\\Launch"],
        "ado_team": "Platform",
        "ado_pipeline_ids": ["42"],
        "ado_repository_ids": ["vertex"],
        "pm_owner": "operator",
        "eng_owner": "eng",
        "accountable_owner": "priya",
        "accountable_email": "priya@example.com",
        "responsible_owners": ["alex", "sam"],
        "consulted_owners": ["lee"],
        "informed_owners": ["jamie"],
        "dri_email": "operator@example.com",
        "alternate_owner": "backup@example.com",
        "always_notify": ["maintainer"],
        "description": "Launch workstream",
        "why_it_matters": "Needed for exit",
        "history_summary": "Was blocked last month",
        "leadership_sensitivity": "high",
        "current_blocker": "Waiting on partner",
        "ado_saved_query_ids": ["query-1"],
        "last_reviewed_date": "2025-01-05",
        "signal_sources": None,
    }

    store.append_fact(
        ProgramFactInput(
            fact_type="workstream.entry",
            scope="program",
            entity_refs=("WS:ws-launch",),
            payload=payload,
            natural_key=build_natural_key("workstream.entry", entity_refs=("WS:ws-launch",), scope="program"),
        ),
        recorded_at=recorded_at,
    )
    store.append_fact(
        ProgramFactInput(
            fact_type="workstream.entry",
            scope="program",
            entity_refs=("WS:ws-launch",),
            payload=payload,
            natural_key=build_natural_key("workstream.entry", entity_refs=("WS:ws-launch",), scope="program"),
            lifecycle_state=FactLifecycleState.CLOSED,
            valid_until=recorded_at,
        ),
        recorded_at=recorded_at,
    )

    snapshot = store.snapshot(as_of=recorded_at)

    assert project_workstreams(snapshot) == ()


def test_load_program_facts_derives_db_root_from_programs_root(monkeypatch, tmp_path: Path) -> None:
    programs_root = _programs_root(tmp_path)
    sentinel = object()
    captured: list[Path | None] = []

    class _FakeStore:
        def __init__(self, program_id: str, *, home_root=None, db_root=None) -> None:
            assert program_id == "acme"
            captured.append(db_root)

        def snapshot(self, *, as_of=None, valid_at=None):
            assert as_of is not None
            return sentinel

    monkeypatch.setattr("src.core.program_fact_store.ProgramFactStore", _FakeStore)

    snapshot = load_program_facts(
        "acme",
        as_of=datetime(2026, 6, 1, tzinfo=timezone.utc),
        programs_root=programs_root,
    )

    assert snapshot is sentinel
    assert captured == [tmp_path / "vertex-db"]


def test_persist_program_fact_snapshot_writes_current_state_facts_to_store(tmp_path: Path) -> None:
    program_id = "acme"
    programs_root = _programs_root(tmp_path)
    program_dir = programs_root / program_id
    program_dir.mkdir(parents=True, exist_ok=True)

    append_action(
        program_id,
        ActionItem(
            id="action-1",
            program_id=program_id,
            text="Follow up",
            owner_alias="alex",
            due_date=date(2026, 5, 20),
            status=ActionStatus.OPEN,
            source_signal_id="signal-1",
            source_type=ActionSourceType.MANUAL,
            linked_work_item_ids=(),
            linked_claim_id=None,
            linked_risk_id="risk-1",
            workstream_id=None,
            created_at=datetime(2026, 5, 1, 9, 0, tzinfo=timezone.utc),
            resolved_at=None,
            resolution_note=None,
        ),
        programs_root=programs_root,
    )
    save_risk_register(
        program_id,
        (
            RiskEntry(
                id="risk-1",
                program_id=program_id,
                title="Supplier delay",
                description="Vendor milestone is late.",
                probability=RiskProbability.POSSIBLE,
                impact=RiskImpact.HIGH,
                category=RiskCategory.DEPENDENCY,
                owner_alias="alex",
                mitigation_plan="Follow up daily",
                mitigation_due_date=date(2026, 5, 20),
                linked_workstream_ids=(),
                linked_work_item_ids=(),
                linked_milestone_ids=(),
                linked_claim_ids=(),
                linked_action_ids=("action-1",),
                status=RiskStatus.OPEN,
                identified_date=date(2026, 5, 1),
                identified_in_vertex_issue=None,
                last_reviewed_date=date(2026, 5, 2),
                entity_refs=(),
            ),
        ),
        programs_root=programs_root,
    )
    save_dependencies(
        program_id,
        (
            Dependency(
                id="dep-1",
                from_program_id=program_id,
                from_workstream_id="ws-launch",
                from_item_id=12345,
                from_milestone_id=None,
                to_program_id="partner",
                to_workstream_id="ws-ship",
                to_item_id=67890,
                to_milestone_id=None,
                dependency_type=DependencyType.BLOCKS,
                risk_if_broken="Launch slips",
                mitigation="Confirm partner readiness",
                status=DependencyStatus.ACTIVE,
                owner_alias="alex",
                resolution_path="Weekly sync",
                planned_resolution_date=date(2026, 5, 21),
                schedule_status=None,
                linked_risk_ids=("risk-1",),
            ),
        ),
        programs_root=programs_root,
    )
    recorded_at = datetime(2026, 5, 10, 8, 0, tzinfo=timezone.utc)
    current_snapshot = load_program_facts(
        program_id,
        fact_types=("action.item", "risk.entry", "dependency.link"),
        programs_root=programs_root,
        db_root=tmp_path / "vertex-db",
    )

    write_results = persist_program_fact_snapshot(
        current_snapshot,
        recorded_at=recorded_at,
        db_root=tmp_path / "vertex-db",
    )

    assert len(write_results) == 3
    assert {result.revision.fact_type: result.action for result in write_results} == {
        "action.item": "noop",
        "dependency.link": "noop",
        "risk.entry": "noop",
    }

    historical_snapshot = load_program_facts(
        program_id,
        fact_types=("action.item", "risk.entry", "dependency.link"),
        as_of=recorded_at,
        db_root=tmp_path / "vertex-db",
    )

    assert [action.id for action in project_action_items(historical_snapshot)] == ["action-1"]
    assert project_risk_entries(historical_snapshot) == ()
    assert project_dependencies(historical_snapshot) == ()


def test_persist_program_fact_snapshot_preserves_gather_visibility(tmp_path: Path) -> None:
    from src.core.gather_run_manifest import (
        GatherRunManifest,
        GatherRunStatus,
        RequiredScopeStatus,
        commit_staging_run,
        create_staging_manifest,
    )

    programs_root = tmp_path / "programs"
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    committed = GatherRunManifest(
        "gather-committed", GatherRunStatus.RUNNING, "acme", "interactive",
        "test", 1, recorded_at, recorded_at, RequiredScopeStatus.FULL,
    )
    create_staging_manifest(committed, programs_root=programs_root)
    commit_staging_run(committed, finished_at=recorded_at, programs_root=programs_root)

    source = ProgramFactStore("acme", db_root=tmp_path / "source")
    for ref, run_id in (
        ("WI:committed", committed.run_id),
        ("WI:uncommitted", "gather-uncommitted"),
        ("WI:legacy", None),
    ):
        source.append_fact(
            ProgramFactInput(
                fact_type="action.item", entity_refs=(ref,),
                payload={"id": ref}, gather_run_id=run_id,
            ),
            recorded_at=recorded_at,
        )
    snapshot = source.snapshot(as_of=recorded_at)
    destination = tmp_path / "destination"

    first_write = persist_program_fact_snapshot(snapshot, recorded_at=recorded_at, db_root=destination)
    repeated = persist_program_fact_snapshot(snapshot, recorded_at=recorded_at, db_root=destination)
    assert all(result.action == "created" for result in first_write)
    assert all(result.action == "noop" for result in repeated)
    assert {result.revision.entity_refs[0]: result.revision.gather_run_id for result in first_write} == {
        "WI:committed": committed.run_id,
        "WI:uncommitted": "gather-uncommitted",
        "WI:legacy": None,
    }

    visible = load_program_facts(
        "acme", as_of=recorded_at, db_root=destination, programs_root=programs_root,
        require_committed_gather_run=True,
    )
    assert {fact.entity_refs[0] for fact in visible.facts} == {"WI:committed", "WI:legacy"}


def test_persist_program_fact_snapshot_preserves_human_historical_disposition(
    tmp_path: Path,
) -> None:
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    source = ProgramFactStore("acme", db_root=tmp_path / "source")
    source.append_fact(
        ProgramFactInput(
            fact_type="action.item",
            entity_refs=("ACTION:historical",),
            payload={"id": "historical", "status": "open"},
            gather_run_id="gather-current-source",
        ),
        recorded_at=recorded_at,
    )
    destination = ProgramFactStore("acme", db_root=tmp_path / "destination")
    destination.append_fact(
        ProgramFactInput(
            fact_type="action.item",
            entity_refs=("ACTION:historical",),
            payload={"id": "historical", "status": "open"},
            lifecycle_state=FactLifecycleState.CLOSED,
            valid_until=recorded_at + timedelta(seconds=1),
            projection_history=(
                {
                    "disposition": "historical_unvalidated",
                    "recorded_at": recorded_at.isoformat(),
                },
            ),
            created_by="operator.human_evidence",
            accepted_by="operator:synthetic-reviewer",
            gather_run_id="gather-human-disposition",
        ),
        recorded_at=recorded_at,
    )

    write_results = persist_program_fact_snapshot(
        source.snapshot(as_of=recorded_at),
        recorded_at=recorded_at + timedelta(seconds=1),
        db_root=tmp_path / "destination",
    )

    assert write_results == ()
    revision = destination.snapshot(
        as_of=recorded_at + timedelta(seconds=2),
        valid_at=recorded_at,
    ).facts[0]
    assert revision.lifecycle_state == FactLifecycleState.CLOSED
    assert revision.gather_run_id == "gather-human-disposition"


def test_append_fact_restamps_same_payload_with_committed_gather_id(
    tmp_path: Path,
) -> None:
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    store = ProgramFactStore("acme", db_root=tmp_path)
    store.append_fact(
        ProgramFactInput(
            fact_type="action.item",
            entity_refs=("ACTION:unlineaged",),
            payload={"id": "unlineaged"},
        ),
        recorded_at=recorded_at,
    )

    result = store.append_fact(
        ProgramFactInput(
            fact_type="action.item",
            entity_refs=("ACTION:unlineaged",),
            payload={"id": "unlineaged"},
            gather_run_id="gather-committed",
        ),
        recorded_at=recorded_at + timedelta(seconds=1),
        committed_gather_run_ids=frozenset({"gather-committed"}),
    )

    assert result.action == "superseded"
    assert result.revision.gather_run_id == "gather-committed"


def test_append_fact_supersedes_when_only_lineage_is_strengthened(
    tmp_path: Path,
) -> None:
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    store = ProgramFactStore("acme", db_root=tmp_path)
    fact = ProgramFactInput(
        fact_type="decision.entry",
        entity_refs=("DECISION:d-1",),
        payload={"id": "d-1", "decision": "keep"},
    )
    first = store.append_fact(fact, recorded_at=recorded_at)
    unchanged = store.append_fact(fact, recorded_at=recorded_at + timedelta(seconds=1))

    strengthened = replace(
        fact,
        source_document_key="source-key",
        source_hash="source-hash",
        evidence_ref="private://decision-register#d-1",
    )
    result = store.append_fact(
        strengthened,
        recorded_at=recorded_at + timedelta(seconds=2),
    )

    assert first.action == "created"
    assert unchanged.action == "noop"
    assert result.action == "superseded"
    assert result.revision.source_document_key == "source-key"
    assert result.revision.payload == fact.payload


@pytest.mark.parametrize(
    ("existing_precedence", "expected_action"),
    (
        (FactPrecedence.VERIFIED_SYSTEM_SIGNAL, "superseded"),
        (FactPrecedence.ACTIVE_PM_JUDGMENT, "proposed_revision"),
    ),
)
def test_persist_program_fact_snapshot_preserves_gather_id_on_revisions(
    tmp_path: Path, existing_precedence: FactPrecedence, expected_action: str,
) -> None:
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    source = ProgramFactStore("acme", db_root=tmp_path / "source")
    source.append_fact(
        ProgramFactInput(
            fact_type="action.item", entity_refs=("WI:1",),
            payload={"title": "New"}, gather_run_id="gather-new",
        ),
        recorded_at=recorded_at,
    )
    destination = tmp_path / "destination"
    ProgramFactStore("acme", db_root=destination).append_fact(
        ProgramFactInput(
            fact_type="action.item", entity_refs=("WI:1",), payload={"title": "Old"},
            precedence=existing_precedence, gather_run_id="gather-old",
        ),
        recorded_at=recorded_at,
    )

    (result,) = persist_program_fact_snapshot(
        source.snapshot(as_of=recorded_at),
        recorded_at=recorded_at + timedelta(seconds=1), db_root=destination,
    )

    assert result.action == expected_action
    assert result.revision.gather_run_id == "gather-new"


def test_load_program_facts_fact_type_filter_limits_live_shims(monkeypatch, tmp_path: Path) -> None:
    programs_root = _programs_root(tmp_path)
    (programs_root / "acme").mkdir(parents=True, exist_ok=True)
    (programs_root / "acme" / "program.yaml").write_text("schema_version: '1.0'\nid: acme\nname: Acme\n", encoding="utf-8")
    risk = RiskEntry(
        id="risk-1",
        program_id="acme",
        title="Launch gate remains blocked",
        description="Critical dependency remains unresolved.",
        probability=RiskProbability.LIKELY,
        impact=RiskImpact.HIGH,
        category=RiskCategory.DEPENDENCY,
        owner_alias="operator",
        mitigation_plan="Escalate daily until resolved.",
        mitigation_due_date=date(2026, 6, 7),
        linked_workstream_ids=("ws-launch",),
        linked_work_item_ids=(12345,),
        linked_milestone_ids=("m1",),
        linked_claim_ids=("claim-1",),
        linked_action_ids=("act-1",),
        status=RiskStatus.OPEN,
        identified_date=date(2026, 6, 1),
        identified_in_vertex_issue=78,
        last_reviewed_date=date(2026, 6, 2),
        entity_refs=("WI:12345",),
    )
    save_risk_register("acme", (risk,), programs_root=programs_root)

    def _boom(*args, **kwargs):
        raise AssertionError("action shim should not load")

    monkeypatch.setattr("src.core.action_tracker.load_actions", _boom)

    snapshot = load_program_facts("acme", db_root=tmp_path, programs_root=programs_root, fact_types=("risk.entry",))

    assert _strip_risk_meta(project_risk_entries(snapshot)) == (risk,)
    assert project_action_items(snapshot) == ()


def test_load_program_facts_fact_type_filter_limits_assumption_shims(monkeypatch, tmp_path: Path) -> None:
    programs_root = _programs_root(tmp_path)
    (programs_root / "acme").mkdir(parents=True, exist_ok=True)
    (programs_root / "acme" / "program.yaml").write_text("schema_version: '1.0'\nid: acme\nname: Acme\n", encoding="utf-8")
    assumption = Assumption(
        id="assumption-1",
        program_id="acme",
        text="Partner schema lands before launch cutoff.",
        validation_method=None,
        validation_due=date(2026, 6, 8),
        status=AssumptionStatus.UNVALIDATED,
        linked_risk_id=None,
        linked_milestone_id=None,
        owner_alias="operator",
        identified_date=date(2026, 6, 1),
        entity_refs=("WI:12345",),
    )
    save_assumptions("acme", (assumption,), programs_root=programs_root)

    def _boom(*args, **kwargs):
        raise AssertionError("action shim should not load")

    monkeypatch.setattr("src.core.action_tracker.load_actions", _boom)

    snapshot = load_program_facts(
        "acme",
        db_root=tmp_path,
        programs_root=programs_root,
        fact_types=("assumption.entry",),
    )

    assert project_assumptions(snapshot) == (assumption,)
    assert project_action_items(snapshot) == ()


def test_load_program_facts_fact_type_filter_projects_milestone_shims(monkeypatch, tmp_path: Path) -> None:
    programs_root = _programs_root(tmp_path)
    (programs_root / "acme").mkdir(parents=True, exist_ok=True)
    (programs_root / "acme" / "program.yaml").write_text("schema_version: '1.0'\nid: acme\nname: Acme\n", encoding="utf-8")
    milestone = Milestone(
        id="m1",
        program_id="acme",
        name="Launch readiness",
        target_date=date(2026, 6, 10),
        owner_alias="operator",
        status=MilestoneStatus.AT_RISK,
        exit_criteria=("Dry run complete", "Sign-off received"),
        linked_workstream_ids=("ws-launch",),
        linked_work_item_ids=(12345,),
        notes="Waiting on partner sign-off.",
    )
    save_milestones("acme", (milestone,), programs_root=programs_root)

    def _boom(*args, **kwargs):
        raise AssertionError("action shim should not load")

    monkeypatch.setattr("src.core.action_tracker.load_actions", _boom)

    snapshot = load_program_facts(
        "acme",
        db_root=tmp_path,
        programs_root=programs_root,
        fact_types=("milestone.entry",),
    )

    assert project_milestones(snapshot) == load_milestones("acme", programs_root=programs_root)
    assert project_action_items(snapshot) == ()


def test_load_program_facts_reports_malformed_milestones_without_dropping_other_facts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    programs_root = _programs_root(tmp_path)
    program_dir = programs_root / "acme"
    program_dir.mkdir(parents=True, exist_ok=True)
    (program_dir / "milestones.yaml").write_text(
        "schema_version: '2.0'\nmilestones: []\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("VERTEX_FACT_SOR", "legacy")
    unrelated = ProgramFactStore("acme", db_root=tmp_path / "database")
    unrelated.append_fact(
        ProgramFactInput("test.fact", ("test:1",), {"value": "retained"}),
        recorded_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )

    snapshot = load_program_facts(
        "acme",
        db_root=tmp_path / "database",
        programs_root=programs_root,
    )

    assert any(fact.fact_type == "test.fact" for fact in snapshot.facts)
    assert len(snapshot.source_diagnostics) == 1
    diagnostic = snapshot.source_diagnostics[0]
    assert diagnostic.source == "milestones.yaml"
    assert diagnostic.status == "invalid"
    assert "milestones.yaml" in diagnostic.message
    assert diagnostic.next_action
    with pytest.raises(ConfigError, match="Unsupported milestones schema_version"):
        load_program_facts(
            "acme",
            db_root=tmp_path / "database",
            programs_root=programs_root,
            fact_types=("milestone.entry",),
        )

    monkeypatch.setenv("VERTEX_DB_PATH", str(tmp_path / "database"))
    from src.core.program_reality import ProgramReality

    reality = ProgramReality.load(
        "acme",
        programs_root=programs_root,
        archive_root=tmp_path / "archive",
        require_committed_gather_run=False,
    )
    milestone_freshness = next(item for item in reality.freshness() if item.domain == "milestones")
    assert milestone_freshness.status == "invalid"
    assert milestone_freshness.diagnostic == diagnostic.message
    assert milestone_freshness.next_action == diagnostic.next_action
    assert reality.to_dict()["source_diagnostics"] == [
        {
            "source": diagnostic.source,
            "status": diagnostic.status,
            "message": diagnostic.message,
            "next_action": diagnostic.next_action,
        }
    ]


def test_load_program_facts_allows_absent_milestones_in_full_load(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    programs_root = _programs_root(tmp_path)
    monkeypatch.setenv("VERTEX_FACT_SOR", "legacy")

    snapshot = load_program_facts(
        "acme",
        db_root=tmp_path / "database",
        programs_root=programs_root,
    )

    assert project_milestones(snapshot) == ()
    assert snapshot.source_diagnostics == ()


def test_load_program_facts_reports_unavailable_milestones_without_blocking(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    programs_root = _programs_root(tmp_path)
    monkeypatch.setenv("VERTEX_FACT_SOR", "legacy")

    def _unavailable(*args, **kwargs):
        raise OSError("synthetic read denial")

    monkeypatch.setattr("src.core.program_fact_store.load_milestones", _unavailable)

    snapshot = load_program_facts(
        "acme",
        db_root=tmp_path / "database",
        programs_root=programs_root,
    )

    assert snapshot.source_diagnostics[0].source == "milestones.yaml"
    assert snapshot.source_diagnostics[0].status == "unavailable"
    assert "synthetic" not in snapshot.source_diagnostics[0].message


def test_load_program_facts_fact_type_filter_projects_workstream_shims(monkeypatch, tmp_path: Path) -> None:
    programs_root = _programs_root(tmp_path)
    program_dir = programs_root / "acme"
    program_dir.mkdir(parents=True, exist_ok=True)
    (program_dir / "program.yaml").write_text("schema_version: '1.0'\nid: acme\nname: Acme\n", encoding="utf-8")
    (program_dir / "workstreams.yaml").write_text(
        "\n".join(
            [
                "schema_version: '2.0'",
                "workstreams:",
                "- id: ws-launch",
                "  name: Launch",
                "  aliases: [launch]",
                "  area_paths: ['One\\Acme\\Launch']",
                "  ado_team: Platform",
                "  ado_pipeline_ids: ['42']",
                "  ado_repository_ids: ['vertex']",
                "  pm_owner: operator",
                "  eng_owner: eng",
                "  raci:",
                "    accountable: priya",
                "    accountable_email: priya@example.com",
                "    responsible: ['alex', 'sam']",
                "    consulted: ['lee']",
                "    informed: ['jamie']",
                "  dri_email: operator@example.com",
                "  alternate_owner: backup@example.com",
                "  always_notify: ['maintainer']",
                "  last_reviewed_date: 2025-01-05",
                "  description: Launch workstream",
                "  why_it_matters: Needed for exit",
                "  history_summary: Was blocked last month",
                "  leadership_sensitivity: high",
                "  current_blocker: Waiting on partner",
                "  ado_saved_query_ids: ['query-1']",
                "  signal_sources:",
                "    teams_meeting_series:",
                "    - display_name: Launch sync",
                "      series_id: series-1",
                "      include_transcripts: true",
                "      work_item_ids: [101, 102]",
                "    teams_chats:",
                "    - display_name: Launch chat",
                "      thread_id: thread-1",
                "      work_item_ids: [201]",
                "    email_subject_filters: ['Launch']",
                "    workiq_keywords: ['launch readiness']",
                "    kusto_query_ids: ['kusto-1']",
                "    ado_coverage:",
                "      min_ado_count: 4",
                "      required_work_item_types: ['Feature']",
                "      suppress_coverage_alert: true",
                "    workiq_exclude_keywords: ['noise']",
                "    email_threads:",
                "    - display_name: Launch thread",
                "      thread_id: email-1",
                "      work_item_ids: [301, 302]",
                "    dependency_ado_queries:",
                "    - label: Partner blockers",
                "      resolution_path: Escalation",
                "      area_path: One\\Partner",
                "      work_item_ids: [101, 102]",
            ]
        ),
        encoding="utf-8",
    )

    expected = Workstream(
        id="ws-launch",
        name="Launch",
        aliases=("launch",),
        area_paths=("One\\Acme\\Launch",),
        ado_team="Platform",
        ado_pipeline_ids=("42",),
        ado_repository_ids=("vertex",),
        pm_owner="operator",
        eng_owner="eng",
        accountable_owner="priya",
        accountable_email="priya@example.com",
        responsible_owners=("alex", "sam"),
        consulted_owners=("lee",),
        informed_owners=("jamie",),
        dri_email="operator@example.com",
        alternate_owner="backup@example.com",
        always_notify=("maintainer",),
        last_reviewed_date=date(2025, 1, 5),
        description="Launch workstream",
        why_it_matters="Needed for exit",
        history_summary="Was blocked last month",
        leadership_sensitivity="high",
        current_blocker="Waiting on partner",
        ado_saved_query_ids=("query-1",),
        signal_sources=WorkstreamSignalSources(
            teams_meeting_series=(TeamsMeetingSeries("Launch sync", "series-1", True, (101, 102)),),
            teams_chats=(TeamsChat("Launch chat", "thread-1", (201,)),),
            email_subject_filters=("Launch",),
            workiq_keywords=("launch readiness",),
            kusto_query_ids=("kusto-1",),
            ado_coverage=ADOCoverageRequirement(
                min_ado_count=4,
                required_work_item_types=("Feature",),
                suppress_coverage_alert=True,
            ),
            workiq_exclude_keywords=("noise",),
            email_threads=(EmailThreadSource("Launch thread", "email-1", (301, 302)),),
            dependency_ado_queries=(
                DependencyADOQuery(
                    label="Partner blockers",
                    resolution_path="Escalation",
                    area_path="One\\Partner",
                    work_item_ids=(101, 102),
                ),
            ),
        ),
        owner_person_id=None,
        status="active",
    )

    def _boom(*args, **kwargs):
        raise AssertionError("action shim should not load")

    monkeypatch.setattr("src.core.action_tracker.load_actions", _boom)

    snapshot = load_program_facts(
        "acme",
        db_root=tmp_path,
        programs_root=programs_root,
        fact_types=("workstream.entry",),
    )

    assert project_workstreams(snapshot) == (expected,)
    assert project_action_items(snapshot) == ()


def test_save_workstreams_document_populates_current_fact_projection(tmp_path: Path) -> None:
    programs_root = _programs_root(tmp_path)
    (programs_root / "acme").mkdir(parents=True, exist_ok=True)

    save_workstreams_document(
        "acme",
        {
            "schema_version": "2.0",
            "workstreams": [
                {
                    "id": "ws-launch",
                    "name": "Launch",
                    "owner_person_id": "person:operator",
                    "status": "blocked",
                    "signal_sources": {
                        "teams_chats": [{"display_name": "Launch chat", "thread_id": "thread-1"}],
                    },
                }
            ],
        },
        programs_root=programs_root,
    )

    snapshot = load_program_facts(
        "acme",
        as_of=datetime.now(timezone.utc),
        db_root=tmp_path / "vertex-db",
        programs_root=programs_root,
        fact_types=("workstream.entry",),
    )

    assert len(project_workstreams(snapshot)) == 1
    assert project_workstreams(snapshot)[0].id == "ws-launch"
    assert project_workstreams(snapshot)[0].owner_person_id == "person:operator"
    assert project_workstreams(snapshot)[0].status == "blocked"
    assert project_workstreams(snapshot)[0].signal_sources is not None
    assert project_workstreams(snapshot)[0].signal_sources.teams_chats[0].thread_id == "thread-1"


def test_save_workstreams_document_honors_configured_db_root(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    programs_root = _programs_root(tmp_path)
    configured_db_root = tmp_path / "vertex-db"
    (programs_root / "acme").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("VERTEX_DB_PATH", str(configured_db_root))

    save_workstreams_document(
        "acme",
        {
            "schema_version": "2.0",
            "workstreams": [
                {
                    "id": "ws-launch",
                    "name": "Launch",
                    "signal_sources": {
                        "teams_meeting_series": [
                            {
                                "display_name": "Launch forum",
                                "series_id": "series-launch",
                            }
                        ]
                    },
                }
            ],
        },
        programs_root=programs_root,
    )

    snapshot = load_program_facts(
        "acme",
        as_of=datetime.now(timezone.utc),
        programs_root=programs_root,
        fact_types=("workstream.entry",),
    )

    workstream = project_workstreams(snapshot)[0]
    assert workstream.signal_sources is not None
    assert workstream.signal_sources.teams_meeting_series[0].series_id == "series-launch"
    assert (configured_db_root / "acme" / "vertex.sqlite3").exists()
    assert not (tmp_path / "acme" / "vertex.sqlite3").exists()


def test_save_workstreams_document_closes_removed_fact_entries(tmp_path: Path) -> None:
    programs_root = _programs_root(tmp_path)
    (programs_root / "acme").mkdir(parents=True, exist_ok=True)

    save_workstreams_document(
        "acme",
        {
            "schema_version": "2.0",
            "workstreams": [
                {"id": "ws-launch", "name": "Launch"},
                {"id": "ws-build", "name": "Build"},
            ],
        },
        programs_root=programs_root,
    )
    save_workstreams_document(
        "acme",
        {
            "schema_version": "2.0",
            "workstreams": [
                {"id": "ws-launch", "name": "Launch"},
            ],
        },
        programs_root=programs_root,
    )

    snapshot = load_program_facts(
        "acme",
        as_of=datetime.now(timezone.utc),
        db_root=tmp_path / "vertex-db",
        programs_root=programs_root,
        fact_types=("workstream.entry",),
    )

    assert tuple(workstream.id for workstream in project_workstreams(snapshot)) == ("ws-launch",)


def test_load_program_facts_as_of_only_returns_persisted_history(tmp_path: Path) -> None:
    programs_root = _programs_root(tmp_path)
    (programs_root / "acme").mkdir(parents=True, exist_ok=True)
    append_action(
        "acme",
        ActionItem(
            id="act-1",
            program_id="acme",
            text="Current-state only action",
            owner_alias="operator",
            due_date=None,
            status=ActionStatus.OPEN,
            source_signal_id=None,
            source_type=ActionSourceType.MANUAL,
            linked_work_item_ids=(),
            linked_claim_id=None,
            linked_risk_id=None,
            workstream_id=None,
            created_at=datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc),
            resolved_at=None,
            resolution_note=None,
        ),
        programs_root=programs_root,
    )

    store = ProgramFactStore("acme", db_root=tmp_path)
    recorded_at = datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc)
    store.append_fact(
        ProgramFactInput(
            fact_type="decision",
            scope="program",
            entity_refs=("PROGRAM:acme",),
            payload={"decision": "go"},
        ),
        recorded_at=recorded_at,
    )

    snapshot = load_program_facts(
        "acme",
        as_of=recorded_at,
        db_root=tmp_path,
        programs_root=programs_root,
    )

    assert [fact.fact_type for fact in snapshot.facts] == ["decision"]
