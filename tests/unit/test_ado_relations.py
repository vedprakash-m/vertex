"""Unit tests for typed ADO work-item relations (ADF-W4.1).

Covers Section 8.4.3's requirements: typed edges (hierarchy parent/child,
related, predecessor/successor, artifact/external links), direction inference,
budgeted traversal (depth, max_nodes, max_edges), cycle/repeated-node
protection, and truncation metadata.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.core.ado_relations import (
    KNOWN_RELATION_TYPES,
    KNOWN_RELATION_TYPES_VERSION,
    parse_relations_for_work_item,
    parse_relations_payload,
    relation_quarantine_errors,
    traverse_relations,
)
from src.core.integration_types import (
    PaginationOutcome,
    RelationKind,
    RelationTargetKind,
    WorkItemRelation,
)


def _raw_relation(rel: str, url: str, *, name: str | None = None) -> dict:
    entry = {"rel": rel, "url": url}
    if name is not None:
        entry["attributes"] = {"name": name}
    return entry


# --------------------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------------------


def test_hierarchy_forward_parses_as_parent() -> None:
    edges = parse_relations_for_work_item(
        100,
        [_raw_relation("System.LinkTypes.Hierarchy-Forward", "vstfs:///WorkItemTracking/WorkItem/101")],
    )
    assert len(edges) == 1
    edge = edges[0]
    assert edge.relation_kind is RelationKind.HIERARCHY_PARENT
    assert edge.direction == "forward"
    assert edge.target_kind is RelationTargetKind.WORK_ITEM
    assert edge.target_id == "101"
    assert edge.source_work_item_id == 100


def test_hierarchy_reverse_parses_as_child() -> None:
    edges = parse_relations_for_work_item(
        101,
        [_raw_relation("System.LinkTypes.Hierarchy-Reverse", "vstfs:///WorkItemTracking/WorkItem/100")],
    )
    assert edges[0].relation_kind is RelationKind.HIERARCHY_CHILD
    assert edges[0].direction == "reverse"


def test_related_predecessor_successor_parsed() -> None:
    edges = parse_relations_for_work_item(
        200,
        [
            _raw_relation("System.LinkTypes.Related", "vstfs:///WorkItemTracking/WorkItem/201"),
            _raw_relation("System.LinkTypes.DependencyPredecessor", "vstfs:///WorkItemTracking/WorkItem/199"),
            _raw_relation("System.LinkTypes.DependencySuccessor", "vstfs:///WorkItemTracking/WorkItem/202"),
        ],
    )
    kinds = [e.relation_kind for e in edges]
    assert RelationKind.RELATED in kinds
    assert RelationKind.PREDECESSOR in kinds
    assert RelationKind.SUCCESSOR in kinds


def test_dependency_forward_is_the_real_ado_reference_name_and_parses_as_predecessor() -> None:
    # RELO-W2.1 (Tech Spec §3.4a): System.LinkTypes.Dependency-Forward
    # is the real ADO provider reference name -- before this fix it was
    # classified UNKNOWN, not merely mis-directed.
    edges = parse_relations_for_work_item(
        200,
        [_raw_relation("System.LinkTypes.Dependency-Forward", "vstfs:///WorkItemTracking/WorkItem/199")],
    )
    assert len(edges) == 1
    assert edges[0].relation_kind is RelationKind.PREDECESSOR
    assert edges[0].direction == "forward"
    assert edges[0].rel_type_name == "System.LinkTypes.Dependency-Forward"


def test_dependency_reverse_is_the_real_ado_reference_name_and_parses_as_successor() -> None:
    edges = parse_relations_for_work_item(
        200,
        [_raw_relation("System.LinkTypes.Dependency-Reverse", "vstfs:///WorkItemTracking/WorkItem/202")],
    )
    assert len(edges) == 1
    assert edges[0].relation_kind is RelationKind.SUCCESSOR
    assert edges[0].direction == "reverse"


def test_dependency_forward_reverse_short_form_also_recognized() -> None:
    # ADO sometimes omits the "System.LinkTypes." prefix (existing short-form
    # fallback path, exercised here for the newly-added names specifically).
    forward = parse_relations_for_work_item(
        200, [_raw_relation("Dependency-Forward", "vstfs:///WorkItemTracking/WorkItem/199")],
    )
    reverse = parse_relations_for_work_item(
        200, [_raw_relation("Dependency-Reverse", "vstfs:///WorkItemTracking/WorkItem/202")],
    )
    assert forward[0].relation_kind is RelationKind.PREDECESSOR
    assert forward[0].direction == "forward"
    assert reverse[0].relation_kind is RelationKind.SUCCESSOR
    assert reverse[0].direction == "reverse"


def test_dependency_forward_reverse_produce_correct_blocker_blocked_via_dependency_graph() -> None:
    # End-to-end: the real ADO reference name must flow all the way through
    # to the same verified blocker/blocked semantics dependency_graph.py's
    # own docstring documents for the (previously-only-recognized)
    # DependencyPredecessor/DependencySuccessor names.
    from src.core.dependency_graph import dependency_from_authoritative_relation

    predecessor_edges = parse_relations_for_work_item(
        200, [_raw_relation("System.LinkTypes.Dependency-Forward", "vstfs:///WorkItemTracking/WorkItem/199")],
    )
    dep = dependency_from_authoritative_relation(predecessor_edges[0], program_id="acme")
    assert dep is not None
    # target (199) is source's (200) predecessor: target blocks source.
    assert dep.from_item_id == 199
    assert dep.to_item_id == 200

    successor_edges = parse_relations_for_work_item(
        200, [_raw_relation("System.LinkTypes.Dependency-Reverse", "vstfs:///WorkItemTracking/WorkItem/202")],
    )
    dep2 = dependency_from_authoritative_relation(successor_edges[0], program_id="acme")
    assert dep2 is not None
    # SUCCESSOR: source (200) is target's (202) predecessor: source blocks target.
    assert dep2.from_item_id == 200
    assert dep2.to_item_id == 202


def test_known_relation_types_is_versioned_and_includes_the_real_dependency_names() -> None:
    assert KNOWN_RELATION_TYPES_VERSION == "5"
    assert "System.LinkTypes.Dependency-Forward" in KNOWN_RELATION_TYPES
    assert "System.LinkTypes.Dependency-Reverse" in KNOWN_RELATION_TYPES
    assert "System.LinkTypes.Hierarchy-Forward" in KNOWN_RELATION_TYPES
    assert "System.LinkTypes.Hierarchy-Reverse" in KNOWN_RELATION_TYPES
    assert "Microsoft.VSTS.Common.Affects-Forward" in KNOWN_RELATION_TYPES
    assert "Microsoft.VSTS.Common.Affects-Reverse" in KNOWN_RELATION_TYPES
    assert "Hyperlink" in KNOWN_RELATION_TYPES
    assert "System.LinkTypes.Duplicate-Forward" in KNOWN_RELATION_TYPES
    assert "System.LinkTypes.Duplicate-Reverse" in KNOWN_RELATION_TYPES
    assert "System.LinkTypes.Remote.Dependency-Forward" in KNOWN_RELATION_TYPES
    assert "System.LinkTypes.Remote.Dependency-Reverse" in KNOWN_RELATION_TYPES
    assert "System.LinkTypes.Remote.Related" in KNOWN_RELATION_TYPES
    assert "System.LinkTypes.Related" in KNOWN_RELATION_TYPES
    assert "ArtifactLink" in KNOWN_RELATION_TYPES
    assert "AttachedFile" in KNOWN_RELATION_TYPES


@pytest.mark.parametrize("rel_type", [
    "System.LinkTypes.Duplicate-Reverse",
    "Duplicate-Reverse",
])
def test_duplicate_reverse_is_not_a_dependency_and_follows_its_local_target(rel_type: str) -> None:
    from src.core.dependency_graph import dependency_from_authoritative_relation

    edge = parse_relations_for_work_item(100, [
        _raw_relation(rel_type, "https://dev.azure.com/example/project/_apis/wit/workItems/200", name="Duplicate Of"),
    ])[0]
    assert edge.relation_kind is RelationKind.DUPLICATE
    assert edge.direction == "reverse"
    assert edge.target_kind is RelationTargetKind.WORK_ITEM
    assert edge.target_id == "200"
    assert edge.attributes == (("name", "Duplicate Of"),)
    assert dependency_from_authoritative_relation(edge, program_id="demo") is None
    result = traverse_relations((edge,), start_ids=[100], max_depth=2)
    assert result.visited_ids == frozenset({100, 200})
    assert result.errors == ()


@pytest.mark.parametrize("rel_type", [
    "System.LinkTypes.Remote.Dependency-Reverse",
    "Remote.Dependency-Reverse",
])
def test_remote_reverse_is_never_a_colliding_local_item(rel_type: str) -> None:
    from src.core.dependency_graph import dependency_from_authoritative_relation, relations_to_dependencies

    edge = parse_relations_for_work_item(100, [
        _raw_relation(rel_type, "https://other.example/project/_apis/wit/workItems/200", name="Consumes From"),
    ])[0]
    assert edge.relation_kind is RelationKind.SUCCESSOR
    assert edge.direction == "reverse"
    assert edge.target_kind is RelationTargetKind.REMOTE_WORK_ITEM
    assert edge.target_id == "200"
    assert edge.attributes == (("name", "Consumes From"),)
    assert dependency_from_authoritative_relation(edge, program_id="demo") is None
    assert relations_to_dependencies((edge,), program_id="demo") == ()
    local = _edge(200, "300")
    result = traverse_relations((edge, local), start_ids=[100], max_depth=3)
    assert result.visited_ids == frozenset({100})
    assert result.errors == ()


def test_remote_link_prefix_is_not_local_even_for_unknown_types() -> None:
    edge = parse_relations_for_work_item(100, [
        _raw_relation("System.LinkTypes.Remote.Custom-Forward", "vstfs:///WorkItemTracking/WorkItem/200"),
    ])[0]
    assert edge.relation_kind is RelationKind.UNKNOWN
    assert edge.target_kind is RelationTargetKind.REMOTE_WORK_ITEM
    assert "remote_work_item:200" in relation_quarantine_errors((edge,))[0].message
    assert traverse_relations((edge,), start_ids=[100]).visited_ids == frozenset({100})


def test_provider_relation_inventory_is_complete_for_system_types() -> None:
    provider_system_types = {
        "System.LinkTypes.Remote.Dependency-Forward", "System.LinkTypes.Remote.Dependency-Reverse",
        "System.LinkTypes.Duplicate-Forward", "System.LinkTypes.Duplicate-Reverse",
        "System.LinkTypes.Dependency-Forward", "System.LinkTypes.Dependency-Reverse",
        "System.LinkTypes.Hierarchy-Forward", "System.LinkTypes.Hierarchy-Reverse",
        "System.LinkTypes.Related", "System.LinkTypes.Remote.Related",
    }
    assert provider_system_types <= KNOWN_RELATION_TYPES
    assert "System.LinkTypes.Remote.Custom-Forward" not in KNOWN_RELATION_TYPES


def test_relation_inventory_version_does_not_change_checkpoint_fingerprints() -> None:
    import json
    import sqlite3

    from src.core.ado_hydration import _relation_checkpoint_advances
    from src.core.ado_hydration_checkpoints import (
        HydrationSubresource, advance_checkpoint, ensure_checkpoint_table, read_checkpoints,
    )

    raw = [{"id": 100, "relations": [
        _raw_relation("System.LinkTypes.Remote.Dependency-Reverse", "https://other.example/_apis/wit/workItems/200"),
        _raw_relation("System.LinkTypes.Duplicate-Reverse", "vstfs:///WorkItemTracking/WorkItem/300"),
    ]}]
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    ensure_checkpoint_table(conn)
    now = datetime(2026, 12, 24, tzinfo=timezone.utc)
    initial = _relation_checkpoint_advances(raw, {100}, "default", {})
    assert len(initial) == 2
    conn.execute("BEGIN")
    for advance in initial:
        advance_checkpoint(conn, advance, provider_instance_id="default", at=now)
    conn.commit()
    checkpoints = read_checkpoints(conn, "default", (100,), at=now)
    after = _relation_checkpoint_advances(raw, {100}, "default", checkpoints)
    assert [advance.cursor for advance in after] == [advance.cursor for advance in initial]
    assert [advance.expected_cursor for advance in after] == [advance.cursor for advance in initial]
    assert all(advance.expected_state == "current" for advance in after)
    assert checkpoints[(100, HydrationSubresource.RELATIONS)].state == "current"
    assert checkpoints[(100, HydrationSubresource.RELATIONS)].schema_version == 2
    records = json.loads(checkpoints[(100, HydrationSubresource.RELATIONS)].evidence_json)["records"]
    assert records == sorted([[relation["rel"], relation["url"]] for relation in raw[0]["relations"]])
    conn.execute("BEGIN")
    for advance in after:
        advance_checkpoint(conn, advance, provider_instance_id="default", at=now)
    conn.commit()
    assert read_checkpoints(conn, "default", (100,), at=now)[(100, HydrationSubresource.RELATIONS)].cursor == initial[0].cursor


def test_relation_inventory_version_leaves_persisted_dependency_facts_unchanged(tmp_path: Path) -> None:
    from src.core.dependency_graph import sync_authoritative_relation_dependencies
    from src.core.program_fact_store import load_program_facts

    programs_root = tmp_path / "programs"
    (programs_root / "acme").mkdir(parents=True)
    local = parse_relations_for_work_item(100, [
        _raw_relation("System.LinkTypes.Dependency-Forward", "vstfs:///WorkItemTracking/WorkItem/200"),
    ])
    sync_authoritative_relation_dependencies("acme", local, programs_root=programs_root)
    db_root = tmp_path / "vertex-db"
    before = load_program_facts("acme", db_root=db_root, programs_root=programs_root)
    assert len(before.facts) == 1
    assert before.facts[0].entity_refs == ("DEPENDENCY:ado-relation-200-blocks-100",)

    reviewed = parse_relations_for_work_item(100, [
        _raw_relation("System.LinkTypes.Remote.Dependency-Reverse", "https://other.example/_apis/wit/workItems/200"),
        _raw_relation("System.LinkTypes.Duplicate-Reverse", "vstfs:///WorkItemTracking/WorkItem/200"),
    ])
    sync_authoritative_relation_dependencies("acme", (*local, *reviewed), programs_root=programs_root)
    after = load_program_facts("acme", db_root=db_root, programs_root=programs_root)
    assert len(after.facts) == 1
    assert after.facts[0].natural_key == before.facts[0].natural_key
    assert after.facts[0].lifecycle_state == before.facts[0].lifecycle_state
    assert after.facts[0].payload == before.facts[0].payload


def test_scope_with_only_reviewed_duplicate_and_remote_links_is_full(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    from src.commands import gather
    from src.commands.gather_pipeline.models import GatherArtifacts
    from src.core.gather_run_manifest import RequiredScopeStatus, resolve_latest_committed_manifest
    from src.core.integration_types import DiscoveryQueryResult

    now = datetime(2026, 12, 24, tzinfo=timezone.utc)
    edges = parse_relations_for_work_item(100, [
        _raw_relation("System.LinkTypes.Duplicate-Reverse", "vstfs:///WorkItemTracking/WorkItem/200"),
        _raw_relation("System.LinkTypes.Remote.Dependency-Reverse", "https://other.example/_apis/wit/workItems/200"),
    ])
    traversal = traverse_relations(edges, start_ids=[100])
    artifacts = GatherArtifacts(
        program_id="acme", scanned_items=1, discovered_signals=0, new_signals=0,
        pending_review=0, trajectory_updates=0, auto_reviews_written=0, ado_calls=1,
        integration_errors=traversal.errors,
        ado_query_results=(DiscoveryQueryResult(
            query_id="scope", scope_id="slice:scope", wiql_hash="a" * 64, captured_at=now,
            raw_count=1, membership_ids=("100",), membership_hash="b" * 64,
            cap_reached=False, completeness_state="FULL", page_count=1,
        ),),
    )
    monkeypatch.setattr(gather, "_gather_program_impl", lambda *_args, **_kwargs: artifacts)
    from tests.support.gather_config_fixture import seed_gather_program
    seed_gather_program(tmp_path)
    assert traversal.errors == ()
    gather.gather_program("acme", as_of=now, programs_root=tmp_path)
    manifest = resolve_latest_committed_manifest("acme", programs_root=tmp_path)
    assert manifest is not None
    assert manifest.required_scope_status is RequiredScopeStatus.FULL
    assert gather._semantic_gather_exit_code(artifacts) == 0


def test_synthetic_relation_aliases_are_typed() -> None:
    affects = parse_relations_for_work_item(
        91000003,
        [_raw_relation(
            "Microsoft.VSTS.Common.Affects-Reverse",
            "vstfs:///WorkItemTracking/WorkItem/91000004",
        )],
    )[0]
    hyperlink = parse_relations_for_work_item(
        91000005,
        [_raw_relation(
            "Hyperlink",
            "https://example.invalid/incidents/91000006",
        )],
    )[0]

    assert affects.relation_kind is RelationKind.AFFECTS
    assert affects.direction == "reverse"
    assert hyperlink.relation_kind is RelationKind.EXTERNAL_LINK
    assert hyperlink.target_kind is RelationTargetKind.EXTERNAL
    assert relation_quarantine_errors((affects, hyperlink)) == ()


def test_unrecognized_relation_type_is_unknown_but_raw_name_preserved_for_visibility() -> None:
    # "Quarantine" per Sec 8.3.2: never absent-by-fixture -- the raw name
    # must stay inspectable on the edge even when unrecognized.
    edges = parse_relations_for_work_item(
        200, [_raw_relation("System.LinkTypes.Custom-Forward", "vstfs:///WorkItemTracking/WorkItem/1")],
    )
    assert edges[0].relation_kind is RelationKind.UNKNOWN
    assert edges[0].rel_type_name == "System.LinkTypes.Custom-Forward"
    assert "System.LinkTypes.Custom-Forward" not in KNOWN_RELATION_TYPES


@pytest.mark.parametrize(
    ("rel_type", "expected_kind"),
    [
        ("Microsoft.VSTS.Common.Affects-Forward", RelationKind.AFFECTS),
        ("System.LinkTypes.Duplicate-Forward", RelationKind.DUPLICATE),
    ],
)
def test_reviewed_non_dependency_relation_types_preserve_distinct_semantics(
    rel_type: str,
    expected_kind: RelationKind,
) -> None:
    edge = parse_relations_for_work_item(
        200,
        [_raw_relation(rel_type, "vstfs:///WorkItemTracking/WorkItem/201")],
    )[0]

    assert edge.relation_kind is expected_kind
    assert edge.direction == "forward"
    assert edge.rel_type_name == rel_type
    assert edge.target_kind is RelationTargetKind.WORK_ITEM
    assert edge.target_id == "201"


def test_attached_file_relation_is_typed_without_work_item_traversal() -> None:
    url = (
        "https://dev.azure.com/example/_apis/wit/attachments/"
        "71e17da9-b956-4dff-b390-38d7026abf7e"
    )
    edge = parse_relations_for_work_item(
        91000007,
        [_raw_relation("AttachedFile", url)],
    )[0]

    assert edge.relation_kind is RelationKind.ARTIFACT_LINK
    assert edge.target_kind is RelationTargetKind.EXTERNAL
    assert edge.target_id == url
    result = traverse_relations((edge,), start_ids=[91000007])
    assert result.visited_ids == frozenset({91000007})
    assert result.errors == ()


@pytest.mark.parametrize(
    ("rel_type", "expected_kind"),
    [
        ("System.LinkTypes.Remote.Related", RelationKind.RELATED),
        ("System.LinkTypes.Remote.Dependency-Forward", RelationKind.PREDECESSOR),
    ],
)
def test_remote_relation_types_preserve_target_without_hydrating_numeric_id(
    rel_type: str,
    expected_kind: RelationKind,
) -> None:
    from src.core.dependency_graph import dependency_from_authoritative_relation

    edge = parse_relations_for_work_item(
        200,
        [_raw_relation(rel_type, "vstfs:///WorkItemTracking/WorkItem/64167")],
    )[0]

    assert edge.relation_kind is expected_kind
    assert edge.target_kind is RelationTargetKind.REMOTE_WORK_ITEM
    assert edge.target_id == "64167"
    assert dependency_from_authoritative_relation(edge, program_id="acme") is None
    result = traverse_relations((edge,), start_ids=[200], max_depth=3)
    assert len(result.edges) == 1
    assert result.edges[0].rel_type_name == rel_type
    assert result.edges[0].depth == 1
    assert result.visited_ids == frozenset({200})
    assert result.errors == ()


def test_artifact_and_external_links_classified() -> None:
    edges = parse_relations_for_work_item(
        300,
        [
            _raw_relation("System.LinkTypes.ArtifactLink", "vstfs:///Git/Commit/repo/abc123"),
            _raw_relation("System.LinkTypes.ExternalLink", "https://example.com/pull/42"),
        ],
    )
    assert edges[0].relation_kind is RelationKind.ARTIFACT_LINK
    assert edges[0].target_kind is RelationTargetKind.ARTIFACT
    assert edges[0].target_type == "Git"  # vstfs:///Git/Commit/... -> category "Git"
    assert edges[1].relation_kind is RelationKind.EXTERNAL_LINK
    assert edges[1].target_kind is RelationTargetKind.EXTERNAL


def test_unknown_rel_preserved_not_dropped() -> None:
    edges = parse_relations_for_work_item(
        400,
        [_raw_relation("System.LinkTypes.Custom-Forward", "vstfs:///WorkItemTracking/WorkItem/401")],
    )
    assert len(edges) == 1
    assert edges[0].relation_kind is RelationKind.UNKNOWN
    assert edges[0].rel_type_name == "System.LinkTypes.Custom-Forward"


@pytest.mark.parametrize("rel_type", [
    "System.LinkTypes.Affects-Reverse",
    "Custom.Dependency-Forward",
    "CustomDependencySuccessor",
])
def test_unknown_relation_is_quarantined_without_traversal_or_dependency_guessing(rel_type: str) -> None:
    from src.core.dependency_graph import dependency_from_authoritative_relation

    edges = parse_relations_for_work_item(
        100, [_raw_relation(rel_type, "vstfs:///WorkItemTracking/WorkItem/200")],
    )
    assert edges[0].relation_kind is RelationKind.UNKNOWN
    assert dependency_from_authoritative_relation(edges[0], program_id="demo") is None
    result = traverse_relations((*edges, _edge(200, "300")), start_ids=[100], max_depth=3)
    assert result.edges == edges
    assert result.visited_ids == frozenset({100})
    assert len(result.errors) == 1
    error = result.errors[0]
    assert error.source == "ado"
    assert error.stage == "relations"
    assert error.ref_id == "100"
    assert error.ref_kind == "work_item"
    assert error.retryable is False
    assert rel_type in error.message
    assert "200" in error.message
    assert "quarantined" in error.message
    assert KNOWN_RELATION_TYPES_VERSION in error.message
    assert error.operator_action


@pytest.mark.parametrize("url", [
    "https://dev.azure.com/demo/project/_apis/wit/workItems/200",
    "vstfs:///WorkItemTracking/WorkItem/200",
])
def test_work_item_target_shapes_are_shared_with_discovery(url: str) -> None:
    edge = parse_relations_for_work_item(100, [_raw_relation("Related", url)])[0]
    assert edge.target_kind is RelationTargetKind.WORK_ITEM
    assert edge.target_id == "200"


@pytest.mark.parametrize("url", [
    "https://example.com/pull/200",
    "vstfs:///Git/Commit/200",
    "https://example.com/WorkItemTracking/WorkItem/200",
])
def test_non_work_item_numeric_targets_are_not_followed(url: str) -> None:
    edges = parse_relations_for_work_item(100, [_raw_relation("Related", url)])
    result = traverse_relations(edges, start_ids=[100])
    assert result.visited_ids == frozenset({100})


def test_malformed_external_url_does_not_hide_unknown_relation() -> None:
    edges = parse_relations_for_work_item(
        100, [_raw_relation("Custom.Related", "https://[invalid/200")],
    )
    result = traverse_relations(edges, start_ids=[100])
    assert result.visited_ids == frozenset({100})
    assert result.edges[0].target_id == "https://[invalid/200"
    assert result.edges[0].target_kind is RelationTargetKind.EXTERNAL
    assert len(result.errors) == 1
    assert "Custom.Related" in result.errors[0].message


def test_quarantine_preserves_usable_known_relations_and_depth_budget() -> None:
    edges = parse_relations_for_work_item(100, [
        _raw_relation("Microsoft.VSTS.Common.Affects-Forward", "vstfs:///WorkItemTracking/WorkItem/200"),
        _raw_relation("System.LinkTypes.Related", "vstfs:///WorkItemTracking/WorkItem/300"),
    ])
    result = traverse_relations((*edges, _edge(200, "400"), _edge(300, "500")), start_ids=[100], max_depth=2)
    assert result.visited_ids == frozenset({100, 200, 300, 400, 500})
    assert result.errors == ()
    assert result.truncation is None
    assert result.outcomes[0].status.value == "complete"


def test_shared_parser_preserves_missing_targets_and_malformed_entry_handling() -> None:
    edges = parse_relations_for_work_item(100, [
        None, {"rel": "Related"}, {"rel": "Related", "attributes": {"name": 5}},
    ])
    assert len(edges) == 2
    assert all(edge.target_kind is RelationTargetKind.EXTERNAL for edge in edges)
    assert all(edge.target_id == "" and edge.target_title is None for edge in edges)
    assert parse_relations_payload([{"relations": []}, {"id": object()}, {"id": 100}]) == ()


def test_traversal_preserves_invalid_work_item_target_without_following() -> None:
    result = traverse_relations([_edge(100, "invalid")], start_ids=[100])
    assert len(result.edges) == 1
    assert result.visited_ids == frozenset({100})
    assert result.errors == ()


def test_attributes_name_is_preserved_without_becoming_target_title() -> None:
    edges = parse_relations_for_work_item(
        500,
        [_raw_relation("System.LinkTypes.Related", "vstfs:///WorkItemTracking/WorkItem/501", name="Sibling epic")],
    )
    assert edges[0].target_title is None
    assert edges[0].attributes == (("name", "Sibling epic"),)


def test_nested_relation_attributes_are_frozen_into_tuples() -> None:
    raw = {
        "rel": "System.LinkTypes.Related",
        "url": "vstfs:///WorkItemTracking/WorkItem/502",
        "attributes": {"detail": {"source": "ado"}, "tags": ["a", {"k": "v"}]},
    }

    edges = parse_relations_for_work_item(500, [raw])

    assert edges[0].attributes == (
        ("detail", (("source", "ado"),)),
        ("tags", ("a", (("k", "v"),))),
    )


def test_missing_rel_skipped() -> None:
    edges = parse_relations_for_work_item(
        600,
        [{"url": "vstfs:///WorkItemTracking/WorkItem/601"}, {"rel": "", "url": "x"}],
    )
    assert edges == ()


def test_parse_relations_payload_batch() -> None:
    payload = [
        {
            "id": 1,
            "relations": [
                _raw_relation("System.LinkTypes.Hierarchy-Forward", "vstfs:///WorkItemTracking/WorkItem/2"),
            ],
        },
        {
            "id": 2,
            "relations": [
                _raw_relation("System.LinkTypes.Hierarchy-Reverse", "vstfs:///WorkItemTracking/WorkItem/1"),
            ],
        },
    ]
    edges = parse_relations_payload(payload)
    assert len(edges) == 2
    assert {e.source_work_item_id for e in edges} == {1, 2}


def test_parse_relations_payload_ignores_non_mapping_and_bad_ids() -> None:
    edges = parse_relations_payload([{"id": "not-a-number"}, "garbage", {"id": 9, "relations": []}])
    assert edges == ()


# --------------------------------------------------------------------------------------
# Budgeted traversal
# --------------------------------------------------------------------------------------


def _edge(src: int, target_id: str, kind: RelationKind = RelationKind.HIERARCHY_PARENT) -> WorkItemRelation:
    return WorkItemRelation(
        source_work_item_id=src,
        relation_kind=kind,
        target_kind=RelationTargetKind.WORK_ITEM,
        target_id=target_id,
        target_type=None,
        target_title=None,
        direction="forward",
        rel_type_name="System.LinkTypes.Hierarchy-Forward",
    )


def test_depth_one_traversal_collects_only_direct_neighbours() -> None:
    # 1 -> 2 -> 3
    relations = [_edge(1, "2"), _edge(2, "3")]
    result = traverse_relations(relations, start_ids=[1], max_depth=1)
    assert {e.source_work_item_id for e in result.edges} == {1}
    assert result.visited_ids == frozenset({1, 2})  # 2 is a target, visited
    assert result.truncation is None


def test_depth_two_follows_chain() -> None:
    relations = [_edge(1, "2"), _edge(2, "3"), _edge(3, "4")]
    result = traverse_relations(relations, start_ids=[1], max_depth=2)
    visited = result.visited_ids
    assert 1 in visited and 2 in visited and 3 in visited
    # 4 is only reachable from 3 at depth 2; 3 is enqueued at depth 1,
    # its edges collected at depth 1 -> targets enqueued at depth 2, but
    # depth 2 nodes do not expand further (depth >= max_depth).
    assert all(e.depth <= 2 for e in result.edges)


def test_cycle_protection_visits_each_node_once() -> None:
    # 1 <-> 2 (mutual edges form a cycle)
    relations = [_edge(1, "2"), _edge(2, "1")]
    result = traverse_relations(relations, start_ids=[1], max_depth=5)
    assert result.visited_ids == frozenset({1, 2})


def test_repeated_node_not_revisited() -> None:
    # 1 -> 2, 1 -> 3, 2 -> 3 (3 reachable two ways)
    relations = [_edge(1, "2"), _edge(1, "3"), _edge(2, "3")]
    result = traverse_relations(relations, start_ids=[1], max_depth=3)
    # 3 visited once even though two edges point at it
    sources_to_three = [e for e in result.edges if e.target_id == "3"]
    # both edges are collected (they're distinct edges), but 3 expands once
    assert len(sources_to_three) <= 2
    assert 3 in result.visited_ids


def test_max_nodes_truncation() -> None:
    relations = [_edge(i, str(i + 1)) for i in range(1, 20)]
    result = traverse_relations(relations, start_ids=[1], max_depth=50, max_nodes=3)
    assert result.truncation is not None
    assert isinstance(result.truncation, PaginationOutcome)
    assert result.truncation.is_truncated is True
    assert result.outcomes[0].status.value == "truncated"


def test_max_edges_truncation() -> None:
    # fan-out: node 1 -> many targets
    relations = [_edge(1, str(t)) for t in range(100, 120)]
    result = traverse_relations(relations, start_ids=[1], max_depth=1, max_edges=5)
    assert result.truncation is not None
    assert result.truncation.is_truncated is True
    assert len(result.edges) <= 5


def test_traversal_non_workitem_targets_not_followed() -> None:
    # An artifact link target is not a work-item id; traversal should not enqueue it.
    artifact_edge = WorkItemRelation(
        source_work_item_id=1,
        relation_kind=RelationKind.ARTIFACT_LINK,
        target_kind=RelationTargetKind.ARTIFACT,
        target_id="vstfs:///Git/Commit/x",
        target_type="Commit",
        target_title=None,
        direction="forward",
        rel_type_name="System.LinkTypes.ArtifactLink",
    )
    result = traverse_relations([artifact_edge], start_ids=[1], max_depth=3)
    assert result.visited_ids == frozenset({1})


def test_empty_relations_returns_empty() -> None:
    result = traverse_relations([], start_ids=[1], max_depth=3)
    assert result.edges == ()
    assert 1 in result.visited_ids
    assert result.truncation is None
