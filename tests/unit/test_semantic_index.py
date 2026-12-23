from __future__ import annotations

from tests.support.archive_write_fixture import write_confirmed_issue as write_confirmed_issue_fixture
from datetime import date, datetime, timezone
from pathlib import Path
import sqlite3

import pytest

from tests.support.archive_write_fixture import write_confirmed_issue
from src.core.incident_journal_store import append_incident_entry
from src.core.models import ConfirmedDimension, EditionType, RunManifest, RiskLevel, Snapshot, SnapshotItem
from src.core.models import Confidence
from src.core.models_v2 import IncidentEntry
from src.core.semantic_index import (
    find_archive_similarity_match,
    get_semantic_index_path,
    get_semantic_index_state_path,
    load_semantic_index_state,
    mark_semantic_index_dirty,
    search_archive_semantic_index,
    search_history_semantic_index,
    update_archive_semantic_index_for_issue,
)


EDITION_NAME = "acme_weekly"


def test_selected_semantic_refresh_and_dirty_state_ignore_decoys(tmp_path: Path) -> None:
    from src.core import archive_store
    from tests.unit.test_archive_store import _build_manifest, _build_snapshot
    from tests.unit.test_archive_workspace_context import _bytes, _seed, _workspace

    archive = tmp_path / "legacy" / "archive"
    _write_confirmed_issue(archive, issue_number=76, markdown_body="flat decoy narrative")
    update_archive_semantic_index_for_issue(EDITION_NAME, 76, archive_root=archive)
    selected, archive, decoy = _workspace(tmp_path)
    _seed(selected)
    _seed(decoy, 77)
    for root, identity in ((selected, "selected incident"), (decoy, "decoy incident")):
        append_incident_entry(
            IncidentEntry(
                program_id="acme", incident_id=identity, signal_id=identity,
                observed_at=datetime(2026, 5, 6, tzinfo=timezone.utc),
                recorded_at=datetime(2026, 5, 6, tzinfo=timezone.utc),
                belief_change_summary=identity, confidence=Confidence.HIGH, workstream_id=None,
            ),
            programs_root=root,
        )
    update_archive_semantic_index_for_issue(EDITION_NAME, 77, archive_root=archive)
    before = _bytes(archive.parent)
    kwargs = {"archive_root": archive, "programs_root": selected}
    path = update_archive_semantic_index_for_issue(EDITION_NAME, 78, **kwargs)
    assert path == selected / "acme" / "semantic_index" / f"{EDITION_NAME}.sqlite3"
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT source_ref FROM archive_documents ORDER BY source_ref").fetchall() == [
            ("IcM selected incident",), ("Issue 078",),
        ]
    initial = load_semantic_index_state(EDITION_NAME, **kwargs)
    assert initial is not None and initial.latest_confirmed_issue == 78
    mark_semantic_index_dirty(EDITION_NAME, " refresh failed ", **kwargs)
    dirty = load_semantic_index_state(EDITION_NAME, **kwargs)
    assert dirty is not None and dirty.semantic_index_dirty and dirty.dirty_reason == "refresh failed"
    assert dirty.last_built_at == initial.last_built_at
    assert dirty.indexed_document_count == initial.indexed_document_count == 2
    write_confirmed_issue_fixture(
        EDITION_NAME, 79, _build_snapshot(79), "selected html", "selected new narrative",
        _build_manifest(79), **kwargs,
    )
    update_archive_semantic_index_for_issue(EDITION_NAME, 79, **kwargs)
    refreshed = load_semantic_index_state(EDITION_NAME, **kwargs)
    assert refreshed is not None and refreshed.latest_confirmed_issue == 79
    assert not refreshed.semantic_index_dirty and refreshed.indexed_document_count == 3
    assert refreshed.last_optimized_at == initial.last_optimized_at
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT DISTINCT issue_number FROM archive_documents ORDER BY issue_number").fetchall() == [
            (None,), (78,), (79,),
        ]
    update_archive_semantic_index_for_issue(EDITION_NAME, 999, **kwargs)
    assert load_semantic_index_state(EDITION_NAME, **kwargs).indexed_document_count == 3
    assert _bytes(archive.parent) == before


def test_selected_semantic_empty_and_missing_state_paths(tmp_path: Path) -> None:
    from src.core import semantic_index
    from tests.unit.test_archive_workspace_context import _seed, _workspace

    selected, archive, _ = _workspace(tmp_path)
    kwargs = {"archive_root": archive, "programs_root": selected}
    mark_semantic_index_dirty(EDITION_NAME, "initial failure", **kwargs)
    state = load_semantic_index_state(EDITION_NAME, **kwargs)
    assert state is not None and state.latest_confirmed_issue is None
    assert state.latest_confirmed_at is None and state.indexed_document_count == 0
    semantic_index.rebuild_archive_semantic_index(EDITION_NAME, **kwargs)
    _seed(selected)
    get_semantic_index_state_path(EDITION_NAME, **kwargs).unlink()
    update_archive_semantic_index_for_issue(EDITION_NAME, 78, **kwargs)
    state = load_semantic_index_state(EDITION_NAME, **kwargs)
    assert state is not None and state.latest_confirmed_issue == 78
    assert state.last_optimized_document_count == 1


@pytest.mark.parametrize("operation", ["update", "rebuild", "dirty", "path", "state"])
@pytest.mark.parametrize("kind", ["missing", "relative", "unresolved", "ambiguous", "malformed", "escaping"])
def test_invalid_semantic_selection_has_no_effects(tmp_path: Path, monkeypatch, operation: str, kind: str) -> None:
    from src.core import semantic_index
    from src.core.exceptions import ConfigError
    from tests.unit.test_archive_workspace_context import _bytes, _workspace

    selected, archive, decoy = _workspace(tmp_path)
    edition = selected / "acme" / "editions" / f"{EDITION_NAME}.yaml"
    if kind == "missing":
        selected = selected / "absent"
    elif kind == "relative":
        selected = Path("relative-home")
    elif kind == "unresolved":
        edition.unlink()
    elif kind == "ambiguous":
        other = selected / "other" / "editions"
        other.mkdir(parents=True)
        (other / edition.name).write_text("program_id: other\n", encoding="utf-8")
    elif kind == "malformed":
        edition.write_text("program_id: ../escape\n", encoding="utf-8")
    else:
        resolve = Path.resolve
        monkeypatch.setattr(Path, "resolve", lambda path, *args, **kwargs: tmp_path / "outside.yaml" if path == edition else resolve(path, *args, **kwargs))
    before = _bytes(tmp_path)

    def forbidden(*args, **kwargs):
        pytest.fail("invalid selection reached semantic effects")

    monkeypatch.setattr(semantic_index, "_connect_index", forbidden)
    monkeypatch.setattr(semantic_index, "read_incident_entries", forbidden)
    monkeypatch.setattr(Path, "mkdir", forbidden)
    kwargs = {"archive_root": archive, "programs_root": selected}
    with pytest.raises(ConfigError):
        if operation == "update":
            update_archive_semantic_index_for_issue(EDITION_NAME, 1, **kwargs)
        elif operation == "rebuild":
            semantic_index.rebuild_archive_semantic_index(EDITION_NAME, **kwargs)
        elif operation == "dirty":
            mark_semantic_index_dirty(EDITION_NAME, "failure", **kwargs)
        elif operation == "path":
            get_semantic_index_path(EDITION_NAME, **kwargs)
        else:
            load_semantic_index_state(EDITION_NAME, **kwargs)
    assert _bytes(tmp_path) == before


@pytest.mark.parametrize("selection", ["omitted", "none"])
@pytest.mark.parametrize("sibling", [False, True])
def test_semantic_legacy_selection_compatibility(tmp_path: Path, monkeypatch, selection: str, sibling: bool) -> None:
    from src.core import semantic_index
    from tests.unit.test_archive_workspace_context import _seed

    get_archive_root = semantic_index.get_archive_root
    monkeypatch.setattr(semantic_index, "get_archive_root", lambda edition, archive: get_archive_root(edition, archive))
    archive = tmp_path / "archive"
    if sibling:
        editions = tmp_path / "programs" / "acme" / "editions"
        editions.mkdir(parents=True)
        (editions / f"{EDITION_NAME}.yaml").write_text("program_id: acme\n", encoding="utf-8")
        _seed(tmp_path / "programs")
    else:
        _write_confirmed_issue(archive, issue_number=78, markdown_body="legacy narrative")
    kwargs = {"programs_root": None} if selection == "none" else {}
    path = update_archive_semantic_index_for_issue(EDITION_NAME, 78, archive_root=archive, **kwargs)
    expected = tmp_path / "programs" / "acme" if sibling else tmp_path
    assert path == expected / "semantic_index" / f"{EDITION_NAME}.sqlite3"
    mark_semantic_index_dirty(EDITION_NAME, "legacy failure", archive_root=archive, **kwargs)
    assert load_semantic_index_state(EDITION_NAME, archive_root=archive, **kwargs).semantic_index_dirty


def test_search_archive_semantic_index_builds_local_index_and_returns_ranked_matches(tmp_path: Path) -> None:
    archive_root = tmp_path / "archive"
    _write_confirmed_issue(
        archive_root,
        issue_number=3,
        markdown_body="# Issue 003\nUD chunking latency regression remains the gating risk for deployment readiness.\n",
    )
    _write_confirmed_issue(
        archive_root,
        issue_number=4,
        markdown_body="# Issue 004\nRepair workstream improved its follow-through and reduced stale asks.\n",
    )

    matches = search_archive_semantic_index(EDITION_NAME, "UD chunking risk", archive_root=archive_root)

    assert matches
    assert matches[0].issue_number == 3
    assert matches[0].source_type == "narrative"
    assert matches[0].risk_level == RiskLevel.MEDIUM
    assert "UD chunking latency regression" in matches[0].excerpt
    assert get_semantic_index_path(EDITION_NAME, archive_root=archive_root).exists()
    state = load_semantic_index_state(EDITION_NAME, archive_root=archive_root)
    assert state is not None
    assert state.latest_confirmed_issue == 4
    assert state.semantic_index_dirty is False
    assert get_semantic_index_state_path(EDITION_NAME, archive_root=archive_root).exists()


def test_search_archive_semantic_index_uses_rapidfuzz_fallback_for_typos(tmp_path: Path) -> None:
    archive_root = tmp_path / "archive"
    _write_confirmed_issue(
        archive_root,
        issue_number=3,
        markdown_body="# Issue 003\nUD chunking latency regression remains the gating risk for deployment readiness.\n",
    )
    _write_confirmed_issue(
        archive_root,
        issue_number=4,
        markdown_body="# Issue 004\nRepair workstream improved its follow-through and reduced stale asks.\n",
    )

    matches = search_archive_semantic_index(EDITION_NAME, "chunkng latncy", archive_root=archive_root)

    assert matches
    assert matches[0].issue_number == 3
    assert "UD chunking latency regression" in matches[0].excerpt
    assert all(match.issue_number != 4 for match in matches)


def test_search_archive_semantic_index_fuzzy_ties_order_by_recency_then_doc_id(tmp_path: Path) -> None:
    archive_root = tmp_path / "archive"
    for issue_number in (5, 6):
        _write_confirmed_issue(
            archive_root,
            issue_number=issue_number,
            markdown_body=f"# Issue {issue_number:03d}\nLatency regression persists.\n",
        )

    first = search_archive_semantic_index(EDITION_NAME, "latncy", archive_root=archive_root)
    second = search_archive_semantic_index(EDITION_NAME, "latncy", archive_root=archive_root)

    assert [match.issue_number for match in first] == [6, 5]
    assert first == second


def test_search_archive_semantic_index_degrades_to_exact_lexical_without_rapidfuzz(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys

    import src.core.semantic_index as semantic_index_module

    archive_root = tmp_path / "archive"
    _write_confirmed_issue(
        archive_root,
        issue_number=3,
        markdown_body="# Issue 003\nUD chunking latency regression remains the gating risk for deployment readiness.\n",
    )
    monkeypatch.setitem(sys.modules, "rapidfuzz", None)
    monkeypatch.setattr(semantic_index_module, "_fts_enabled", lambda connection: False)

    assert search_archive_semantic_index(EDITION_NAME, "chunkng latncy", archive_root=archive_root) == ()
    exact = search_archive_semantic_index(EDITION_NAME, "chunking latency", archive_root=archive_root)
    assert exact
    assert exact[0].issue_number == 3


def test_semantic_index_dirty_state_clears_after_incremental_issue_refresh(tmp_path: Path) -> None:
    archive_root = tmp_path / "archive"
    _write_confirmed_issue(
        archive_root,
        issue_number=8,
        markdown_body="# Issue 008\nInitial semantic memory excerpt.\n",
    )

    search_archive_semantic_index(EDITION_NAME, "initial semantic", archive_root=archive_root)

    mark_semantic_index_dirty(
        EDITION_NAME,
        "confirm index refresh failed",
        archive_root=archive_root,
    )
    dirty_state = load_semantic_index_state(EDITION_NAME, archive_root=archive_root)

    assert dirty_state is not None
    assert dirty_state.semantic_index_dirty is True
    assert dirty_state.dirty_reason == "confirm index refresh failed"

    _write_confirmed_issue(
        archive_root,
        issue_number=9,
        markdown_body="# Issue 009\nFollow-up excerpt after confirm success.\n",
    )

    update_archive_semantic_index_for_issue(
        EDITION_NAME,
        9,
        archive_root=archive_root,
    )
    refreshed_state = load_semantic_index_state(EDITION_NAME, archive_root=archive_root)

    assert refreshed_state is not None
    assert refreshed_state.semantic_index_dirty is False
    assert refreshed_state.latest_confirmed_issue == 9

    matches = search_archive_semantic_index(EDITION_NAME, "follow-up excerpt", archive_root=archive_root)
    assert matches
    assert matches[0].issue_number == 9


def test_find_archive_similarity_match_returns_high_overlap_prior_excerpt(tmp_path: Path) -> None:
    archive_root = tmp_path / "archive"
    _write_confirmed_issue(
        archive_root,
        issue_number=11,
        markdown_body="# Issue 011\nUD chunking latency regression remains the gating risk for deployment readiness.\n",
    )

    similarity_match = find_archive_similarity_match(
        EDITION_NAME,
        "UD chunking latency regression remains the gating risk for deployment readiness.",
        archive_root=archive_root,
        min_similarity=0.9,
    )

    assert similarity_match is not None
    assert similarity_match.issue_number == 11
    assert similarity_match.similarity >= 0.9


def test_search_history_semantic_index_includes_incident_journal_entries_and_refreshes_stale_index(tmp_path: Path) -> None:
    archive_root = tmp_path / "archive"
    _write_edition_scaffold(tmp_path, program_id="acme")
    _write_confirmed_issue(
        archive_root,
        issue_number=13,
        markdown_body="# Issue 013\nDeployment rhythm stabilized after prior mitigation work completed.\n",
    )

    search_archive_semantic_index(EDITION_NAME, "deployment rhythm", archive_root=archive_root)

    append_incident_entry(
        IncidentEntry(
            program_id="acme",
            incident_id="456789",
            signal_id="sig-456789",
            observed_at=datetime(2026, 5, 6, 10, 0, tzinfo=timezone.utc),
            recorded_at=datetime(2026, 5, 6, 10, 5, tzinfo=timezone.utc),
            belief_change_summary="Bridge outage exposed hidden capacity coupling and forced a rollback mitigation.",
            workstream_id="runtime",
            owning_team="Acme Runtime",
            severity=2,
            linked_work_item_ids=(4112,),
            ado_entity_refs=("wi:4112",),
            confidence=Confidence.HIGH,
        ),
        programs_root=tmp_path / "programs",
    )

    history_matches = search_history_semantic_index(
        EDITION_NAME,
        "bridge outage rollback mitigation",
        archive_root=archive_root,
    )

    assert history_matches
    assert history_matches[0].source_type == "incident"
    assert history_matches[0].issue_number is None
    assert history_matches[0].source_ref == "IcM 456789"
    assert history_matches[0].risk_level == RiskLevel.HIGH
    assert "hidden capacity coupling" in history_matches[0].excerpt

    archive_only_matches = search_archive_semantic_index(
        EDITION_NAME,
        "bridge outage rollback mitigation",
        archive_root=archive_root,
    )
    assert archive_only_matches
    assert all(match.source_type == "narrative" for match in archive_only_matches)
    assert all(match.source_ref != "IcM 456789" for match in archive_only_matches)


def _write_confirmed_issue(
    archive_root: Path,
    *,
    issue_number: int,
    markdown_body: str,
) -> None:
    as_of = datetime(2026, 5, 5, 9, 0, tzinfo=timezone.utc)
    write_confirmed_issue(
        edition=EDITION_NAME,
        issue_number=issue_number,
        snapshot=Snapshot(
            issue_number=issue_number,
            generated_at=as_of,
            ado_data_as_of=as_of,
            edition_type=EditionType.DETAILED,
            items=(
                SnapshotItem(
                    id=issue_number,
                    type="Feature",
                    title=f"Issue {issue_number}",
                    state="Active",
                    assigned_to="Vertex Maintainer",
                    area_path="Example\\Contoso\\Acme",
                    target_date=date(2026, 5, 12),
                    risk_level=RiskLevel.MEDIUM,
                    tags=["acme"],
                ),
            ),
            scorecards=(
                ConfirmedDimension(
                    scorecard_name="Acme Readiness",
                    name="Deployment Velocity",
                    risk=RiskLevel.MEDIUM,
                    prior_risk=RiskLevel.LOW,
                    item_count=1,
                    ado_query_url="https://dev.azure.com/your-org/One/_queries/query-id",
                ),
            ),
        ),
        html_body=f"<html><body>Issue {issue_number:03d}</body></html>",
        markdown_body=markdown_body,
        manifest=RunManifest(
            manifest_id=f"manifest-{issue_number}",
            issue_number=issue_number,
            edition=EDITION_NAME,
            started_at=as_of,
            ended_at=as_of,
            config_hash="config",
            snapshot_hash="snapshot",
            html_hash="html",
            md_hash="md",
            ado_calls=1,
            ai_calls=0,
            ai_cost_usd=0.0,
            freshness_summary={"blocks": 0, "warns": 0, "infos": 0},
            qg_results={"QG-4": True, "QG-5": True, "QG-6": True, "QG-8": True},
            git_sha=None,
        ),
        archive_root=archive_root,
    )


def _write_edition_scaffold(root: Path, *, program_id: str) -> None:
    editions_dir = root / "editions"
    programs_dir = root / "programs" / program_id
    editions_dir.mkdir(parents=True, exist_ok=True)
    programs_dir.mkdir(parents=True, exist_ok=True)
    (editions_dir / f"{EDITION_NAME}.yaml").write_text(
        "\n".join(
            (
                f"id: {EDITION_NAME}",
                f"program_id: {program_id}",
            )
        )
        + "\n",
        encoding="utf-8",
    )