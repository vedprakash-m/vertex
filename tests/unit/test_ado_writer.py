from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import portalocker
import pytest
import yaml

from src.commands.ado import apply_ado_proposal
from src.core.actuation_outbox import (
    DispatchResult,
    create_task_idempotency_key,
    enqueue_create_task_intent,
    outbox_db_path,
)
from src.core.ado_client import ADOClient
from src.core.ado_write_gateway import AdoWriteRefused
from src.core.actuation_approval_store import _APPROVAL_SCHEMA_SQL
from src.core._db import open_program_db_with_retry
from src.core.ado_proposal import ADOUpdateEntry, ADOUpdateProposal, ProposalManifestLockedError, proposal_from_document, read_proposal_manifest, write_proposal_manifest
from src.core.exceptions import AuthError, CredentialExpired, MutationOutcomeUnknown, QueryError, QueryTimeoutError
from src.core.integration_types import PaginationOutcome
from src.core.journal import load_latest_review_decisions, read_signals
from src.core.models_v2 import ADOConfig, Program
from src.core.operation_capabilities import (
    normalize_semantic_payload,
    semantic_effect_key,
)
from src.core.sqlite_stores import SQLiteSignalStore
from src.m365.ado_writer import (
    ADOApplyArtifacts,
    ADOWriter,
    _build_create_task_relations_patch,
    _create_remote_tags,
    _field_values_from_patch,
)
from tests.support.actuation_reconciliation import synthetic_completed_reconciliation


def test_field_diff_excludes_nonfield_relations() -> None:
    assert _field_values_from_patch(
        [
            {"op": "add", "path": "/fields/System.Title", "value": "Synthetic"},
            {"op": "add", "path": "/relations/-", "value": {"rel": "parent"}},
        ]
    ) == (("System.Title", "Synthetic"),)


def _apply_ado_proposal_with_fake_client(
    proposal_reference: str,
    *,
    applied_at: datetime,
    programs_root: Path,
    program: Program,
    client: _FakeADOClient,
) -> ADOApplyArtifacts:
    def program_loader(program_id: str, root: Path) -> tuple[Program, tuple[Any, ...]]:
        assert program_id == program.id
        assert root == programs_root
        return program, ()

    def client_factory(loaded_program: Program) -> _FakeADOClient:
        assert loaded_program is program
        return client

    return apply_ado_proposal(
        proposal_reference,
        applied_at=applied_at,
        programs_root=programs_root,
        program_loader=program_loader,
        client_factory=client_factory,
    )


def _comment_program() -> Program:
    return Program(
        schema_version="2.0",
        id="demo",
        name="Demo",
        ado=ADOConfig(
            organization="your-org",
            project="One",
            area_paths=("One\\Demo",),
            work_item_types=("Task",),
            excluded_states=(),
            date_window_days=30,
        ),
    )


def _authorized_create_effect() -> dict[str, Any]:
    observed_at = "2026-05-13T18:00:00+00:00"
    return {
        "program_id": "demo",
        "intent_id": "intent-1",
        "approval_id": "approval-1",
        "provider": "ado",
        "tenant_id": "fixture",
        "project": "One",
        "operation": "create_task.v1",
        "target_identity": "One:new",
        "desired_value": {
            "System.Title": "Synthetic",
            "System.Tags": "vertex-intent-intent-1",
        },
        "execution_principal": "operator:fixture",
        "audience_manifest": {
            "generated_at": observed_at,
            "program_id": "demo",
            "entries": [],
        },
        "intended_recipients": [],
        "preflight_revision": 1,
        "precondition_observed_at": observed_at,
        "evidence_version": "synthetic-evidence-v1",
        "policy_version": "synthetic-policy-v1",
        "rollback_mechanism": "none",
    }


def _qualified_create_payload() -> dict[str, Any]:
    return {
        "program_id": "demo",
        "org": "fixture",
        "project": "One",
        "title": "Synthetic",
        "tags": "vertex-intent-intent-1",
        "operation_intent_id": "intent-1",
        "authorized_effect": _authorized_create_effect(),
    }


@pytest.mark.parametrize("response", [{}, {"id": None}, {"id": True}, {"id": 0}, {"id": -1}, {"id": "42"}, {"id": 1.5}])
def test_create_callback_invalid_acknowledgement_is_uncertain(tmp_path, monkeypatch, response) -> None:
    from types import SimpleNamespace

    writer = ADOWriter(SimpleNamespace(
        organization="fixture",
        project="One",
        _rest_base_url="https://example.invalid/",
        _vertex_synthetic_provider=True,
    ), programs_root=tmp_path)
    calls = []

    def respond(*args, **kwargs):
        calls.append((args, kwargs))
        return response

    monkeypatch.setattr(writer, "_dispatch_write_operation", respond)
    result = writer._dispatch_create_task_outbox_entry(SimpleNamespace(
        payload_json=json.dumps(_qualified_create_payload()),
        outbox_id="fixture-outbox",
        attempt_count=1,
    ))
    assert result.succeeded is False and result.uncertain is True
    assert result.remote_id is None and len(calls) == 1


def test_create_callback_hashes_actual_success_response(tmp_path, monkeypatch) -> None:
    import hashlib
    from types import SimpleNamespace

    response = {"id": 42, "rev": 1, "fields": {"System.Title": "Synthetic"}}
    writer = ADOWriter(SimpleNamespace(
        organization="fixture",
        project="One",
        _rest_base_url="https://example.invalid/",
        _vertex_synthetic_provider=True,
    ), programs_root=tmp_path)
    monkeypatch.setattr(writer, "_dispatch_write_operation", lambda *args, **kwargs: response)
    result = writer._dispatch_create_task_outbox_entry(SimpleNamespace(
        payload_json=json.dumps(_qualified_create_payload()),
        outbox_id="fixture-outbox",
        attempt_count=1,
    ))
    assert result.succeeded is True and result.uncertain is False and result.remote_id == 42
    assert result.remote_rev == 1
    assert result.remote_response_hash == hashlib.sha256(json.dumps(response, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def test_create_dispatch_binds_parent_relation() -> None:
    assert _build_create_task_relations_patch(
        {
            "org": "example",
            "project": "Example",
            "parent_work_item_id": 91000008,
        }
    ) == [
        {
            "op": "add",
            "path": "/relations/-",
            "value": {
                "rel": "System.LinkTypes.Hierarchy-Reverse",
                "url": (
                    "https://dev.azure.com/example/Example/"
                    "_apis/wit/workItems/91000008"
                ),
                "attributes": {"name": "Parent"},
            },
        }
    ]


def test_create_dispatch_preserves_canary_tags_with_exact_markers() -> None:
    assert _create_remote_tags(
        base_tags="vertex-canary;w5-create-task",
        operation_intent_id="intent-1",
        approved_marker="vertex-effect-abc123",
    ) == (
        "vertex-canary; w5-create-task; vertex-intent-intent-1; "
        "vertex-effect-abc123"
    )


def test_live_create_dispatch_requires_exact_one_shot_intent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer = ADOWriter(
        SimpleNamespace(
            organization="fixture",
            project="One",
            _rest_base_url="https://example.invalid/",
            _vertex_synthetic_provider=False,
        ),
        programs_root=tmp_path,
    )
    monkeypatch.setattr(
        writer,
        "_dispatch_write_operation",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AdoWriteRefused("interactive approval refused")
        ),
    )

    result = writer._dispatch_create_task_outbox_entry(
        SimpleNamespace(
            payload_json=json.dumps(_qualified_create_payload()),
            outbox_id="fixture-outbox",
            attempt_count=1,
        )
    )

    assert result.succeeded is False
    assert "approval refused" in (result.failure_reason or "")


def test_live_create_dispatch_readbacks_exact_parent_and_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(timezone.utc)
    payload = _qualified_create_payload()
    payload["tags"] = "vertex-effect-retained; vertex-intent-intent-1"
    payload["authorized_effect"]["desired_value"]["System.Tags"] = (
        "vertex-effect-retained; vertex-intent-intent-1"
    )
    payload["parent_work_item_id"] = 91000008
    payload["authorized_effect"]["desired_value"]["System.Parent"] = 91000008
    payload["authorized_effect"]["execution_principal"] = "operator@example.test"
    payload["authorized_effect"]["precondition_observed_at"] = (now - timedelta(seconds=5)).isoformat()
    payload["authorized_effect"]["audience_manifest"]["generated_at"] = (
        now - timedelta(seconds=5)
    ).isoformat()
    client = SimpleNamespace(
        organization="fixture",
        project="One",
        _rest_base_url="https://example.invalid/",
        _vertex_synthetic_provider=False,
        get_work_items=lambda work_item_ids, **kwargs: [
            {
                "id": 42,
                "rev": 1,
                "fields": {
                    "System.Title": "Synthetic",
                    "System.Tags": "vertex-intent-intent-1; vertex-effect-retained",
                    "System.Parent": 91000008,
                    "System.CreatedBy": {
                        "uniqueName": "operator@example.test",
                    },
                    "System.ChangedDate": (now + timedelta(seconds=1)).isoformat(),
                },
            }
        ],
    )
    writer = ADOWriter(client, programs_root=tmp_path)
    captured: dict[str, Any] = {}

    def request(*args, **kwargs: Any) -> dict[str, Any]:
        captured.update(kwargs)
        return {"id": 42, "rev": 1, "fields": {"System.Title": "Synthetic"}}

    monkeypatch.setattr(writer, "_dispatch_write_operation", request)
    monkeypatch.setenv("VERTEX_ADO_LIVE_CREATE_INTENT", "intent-1")

    result = writer._dispatch_create_task_outbox_entry(
        SimpleNamespace(
            payload_json=json.dumps(payload),
            outbox_id="fixture-outbox",
            attempt_count=1,
        )
    )

    assert result.succeeded is True
    assert result.reconciliation is not None and result.reconciliation.completed
    assert captured["json_body"][-1] == _build_create_task_relations_patch(payload)[0]


def test_create_callback_query_timeout_is_uncertain_not_definite_failure(tmp_path, monkeypatch) -> None:
    from types import SimpleNamespace

    writer = ADOWriter(SimpleNamespace(
        organization="fixture",
        project="One",
        _rest_base_url="https://example.invalid/",
        _vertex_synthetic_provider=True,
    ), programs_root=tmp_path)
    calls = []

    def timeout(*args, **kwargs):
        calls.append(args)
        raise MutationOutcomeUnknown("private-timeout-detail")

    monkeypatch.setattr(writer, "_dispatch_write_operation", timeout)
    result = writer._dispatch_create_task_outbox_entry(SimpleNamespace(
        payload_json=json.dumps(_qualified_create_payload()),
        outbox_id="fixture-outbox",
        attempt_count=1,
    ))
    assert result.uncertain is True and result.succeeded is False
    assert "private-timeout-detail" not in result.failure_reason
    assert len(calls) == 1


def test_non_create_ado_mutations_have_no_dispatch_surface(tmp_path: Path) -> None:
    writer = ADOWriter(
        SimpleNamespace(
            organization="fixture",
            project="One",
            _rest_base_url="https://example.invalid/",
        ),
        programs_root=tmp_path,
    )
    assert not hasattr(writer, "_dispatch_mutation_via_outbox")


def test_create_callback_refuses_unbound_authorization_before_post(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    writer = ADOWriter(
        SimpleNamespace(
            organization="fixture",
            project="One",
            _rest_base_url="https://example.invalid/",
            _vertex_synthetic_provider=True,
        ),
        programs_root=tmp_path,
    )
    monkeypatch.setattr(
        writer,
        "_dispatch_write_operation",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("provider must not be reached")
        ),
    )
    result = writer._dispatch_create_task_outbox_entry(SimpleNamespace(
        payload_json=json.dumps({
            "org": "fixture",
            "project": "One",
            "title": "Synthetic",
            "operation_intent_id": "intent-1",
        }),
        outbox_id="fixture-outbox",
        attempt_count=1,
    ))
    assert result.succeeded is False
    assert result.uncertain is False
    assert "authorized effect" in (result.failure_reason or "").lower()


def test_create_callback_refuses_gateway_decline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    writer = ADOWriter(
        SimpleNamespace(
            organization="fixture",
            project="One",
            _rest_base_url="https://example.invalid/",
        ),
        programs_root=tmp_path,
    )
    monkeypatch.setattr(
        writer,
        "_dispatch_write_operation",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AdoWriteRefused("interactive approval refused")
        ),
    )
    result = writer._dispatch_create_task_outbox_entry(SimpleNamespace(
        payload_json=json.dumps(_qualified_create_payload()),
        outbox_id="fixture-outbox",
        attempt_count=1,
    ))
    assert result.succeeded is False
    assert result.uncertain is False
    assert "interactive approval refused" in (
        result.failure_reason or ""
    ).lower()


def test_create_callback_reconciles_authorized_remote_effect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    writer = ADOWriter(
        SimpleNamespace(
            organization="fixture",
            project="One",
            _rest_base_url="https://example.invalid/",
            _vertex_synthetic_provider=True,
        ),
        programs_root=tmp_path,
    )
    response = {
        "id": 42,
        "rev": 2,
        "intent_id": "intent-1",
        "approval_id": "approval-1",
        "provider": "ado",
        "provider_tenant_id": "fixture",
        "provider_project": "One",
        "operation": "create_task.v1",
        "provider_target_identity": "One:new",
        "preflight_revision": 1,
        "fields": {
            "System.Title": "Synthetic",
            "System.Tags": "vertex-intent-intent-1",
            "System.CreatedBy": {"uniqueName": "operator:fixture"},
        },
        "provider_request_id": "provider-request-1",
        "provider_correlation_id": "provider-correlation-1",
        "evidence_version": "synthetic-evidence-v1",
        "policy_version": "synthetic-policy-v1",
        "dispatched_at": "2026-05-13T18:00:00+00:00",
        "observed_at": "2026-05-13T18:00:01+00:00",
    }
    monkeypatch.setattr(writer, "_dispatch_write_operation", lambda *args, **kwargs: response)
    result = writer._dispatch_create_task_outbox_entry(SimpleNamespace(
        payload_json=json.dumps({
            "org": "fixture",
            "project": "One",
            "program_id": "demo",
            "title": "Synthetic",
            "operation_intent_id": "intent-1",
            "tags": "vertex-intent-intent-1",
            "authorized_effect": _authorized_create_effect(),
        }),
        outbox_id="fixture-outbox",
        attempt_count=1,
    ))
    assert result.succeeded is True
    assert result.reconciliation is not None
    assert result.reconciliation.completed is True
    assert len(result.reconciliation.receipts) == 1


def _comment_proposal(proposal_id: str, at: datetime, *, entry_status: str = "pending") -> ADOUpdateProposal:
    return ADOUpdateProposal(
        id=proposal_id,
        program_id="demo",
        edition_id="demo_weekly",
        issue_number=7,
        update_type="comment",
        created_at=at - timedelta(hours=2),
        expires_at=at + timedelta(hours=70),
        entries=(
            ADOUpdateEntry(
                work_item_id=1001,
                action="add_comment",
                field_or_tag="comment",
                current_value=None,
                proposed_value="Vertex demo_weekly issue #007\nRisk: high.",
                reason="Cited in confirmed issue #007.",
                revision_id=7,
                entry_status=entry_status,
            ),
        ),
    )


@pytest.mark.parametrize(
    ("update_type", "existing_text", "expected_applied"),
    [
        ("meeting_action", "Vertex shared title\nDifferent obligation", 1),
        ("meeting_action", "Vertex shared title\nApproved obligation", 0),
        ("meeting_action", "Vertex shared title\nApproved obligation\n", 1),
        ("meeting_action", " Vertex shared title\nApproved obligation", 1),
        ("meeting_action", "Vertex shared title\r\nApproved obligation", 1),
        ("comment", "Vertex shared title\nDifferent obligation", 0),
        ("vitality_nudge", "Vertex shared title\nDifferent obligation", 0),
    ],
)
def _retired_direct_path_test_apply_manifest_uses_exact_body_only_for_typed_meeting_actions(
    tmp_path: Path, update_type: str, existing_text: str, expected_applied: int,
) -> None:
    at = datetime(2026, 5, 13, 18, tzinfo=timezone.utc)
    original = _comment_proposal("prop-typed-identity", at)
    proposal = replace(
        original, update_type=update_type,
        entries=(replace(original.entries[0], proposed_value="Vertex shared title\nApproved obligation"),),
    )
    programs_root = tmp_path / "programs"
    path = write_proposal_manifest(proposal, programs_root=programs_root)
    client = _FakeADOClient(
        rows_by_id={1001: {"rev": 7, "fields": {"System.Id": 1001, "System.Rev": 7}}},
        comments_by_id={1001: [{"id": 9, "text": existing_text}]},
    )
    artifacts = _apply_ado_proposal_with_fake_client(
        str(path), applied_at=at, programs_root=programs_root, program=_comment_program(), client=client,
    )
    assert artifacts.applied_count == expected_applied
    assert artifacts.skipped_count == 1 - expected_applied
    assert len(client.session.calls) == expected_applied
    assert read_proposal_manifest(path)[1] == "applied"


def test_apply_manifest_updates_entries_and_logs_audit_signals(tmp_path: Path) -> None:
    programs_root = tmp_path / "programs"
    applied_at = datetime(2026, 5, 13, 18, 0, tzinfo=timezone.utc)
    proposal = ADOUpdateProposal(
        id="prop-demo",
        program_id="demo",
        edition_id="demo_weekly",
        issue_number=7,
        update_type="comment",
        created_at=applied_at - timedelta(hours=2),
        expires_at=applied_at + timedelta(hours=70),
        entries=(
            ADOUpdateEntry(
                work_item_id=1001,
                action="add_comment",
                field_or_tag="comment",
                current_value=None,
                proposed_value="Vertex demo_weekly issue #007\nRisk: high.",
                reason="Cited in confirmed issue #007.",
                revision_id=7,
            ),
            ADOUpdateEntry(
                work_item_id=1002,
                action="add_comment",
                field_or_tag="comment",
                current_value=None,
                proposed_value="Vertex demo_weekly issue #007\nRisk: medium.",
                reason="Cited in confirmed issue #007.",
                revision_id=1,
            ),
            ADOUpdateEntry(
                work_item_id=1003,
                action="add_comment",
                field_or_tag="comment",
                current_value=None,
                proposed_value="Vertex demo_weekly issue #007\nRisk: medium.",
                reason="Cited in confirmed issue #007.",
                revision_id=5,
            ),
            ADOUpdateEntry(
                work_item_id=1004,
                action="set_field",
                field_or_tag="Custom.RiskLevel",
                current_value="high",
                proposed_value="medium",
                reason="Sync Vertex override.",
                revision_id=8,
            ),
            ADOUpdateEntry(
                work_item_id=1005,
                action="add_tag",
                field_or_tag="System.Tags",
                current_value="alpha; beta",
                proposed_value="Needs-PM-Review",
                reason="Coverage gap persists.",
                revision_id=9,
            ),
        ),
    )
    manifest_path = write_proposal_manifest(proposal, programs_root=programs_root)
    client = _FakeADOClient(
        rows_by_id={
            1001: {"rev": 7, "fields": {"System.Id": 1001, "System.Rev": 7}},
            1002: {"rev": 2, "fields": {"System.Id": 1002, "System.Rev": 2}},
            1003: {"rev": 5, "fields": {"System.Id": 1003, "System.Rev": 5}},
            1004: {
                "rev": 8,
                "fields": {"System.Id": 1004, "System.Rev": 8, "Custom.RiskLevel": "high"},
            },
            1005: {
                "rev": 9,
                "fields": {"System.Id": 1005, "System.Rev": 9, "System.Tags": "alpha; beta"},
            },
        },
        comments_by_id={1003: [{"id": 900, "text": "Vertex demo_weekly issue #007\nAlready posted."}]},
    )

    artifacts = ADOWriter(client, programs_root=programs_root).apply_manifest(manifest_path, applied_at=applied_at)
    updated_proposal, proposal_status = read_proposal_manifest(manifest_path)
    signals = read_signals("demo", programs_root=programs_root)
    reviews = load_latest_review_decisions("demo", programs_root=programs_root)

    assert artifacts.proposal_status == "partially_applied"
    assert artifacts.applied_count == 0
    assert artifacts.skipped_count == 0
    assert artifacts.conflict_count == 0
    assert artifacts.failed_count == 5
    assert proposal_status == "partially_applied"
    assert [entry.entry_status for entry in updated_proposal.entries] == ["failed"] * 5
    assert not signals
    assert not reviews
    assert client.comment_lookup_count == 0
    assert client.session.calls == []

    rerun = ADOWriter(client, programs_root=programs_root).apply_manifest(manifest_path, applied_at=applied_at)

    assert rerun.applied_count == 0
    assert rerun.failed_count == 5
    assert client.session.calls == []
    assert not read_signals("demo", programs_root=programs_root)


@pytest.mark.parametrize(
    "admission_state",
    [
        "missing",
        "revoked",
        "expired",
        "evidence_expired",
        "payload_mismatch",
        "disabled_policy",
    ],
)
def test_live_writer_denies_unqualified_create_before_provider_call(
    tmp_path: Path, admission_state: str,
) -> None:
    programs_root = tmp_path / "programs"
    applied_at = datetime(2026, 5, 13, 18, 0, tzinfo=timezone.utc)
    if admission_state == "missing":
        _enable_create_policy(programs_root)
        task = _qualified_create_payload()
    else:
        task = _admit_live_create(
            programs_root,
            applied_at=applied_at,
            proposal_id="prop-live-denied",
            intent_id="intent-live-denied",
            reason="action-denied",
            admission_state=admission_state,
        )
        if admission_state == "disabled_policy":
            _enable_create_policy(programs_root, enabled=False)
    proposal = ADOUpdateProposal(
        id="prop-live-denied",
        program_id="demo",
        edition_id="demo_weekly",
        issue_number=7,
        update_type="action_item",
        created_at=applied_at - timedelta(hours=1),
        expires_at=applied_at + timedelta(hours=1),
        entries=(
            ADOUpdateEntry(
                work_item_id=0,
                action="create_task",
                field_or_tag="Task",
                current_value=None,
                proposed_value=json.dumps(task),
                reason="action-denied",
                operation_intent_id=(
                    "intent-1" if admission_state == "missing" else "intent-live-denied"
                ),
            ),
        ),
    )
    manifest_path = write_proposal_manifest(proposal, programs_root=programs_root)
    client = _FakeADOClient(rows_by_id={})
    client.organization = "fixture"
    writer = ADOWriter(client, programs_root=programs_root)
    provider_calls: list[str] = []
    writer._dispatch_create_task_outbox_entry = lambda entry: provider_calls.append(  # type: ignore[method-assign]
        entry.outbox_id
    )

    artifacts = writer.apply_manifest(manifest_path, applied_at=applied_at)

    assert artifacts.failed_count == 1
    assert provider_calls == []
    assert client.session.calls == []


def test_live_writer_dispatches_an_explicitly_admitted_create(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root = tmp_path / "programs"
    applied_at = datetime(2026, 5, 13, 18, 0, tzinfo=timezone.utc)
    payload = _admit_live_create(
        programs_root,
        applied_at=applied_at,
        proposal_id="prop-live-approved",
        intent_id="intent-live-approved",
        reason="action-approved",
    )
    proposal = ADOUpdateProposal(
        id="prop-live-approved",
        program_id="demo",
        edition_id="demo_weekly",
        issue_number=7,
        update_type="action_item",
        created_at=applied_at - timedelta(hours=1),
        expires_at=applied_at + timedelta(hours=1),
        entries=(
            ADOUpdateEntry(
                work_item_id=0,
                action="create_task",
                field_or_tag="Task",
                current_value=None,
                proposed_value=json.dumps(payload),
                reason="action-approved",
                operation_intent_id="intent-live-approved",
            ),
        ),
    )
    manifest_path = write_proposal_manifest(proposal, programs_root=programs_root)
    client = _FakeADOClient(rows_by_id={})
    client.organization = "fixture"
    writer = ADOWriter(client, programs_root=programs_root)
    provider_calls: list[str] = []

    def dispatch(entry) -> DispatchResult:
        provider_calls.append(entry.outbox_id)
        authorized = json.loads(entry.payload_json)["authorized_effect"]
        return DispatchResult(
            succeeded=True,
            remote_id=42,
            remote_rev=1,
            remote_response_hash="provider-response",
            reconciliation=synthetic_completed_reconciliation(
                authorized,
                remote_id=42,
                remote_rev=1,
            ),
        )

    monkeypatch.setattr(writer, "_dispatch_create_task_outbox_entry", dispatch)

    artifacts = writer.apply_manifest(manifest_path, applied_at=applied_at)

    assert artifacts.applied_count == 1
    assert provider_calls


def test_writer_rejects_provider_lookup_after_retained_attempt_changes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "programs"
    now = datetime(2026, 5, 13, 18, tzinfo=timezone.utc)
    payload = _admit_live_create(root, applied_at=now, proposal_id="fence", intent_id="intent-fence", reason="fence")
    proposal = ADOUpdateProposal(
        id="fence", program_id="demo", edition_id=None, issue_number=None, update_type="action_item",
        created_at=now - timedelta(hours=1), expires_at=now + timedelta(hours=1),
        entries=(ADOUpdateEntry(work_item_id=0, action="create_task", field_or_tag="Task", current_value=None,
                                proposed_value=json.dumps(payload), reason="fence", operation_intent_id="intent-fence",
                                outbox_id=create_task_idempotency_key(program_id="demo", org="fixture", project="One",
                                                                     operation_intent_id="intent-fence")),),
    )
    path = write_proposal_manifest(proposal, programs_root=root)
    client = _FakeADOClient(rows_by_id={})
    client.organization = "fixture"
    writer = ADOWriter(client, programs_root=root)
    called = []
    retained_id = proposal.entries[0].outbox_id
    from src.core.ledger.durable_outbox_store import load_entry
    row = load_entry(outbox_db_path("demo", programs_root=root), retained_id)
    assert row is not None
    existing = json.loads(row.payload_json)
    expected = {
        "program_id": "demo", "operation": "create_task.v1", "operation_intent_id": "intent-fence",
        "proposal_id": "fence", "causal_occurrence_id": "fence", "org": "fixture", "project": "One",
        "title": "Synthetic", "description": None, "assigned_to": None, "area_path": None, "iteration_path": None,
        "parent_work_item_id": None, "priority": None, "target_date": None, "tags": "vertex-intent-intent-fence",
        "approved_remote_marker": None, "authorized_effect": payload["authorized_effect"],
        "semantic_effect_id": existing["semantic_effect_id"], "target_identity": existing["target_identity"],
    }
    with open_program_db_with_retry(outbox_db_path("demo", programs_root=root), durability="strict") as connection:
        connection.execute("UPDATE outbox SET payload_json = ? WHERE outbox_id = ?", (json.dumps(expected), retained_id))
        approval_payload = {key: value for key, value in expected.items()
                            if key not in {"semantic_effect_id", "target_identity", "causal_occurrence_id"}}
        payload_hash = hashlib.sha256(json.dumps(approval_payload, sort_keys=True, separators=(",", ":"),
                                                ensure_ascii=False).encode()).hexdigest()
        connection.execute("UPDATE outbox_approvals SET payload_sha256 = ?", (payload_hash,))
        connection.execute("UPDATE outbox_admissions SET payload_sha256 = ?", (payload_hash,))

    def lookup(**kwargs):
        called.append(kwargs)
        with open_program_db_with_retry(outbox_db_path("demo", programs_root=root), durability="strict") as connection:
            connection.execute("UPDATE outbox SET lease_fencing_token = lease_fencing_token + 1 WHERE outbox_id = ?",
                               (proposal.entries[0].outbox_id,))
        return None, None, None

    monkeypatch.setattr(writer, "_search_existing_create", lookup)
    result = writer.apply_manifest(path, applied_at=now)
    assert len(called) == 1, result.proposal.entries[0].status_reason
    assert result.failed_count == 1
    assert "changed during provider lookup" in result.proposal.entries[0].status_reason
    assert client.session.calls == []


def _admit_live_create(
    programs_root: Path,
    *,
    applied_at: datetime,
    proposal_id: str,
    intent_id: str,
    reason: str,
    admission_state: str = "approved",
) -> dict[str, Any]:
    _enable_create_policy(programs_root)
    task = {
        "title": "Synthetic",
        "tags": f"vertex-intent-{intent_id}",
    }
    desired_effect = normalize_semantic_payload("create_task.v1", task)
    authorized_effect = _authorized_create_effect()
    authorized_effect.update(
        {
            "intent_id": intent_id,
            "approval_id": f"approval:{intent_id}",
            "desired_value": {
                "System.Title": "Synthetic",
                "System.Tags": f"vertex-intent-{intent_id}",
            },
            "execution_principal": "operator:fixture",
        }
    )
    payload = {
        **task,
        "program_id": "demo",
        "operation": "create_task.v1",
        "operation_intent_id": intent_id,
        "proposal_id": proposal_id,
        "org": "fixture",
        "project": "One",
        "causal_occurrence_id": reason,
        "desired_effect": desired_effect,
        "authorized_effect": authorized_effect,
    }
    semantic_effect_id = semantic_effect_key(
        program_id="demo",
        provider="ado",
        tenant="fixture",
        project="One",
        operation="create_task.v1",
        target_identity=authorized_effect["target_identity"],
        causal_occurrence_id=reason,
        payload=desired_effect,
    )
    payload["semantic_effect_id"] = semantic_effect_id
    payload["target_identity"] = authorized_effect["target_identity"]
    outbox_id = create_task_idempotency_key(
        program_id="demo",
        org="fixture",
        project="One",
        operation_intent_id=intent_id,
    )
    enqueued = enqueue_create_task_intent(
        program_id="demo",
        idempotency_key=outbox_id,
        operation_intent_id=intent_id,
        proposal_id=proposal_id,
        payload_json=json.dumps(payload, sort_keys=True, separators=(",", ":")),
        programs_root=programs_root,
        effect_id=semantic_effect_id,
        target_identity=str(authorized_effect["target_identity"]),
    )
    approval_payload = dict(payload)
    approval_payload.pop("semantic_effect_id")
    approval_payload.pop("target_identity")
    approval_payload.pop("causal_occurrence_id")
    payload_sha256 = hashlib.sha256(
        json.dumps(
            approval_payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()
    approval_at = applied_at - timedelta(minutes=5)
    expires_at = applied_at + timedelta(minutes=30)
    evidence_expires_at = expires_at
    if admission_state == "expired":
        expires_at = applied_at
    elif admission_state == "evidence_expired":
        evidence_expires_at = applied_at
    revoked_at = (
        applied_at.isoformat()
        if admission_state == "revoked"
        else None
    )
    approval_hash = (
        "mismatched-payload"
        if admission_state == "payload_mismatch"
        else payload_sha256
    )
    db_path = outbox_db_path("demo", programs_root=programs_root)
    with open_program_db_with_retry(db_path, durability="strict") as connection:
        connection.executescript(_APPROVAL_SCHEMA_SQL)
        connection.execute(
            """
            INSERT INTO outbox_approvals (
                approval_id, intent_id, revision, semantic_effect_key, payload_sha256,
                approval_policy_version, approver_actor, approver_principal,
                approver_machine, approver_session, evidence_snapshot_id,
                evidence_expires_at, approved_at, expires_at, revoked_at
            ) VALUES (?, ?, 1, ?, ?, 'synthetic-policy-v1', 'tester',
                      'operator:fixture', 'fixture-host', 'fixture-session',
                      'synthetic-evidence-v1', ?, ?, ?, ?)
            """,
            (
                f"approval:{intent_id}",
                intent_id,
                semantic_effect_id,
                approval_hash,
                evidence_expires_at.isoformat(),
                approval_at.isoformat(),
                expires_at.isoformat(),
                revoked_at,
            ),
        )
        connection.execute(
            "INSERT INTO outbox_current_approvals (intent_id, approval_id, revision) VALUES (?, ?, 1)",
            (intent_id, f"approval:{intent_id}"),
        )
        connection.execute(
            """
            INSERT INTO outbox_admissions (
                outbox_id, intent_id, approval_id, approval_revision,
                semantic_effect_key, payload_sha256, desired_effect_hash,
                provider, tenant, project, operation, target_identity,
                causal_occurrence_id, expected_revision, expected_state,
                rate_key, rate_limit, blast_radius, admitted_at
            ) VALUES (?, ?, ?, 1, ?, ?, ?, 'ado', 'fixture', 'One',
                      'create_task.v1', ?, ?, NULL, NULL, ?, 1, 1, ?)
            """,
            (
                enqueued.outbox_id,
                intent_id,
                f"approval:{intent_id}",
                semantic_effect_id,
                payload_sha256,
                "retained-effect",
                authorized_effect["target_identity"],
                reason,
                proposal_id,
                approval_at.isoformat(),
            ),
        )
    return task | {"authorized_effect": authorized_effect}


def _enable_create_policy(programs_root: Path, *, enabled: bool = True) -> None:
    policy_path = programs_root / "demo" / "policies" / "actuation_rules.yaml"
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    policy_path.write_text(
        "\n".join(
            (
                "actuation:",
                f"  enabled: {'true' if enabled else 'false'}",
                "rules:",
                "  - id: allow-create",
                "    adapter: ado",
                "    operation: work_item_create",
                "    gate: same_system",
                "    enabled: true",
            )
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    ("entry", "row", "operation", "method"),
    [
        (
            ADOUpdateEntry(work_item_id=1001, action="add_comment", field_or_tag="comment", current_value=None,
                           proposed_value="Vertex demo_weekly issue #007\nRisk: high.", reason="r", revision_id=7),
            {"rev": 7, "fields": {"System.Id": 1001, "System.Rev": 7}},
            "add_comment.v1",
            "POST",
        ),
        (
            ADOUpdateEntry(work_item_id=1001, action="add_tag", field_or_tag="System.Tags", current_value="alpha",
                           proposed_value="Needs-PM-Review", reason="r", revision_id=7),
            {"rev": 7, "fields": {"System.Id": 1001, "System.Rev": 7, "System.Tags": "alpha"}},
            "add_tag.v1",
            "PATCH",
        ),
        (
            ADOUpdateEntry(work_item_id=1001, action="remove_tag", field_or_tag="System.Tags", current_value="alpha",
                           proposed_value="Needs-PM-Review", reason="r", revision_id=7),
            {"rev": 7, "fields": {"System.Id": 1001, "System.Rev": 7, "System.Tags": "alpha; Needs-PM-Review"}},
            "add_tag.v1",
            "PATCH",
        ),
        (
            ADOUpdateEntry(work_item_id=1001, action="set_tags", field_or_tag="System.Tags", current_value="alpha",
                           proposed_value="Needs-PM-Review", reason="r", revision_id=7),
            {"rev": 7, "fields": {"System.Id": 1001, "System.Rev": 7, "System.Tags": "alpha"}},
            "add_tag.v1",
            "PATCH",
        ),
        (
            ADOUpdateEntry(work_item_id=1001, action="set_field", field_or_tag="Custom.RiskLevel", current_value="high",
                           proposed_value="medium", reason="r", revision_id=7),
            {"rev": 7, "fields": {"System.Id": 1001, "System.Rev": 7, "Custom.RiskLevel": "high"}},
            "set_field.v1",
            "PATCH",
        ),
    ],
)
def test_non_create_mutation_fails_closed_without_provider_write(
    tmp_path: Path, entry: ADOUpdateEntry, row: dict[str, Any], operation: str, method: str,
) -> None:
    from src.core.actuation_outbox import outbox_db_path

    programs_root = tmp_path / "programs"
    applied_at = datetime(2026, 5, 13, 18, 0, tzinfo=timezone.utc)
    proposal = replace(_comment_proposal(f"prop-{operation}", applied_at), entries=(entry,))
    manifest_path = write_proposal_manifest(proposal, programs_root=programs_root)
    client = _FakeADOClient(rows_by_id={1001: row})

    artifacts = ADOWriter(client, programs_root=programs_root).apply_manifest(manifest_path, applied_at=applied_at)
    rerun = ADOWriter(client, programs_root=programs_root).apply_manifest(manifest_path, applied_at=applied_at)

    assert artifacts.applied_count == rerun.applied_count == 0
    assert artifacts.failed_count == rerun.failed_count == 1
    assert len(client.session.calls) == 0
    db = outbox_db_path("demo", programs_root=programs_root)
    assert not db.exists()
    assert "outbox" in (read_proposal_manifest(manifest_path)[0].entries[0].status_reason or "").lower()
    assert operation not in set(("create_task.v1",))


@pytest.mark.parametrize("action", ["add_comment", "add_tag", "remove_tag", "set_tags", "set_field"])
def test_non_create_rollback_fails_closed_without_provider_write(
    tmp_path: Path, action: str,
) -> None:
    proposal = ADOUpdateProposal(
        id=f"prop-rollback-{action}",
        program_id="demo",
        edition_id="demo_weekly",
        issue_number=7,
        update_type=action,
        created_at=datetime(2026, 5, 13, 16, tzinfo=timezone.utc),
        expires_at=datetime(2026, 5, 16, 16, tzinfo=timezone.utc),
        entries=(ADOUpdateEntry(
            work_item_id=1001,
            action=action,
            field_or_tag="comment" if action == "add_comment" else "System.Tags" if action != "set_field" else "Custom.RiskLevel",
            current_value="old",
            proposed_value="new",
            reason="r",
            revision_id=7,
            entry_status="applied",
        ),),
    )
    path = write_proposal_manifest(proposal, programs_root=tmp_path / "programs")
    client = _FakeADOClient(rows_by_id={1001: {"rev": 8, "fields": {}}})
    result = ADOWriter(client, programs_root=tmp_path / "programs").rollback_manifest(
        path,
        action_id="rollback-1",
        rolled_back_at=datetime(2026, 5, 13, 18, tzinfo=timezone.utc),
    )
    assert result.failed_count == 1
    assert result.rolled_back_count == 0
    assert result.results[0].status_reason and "outbox" in result.results[0].status_reason.lower()
    assert client.session.calls == []


@pytest.mark.parametrize("mismatch", [None, "proposal", "target", "effect", "fence", "missing_workspace", "stale_workspace", "canonical"])
def test_retained_non_create_rollback_requests_offline_compensation_without_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mismatch: str | None,
) -> None:
    from src.core.ledger.durable_outbox_store import enqueue, lease_next, mark_dispatched, mark_succeeded
    from src.core.workspace_lease import ACTUATION_DISPATCH_DOMAIN, acquire_lease

    root = tmp_path / "programs"
    db = outbox_db_path("demo", programs_root=root)
    payload = {"operation": "add_comment.v1", "proposal_id": "rollback", "target_identity": "1001",
               "desired_effect": {"text": "Vertex demo_weekly issue #007\nRisk: high."}}
    if mismatch == "proposal":
        payload["proposal_id"] = "other"
    elif mismatch == "target":
        payload["target_identity"] = "1002"
    elif mismatch == "effect":
        payload["desired_effect"] = {"text": "other"}
    elif mismatch == "canonical":
        payload.update({"operation": "add_tag.v1", "desired_effect": {"tags": ["alpha", "beta"]}})
    row = enqueue(db, "comment-1", domain="actuation_dispatch", correlation_id="comment-1",
                  payload_json=json.dumps(payload))
    leased = lease_next(db, "actuation_dispatch", owner="worker")
    assert leased is not None
    mark_dispatched(db, row.outbox_id, owner="worker", fencing_token=leased.lease_fencing_token)
    mark_succeeded(db, row.outbox_id, owner="worker", fencing_token=leased.lease_fencing_token)
    proposal = _comment_proposal("rollback", datetime(2026, 5, 13, 18, tzinfo=timezone.utc))
    proposal = replace(proposal, entries=(replace(proposal.entries[0], entry_status="applied", outbox_id=row.outbox_id),))
    if mismatch == "canonical":
        proposal = replace(proposal, entries=(replace(proposal.entries[0], action="add_tag",
                                                     field_or_tag="System.Tags", proposed_value="alpha; beta"),))
    path = write_proposal_manifest(proposal, programs_root=root)
    client = _FakeADOClient(rows_by_id={})
    handle = None
    if mismatch != "missing_workspace":
        handle = acquire_lease("demo", "worker", mutation_domain=ACTUATION_DISPATCH_DOMAIN, programs_root=root)
    if mismatch == "stale_workspace":
        acquire_lease("demo", "worker", mutation_domain=ACTUATION_DISPATCH_DOMAIN, programs_root=root)
    if mismatch == "fence":
        from src.m365 import ado_writer
        original = ado_writer.request_compensation

        def raced(*args, **kwargs):
            with open_program_db_with_retry(db, durability="strict") as connection:
                connection.execute("UPDATE outbox SET lease_fencing_token = lease_fencing_token + 1 WHERE outbox_id = ?",
                                   (row.outbox_id,))
            return original(*args, **kwargs)

        monkeypatch.setattr(ado_writer, "request_compensation", raced)
    result = ADOWriter(client, programs_root=root).rollback_manifest(path, action_id="rollback-1", workspace_lease=handle)
    assert result.failed_count == 1
    if mismatch in {"fence", "missing_workspace", "stale_workspace"}:
        assert "could not be recorded" in result.results[0].status_reason
    elif mismatch == "canonical":
        assert result.results[0].status_reason == "add_tag.v1 compensation recorded; inverse provider write remains disabled."
    elif mismatch:
        assert "does not match" in result.results[0].status_reason
    else:
        assert result.results[0].status_reason == "add_comment.v1 compensation recorded; inverse provider write remains disabled."
    assert client.session.calls == []
    from src.core.ledger.durable_outbox_store import load_entry
    retained = load_entry(db, row.outbox_id)
    assert retained is not None and retained.status == ("succeeded" if mismatch and mismatch != "canonical" else "compensation_required")


def _retired_direct_path_test_apply_manifest_writes_sqlite_backed_audit_signals(tmp_path: Path) -> None:
    programs_root = tmp_path / "programs"
    program_dir = programs_root / "demo"
    program_dir.mkdir(parents=True, exist_ok=True)
    (program_dir / "program.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "2.0",
                "id": "demo",
                "name": "Demo",
                "storage_backend": "sqlite",
            },
            sort_keys=False,
            allow_unicode=False,
        ),
        encoding="utf-8",
    )

    applied_at = datetime(2026, 5, 13, 18, 0, tzinfo=timezone.utc)
    proposal = ADOUpdateProposal(
        id="prop-demo-sqlite",
        program_id="demo",
        edition_id="demo_weekly",
        issue_number=7,
        update_type="comment",
        created_at=applied_at - timedelta(hours=2),
        expires_at=applied_at + timedelta(hours=70),
        entries=(
            ADOUpdateEntry(
                work_item_id=1001,
                action="add_comment",
                field_or_tag="comment",
                current_value=None,
                proposed_value="Vertex demo_weekly issue #007\nRisk: high.",
                reason="Cited in confirmed issue #007.",
                revision_id=7,
            ),
        ),
    )
    manifest_path = write_proposal_manifest(proposal, programs_root=programs_root)
    client = _FakeADOClient(
        rows_by_id={
            1001: {"rev": 7, "fields": {"System.Id": 1001, "System.Rev": 7}},
        },
    )

    artifacts = ADOWriter(client, programs_root=programs_root).apply_manifest(manifest_path, applied_at=applied_at)

    signal_store = SQLiteSignalStore(programs_root=programs_root)
    signals = signal_store.read("demo")
    reviews = signal_store.read_reviews("demo")

    assert artifacts.proposal_status == "applied"
    assert len(signals) == 1
    assert not read_signals("demo", programs_root=programs_root)
    assert signals[0].source == "vertex/ado_update"
    assert signals[0].metadata["proposal_id"] == "prop-demo-sqlite"
    assert reviews[signals[0].id].decision == "approved"


@pytest.mark.parametrize("update_type", ["comment", "meeting_action"])
def _retired_direct_path_test_rollback_manifest_reverts_applied_entries_idempotently(
    tmp_path: Path, update_type: str,
) -> None:
    programs_root = tmp_path / "programs"
    applied_at = datetime(2026, 5, 13, 18, 0, tzinfo=timezone.utc)
    rollback_at = datetime(2026, 5, 14, 9, 30, tzinfo=timezone.utc)
    proposal = ADOUpdateProposal(
        id="prop-rollback",
        program_id="demo",
        edition_id="demo_weekly",
        issue_number=7,
        update_type=update_type,
        created_at=applied_at - timedelta(hours=2),
        expires_at=applied_at + timedelta(hours=70),
        entries=(
            ADOUpdateEntry(
                work_item_id=1001,
                action="add_comment",
                field_or_tag="comment",
                current_value=None,
                proposed_value="Vertex demo_weekly issue #007\nRisk: high.",
                reason="Cited in confirmed issue #007.",
                revision_id=7,
                entry_status="applied",
            ),
            ADOUpdateEntry(
                work_item_id=1002,
                action="set_field",
                field_or_tag="Custom.RiskLevel",
                current_value="high",
                proposed_value="medium",
                reason="Sync Vertex override.",
                revision_id=8,
                entry_status="applied",
            ),
            ADOUpdateEntry(
                work_item_id=1003,
                action="set_field",
                field_or_tag="Custom.Owner",
                current_value="alex",
                proposed_value="sam",
                reason="Sync Vertex override.",
                revision_id=9,
                entry_status="pending",
            ),
        ),
    )
    manifest_path = write_proposal_manifest(proposal, programs_root=programs_root)
    client = _FakeADOClient(
        rows_by_id={
            1002: {
                "rev": 10,
                "fields": {"System.Id": 1002, "System.Rev": 10, "Custom.RiskLevel": "medium"},
            },
        },
        comments_by_id={1001: [{"id": 900, "text": "Vertex demo_weekly issue #007\nRisk: high."}]},
    )

    artifacts = ADOWriter(client, programs_root=programs_root).rollback_manifest(
        manifest_path, action_id="action-123", rolled_back_at=rollback_at,
    )

    assert artifacts.rolled_back_count == 2
    assert artifacts.skipped_count == 1
    assert artifacts.conflict_count == 0
    assert artifacts.failed_count == 0
    assert [result.status for result in artifacts.results] == ["rolled_back", "rolled_back", "skipped"]
    assert client.rows_by_id[1002]["fields"]["Custom.RiskLevel"] == "high"
    assert client.comments_by_id[1001][-1]["text"].startswith("Vertex rollback action-123")
    assert client.session.calls[0]["method"] == "POST"
    assert client.session.calls[1]["method"] == "PATCH"

    rerun = ADOWriter(client, programs_root=programs_root).rollback_manifest(
        manifest_path, action_id="action-123", rolled_back_at=rollback_at + timedelta(days=1),
    )

    assert rerun.rolled_back_count == 0
    assert rerun.skipped_count == 3
    assert rerun.conflict_count == 0
    assert rerun.failed_count == 0
    assert len(client.session.calls) == 2


@pytest.mark.parametrize(
    ("pagination_mode", "lookup_error", "expected_status"),
    [
        *[(mode, None, "conflict") for mode in (
            "truncated",
            "missing",
            "invalid",
            "multiple",
            "invalid_total",
            "mismatched_total",
            "invalid_page_count",
            "zero_pages",
            "invalid_truncation",
        )],
        ("complete", AuthError("unauthorized"), "failed"),
        ("complete", CredentialExpired("credential expired"), "failed"),
        ("complete", QueryError("query failed"), "failed"),
        ("complete", QueryTimeoutError("query timed out"), "failed"),
    ],
)
def _retired_direct_path_test_apply_ado_proposal_persists_comment_lookup_disposition(
    tmp_path: Path, pagination_mode: str, lookup_error: Exception | None, expected_status: str
) -> None:
    programs_root = tmp_path / "programs"
    applied_at = datetime(2026, 5, 13, 18, 0, tzinfo=timezone.utc)
    proposal = _comment_proposal(f"prop-apply-{pagination_mode}-{expected_status}", applied_at)
    manifest_path = write_proposal_manifest(proposal, programs_root=programs_root)
    client = _FakeADOClient(
        rows_by_id={1001: {"rev": 7, "fields": {"System.Id": 1001, "System.Rev": 7}}},
        comment_pagination_mode=pagination_mode,
        comment_lookup_error=lookup_error,
    )
    artifacts = _apply_ado_proposal_with_fake_client(
        str(manifest_path),
        applied_at=applied_at,
        programs_root=programs_root,
        program=_comment_program(),
        client=client,
    )

    persisted_proposal, persisted_status = read_proposal_manifest(manifest_path)
    assert artifacts.conflict_count == int(expected_status == "conflict")
    assert artifacts.failed_count == int(expected_status == "failed")
    assert persisted_status == "partially_applied"
    assert persisted_proposal.entries[0].entry_status == expected_status
    reason = persisted_proposal.entries[0].status_reason or ""
    assert ("comment history" if expected_status == "conflict" else "lookup failed") in reason
    assert client.session.calls == []
    assert read_signals("demo", programs_root=programs_root) == ()


@pytest.mark.parametrize(
    ("pagination_mode", "lookup_error", "expected_status"),
    [
        ("truncated", None, "conflict"),
        ("missing", None, "conflict"),
        ("invalid", None, "conflict"),
        ("complete", AuthError("unauthorized"), "failed"),
        ("complete", CredentialExpired("credential expired"), "failed"),
        ("complete", QueryError("query failed"), "failed"),
        ("complete", QueryTimeoutError("query timed out"), "failed"),
    ],
)
def _retired_direct_path_test_rollback_comment_lookup_blocks_post_and_maps_disposition(
    tmp_path: Path,
    pagination_mode: str,
    lookup_error: Exception | None,
    expected_status: str,
) -> None:
    rolled_back_at = datetime(2026, 5, 14, 9, 30, tzinfo=timezone.utc)
    proposal = _comment_proposal("prop-rollback-comment-lookup", rolled_back_at, entry_status="applied")
    manifest_path = write_proposal_manifest(proposal, programs_root=tmp_path / "programs")
    client = _FakeADOClient(
        rows_by_id={},
        comment_pagination_mode=pagination_mode,
        comment_lookup_error=lookup_error,
    )

    artifacts = ADOWriter(client, programs_root=tmp_path / "programs").rollback_manifest(
        manifest_path, action_id="action-123", rolled_back_at=rolled_back_at
    )

    assert artifacts.rolled_back_count == 0
    assert artifacts.conflict_count == int(expected_status == "conflict")
    assert artifacts.failed_count == int(expected_status == "failed")
    assert artifacts.results[0].status == expected_status
    assert client.session.calls == []


@pytest.mark.parametrize("operation", ["apply", "rollback"])
@pytest.mark.parametrize("page_case", ["duplicate", "clear", "missing", "conflict", "capped"])
def _retired_direct_path_test_comment_response_reaches_real_duplicate_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str, page_case: str,
) -> None:
    at = datetime(2026, 5, 13, 18, tzinfo=timezone.utc)
    proposal = _comment_proposal(
        f"prop-real-pages-{operation}-{page_case}", at,
        entry_status="applied" if operation == "rollback" else "pending",
    )
    programs_root = tmp_path / "programs"
    manifest_path = write_proposal_manifest(proposal, programs_root=programs_root)
    client = _FakeADOClient(rows_by_id={1001: {"rev": 7, "fields": {"System.Id": 1001, "System.Rev": 7}}})
    real_client = object.__new__(ADOClient)
    real_client._rest_base_url = client._rest_base_url
    requested: list[object] = []

    def request(method: str, url: str, **kwargs: object) -> SimpleNamespace:
        assert method == "GET"
        assert url == f"{client._rest_base_url}workItems/1001/comments?api-version=7.1-preview.4"
        requested.append(kwargs.get("params"))
        if page_case == "capped":
            body: dict[str, object] = {
                "comments": [], "count": 0, "continuationToken": f"page-{len(requested) + 1}",
            }
            headers: dict[str, str] = {}
        elif len(requested) == 1:
            body = {"comments": [{"id": 1, "text": "Unrelated"}], "count": 1, "continuationToken": "page-2"}
            headers = {}
        elif page_case == "missing":
            body = {"message": "private-response-detail"}
            headers = {}
        elif page_case == "conflict":
            body = {"comments": [], "continuationToken": "private-body"}
            headers = {"x-ms-continuationtoken": "private-header"}
        else:
            duplicate = (
                proposal.entries[0].proposed_value if operation == "apply"
                else "Vertex rollback action-123\nAlready recorded"
            )
            text = duplicate if page_case == "duplicate" else "Another unrelated comment"
            body = {"comments": [{"id": 2, "text": text}], "count": 1}
            headers = {}
        return SimpleNamespace(json=lambda: body, headers=headers)

    monkeypatch.setattr(real_client, "_request_response", request)
    monkeypatch.setattr(client, "list_work_item_comments", real_client.list_work_item_comments)
    writer = ADOWriter(client, programs_root=programs_root)
    if operation == "apply":
        artifacts = writer.apply_manifest(manifest_path, applied_at=at)
        entry = artifacts.proposal.entries[0]
        status, reason = entry.entry_status, entry.status_reason or ""
        persisted, _ = read_proposal_manifest(manifest_path)
        assert persisted.entries[0].entry_status == status
    else:
        result = writer.rollback_manifest(manifest_path, action_id="action-123", rolled_back_at=at).results[0]
        status, reason = result.status, result.status_reason or ""

    expected = {
        "duplicate": "skipped",
        "clear": "applied" if operation == "apply" else "rolled_back",
        "missing": "failed",
        "conflict": "failed",
        "capped": "conflict",
    }
    assert status == expected[page_case]
    assert len(requested) == (10 if page_case == "capped" else 2)
    assert requested[0] is None
    assert requested[1] == {"continuationToken": "page-2"}
    assert len(client.session.calls) == int(page_case == "clear")
    assert all(call["method"] == "POST" for call in client.session.calls)
    assert "private" not in reason
    if page_case != "clear":
        assert read_signals("demo", programs_root=programs_root) == ()


@pytest.mark.parametrize("operation", ["apply", "rollback"])
def _retired_direct_path_test_unexpected_comment_lookup_error_propagates_without_post(
    tmp_path: Path, operation: str,
) -> None:
    at = datetime(2026, 5, 13, 18, 0, tzinfo=timezone.utc)
    entry_status = "applied" if operation == "rollback" else "pending"
    proposal = _comment_proposal(f"prop-unexpected-{operation}", at, entry_status=entry_status)
    manifest_path = write_proposal_manifest(proposal, programs_root=tmp_path / "programs")
    rows_by_id = {1001: {"rev": 7, "fields": {"System.Id": 1001, "System.Rev": 7}}} if operation == "apply" else {}
    client = _FakeADOClient(rows_by_id=rows_by_id, comment_lookup_error=RuntimeError("unexpected failure"))
    writer = ADOWriter(client, programs_root=tmp_path / "programs")

    with pytest.raises(RuntimeError, match="unexpected failure"):
        if operation == "apply":
            writer.apply_manifest(manifest_path, applied_at=at)
        else:
            writer.rollback_manifest(manifest_path, action_id="action-123", rolled_back_at=at)

    assert client.session.calls == []


def test_empty_comment_signature_keeps_existing_no_lookup_behavior() -> None:
    client = _FakeADOClient(rows_by_id={})
    writer = ADOWriter(client)
    entry = ADOUpdateEntry(
        work_item_id=1001,
        action="add_comment",
        field_or_tag="comment",
        current_value=None,
        proposed_value=" \n\t",
        reason="test empty signature",
        revision_id=1,
    )

    assert writer._has_duplicate_comment(entry) is False
    assert client.comment_lookup_count == 0


def test_apply_manifest_rejects_expired_pending_entries(tmp_path: Path) -> None:
    manifest_path = write_proposal_manifest(
        ADOUpdateProposal(
            id="prop-expired",
            program_id="demo",
            edition_id="demo_weekly",
            issue_number=7,
            update_type="comment",
            created_at=datetime(2026, 5, 10, 10, 0, tzinfo=timezone.utc),
            expires_at=datetime(2026, 5, 11, 10, 0, tzinfo=timezone.utc),
            entries=(
                ADOUpdateEntry(
                    work_item_id=1001,
                    action="add_comment",
                    field_or_tag="comment",
                    current_value=None,
                    proposed_value="Vertex demo_weekly issue #007",
                    reason="Cited in confirmed issue #007.",
                    revision_id=7,
                ),
            ),
        ),
        programs_root=(tmp_path / "programs"),
    )

    with pytest.raises(ValueError, match="expired"):
        ADOWriter(_FakeADOClient(rows_by_id={1001: {"rev": 7, "fields": {"System.Id": 1001, "System.Rev": 7}}})).apply_manifest(
            manifest_path,
            applied_at=datetime(2026, 5, 12, 12, 0, tzinfo=timezone.utc),
        )

    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert payload["proposal_status"] == "expired"


def test_apply_manifest_rejects_locked_manifest(tmp_path: Path) -> None:
    manifest_path = write_proposal_manifest(
        ADOUpdateProposal(
            id="prop-locked",
            program_id="demo",
            edition_id="demo_weekly",
            issue_number=7,
            update_type="comment",
            created_at=datetime(2026, 5, 10, 10, 0, tzinfo=timezone.utc),
            expires_at=datetime(2026, 5, 11, 10, 0, tzinfo=timezone.utc),
            entries=(
                ADOUpdateEntry(
                    work_item_id=1001,
                    action="add_comment",
                    field_or_tag="comment",
                    current_value=None,
                    proposed_value="Vertex demo_weekly issue #007",
                    reason="Cited in confirmed issue #007.",
                    revision_id=7,
                ),
            ),
        ),
        programs_root=(tmp_path / "programs"),
    )

    with manifest_path.open("a+", encoding="utf-8") as handle:
        portalocker.lock(handle, portalocker.LOCK_EX | portalocker.LOCK_NB)
        with pytest.raises(ProposalManifestLockedError, match="Another apply is in progress"):
            ADOWriter(_FakeADOClient(rows_by_id={1001: {"rev": 7, "fields": {"System.Id": 1001, "System.Rev": 7}}})).apply_manifest(
                manifest_path,
                applied_at=datetime(2026, 5, 10, 12, 0, tzinfo=timezone.utc),
            )
        portalocker.unlock(handle)


class _FakeADOClient:
    def __init__(
        self,
        *,
        rows_by_id: dict[int, dict[str, Any]],
        comments_by_id: dict[int, list[dict[str, Any]]] | None = None,
        fail_patch_for: set[int] | None = None,
        comment_pagination_mode: str = "complete",
        comment_lookup_error: Exception | None = None,
    ) -> None:
        self.rows_by_id = rows_by_id
        self.comments_by_id = comments_by_id or {}
        self.comment_pagination_mode = comment_pagination_mode
        self.comment_lookup_error = comment_lookup_error
        self.comment_lookup_count = 0
        self.timeout = 30
        self.organization = "your-org"
        self.project = "One"
        self._vertex_synthetic_provider = True
        self._rest_base_url = "https://dev.azure.com/your-org/One/_apis/wit/"
        self._session = _FakeSession(self, fail_patch_for=fail_patch_for or set())
        # ADF-W1.1: ADOwriter._dispatch_write_operation now routes mutations through the
        # dedicated non-retrying session; alias it to the same fake so every
        # existing assertion against `_FakeSession.calls` keeps working.
        self._mutation_session = self._session

    @property
    def session(self) -> _FakeSession:
        return self._session

    def _headers(self) -> dict[str, str]:
        return {"Authorization": "Bearer fake", "Accept": "application/json", "Content-Type": "application/json"}

    def query_work_items_batch(self, work_item_ids: list[int], fields: tuple[str, ...]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for work_item_id in work_item_ids:
            if work_item_id not in self.rows_by_id:
                continue
            stored = self.rows_by_id[work_item_id]
            all_fields = dict(stored.get("fields", {}))
            rows.append(
                {
                    "id": work_item_id,
                    "rev": stored.get("rev"),
                    "fields": {field: all_fields[field] for field in fields if field in all_fields},
                }
            )
        return rows

    def list_work_item_comments(
        self,
        work_item_id: int,
        *,
        on_pagination: Any | None = None,
    ) -> list[dict[str, Any]]:
        self.comment_lookup_count += 1
        if self.comment_lookup_error is not None:
            raise self.comment_lookup_error
        if on_pagination is not None and self.comment_pagination_mode != "missing":
            total = len(self.comments_by_id.get(work_item_id, ()))
            outcomes = {
                "invalid": (object(),),
                "multiple": (
                    PaginationOutcome(total_fetched=0, page_count=1, is_truncated=False),
                    PaginationOutcome(total_fetched=0, page_count=1, is_truncated=False),
                ),
                "invalid_total": (PaginationOutcome(total_fetched=True, page_count=1, is_truncated=False),),  # type: ignore[arg-type]
                "mismatched_total": (PaginationOutcome(total_fetched=total + 1, page_count=1, is_truncated=False),),
                "invalid_page_count": (PaginationOutcome(total_fetched=total, page_count=True, is_truncated=False),),  # type: ignore[arg-type]
                "zero_pages": (PaginationOutcome(total_fetched=total, page_count=0, is_truncated=False),),
                "invalid_truncation": (PaginationOutcome(total_fetched=total, page_count=1, is_truncated=1),),  # type: ignore[arg-type]
                "truncated": (PaginationOutcome(total_fetched=total, page_count=10, is_truncated=True),),
            }.get(
                self.comment_pagination_mode,
                (PaginationOutcome(total_fetched=total, page_count=1, is_truncated=False),),
            )
            for outcome in outcomes:
                on_pagination(outcome)  # type: ignore[arg-type]
        return list(self.comments_by_id.get(work_item_id, ()))


class _FakeSession:
    def __init__(self, client: _FakeADOClient, *, fail_patch_for: set[int] | None = None) -> None:
        self.client = client
        self.calls: list[dict[str, Any]] = []
        self._next_comment_id = 10000
        self.fail_patch_for: set[int] = fail_patch_for or set()

    def request(self, method: str, url: str, **kwargs: Any) -> _FakeResponse:
        self.calls.append({"method": method, "url": url, **kwargs})
        work_item_id = int(url.split("/workItems/")[1].split("/")[0].split("?")[0])
        if method == "POST" and url.endswith("comments?api-version=7.1-preview.4"):
            text = str(kwargs["json"]["text"])
            comment_id = self._next_comment_id
            self._next_comment_id += 1
            self.client.comments_by_id.setdefault(work_item_id, []).append({"id": comment_id, "text": text})
            return _FakeResponse({"id": comment_id, "text": text})
        if method == "PATCH" and url.endswith("?api-version=7.1"):
            if work_item_id in self.fail_patch_for:
                return _FakeResponse({"message": "Test op failed: System.Rev mismatch"}, status_code=400)
            for op in kwargs["json"]:
                if op["op"] == "test":  # read-only assertion — do not apply as a write
                    continue
                field_name = str(op["path"]).removeprefix("/fields/")
                self.client.rows_by_id[work_item_id].setdefault("fields", {})[field_name] = op["value"]
            return _FakeResponse({"id": work_item_id})
        raise AssertionError(f"Unexpected fake request: {method} {url}")


class _FakeResponse:
    def __init__(self, payload: dict[str, Any], status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code
        self.text = json.dumps(payload)

    def json(self) -> dict[str, Any]:
        return self._payload


# ---------------------------------------------------------------------------
# Inline test-op: four-outcome cassette (S1A.2)
# ---------------------------------------------------------------------------


def _retired_direct_path_test_inline_test_op_four_outcomes(tmp_path: Path) -> None:
    """Verify inline PATCH test-op covers applied, conflict, skipped, and failed."""
    programs_root = tmp_path / "programs"
    applied_at = datetime(2026, 5, 20, 12, 0, tzinfo=timezone.utc)

    proposal = ADOUpdateProposal(
        id="prop-test-op",
        program_id="demo",
        edition_id="demo_weekly",
        issue_number=9,
        update_type="field",
        created_at=applied_at - timedelta(hours=1),
        expires_at=applied_at + timedelta(hours=48),
        entries=(
            # 1. applied — test op passes, field written
            ADOUpdateEntry(
                work_item_id=2001,
                action="set_field",
                field_or_tag="Custom.RiskLevel",
                current_value="medium",
                proposed_value="high",
                reason="Risk escalation.",
                revision_id=3,
            ),
            # 2. conflict — test op fails (race: revision changed between preflight and PATCH)
            ADOUpdateEntry(
                work_item_id=2002,
                action="add_tag",
                field_or_tag="System.Tags",
                current_value=None,
                proposed_value="Needs-Review",
                reason="Coverage gap.",
                revision_id=5,
            ),
            # 3. skipped — duplicate comment (POST path, no PATCH test op involved)
            ADOUpdateEntry(
                work_item_id=2003,
                action="add_comment",
                field_or_tag="comment",
                current_value=None,
                proposed_value="Vertex demo_weekly issue #009\nAlready posted.",
                reason="Cited in issue #009.",
                revision_id=7,
            ),
            # 4. failed — work item not found (live_row is None)
            ADOUpdateEntry(
                work_item_id=9999,
                action="set_field",
                field_or_tag="Custom.RiskLevel",
                current_value="low",
                proposed_value="medium",
                reason="Missing item.",
                revision_id=1,
            ),
        ),
    )

    manifest_path = write_proposal_manifest(proposal, programs_root=programs_root)
    client = _FakeADOClient(
        rows_by_id={
            2001: {"rev": 3, "fields": {"System.Id": 2001, "System.Rev": 3, "Custom.RiskLevel": "medium"}},
            2002: {"rev": 5, "fields": {"System.Id": 2002, "System.Rev": 5, "System.Tags": ""}},
            2003: {"rev": 7, "fields": {"System.Id": 2003, "System.Rev": 7}},
        },
        comments_by_id={
            2003: [{"id": 801, "text": "Vertex demo_weekly issue #009\nAlready posted."}]
        },
        fail_patch_for={2002},  # simulate race: WI 2002's revision changed after preflight
    )

    artifacts = ADOWriter(client, programs_root=programs_root).apply_manifest(
        manifest_path, applied_at=applied_at
    )
    updated_proposal, _ = read_proposal_manifest(manifest_path)

    assert [e.entry_status for e in updated_proposal.entries] == [
        "applied",
        "conflict",
        "skipped",
        "failed",
    ]
    assert artifacts.applied_count == 1
    assert artifacts.conflict_count == 1
    assert artifacts.skipped_count == 1
    assert artifacts.failed_count == 1

    # Verify the applied PATCH carried the test op as the first operation
    patch_call = next(c for c in client.session.calls if c["method"] == "PATCH")
    ops = patch_call["json"]
    assert ops[0] == {"op": "test", "path": "/fields/System.Rev", "value": 3}


# ---------------------------------------------------------------------------
# Lazy migration: old manifests without status_reason/remote_rev (S1A.5)
# ---------------------------------------------------------------------------


def test_lazy_migration_old_manifest_fields_are_none() -> None:
    """Old manifest documents without status_reason/remote_rev deserialize to None."""
    document = {
        "id": "prop-old",
        "program_id": "demo",
        "edition_id": "demo_weekly",
        "issue_number": 5,
        "update_type": "comment",
        "created_at": "2026-01-01T00:00:00+00:00",
        "expires_at": "2026-01-08T00:00:00+00:00",
        "proposal_status": "applied",
        "entries": [
            {
                "work_item_id": 42,
                "action": "add_comment",
                "field_or_tag": "comment",
                "current_value": None,
                "proposed_value": "Hello",
                "reason": "Legacy entry.",
                "revision_id": 3,
                "entry_status": "applied",
                # status_reason and remote_rev intentionally absent
            }
        ],
    }

    proposal = proposal_from_document(document)

    assert len(proposal.entries) == 1
    entry = proposal.entries[0]
    assert entry.status_reason is None
    assert entry.remote_rev is None
    assert entry.entry_status == "applied"


def test_new_fields_round_trip_through_manifest(tmp_path: Path) -> None:
    """status_reason and remote_rev survive a write → read round-trip."""
    from src.core.ado_proposal import proposal_to_document

    applied_at = datetime(2026, 5, 20, 12, 0, tzinfo=timezone.utc)
    entry = ADOUpdateEntry(
        work_item_id=99,
        action="set_field",
        field_or_tag="Custom.RiskLevel",
        current_value="low",
        proposed_value="high",
        reason="Escalation.",
        revision_id=11,
        entry_status="applied",
        status_reason=None,
        remote_rev=11,
    )
    proposal = ADOUpdateProposal(
        id="prop-round-trip",
        program_id="demo",
        edition_id="demo_weekly",
        issue_number=3,
        update_type="field",
        created_at=applied_at,
        expires_at=applied_at + timedelta(hours=48),
        entries=(entry,),
    )

    doc = proposal_to_document(proposal, proposal_status="applied")
    restored = proposal_from_document(doc)

    assert restored.entries[0].remote_rev == 11
    assert restored.entries[0].status_reason is None
