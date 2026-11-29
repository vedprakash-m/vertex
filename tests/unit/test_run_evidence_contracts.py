from dataclasses import FrozenInstanceError, asdict, fields, replace
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, cast

import pytest

from src.core.exceptions import ConfigError
from src.core.manifest_writer import (
    build_run_evidence_snapshot,
    build_run_manifest,
    hash_jsonable,
    load_run_evidence_snapshot,
    validate_run_evidence_snapshot,
)
from src.core.gather_run_manifest import GatherRunManifest, GatherRunStatus, QueryResultEntry, RequiredScopeStatus
from src.core.models import EditionType, EvidenceBinding, RiskLevel, RunEvidenceSnapshot, Snapshot, SnapshotItem, SourceScopeContract
from src.core.program_fact_store import (
    FactLifecycleState, FactPrecedence, FactReviewState,
    FactSnapshotPin, ProgramFactRevision, ProgramFactSnapshot, fact_snapshot_content_sha256,
)


def _fact(revision_id="revision", entity_refs=("PROGRAM:fixture",)):
    return ProgramFactRevision(
        revision_id=revision_id, fact_id=f"fact-{revision_id}", program_id="fixture",
        natural_key=revision_id, fact_type="judgment", scope="program",
        entity_refs=entity_refs, payload={"state": "accepted"}, source_signal_ids=(),
        confidence="high", precedence=FactPrecedence.ACTIVE_PM_JUDGMENT,
        review_state=FactReviewState.ACCEPTED, lifecycle_state=FactLifecycleState.ACTIVE,
        valid_from=None, valid_until=None, recorded_at=datetime(2026, 5, 5, tzinfo=timezone.utc),
        superseded_at=None, projection_history=(), proposed_against_revision_id=None,
        created_by="test",
    )


def _capture_inputs(*, ids=(2, 1), queries=(), facts=()):
    clock = datetime(2026, 5, 5, tzinfo=timezone.utc)
    pin = FactSnapshotPin(
        "pfs_original", "fixture", clock, None, len(facts), {}, 2, fact_snapshot_content_sha256(facts),
    )
    snapshot = ProgramFactSnapshot("fixture", clock, cast(tuple[ProgramFactRevision, ...], facts), clock)
    report = Snapshot(7, clock, clock, EditionType.DETAILED, tuple(
        SnapshotItem(item_id, "Task", "Synthetic", "Active", None, "Area", None, RiskLevel.LOW, [])
        for item_id in ids
    ), ())
    gather = GatherRunManifest(
        run_id="gather", status=GatherRunStatus.COMMITTED, program_id="fixture",
        actor_identity_type="interactive", lease_owner="test", lease_fencing_token=1,
        started_at=clock, scope_as_of=clock, required_scope_status=RequiredScopeStatus.FULL,
        manifest_hash="gather-hash", query_results=cast(tuple[QueryResultEntry, ...], queries),
    )
    manifest = build_run_manifest(
        "manifest", 7, "fixture", clock, clock, {}, report, "", "", 0, 0, 0.0, {}, {}, None,
        gather_run_id="gather", gather_run_hash="gather-hash",
    )
    return pin, snapshot, gather, manifest, report


def _capture(**kwargs):
    return build_run_evidence_snapshot(
        *_capture_inputs(**kwargs),
        effective_family_modes=(("judgment", "primary"), ("workitem.state", "shadow")),
    )


def _wire(capture):
    payload = {
        "config_hash": capture.config_hash, "snapshot_hash": capture.report_snapshot_hash,
        "gather_run_id": capture.gather_run_id, "gather_run_hash": capture.gather_run_hash,
        "metadata": {"run_evidence_snapshot": asdict(capture)},
    }
    draft = {
        "program_fact_snapshot": {"snapshot_id": capture.fact_snapshot_id, "program_id": capture.program_id},
        "gather_run_id": capture.gather_run_id, "gather_run_hash": capture.gather_run_hash,
        "run_evidence_snapshot_sha256": capture.sha256,
    }
    return payload, draft


def test_minimal_capture_round_trip_and_integrity():
    capture = _capture()
    assert sum(len(fields(model)) for model in (SourceScopeContract, EvidenceBinding, RunEvidenceSnapshot)) == 25
    assert capture.capture_state == "unqualified_capture"
    assert capture.schema_version == "run-evidence-capture.v3"
    assert capture.effective_family_modes == (("judgment", "primary"), ("workitem.state", "shadow"))
    assert capture.source_scope_sha256.startswith("sha256:")
    assert capture.binding_set_sha256.startswith("sha256:")
    assert capture.selector_sha256.startswith("sha256:")
    assert capture.fetched_item_ids == (1, 2)
    payload, draft = _wire(capture)
    assert load_run_evidence_snapshot(payload, draft) == capture
    with pytest.raises(FrozenInstanceError):
        capture.program_id = "other"


@pytest.mark.parametrize("field,value", [
    ("schema_version", "other"), ("capture_state", "qualified"), ("limitations", ()),
    ("sha256", "bad"), ("as_of", datetime(2026, 5, 5)), ("fetched_item_ids", (True,)),
    ("fetched_item_ids", (1, 1)), ("fetched_item_ids", (-1,)), ("program_id", ""),
    ("source_scopes", ({"query_id": "q", "scope_id": "s", "query_hash": "h"},
                       {"query_id": "q", "scope_id": "s", "query_hash": "other"})),
])
def test_invalid_declared_capture_fails(field, value):
    payload, draft = _wire(_capture())
    payload["metadata"]["run_evidence_snapshot"][field] = value
    with pytest.raises(ConfigError):
        load_run_evidence_snapshot(payload, draft)


@pytest.mark.parametrize("location,field,value", [
    ("draft", "run_evidence_snapshot_sha256", None),
    ("draft", "gather_run_id", "other"),
    ("payload", "config_hash", "other"),
    ("payload", "snapshot_hash", "other"),
    ("payload", "gather_run_hash", "other"),
    ("draft", "program_fact_snapshot", {"snapshot_id": "other", "program_id": "fixture"}),
    ("draft", "program_fact_snapshot", {"snapshot_id": "pfs_original", "program_id": "other"}),
])
def test_capture_reference_and_alias_mismatch_fails(location, field, value):
    payload, draft = _wire(_capture())
    (draft if location == "draft" else payload)[field] = value
    with pytest.raises(ConfigError):
        load_run_evidence_snapshot(payload, draft)


def test_declarations_are_not_observed_membership_or_evaluated_bindings():
    query = SimpleNamespace(query_id="q", scope_id="s", wiql_hash="query", membership_ids=("1", "2"))
    fact = _fact()
    first = _capture(queries=(query,), facts=(fact,))
    second = _capture(ids=(2, 1), queries=(SimpleNamespace(
        query_id="q", scope_id="s", wiql_hash="query", membership_ids=("2", "1"),
    ),), facts=(fact,))
    assert first.source_scopes == second.source_scopes == (SourceScopeContract("q", "s", "query"),)
    assert first.sha256 == second.sha256
    assert first.binding_declarations == (EvidenceBinding("revision", ("PROGRAM:fixture",)),)
    assert "binding_unevaluated" in first.limitations
    assert not hasattr(first.binding_declarations[0], "accepted")
    assert _capture(facts=(_fact("empty", ()),)).binding_declarations[0].entity_refs == ()


def test_builder_refuses_rendered_items_outside_captured_source_scopes():
    query = QueryResultEntry(
        query_id="q", scope_id="scope", wiql_hash="query",
        captured_at=datetime(2026, 5, 5, tzinfo=timezone.utc),
        raw_count=2, membership_ids=("1", "2"), membership_hash="membership",
        cap_reached=False, completeness_state="FULL",
    )
    assert _capture(ids=(2, 1), queries=(query,), facts=(_fact(),))

    with pytest.raises(ConfigError, match="source scope membership"):
        _capture(ids=(2, 3), queries=(query,), facts=(_fact(),))


@pytest.mark.parametrize("membership_id", ("", "not-a-number", "0", "-1"))
def test_builder_refuses_invalid_source_scope_membership(membership_id):
    query = SimpleNamespace(
        query_id="q",
        scope_id="scope",
        wiql_hash="query",
        membership_ids=(membership_id,),
    )

    with pytest.raises(ConfigError, match="source scope membership is invalid"):
        _capture(queries=(query,))


def test_builder_refuses_binding_outside_rendered_source_scope_membership():
    query = QueryResultEntry(
        query_id="q", scope_id="scope", wiql_hash="query",
        captured_at=datetime(2026, 5, 5, tzinfo=timezone.utc),
        raw_count=1, membership_ids=("1",), membership_hash="membership",
        cap_reached=False, completeness_state="FULL",
    )

    with pytest.raises(ConfigError, match="source scope binding"):
        _capture(
            ids=(1,),
            queries=(query,),
            facts=(replace(_fact("wrong", ("WI:2",)), gather_run_id="gather"),),
        )


def test_builder_keeps_unstamped_authored_wi_facts_outside_current_source_bindings():
    query = QueryResultEntry(
        query_id="q", scope_id="scope", wiql_hash="query",
        captured_at=datetime(2026, 5, 5, tzinfo=timezone.utc),
        raw_count=1, membership_ids=("1",), membership_hash="membership",
        cap_reached=False, completeness_state="FULL",
    )

    capture = _capture(
        ids=(1,),
        queries=(query,),
        facts=(_fact("authored", ("WI:2",)),),
    )

    assert capture.binding_declarations == ()


def test_reader_refuses_binding_outside_captured_fetched_items():
    payload, draft = _wire(_capture(
        facts=(replace(_fact("declared", ("WI:1",)), gather_run_id="gather"),),
    ))
    raw = payload["metadata"]["run_evidence_snapshot"]
    raw["binding_declarations"][0]["entity_refs"] = ["WI:3"]
    raw.pop("sha256")
    raw["binding_set_sha256"] = hash_jsonable({
        "kind": "evidence-binding-set.v1",
        "value": raw["binding_declarations"],
    })
    raw["sha256"] = hash_jsonable(raw)
    draft["run_evidence_snapshot_sha256"] = raw["sha256"]

    with pytest.raises(ConfigError, match="capture is invalid"):
        load_run_evidence_snapshot(payload, draft)


@pytest.mark.parametrize("field,value", [
    ("content_sha256", None), ("content_sha256", "a" * 64),
    ("pinned_revision_count", 1), ("membership_version", None), ("membership_version", 1),
])
def test_builder_rejects_mismatched_pin_content_contract(field, value):
    pin, snapshot, gather, manifest, report = _capture_inputs()
    pin = replace(pin, **{field: value})
    with pytest.raises(ConfigError):
        build_run_evidence_snapshot(pin, snapshot, gather, manifest, report, effective_family_modes=())


@pytest.mark.parametrize("wiql_hash", ["", " \t"])
@pytest.mark.parametrize("state", ["ERROR", "FULL", "PARTIAL"])
def test_builder_diagnoses_unavailable_query_identity_without_admitting_capture(wiql_hash, state):
    row = QueryResultEntry(
        query_id="query", scope_id="scope", wiql_hash=wiql_hash,
        captured_at=datetime(2026, 5, 5, tzinfo=timezone.utc), raw_count=0,
        membership_ids=(), membership_hash="empty-membership", cap_reached=False,
        completeness_state=state, failure_category="missing_wiql" if state == "ERROR" else None,
    )
    inputs = _capture_inputs(queries=(row,))
    with pytest.raises(ConfigError, match="saved-query identity is unavailable.*Inspect failed gather diagnostics"):
        build_run_evidence_snapshot(*inputs, effective_family_modes=())
    assert inputs[2].query_results == (row,)
    assert inputs[2].query_results[0].wiql_hash == wiql_hash


@pytest.mark.parametrize("state", ["ERROR", "FULL", "PARTIAL"])
def test_builder_retains_existing_hash_present_query_behavior(state):
    row = QueryResultEntry(
        query_id="query", scope_id="scope", wiql_hash="known-query-hash",
        captured_at=datetime(2026, 5, 5, tzinfo=timezone.utc), raw_count=0,
        membership_ids=(), membership_hash="empty-membership", cap_reached=False,
        completeness_state=state, failure_category="query_error" if state == "ERROR" else None,
    )
    capture = _capture(ids=(), queries=(row,))
    assert capture.source_scopes == (SourceScopeContract("query", "scope", "known-query-hash"),)
    assert capture.capture_state == "unqualified_capture"


@pytest.mark.parametrize("field,value", [
    ("payload", {"state": "changed"}),
    ("entity_refs", ("PROGRAM:other",)),
    ("revision_id", "substituted"),
])
def test_builder_rejects_same_count_substituted_fact_content(field, value):
    pin, snapshot, gather, manifest, report = _capture_inputs(facts=(_fact(),))
    snapshot = replace(snapshot, facts=(replace(snapshot.facts[0], **{field: value}),))
    with pytest.raises(ConfigError, match="retained fact"):
        build_run_evidence_snapshot(pin, snapshot, gather, manifest, report, effective_family_modes=())


def test_builder_rejects_in_place_retained_payload_mutation():
    pin, snapshot, gather, manifest, report = _capture_inputs(facts=(_fact(),))
    snapshot.facts[0].payload["state"] = "changed"
    with pytest.raises(ConfigError, match="retained fact"):
        build_run_evidence_snapshot(pin, snapshot, gather, manifest, report, effective_family_modes=())


def test_retained_content_hash_preserves_order_independent_capture():
    first, second = _fact("first"), _fact("second")
    assert _capture(facts=(first, second)) == _capture(facts=(second, first))


def test_absent_capture_is_legacy_but_one_sided_reference_is_not():
    assert load_run_evidence_snapshot({}, {}) is None
    assert load_run_evidence_snapshot({}, {"run_evidence_snapshot_sha256": None}) is None
    with pytest.raises(ConfigError):
        load_run_evidence_snapshot({}, {"run_evidence_snapshot_sha256": "declared"})
    with pytest.raises(ConfigError):
        load_run_evidence_snapshot({"metadata": {"run_evidence_snapshot": None}}, {})
    with pytest.raises(ConfigError):
        load_run_evidence_snapshot({"metadata": ["invalid"]}, {})


def test_v1_capture_remains_readable_without_selector_identity():
    capture = _capture()
    payload, draft = _wire(capture)
    raw = payload["metadata"]["run_evidence_snapshot"]
    for key in ("source_scope_sha256", "binding_set_sha256", "selector_sha256"):
        raw.pop(key)
    raw.pop("effective_family_modes")
    raw["schema_version"] = "run-evidence-capture.v1"
    raw.pop("sha256")
    raw["sha256"] = hash_jsonable(raw)
    draft["run_evidence_snapshot_sha256"] = raw["sha256"]
    loaded = load_run_evidence_snapshot(payload, draft)
    assert loaded is not None
    assert loaded.schema_version == "run-evidence-capture.v1"
    assert loaded.effective_family_modes == ()


def test_v2_capture_without_observed_selectors_remains_readable_unbound():
    payload, draft = _wire(_capture())
    raw = payload["metadata"]["run_evidence_snapshot"]
    for key in ("source_scope_sha256", "binding_set_sha256", "selector_sha256"):
        raw.pop(key)
    raw["schema_version"] = "run-evidence-capture.v2"
    raw["effective_family_modes"] = []
    raw.pop("sha256")
    raw["sha256"] = hash_jsonable(raw)
    draft["run_evidence_snapshot_sha256"] = raw["sha256"]

    loaded = load_run_evidence_snapshot(payload, draft)

    assert loaded is not None
    assert loaded.schema_version == "run-evidence-capture.v2"
    assert loaded.effective_family_modes == ()


@pytest.mark.parametrize(
    "field",
    ("source_scope_sha256", "binding_set_sha256", "selector_sha256"),
)
def test_v3_selector_identity_refuses_rebound_substitution(field):
    payload, draft = _wire(_capture(queries=(
        SimpleNamespace(
            query_id="q", scope_id="s", wiql_hash="query",
            membership_ids=("1", "2"),
        ),
    ), facts=(_fact(),)))
    raw = payload["metadata"]["run_evidence_snapshot"]
    raw[field] = "sha256:" + "0" * 64
    raw.pop("sha256")
    raw["sha256"] = hash_jsonable(raw)
    draft["run_evidence_snapshot_sha256"] = raw["sha256"]

    with pytest.raises(ConfigError, match="capture is invalid"):
        load_run_evidence_snapshot(payload, draft)


@pytest.mark.parametrize(
    "wrong_ref",
    ("PROGRAM:other", "program:other"),
)
def test_builder_rejects_fact_binding_for_wrong_program_entity(wrong_ref):
    with pytest.raises(ConfigError, match="entity"):
        _capture(facts=(_fact("wrong", (wrong_ref,)),))


def test_selector_identities_are_order_independent_and_set_separated():
    first_query = SimpleNamespace(
        query_id="q1", scope_id="s1", wiql_hash="h1", membership_ids=("1",)
    )
    second_query = SimpleNamespace(
        query_id="q2", scope_id="s2", wiql_hash="h2", membership_ids=("2",)
    )
    first_fact, second_fact = _fact("first"), _fact("second")
    left = _capture(queries=(first_query, second_query), facts=(first_fact, second_fact))
    right = _capture(queries=(second_query, first_query), facts=(second_fact, first_fact))

    assert left.source_scope_sha256 == right.source_scope_sha256
    assert left.binding_set_sha256 == right.binding_set_sha256
    assert left.selector_sha256 == right.selector_sha256
    assert len({
        left.source_scope_sha256,
        left.binding_set_sha256,
        left.selector_sha256,
    }) == 3


@pytest.mark.parametrize("modes", [
    (("judgment", "legacy"), ("judgment", "primary"), ("workitem.state", "shadow")),
    (("judgment", "primary"), ("workitem.state", "legacy"), ("workitem.state", "shadow")),
    (("judgment", "legacy"), ("judgment", "primary"), ("workitem.state", "legacy"), ("workitem.state", "shadow")),
])
@pytest.mark.parametrize("entry", ["builder", "validator", "reader"])
def test_capture_rejects_conflicting_modes_for_one_family(modes, entry):
    if entry == "builder":
        with pytest.raises(ConfigError, match="capture is invalid"):
            build_run_evidence_snapshot(*_capture_inputs(), effective_family_modes=modes)
        return
    capture = replace(_capture(), effective_family_modes=modes, sha256="")
    content = asdict(capture)
    content.pop("sha256")
    capture = replace(capture, sha256=hash_jsonable(content))
    with pytest.raises(ConfigError, match="capture is invalid"):
        if entry == "validator":
            validate_run_evidence_snapshot(capture)
        else:
            load_run_evidence_snapshot(*_wire(capture))


@pytest.mark.parametrize("modes", [
    [["judgment"]],
    [["judgment", "legacy", "extra"]],
    [["judgment", "legacy"], ["judgment", "legacy"]],
    [["judgment", "legacy"], ["unknown", "primary"]],
    [["judgment", "unknown"]],
    [["workitem.state", "legacy"], ["judgment", "legacy"]],
])
def test_reader_rejects_other_invalid_selector_shapes(modes):
    payload, draft = _wire(_capture())
    raw = payload["metadata"]["run_evidence_snapshot"]
    raw["effective_family_modes"] = modes
    raw.pop("sha256")
    raw["sha256"] = hash_jsonable(raw)
    draft["run_evidence_snapshot_sha256"] = raw["sha256"]
    with pytest.raises(ConfigError, match="capture is invalid"):
        load_run_evidence_snapshot(payload, draft)


@pytest.mark.parametrize("modes", [
    (),
    (("judgment", "legacy"),),
    (("workitem.state", "primary"),),
    (("workitem.state", "shadow"), ("judgment", "primary")),
])
def test_builder_preserves_valid_empty_partial_and_unsorted_selectors(modes):
    capture = build_run_evidence_snapshot(*_capture_inputs(), effective_family_modes=modes)
    assert capture.effective_family_modes == tuple(sorted(modes))
    payload, draft = _wire(capture)
    assert load_run_evidence_snapshot(payload, draft) == capture


def test_builder_rejects_missing_or_foreign_retained_facts():
    clock = datetime(2026, 5, 5, tzinfo=timezone.utc)
    pin = SimpleNamespace(program_id="fixture")
    for snapshot in (None, SimpleNamespace(program_id="other", as_of=clock)):
        with pytest.raises(ConfigError):
            build_run_evidence_snapshot(
                cast(Any, pin), cast(Any, snapshot), None, cast(Any, None), cast(Any, None),
                effective_family_modes=(),
            )


def test_capture_requires_exact_wire_fields():
    payload, draft = _wire(_capture())
    del payload["metadata"]["run_evidence_snapshot"]["config_hash"]
    with pytest.raises(ConfigError):
        load_run_evidence_snapshot(payload, draft)
