from __future__ import annotations

from contextlib import closing
from datetime import UTC, date, datetime, timezone
import json
from pathlib import Path
import sqlite3

import pytest
import yaml

from src.core import analytics_store as analytics_store_module
from src.core.analytics_store import AutonomyAuditArchiveArtifacts, AutonomyAuditRecord, ConfirmedDecisionProjection, append_autonomy_audit_record, archive_autonomy_audit_records, get_program_analytics_store_path, get_program_autonomy_audit_archive_path, get_program_autonomy_audit_path, load_autonomy_audit_records, load_contradiction_state, rebuild_program_analytics, replace_contradiction_state
from src.core.claim_tracker import append_claim_entry
from src.core.context_snapshot_store import write_context_snapshot
from src.core.decision_register import save_decisions
from src.core.models import ConfirmedDimension, EditionType, RiskLevel, Snapshot, SnapshotItem
from src.core.models import Confidence
from src.core.models_v2 import ClaimEntry, Contradiction, ContradictionPacket, DataSourceType, DecisionEntry, DecisionStatus, ResolvedContradiction
from src.core.snapshot_store import write_confirmed


def test_append_autonomy_audit_record_writes_primary_and_projection(tmp_path: Path) -> None:
    programs_root = _seed_program_layout(tmp_path)
    applied_at = datetime(2026, 5, 19, 18, 0, tzinfo=timezone.utc)

    path = append_autonomy_audit_record(
        AutonomyAuditRecord(
            program_id="demo",
            action_id="action-1",
            level="l2",
            author_alias="operator",
            subject_alias="alex",
            evidence_refs=("WI:1001", "signal:1"),
            policy_rule="vitality_nudge",
            accepted=True,
            applied_at=applied_at,
        ),
        programs_root=programs_root,
    )

    assert path == get_program_autonomy_audit_path("demo", programs_root=programs_root)
    payloads = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert payloads == [
        {
            "accepted": True,
            "action_id": "action-1",
            "applied_at": applied_at.isoformat(),
            "author_alias": "operator",
            "evidence_refs": ["WI:1001", "signal:1"],
            "level": "l2",
            "policy_rule": "vitality_nudge",
            "schema_version": "1.0",
            "subject_alias": "alex",
        }
    ]

    connection = sqlite3.connect(get_program_analytics_store_path("demo", programs_root=programs_root))
    try:
        row = connection.execute(
            "SELECT action_id, level, author_alias, subject_alias, accepted FROM autonomy_audit"
        ).fetchone()
    finally:
        connection.close()

    assert row == ("action-1", "l2", "operator", "alex", 1)


def test_rebuild_program_analytics_rebuilds_confirmed_rows(tmp_path: Path) -> None:
    programs_root = _seed_program_layout(tmp_path)
    archive_root = programs_root / "demo" / "archive"
    snapshot = Snapshot(
        issue_number=1,
        generated_at=datetime(2026, 5, 19, 18, 0, tzinfo=timezone.utc),
        ado_data_as_of=datetime(2026, 5, 19, 17, 0, tzinfo=timezone.utc),
        edition_type=EditionType.DETAILED,
        items=(
            SnapshotItem(
                id=1001,
                type="Feature",
                title="Demo item",
                state="Active",
                assigned_to="owner@example.com",
                area_path="One\\Demo",
                target_date=date(2026, 6, 1),
                risk_level=RiskLevel.HIGH,
                tags=["demo"],
            ),
        ),
        scorecards=(
            ConfirmedDimension(
                scorecard_name="Demo",
                name="Readiness",
                risk=RiskLevel.HIGH,
                prior_risk=RiskLevel.MEDIUM,
                item_count=1,
                ado_query_url="https://ado/demo",
            ),
        ),
    )
    snapshot_path = write_confirmed(
        edition="demo_weekly",
        issue_number=1,
        snapshot=snapshot,
        archive_root=archive_root,
        promote=True,
    )
    edition_root = archive_root / "demo_weekly"
    (edition_root / "index.json").write_text(
        json.dumps(
            {
                "edition": "demo_weekly",
                "issues": [
                    {
                        "issue_number": 1,
                        "generated_at": snapshot.generated_at.isoformat(),
                        "kind": "confirmed",
                        "snapshot_path": str(snapshot_path),
                        "manifest_path": None,
                    }
                ],
            },
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    append_claim_entry(
        ClaimEntry(
            id="claim-1",
            program_id="demo",
            edition_id="demo_weekly",
            issue_number=1,
            workstream_id="ws_demo",
            text="Expected by 2026-06-01",
            entity_refs=("WI:1001",),
            claim_date=date(2026, 5, 19),
            owner_alias="operator",
            due_date=date(2026, 6, 1),
        ),
        programs_root=programs_root,
    )
    save_decisions(
        "demo",
        (
            DecisionEntry(
                id="decision-1",
                program_id="demo",
                title="Promote demo gate",
                context="Context",
                decision="Proceed",
                rationale=None,
                alternatives_considered=(),
                decided_by="operator",
                decision_date=date(2026, 5, 19),
                status=DecisionStatus.DECIDED,
                superseded_by=None,
                linked_claim_id=None,
                linked_risk_id=None,
                linked_action_ids=(),
                workstream_id="ws_demo",
                entity_refs=("WI:1001",),
            ),
        ),
        programs_root=programs_root,
    )

    artifacts = rebuild_program_analytics(program_id="demo", programs_root=programs_root)

    assert artifacts.confirmed_risks == 1
    assert artifacts.confirmed_claims == 1
    assert artifacts.confirmed_decisions == 1
    assert artifacts.program_fact_decisions == 0
    assert artifacts.context_snapshot_decisions == 0
    assert artifacts.raw_decision_fallbacks == 1
    assert artifacts.low_fidelity_decisions == 1
    connection = sqlite3.connect(artifacts.database_path)
    try:
        risk_count = connection.execute("SELECT COUNT(*) FROM confirmed_risks").fetchone()[0]
        claim_count = connection.execute("SELECT COUNT(*) FROM confirmed_claims").fetchone()[0]
        decision_count = connection.execute("SELECT COUNT(*) FROM confirmed_decisions").fetchone()[0]
    finally:
        connection.close()

    assert risk_count == 1
    assert claim_count == 1
    assert decision_count == 1


def test_decision_rows_as_of_prefers_program_facts_when_available(monkeypatch, tmp_path: Path) -> None:
    snapshot = object()
    decision = DecisionEntry(
        id="decision-1",
        program_id="demo",
        title="Promote demo gate",
        context="Context",
        decision="Proceed",
        rationale=None,
        alternatives_considered=(),
        decided_by="operator",
        decision_date=date(2026, 5, 19),
        status=DecisionStatus.DECIDED,
        superseded_by=None,
        linked_claim_id=None,
        linked_risk_id=None,
        linked_action_ids=(),
        workstream_id="ws_demo",
        entity_refs=("WI:1001",),
    )
    captured: list[tuple[str, datetime, Path]] = []

    monkeypatch.setattr(
        analytics_store_module,
        "load_program_facts",
        lambda program_id, *, as_of, programs_root: captured.append((program_id, as_of, programs_root)) or snapshot,
    )
    monkeypatch.setattr(
        analytics_store_module,
        "project_decision_entries",
        lambda loaded_snapshot: (decision,) if loaded_snapshot is snapshot else (),
    )

    rows = analytics_store_module._decision_rows_as_of(
        program_id="demo",
        edition_id="demo_weekly",
        issue_number=1,
        as_of=datetime(2026, 5, 19, 18, 0, tzinfo=timezone.utc),
        programs_root=tmp_path / "programs",
    )

    assert rows == [
        ConfirmedDecisionProjection(
            decision_id="decision-1",
            issue_number=1,
            text="Promote demo gate",
            owner="operator",
            status="decided",
            resolved_at="2026-05-19",
            source_tier="program_facts",
        )
    ]
    assert captured == [("demo", datetime(2026, 5, 19, 18, 0, tzinfo=timezone.utc), tmp_path / "programs")]


def test_decision_rows_skip_undated_entries_from_facts_snapshot_and_raw(monkeypatch, tmp_path: Path) -> None:
    from dataclasses import replace

    programs_root = _seed_program_layout(tmp_path)
    as_of = datetime(2026, 5, 19, 18, 0, tzinfo=UTC)
    undated = DecisionEntry(
        id="undated", program_id="demo", title="Undated", context="Context", decision="Decision",
        rationale=None, alternatives_considered=(), decided_by="operator", decision_date=None,
        status=DecisionStatus.DECIDED, superseded_by=None, linked_claim_id=None,
        linked_risk_id=None, linked_action_ids=(), workstream_id=None, entity_refs=(),
    )
    dated = replace(undated, id="dated", decision_date=as_of.date())
    future = replace(undated, id="future", decision_date=date(2026, 5, 20))
    monkeypatch.setattr(analytics_store_module, "load_program_facts", lambda *args, **kwargs: object())
    monkeypatch.setattr(analytics_store_module, "project_decision_entries", lambda snapshot: (undated, future, dated))

    def rows() -> list[ConfirmedDecisionProjection]:
        return analytics_store_module._decision_rows_as_of(
            program_id="demo", edition_id="demo_weekly", issue_number=1, as_of=as_of, programs_root=programs_root,
        )

    assert [(row.decision_id, row.source_tier) for row in rows()] == [("dated", "program_facts")]
    monkeypatch.setattr(analytics_store_module, "project_decision_entries", lambda snapshot: (undated,))
    raw_loader = lambda *args, **kwargs: (undated, future, dated)
    monkeypatch.setattr(analytics_store_module, "load_decisions", raw_loader)
    monkeypatch.setattr(analytics_store_module, "_DEFAULT_LOAD_DECISIONS", raw_loader)
    write_context_snapshot(
        "demo", "demo_weekly", 1, milestones=[], risks=[], workstreams=[], decisions=[undated],
        confirmed_at=as_of, plane1_change_count_since_prior=0, archive_root=programs_root,
    )
    snapshot = analytics_store_module.load_context_snapshot("demo", "demo_weekly", 1, programs_root=programs_root)
    assert snapshot is not None
    assert analytics_store_module._decision_rows_from_context_snapshot(snapshot, issue_number=1, as_of=as_of) == []
    assert [(row.decision_id, row.source_tier) for row in rows()] == [("dated", "raw_decisions")]
    monkeypatch.setattr(analytics_store_module, "load_context_snapshot", lambda *args, **kwargs: None)
    assert [(row.decision_id, row.source_tier) for row in rows()] == [("dated", "raw_decisions")]
    monkeypatch.setattr(analytics_store_module, "project_decision_entries", lambda snapshot: (future,))
    assert [(row.decision_id, row.source_tier) for row in rows()] == [("dated", "raw_decisions")]
    monkeypatch.setattr(analytics_store_module, "project_decision_entries", lambda snapshot: ())
    assert [(row.decision_id, row.source_tier) for row in rows()] == [("dated", "raw_decisions")]


def test_decision_snapshot_missing_required_fields_still_raises_before_date(monkeypatch, tmp_path: Path) -> None:
    from dataclasses import replace

    programs_root = _seed_program_layout(tmp_path)
    as_of = datetime(2026, 5, 19, 18, 0, tzinfo=UTC)
    write_context_snapshot("demo", "demo_weekly", 1, milestones=[], risks=[], workstreams=[], decisions=[],
        confirmed_at=as_of, plane1_change_count_since_prior=0, archive_root=programs_root)
    snapshot = analytics_store_module.load_context_snapshot("demo", "demo_weekly", 1, programs_root=programs_root)
    assert snapshot is not None
    base = {"id": "decision", "title": "Title", "decided_by": "operator", "status": "decided", "decision_date": " "}
    for field in ("id", "title", "status"):
        invalid = dict(base)
        invalid.pop(field)
        with pytest.raises(ValueError, match="missing required historical fields"):
            analytics_store_module._decision_rows_from_context_snapshot(
                replace(snapshot, decisions=(invalid,)), issue_number=1, as_of=as_of,
            )
    assert analytics_store_module._decision_rows_from_context_snapshot(
        replace(snapshot, decisions=(base,)), issue_number=1, as_of=as_of,
    ) == []
    ownerless = dict(base, decision_date=as_of.date().isoformat(), decided_by=None)
    with pytest.raises(ValueError, match="missing required historical fields"):
        analytics_store_module._decision_rows_from_context_snapshot(
            replace(snapshot, decisions=(ownerless,)), issue_number=1, as_of=as_of,
        )
    ownerless_undated = dict(base, decision_date=None, decided_by=None)
    assert analytics_store_module._decision_rows_from_context_snapshot(
        replace(snapshot, decisions=(ownerless_undated,)), issue_number=1, as_of=as_of,
    ) == []
    assert analytics_store_module._decision_rows_from_context_snapshot(
        replace(snapshot, decisions=(dict(ownerless, decision_date="2026-05-20"),)), issue_number=1, as_of=as_of,
    ) == []
    with pytest.raises(ValueError, match="Unsupported DecisionStatus"):
        analytics_store_module._decision_rows_from_context_snapshot(
            replace(snapshot, decisions=(dict(base, status="bad"),)), issue_number=1, as_of=as_of,
        )


def test_present_empty_historical_snapshot_falls_back_to_raw(monkeypatch, tmp_path: Path) -> None:
    programs_root = _seed_program_layout(tmp_path)
    as_of = datetime(2026, 5, 19, 18, 0, tzinfo=UTC)
    write_context_snapshot("demo", "demo_weekly", 1, milestones=[], risks=[], workstreams=[], decisions=[],
        confirmed_at=as_of, plane1_change_count_since_prior=0, archive_root=programs_root)
    dated = DecisionEntry(
        id="dated", program_id="demo", title="Dated", context="Context", decision="Decision",
        rationale=None, alternatives_considered=(), decided_by="operator", decision_date=as_of.date(),
        status=DecisionStatus.DECIDED, superseded_by=None, linked_claim_id=None,
        linked_risk_id=None, linked_action_ids=(), workstream_id=None, entity_refs=(),
    )
    raw_loader = lambda *args, **kwargs: (dated,)
    monkeypatch.setattr(analytics_store_module, "load_decisions", raw_loader)
    monkeypatch.setattr(analytics_store_module, "_DEFAULT_LOAD_DECISIONS", raw_loader)
    rows = analytics_store_module._decision_rows_as_of(
        program_id="demo", edition_id="demo_weekly", issue_number=1, as_of=as_of, programs_root=programs_root,
    )
    assert [(row.decision_id, row.source_tier) for row in rows] == [("dated", "raw_decisions")]


def test_future_facts_fall_through_to_eligible_snapshot(monkeypatch, tmp_path: Path) -> None:
    from dataclasses import replace

    programs_root = _seed_program_layout(tmp_path)
    as_of = datetime(2026, 5, 19, 18, 0, tzinfo=UTC)
    dated = DecisionEntry(
        id="dated", program_id="demo", title="Dated", context="Context", decision="Decision",
        rationale=None, alternatives_considered=(), decided_by="operator", decision_date=as_of.date(),
        status=DecisionStatus.DECIDED, superseded_by=None, linked_claim_id=None,
        linked_risk_id=None, linked_action_ids=(), workstream_id=None, entity_refs=(),
    )
    raw = replace(dated, id="raw")
    monkeypatch.setattr(analytics_store_module, "load_program_facts", lambda *args, **kwargs: object())
    monkeypatch.setattr(analytics_store_module, "project_decision_entries", lambda snapshot: (replace(dated, decision_date=date(2026, 5, 20)),))
    write_context_snapshot("demo", "demo_weekly", 1, milestones=[], risks=[], workstreams=[], decisions=[dated],
        confirmed_at=as_of, plane1_change_count_since_prior=0, archive_root=programs_root)
    monkeypatch.setattr(analytics_store_module, "load_decisions", lambda *args, **kwargs: (raw,))
    monkeypatch.setattr(analytics_store_module, "_DEFAULT_LOAD_DECISIONS", analytics_store_module.load_decisions)

    rows = analytics_store_module._decision_rows_as_of(
        program_id="demo", edition_id="demo_weekly", issue_number=1, as_of=as_of, programs_root=programs_root,
    )

    assert [(row.decision_id, row.source_tier) for row in rows] == [("dated", "context_snapshot_1_1")]


@pytest.mark.parametrize("source", ["facts", "snapshot"])
def test_raw_backdated_copy_of_historical_undated_decision_is_excluded(
    monkeypatch, tmp_path: Path, source: str,
) -> None:
    from dataclasses import replace

    programs_root = _seed_program_layout(tmp_path)
    as_of = datetime(2026, 5, 19, 18, 0, tzinfo=UTC)
    undated = DecisionEntry(
        id="undated", program_id="demo", title="Undated", context="Context", decision="Decision",
        rationale=None, alternatives_considered=(), decided_by="operator", decision_date=None,
        status=DecisionStatus.DECIDED, superseded_by=None, linked_claim_id=None,
        linked_risk_id=None, linked_action_ids=(), workstream_id=None, entity_refs=(),
    )
    raw_copy = replace(undated, decision_date=date(2026, 5, 18))
    other = replace(raw_copy, id="other")
    raw_loader = lambda *args, **kwargs: (raw_copy, other)
    monkeypatch.setattr(analytics_store_module, "load_program_facts", lambda *args, **kwargs: object())
    monkeypatch.setattr(analytics_store_module, "project_decision_entries", lambda snapshot: (undated,) if source == "facts" else ())
    monkeypatch.setattr(analytics_store_module, "load_decisions", raw_loader)
    monkeypatch.setattr(analytics_store_module, "_DEFAULT_LOAD_DECISIONS", raw_loader)
    write_context_snapshot("demo", "demo_weekly", 1, milestones=[], risks=[], workstreams=[],
        decisions=[undated] if source == "snapshot" else [],
        confirmed_at=as_of, plane1_change_count_since_prior=0, archive_root=programs_root)

    rows = analytics_store_module._decision_rows_as_of(
        program_id="demo", edition_id="demo_weekly", issue_number=1, as_of=as_of, programs_root=programs_root,
    )

    assert [(row.decision_id, row.source_tier) for row in rows] == [("other", "raw_decisions")]


def test_decision_rows_as_of_uses_context_snapshot_when_program_facts_are_empty(tmp_path: Path) -> None:
    programs_root = _seed_program_layout(tmp_path)
    write_context_snapshot(
        "demo",
        "demo_weekly",
        1,
        milestones=[],
        risks=[],
        workstreams=[],
        decisions=[
            DecisionEntry(
                id="decision-1",
                program_id="demo",
                title="Promote demo gate",
                context="Context",
                decision="Proceed",
                rationale=None,
                alternatives_considered=(),
                decided_by="operator",
                decision_date=date(2026, 5, 19),
                status=DecisionStatus.DECIDED,
                superseded_by=None,
                linked_claim_id=None,
                linked_risk_id=None,
                linked_action_ids=(),
                workstream_id="ws_demo",
                entity_refs=("WI:1001",),
            ),
        ],
        confirmed_at=datetime(2026, 5, 19, 18, 0, tzinfo=timezone.utc),
        plane1_change_count_since_prior=0,
        archive_root=programs_root,
    )

    rows = analytics_store_module._decision_rows_as_of(
        program_id="demo",
        edition_id="demo_weekly",
        issue_number=1,
        as_of=datetime(2026, 5, 19, 18, 0, tzinfo=timezone.utc),
        programs_root=programs_root,
    )

    assert rows == [
        ConfirmedDecisionProjection(
            decision_id="decision-1",
            issue_number=1,
            text="Promote demo gate",
            owner="operator",
            status="decided",
            resolved_at="2026-05-19",
            source_tier="context_snapshot_1_1",
        )
    ]


def test_rebuild_program_analytics_uses_context_snapshot_decisions_without_program_facts(tmp_path: Path) -> None:
    programs_root = _seed_program_layout(tmp_path)
    archive_root = programs_root / "demo" / "archive"
    snapshot = Snapshot(
        issue_number=1,
        generated_at=datetime(2026, 5, 19, 18, 0, tzinfo=timezone.utc),
        ado_data_as_of=datetime(2026, 5, 19, 17, 0, tzinfo=timezone.utc),
        edition_type=EditionType.DETAILED,
        items=(),
        scorecards=(),
    )
    snapshot_path = write_confirmed(
        edition="demo_weekly",
        issue_number=1,
        snapshot=snapshot,
        archive_root=archive_root,
        promote=True,
    )
    edition_root = archive_root / "demo_weekly"
    (edition_root / "index.json").write_text(
        json.dumps(
            {
                "edition": "demo_weekly",
                "issues": [
                    {
                        "issue_number": 1,
                        "generated_at": snapshot.generated_at.isoformat(),
                        "kind": "confirmed",
                        "snapshot_path": str(snapshot_path),
                        "manifest_path": None,
                    }
                ],
            },
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    write_context_snapshot(
        "demo",
        "demo_weekly",
        1,
        milestones=[],
        risks=[],
        workstreams=[],
        decisions=[
            DecisionEntry(
                id="decision-1",
                program_id="demo",
                title="Promote demo gate",
                context="Context",
                decision="Proceed",
                rationale=None,
                alternatives_considered=(),
                decided_by="operator",
                decision_date=date(2026, 5, 19),
                status=DecisionStatus.DECIDED,
                superseded_by=None,
                linked_claim_id=None,
                linked_risk_id=None,
                linked_action_ids=(),
                workstream_id="ws_demo",
                entity_refs=("WI:1001",),
            ),
        ],
        confirmed_at=datetime(2026, 5, 19, 18, 0, tzinfo=timezone.utc),
        plane1_change_count_since_prior=0,
        archive_root=programs_root,
    )

    artifacts = rebuild_program_analytics(program_id="demo", programs_root=programs_root)

    assert artifacts.confirmed_decisions == 1
    assert artifacts.program_fact_decisions == 0
    assert artifacts.context_snapshot_decisions == 1
    assert artifacts.raw_decision_fallbacks == 0
    assert artifacts.low_fidelity_decisions == 1
    connection = sqlite3.connect(artifacts.database_path)
    try:
        rows = connection.execute(
            "SELECT decision_id, issue_number, edition, text, owner, status, resolved_at, confirmed_at, source_tier FROM confirmed_decisions"
        ).fetchall()
    finally:
        connection.close()

    assert rows == [
        (
            "decision-1",
            1,
            "demo_weekly",
            "Promote demo gate",
            "operator",
            "decided",
            "2026-05-19",
            "2026-05-19T18:00:00+00:00",
            "context_snapshot_1_1",
        )
    ]


def test_rebuild_confirmed_issue_with_only_dated_decisions_matches_main(tmp_path: Path) -> None:
    from dataclasses import replace

    programs_root = _seed_program_layout(tmp_path)
    archive_root = programs_root / "demo" / "archive"
    confirmed_at = datetime(2026, 5, 19, 18, 0, tzinfo=UTC)
    snapshot = Snapshot(issue_number=1, generated_at=confirmed_at, ado_data_as_of=confirmed_at,
        edition_type=EditionType.DETAILED, items=(), scorecards=())
    snapshot_path = write_confirmed(edition="demo_weekly", issue_number=1, snapshot=snapshot,
        archive_root=archive_root, promote=True)
    edition_root = archive_root / "demo_weekly"
    (edition_root / "index.json").write_text(json.dumps({"edition": "demo_weekly", "issues": [{
        "issue_number": 1, "generated_at": confirmed_at.isoformat(), "kind": "confirmed",
        "snapshot_path": str(snapshot_path), "manifest_path": None,
    }]}), encoding="utf-8")
    decided = DecisionEntry(
        id="decided", program_id="demo", title="Decided", context="Context", decision="Decision",
        rationale=None, alternatives_considered=(), decided_by="operator", decision_date=date(2026, 5, 18),
        status=DecisionStatus.DECIDED, superseded_by=None, linked_claim_id=None,
        linked_risk_id=None, linked_action_ids=(), workstream_id=None, entity_refs=(),
    )
    proposed = replace(decided, id="proposed", title="Proposed", status=DecisionStatus.PROPOSED,
        decision_date=date(2026, 5, 19))
    write_context_snapshot("demo", "demo_weekly", 1, milestones=[], risks=[], workstreams=[],
        decisions=[decided, proposed], confirmed_at=confirmed_at, plane1_change_count_since_prior=0,
        archive_root=programs_root)

    artifacts = rebuild_program_analytics(program_id="demo", programs_root=programs_root)

    with closing(sqlite3.connect(artifacts.database_path)) as connection:
        rows = connection.execute(
            "SELECT decision_id, issue_number, edition, text, owner, status, resolved_at, confirmed_at, source_tier "
            "FROM confirmed_decisions ORDER BY decision_id"
        ).fetchall()
    assert rows == [
        ("decided", 1, "demo_weekly", "Decided", "operator", "decided", "2026-05-18",
         "2026-05-19T18:00:00+00:00", "context_snapshot_1_1"),
        ("proposed", 1, "demo_weekly", "Proposed", "operator", "proposed", None,
         "2026-05-19T18:00:00+00:00", "context_snapshot_1_1"),
    ]


def test_rebuild_program_analytics_records_program_fact_decision_source_tier(monkeypatch, tmp_path: Path) -> None:
    programs_root = _seed_program_layout(tmp_path)
    archive_root = programs_root / "demo" / "archive"
    snapshot = Snapshot(
        issue_number=1,
        generated_at=datetime(2026, 5, 19, 18, 0, tzinfo=timezone.utc),
        ado_data_as_of=datetime(2026, 5, 19, 17, 0, tzinfo=timezone.utc),
        edition_type=EditionType.DETAILED,
        items=(),
        scorecards=(),
    )
    snapshot_path = write_confirmed(
        edition="demo_weekly",
        issue_number=1,
        snapshot=snapshot,
        archive_root=archive_root,
        promote=True,
    )
    edition_root = archive_root / "demo_weekly"
    (edition_root / "index.json").write_text(
        json.dumps(
            {
                "edition": "demo_weekly",
                "issues": [
                    {
                        "issue_number": 1,
                        "generated_at": snapshot.generated_at.isoformat(),
                        "kind": "confirmed",
                        "snapshot_path": str(snapshot_path),
                        "manifest_path": None,
                    }
                ],
            },
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    program_fact_snapshot = object()
    decision = DecisionEntry(
        id="decision-1",
        program_id="demo",
        title="Promote demo gate",
        context="Context",
        decision="Proceed",
        rationale=None,
        alternatives_considered=(),
        decided_by="operator",
        decision_date=date(2026, 5, 19),
        status=DecisionStatus.DECIDED,
        superseded_by=None,
        linked_claim_id=None,
        linked_risk_id=None,
        linked_action_ids=(),
        workstream_id="ws_demo",
        entity_refs=("WI:1001",),
    )
    monkeypatch.setattr(
        analytics_store_module,
        "load_program_facts",
        lambda program_id, *, as_of, programs_root: program_fact_snapshot,
    )
    monkeypatch.setattr(
        analytics_store_module,
        "project_decision_entries",
        lambda loaded_snapshot: (decision,) if loaded_snapshot is program_fact_snapshot else (),
    )
    artifacts = rebuild_program_analytics(program_id="demo", programs_root=programs_root)

    assert artifacts.confirmed_decisions == 1
    assert artifacts.program_fact_decisions == 1
    assert artifacts.context_snapshot_decisions == 0
    assert artifacts.raw_decision_fallbacks == 0
    assert artifacts.low_fidelity_decisions == 0
    connection = sqlite3.connect(artifacts.database_path)
    try:
        rows = connection.execute(
            "SELECT decision_id, issue_number, edition, text, owner, status, resolved_at, confirmed_at, source_tier FROM confirmed_decisions"
        ).fetchall()
    finally:
        connection.close()

    assert rows == [
        (
            "decision-1",
            1,
            "demo_weekly",
            "Promote demo gate",
            "operator",
            "decided",
            "2026-05-19",
            "2026-05-19T18:00:00+00:00",
            "program_facts",
        )
    ]


def test_rebuild_program_analytics_records_raw_decision_fallback_tier(tmp_path: Path) -> None:
    programs_root = _seed_program_layout(tmp_path)
    archive_root = programs_root / "demo" / "archive"
    snapshot = Snapshot(
        issue_number=1,
        generated_at=datetime(2026, 5, 19, 18, 0, tzinfo=timezone.utc),
        ado_data_as_of=datetime(2026, 5, 19, 17, 0, tzinfo=timezone.utc),
        edition_type=EditionType.DETAILED,
        items=(),
        scorecards=(),
    )
    snapshot_path = write_confirmed(
        edition="demo_weekly",
        issue_number=1,
        snapshot=snapshot,
        archive_root=archive_root,
        promote=True,
    )
    edition_root = archive_root / "demo_weekly"
    (edition_root / "index.json").write_text(
        json.dumps(
            {
                "edition": "demo_weekly",
                "issues": [
                    {
                        "issue_number": 1,
                        "generated_at": snapshot.generated_at.isoformat(),
                        "kind": "confirmed",
                        "snapshot_path": str(snapshot_path),
                        "manifest_path": None,
                    }
                ],
            },
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    save_decisions(
        "demo",
        (
            DecisionEntry(
                id="decision-1",
                program_id="demo",
                title="Promote demo gate",
                context="Context",
                decision="Proceed",
                rationale=None,
                alternatives_considered=(),
                decided_by="operator",
                decision_date=date(2026, 5, 19),
                status=DecisionStatus.DECIDED,
                superseded_by=None,
                linked_claim_id=None,
                linked_risk_id=None,
                linked_action_ids=(),
                workstream_id="ws_demo",
                entity_refs=("WI:1001",),
            ),
        ),
        programs_root=programs_root,
    )

    artifacts = rebuild_program_analytics(program_id="demo", programs_root=programs_root)

    assert artifacts.confirmed_decisions == 1
    assert artifacts.program_fact_decisions == 0
    assert artifacts.context_snapshot_decisions == 0
    assert artifacts.raw_decision_fallbacks == 1
    assert artifacts.low_fidelity_decisions == 1
    connection = sqlite3.connect(artifacts.database_path)
    try:
        rows = connection.execute(
            "SELECT decision_id, issue_number, edition, text, owner, status, resolved_at, confirmed_at, source_tier FROM confirmed_decisions"
        ).fetchall()
    finally:
        connection.close()

    assert rows == [
        (
            "decision-1",
            1,
            "demo_weekly",
            "Promote demo gate",
            "operator",
            "decided",
            "2026-05-19",
            "2026-05-19T18:00:00+00:00",
            "raw_decisions",
        )
    ]


def test_archive_autonomy_audit_records_moves_rows_into_year_archive_and_rebuilds_projection(tmp_path: Path) -> None:
    programs_root = _seed_program_layout(tmp_path)
    older_at = datetime(2025, 12, 31, 18, 0, tzinfo=timezone.utc)
    newer_at = datetime(2026, 5, 19, 18, 0, tzinfo=timezone.utc)

    append_autonomy_audit_record(
        AutonomyAuditRecord(
            program_id="demo",
            action_id="action-older",
            level="l2",
            author_alias="operator",
            subject_alias="alex",
            evidence_refs=("WI:1001",),
            policy_rule="vitality_nudge",
            accepted=True,
            applied_at=older_at,
        ),
        programs_root=programs_root,
    )
    append_autonomy_audit_record(
        AutonomyAuditRecord(
            program_id="demo",
            action_id="action-newer",
            level="l2",
            author_alias="operator",
            subject_alias="alex",
            evidence_refs=("WI:1002",),
            policy_rule="vitality_nudge",
            accepted=False,
            applied_at=newer_at,
        ),
        programs_root=programs_root,
    )

    artifacts = archive_autonomy_audit_records(
        "demo",
        before=date(2026, 1, 1),
        programs_root=programs_root,
    )

    assert artifacts == AutonomyAuditArchiveArtifacts(
        program_id="demo",
        before_date=date(2026, 1, 1),
        archived_count=1,
        remaining_count=1,
        archive_paths=(get_program_autonomy_audit_archive_path("demo", 2025, programs_root=programs_root),),
    )
    assert [record.action_id for record in load_autonomy_audit_records("demo", programs_root=programs_root)] == [
        "action-newer"
    ]

    archived_payloads = [
        json.loads(line)
        for line in get_program_autonomy_audit_archive_path("demo", 2025, programs_root=programs_root).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert [payload["action_id"] for payload in archived_payloads] == ["action-older"]

    active_payloads = [
        json.loads(line)
        for line in get_program_autonomy_audit_path("demo", programs_root=programs_root).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert [payload["action_id"] for payload in active_payloads] == ["action-newer"]

    connection = sqlite3.connect(get_program_analytics_store_path("demo", programs_root=programs_root))
    try:
        rows = connection.execute("SELECT action_id FROM autonomy_audit ORDER BY action_id").fetchall()
    finally:
        connection.close()

    assert rows == [("action-newer",)]


def test_replace_contradiction_state_writes_and_reads_packets(tmp_path: Path) -> None:
    programs_root = _seed_program_layout(tmp_path)

    replace_contradiction_state(
        "demo",
        (
            ContradictionPacket(
                work_item_id=1001,
                workstream_id="ws_demo",
                contradictions=(
                    Contradiction(
                        field="target_date",
                        source_a="ado/target_date",
                        source_b="workiq/signal",
                        summary="WorkIQ implies 2026-06-24 while ADO still says 2026-06-10",
                        confidence=Confidence.HIGH,
                        evidence_refs=("WI:1001", "signal-1"),
                    ),
                ),
                confidence=Confidence.HIGH,
                recommended_resolution=ResolvedContradiction(
                    winning_source=DataSourceType.WORKIQ,
                    confidence=Confidence.HIGH,
                    rationale="Prefer WorkIQ because calibration indicates consistent optimism.",
                    evidence_refs=("WI:1001", "signal-1"),
                ),
                generated_at=datetime(2026, 5, 21, 9, 0, tzinfo=timezone.utc),
            ),
        ),
        programs_root=programs_root,
    )

    packets = load_contradiction_state("demo", programs_root=programs_root)

    assert len(packets) == 1
    assert packets[0].work_item_id == 1001
    assert packets[0].recommended_resolution is not None
    assert packets[0].recommended_resolution.winning_source == DataSourceType.WORKIQ


def test_measure_t2_rebuild_preserves_contradictions_and_high_gate(tmp_path: Path) -> None:
    from src.core.quality_gates import evaluate_contradiction_gate
    root = _seed_program_layout(tmp_path)
    packet = ContradictionPacket(
        work_item_id=1001, workstream_id="ws_demo",
        contradictions=(Contradiction(field="target_date", source_a="ado", source_b="journal",
                                      summary="stored", confidence=Confidence.HIGH, evidence_refs=()),),
        confidence=Confidence.HIGH, recommended_resolution=None,
        generated_at=datetime(2026, 5, 21, tzinfo=timezone.utc),
    )
    replace_contradiction_state("demo", (packet,), programs_root=root)
    rebuild_program_analytics(program_id="demo", programs_root=root)
    assert load_contradiction_state("demo", programs_root=root) == (packet,)
    assert not evaluate_contradiction_gate(load_contradiction_state("demo", programs_root=root)).passed


def test_get_recurring_gate_failures_returns_only_gates_at_threshold(tmp_path: Path) -> None:
    programs_root = tmp_path / "programs"
    for gate_id, cause in (("QG-4", "missing_owner"), ("QG-5", "stale_data")):
        analytics_store_module.record_gate_failure(
            "acme", gate_id=gate_id, cause=cause, edition_id="acme_weekly", programs_root=programs_root,
        )
    db_path = get_program_analytics_store_path("acme", programs_root=programs_root)
    with closing(sqlite3.connect(db_path)) as connection, connection:
        connection.execute("UPDATE gate_failure_log SET occurrence_count = 3 WHERE gate_id = 'QG-4'")
        connection.execute("UPDATE gate_failure_log SET occurrence_count = 2 WHERE gate_id = 'QG-5'")

    recurring = analytics_store_module.get_recurring_gate_failures("acme", min_occurrences=3, programs_root=programs_root)

    assert [(record.gate_id, record.cause, record.occurrence_count) for record in recurring] == [("QG-4", "missing_owner", 3)]
    assert recurring[0].edition_id == "acme_weekly"
    assert recurring[0].program_id == "acme"


def _seed_program_layout(tmp_path: Path) -> Path:
    programs_root = tmp_path / "programs"
    program_dir = programs_root / "demo"
    program_dir.mkdir(parents=True)
    (program_dir / "program.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "2.0",
                "id": "demo",
                "name": "Demo Program",
            },
            sort_keys=False,
            allow_unicode=False,
        ),
        encoding="utf-8",
    )
    return programs_root