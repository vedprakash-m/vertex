from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner
import yaml

from cli import app
from src.commands import ado as ado_cmd
from src.commands import notify as notify_cmd
from src.commands.confirm_stages.weekly_summary_card import post_confirm_weekly_summary_card
from src.commands.escalate import EscalationPreview, _send_escalation_email
from src.commands import meeting_close as meeting_close_cmd
from src.commands.meeting_close import generate_meeting_close_artifacts
from src.commands.report_email import _send_draft_email
from src.commands.review_full import _build_section_review_teams_sender
from src.core.actuation_approval_store import ActuationAdmissionRequest
from src.core.actuation_outbox import (
    create_actuation_approval,
    create_task_idempotency_key,
    dispatch_approved_actuation_intent,
    enqueue_approved_actuation_intent,
    revoke_actuation_approval,
)
from src.core.actuation_approval_store import ActuationPreflightObservation
from src.core.ado_client import ADOClient
from src.core.ado_proposal import (
    ADOUpdateEntry,
    ADOUpdateProposal,
    read_proposal_manifest,
    write_proposal_manifest,
)
from src.core.exceptions import StateError
from src.core.ledger.event_log import ConfidenceTier, TemporalConfidence, build_event_envelope, write_event
from src.core.models import (
    Confidence,
    NotifyPreview,
    RiskLevel,
)
from src.core.models_v2 import ActionItem, ActionSourceType, ActionStatus, ADOConfig, Program
from src.core.operation_capabilities import approved_remote_marker, create_target_identity, semantic_effect_key
from src.core.operator_identity import OperatorIdentity
from src.m365.ado_writer import ADOWriter
from src.m365.graph_send_client import GraphMailMessage
from src.m365.outbound_dispatch import dispatch_email_via_outbox, dispatch_teams_card_via_outbox
from tests.support.report_test_setup import disable_kusto_in_report_copy, stage_v2_report_workspace
from tests.support.synthetic_report_source import EDITION_NAME, build_synthetic_report_source
from tests.support.ado_write_gateway_fake import install_legacy_write_transport


_NOW = datetime(2026, 11, 19, 18, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _legacy_write_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    install_legacy_write_transport(monkeypatch)


class _FakeBackend:
    def __init__(self) -> None:
        self.work_items: dict[int, dict] = {}
        self._next_id = 5001

    def create_work_item(self, patch: list[dict]) -> int:
        fields: dict[str, object] = {}
        for op in patch:
            fields[op["path"].split("/fields/")[1]] = op["value"]
        wid = self._next_id
        self._next_id += 1
        self.work_items[wid] = {"id": wid, "rev": 1, "fields": fields}
        return wid


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self.status_code = 200
        self._payload = payload
        self.text = "{}"
        self.headers: dict[str, str] = {}

    def json(self) -> dict:
        return self._payload


class _FakeReadSession:
    def __init__(self, backend: _FakeBackend) -> None:
        self.backend = backend
        self.calls: list[dict] = []

    def request(self, method: str, url: str, **kwargs) -> _FakeResponse:
        self.calls.append({"method": method, "url": url, **kwargs})
        if "wiql" in url:
            return _FakeResponse({"workItems": []})
        if "workitemsbatch" in url:
            return _FakeResponse({"value": []})
        raise AssertionError(f"Unexpected read call: {method} {url}")


class _FakeMutationSession:
    def __init__(self, backend: _FakeBackend) -> None:
        self.backend = backend
        self.calls: list[dict] = []

    def request(self, method: str, url: str, **kwargs) -> _FakeResponse:
        self.calls.append({"method": method, "url": url, **kwargs})
        wid = self.backend.create_work_item(kwargs["json"])
        fields = dict(self.backend.work_items[wid]["fields"])
        fields.setdefault("System.CreatedBy", r"CONTOSO\reviewer")
        now_iso = max(_NOW, datetime.now(timezone.utc)).isoformat()
        marker = next(
            (
                tag.strip().removeprefix("vertex-intent-")
                for tag in str(fields.get("System.Tags", "")).split(";")
                if tag.strip().startswith("vertex-intent-")
            ),
            "intent-s7",
        )
        return _FakeResponse(
            {
                "id": wid,
                "rev": 1,
                "intent_id": marker,
                "approval_id": "approval-s7",
                "provider": "ado",
                "provider_tenant_id": "your-org",
                "provider_project": "ExampleProject",
                "operation": "create_task.v1",
                "provider_target_identity": "ExampleProject:new",
                "preflight_revision": 1,
                "fields": fields,
                "provider_request_id": f"req-{wid}",
                "provider_correlation_id": marker,
                "evidence_version": "snap-s7",
                "policy_version": "pol-s7",
                "dispatched_at": now_iso,
                "observed_at": now_iso,
            }
        )


def _fake_ado_client() -> ADOClient:
    backend = _FakeBackend()
    client = object.__new__(ADOClient)
    client._vertex_synthetic_provider = True
    client.organization = "your-org"
    client.project = "ExampleProject"
    client.timeout = 30
    client.auth_method = "pat"
    client.show_progress = False
    client._rest_base_url = "https://dev.azure.com/your-org/ExampleProject/_apis/wit/"
    client._session = _FakeReadSession(backend)
    client._mutation_session = _FakeMutationSession(backend)
    client._headers = lambda: {"Authorization": "Bearer fake", "Accept": "application/json"}
    return client


def _operator_identity() -> OperatorIdentity:
    return OperatorIdentity(
        actor="reviewer@example.test",
        principal=r"CONTOSO\reviewer",
        machine="reviewer-host",
        session="session-s7",
    )


def _create_task_proposal(
    programs_root: Path,
    *,
    program_id: str = "acme",
    proposal_id: str = "prop-s7-1",
    intent_id: str = "intent-s7-1",
    approval_id: str = "approval-s7",
) -> tuple[ADOUpdateProposal, Path, ActuationAdmissionRequest]:
    desired_value = {
        "System.Title": "Follow up on rollout gate",
        "System.AreaPath": r"ExampleProject\Acme\Deployment",
        "System.AssignedTo": "alice@example.test",
        "System.Tags": f"vertex-intent-{intent_id}",
    }
    target_identity = create_target_identity(
        provider="ado",
        tenant="your-org",
        project="ExampleProject",
        causal_occurrence_id="action-s7",
        payload=desired_value,
    )
    effect_key = semantic_effect_key(
        program_id=program_id,
        provider="ado",
        tenant="your-org",
        project="ExampleProject",
        operation="create_task.v1",
        target_identity=target_identity,
        causal_occurrence_id="action-s7",
        payload=desired_value,
    )
    marker = approved_remote_marker(
        operation="create_task.v1",
        semantic_effect_key=effect_key,
    )
    authorized_effect = {
        "program_id": program_id,
        "intent_id": intent_id,
        "approval_id": approval_id,
        "provider": "ado",
        "tenant_id": "your-org",
        "project": "ExampleProject",
        "operation": "create_task.v1",
        "target_identity": target_identity,
        "desired_value": dict(desired_value),
        "execution_principal": r"CONTOSO\reviewer",
        "audience_manifest": {
            "generated_at": _NOW.isoformat(),
            "program_id": program_id,
            "entries": [],
        },
        "intended_recipients": [],
        "preflight_revision": 1,
        "precondition_observed_at": _NOW.isoformat(),
        "evidence_version": "snap-s7",
        "policy_version": "pol-s7",
        "rollback_mechanism": "none",
    }
    task = {
        "title": "Follow up on rollout gate",
        "area_path": r"ExampleProject\Acme\Deployment",
        "assigned_to": "alice@example.test",
        "approved_remote_marker": marker,
        "authorized_effect": authorized_effect,
    }
    entry = ADOUpdateEntry(
        work_item_id=0,
        action="create_task",
        field_or_tag="Task",
        current_value=None,
        proposed_value=json.dumps(task),
        reason="action-s7",
        operation_intent_id=intent_id,
    )
    proposal = ADOUpdateProposal(
        id=proposal_id,
        program_id=program_id,
        edition_id="acme_weekly",
        issue_number=1,
        update_type="action_item",
        created_at=_NOW - timedelta(hours=1),
        expires_at=_NOW + timedelta(hours=48),
        entries=(entry,),
    )
    manifest_path = write_proposal_manifest(proposal, programs_root=programs_root)

    outbox_payload = {
        "program_id": program_id,
        "operation": "create_task.v1",
        "operation_intent_id": intent_id,
        "proposal_id": proposal_id,
        "causal_occurrence_id": "action-s7",
        "org": "your-org",
        "project": "ExampleProject",
        "title": "Follow up on rollout gate",
        "description": None,
        "assigned_to": "alice@example.test",
        "area_path": r"ExampleProject\Acme\Deployment",
        "iteration_path": None,
        "parent_work_item_id": None,
        "priority": None,
        "target_date": None,
        "tags": f"vertex-intent-{intent_id}; {marker}",
        "approved_remote_marker": marker,
        "desired_effect": dict(desired_value),
        "authorized_effect": authorized_effect,
        "semantic_effect_id": effect_key,
        "target_identity": target_identity,
    }
    admission_request = ActuationAdmissionRequest(
        program_id=program_id,
        intent_id=intent_id,
        proposal_id=proposal_id,
        provider="ado",
        tenant="your-org",
        project="ExampleProject",
        operation="create_task.v1",
        target_identity=target_identity,
        causal_occurrence_id="action-s7",
        desired_effect=dict(desired_value),
        payload_json=json.dumps(outbox_payload, sort_keys=True),
        approval_policy_version="pol-s7",
        rate_scope="program:acme",
        rate_limit=5,
        blast_radius=1,
        scope_enabled=True,
        rule_enabled=True,
        expected_revision=None,
        expected_state=None,
        evidence_snapshot_id="snap-s7",
        evidence_expires_at=_NOW + timedelta(hours=24),
    )
    return proposal, manifest_path, admission_request


def test_ado_writer_create_task_requires_durable_approval_and_succeeds_when_approved(tmp_path: Path) -> None:
    programs_root = tmp_path / "programs"
    _, manifest_path, _ = _create_task_proposal(programs_root)

    # 1. Missing approval -> zero provider calls.
    # Use a standard ADOWriter create_task proposal (without pre-baked marker)
    # so ADOWriter reaches its dispatch path on unpatched HEAD and proves TSB-G01.
    writer_task = {
        "title": "Follow up on rollout gate",
        "area_path": r"ExampleProject\Acme\Deployment",
        "assigned_to": "alice@example.test",
    }
    writer_task["authorized_effect"] = {
        "program_id": "acme",
        "intent_id": "intent-s7-writer",
        "approval_id": "approval-s7-writer",
        "provider": "ado",
        "tenant_id": "your-org",
        "project": "ExampleProject",
        "operation": "create_task.v1",
        "target_identity": "ExampleProject:new",
        "desired_value": {
            "System.Title": writer_task["title"],
            "System.AreaPath": writer_task["area_path"],
            "System.AssignedTo": writer_task["assigned_to"],
            "System.Tags": "vertex-intent-intent-s7-writer",
        },
        "execution_principal": r"CONTOSO\reviewer",
        "audience_manifest": {
            "generated_at": _NOW.isoformat(),
            "program_id": "acme",
            "entries": [],
        },
        "intended_recipients": [],
        "preflight_revision": 1,
        "precondition_observed_at": _NOW.isoformat(),
        "evidence_version": "snap-s7",
        "policy_version": "pol-s7",
        "rollback_mechanism": "none",
    }
    writer_proposal = ADOUpdateProposal(
        id="prop-s7-unapproved",
        program_id="acme",
        edition_id="acme_weekly",
        issue_number=1,
        update_type="action_item",
        created_at=_NOW - timedelta(hours=1),
        expires_at=_NOW + timedelta(hours=48),
        entries=(
            ADOUpdateEntry(
                work_item_id=0,
                action="create_task",
                field_or_tag="Task",
                current_value=None,
                proposed_value=json.dumps(writer_task),
                reason="action-s7",
                operation_intent_id="intent-s7-writer",
            ),
        ),
    )
    manifest_path = write_proposal_manifest(writer_proposal, programs_root=programs_root)

    unapproved_client = _fake_ado_client()
    denied_artifacts = ADOWriter(unapproved_client, programs_root=programs_root).apply_manifest(
        manifest_path,
        applied_at=_NOW,
    )
    assert denied_artifacts.applied_count == 0
    assert unapproved_client._mutation_session.calls == []

    # 2. Revoked approval -> zero provider calls via outbox dispatch.
    _, _, revoked_req = _create_task_proposal(
        programs_root,
        proposal_id="prop-s7-revoked",
        intent_id="intent-s7-revoked",
        approval_id="approval-s7-revoked",
    )
    revoked_approval = create_actuation_approval(
        programs_root,
        request=revoked_req,
        approver=_operator_identity(),
        approved_at=_NOW - timedelta(minutes=10),
        expires_at=_NOW + timedelta(hours=2),
        approval_id="approval-s7-revoked",
    )
    revoked_entry = enqueue_approved_actuation_intent(
        programs_root,
        request=revoked_req,
        approval=revoked_approval,
        now=_NOW,
    )
    revoke_actuation_approval(
        programs_root,
        program_id="acme",
        approval_id=revoked_approval.approval_id,
        intent_id=revoked_req.intent_id,
        revision=revoked_approval.revision,
        revoked_by=_operator_identity(),
        reason="denied by operator",
        now=_NOW,
    )
    revoked_provider = Mock()
    revoked_outcome = dispatch_approved_actuation_intent(
        program_id="acme",
        outbox_id=revoked_entry.outbox_id,
        owner="worker-s7",
        programs_root=programs_root,
        preflight_fn=lambda _r: ActuationPreflightObservation(
            evidence_snapshot_id="snap-s7",
            target_count=0,
            current_revision=None,
            current_state=None,
            marker_found=False,
            observed_at=_NOW,
        ),
        dispatch_fn=revoked_provider,
        approval_policy_version="pol-s7",
        scope_enabled=True,
        rule_enabled=True,
        now=_NOW,
    )
    assert revoked_outcome.status != "completed"
    revoked_provider.assert_not_called()

    # 3. Valid durable approval -> approved outbox dispatch succeeds with one provider call.
    from tests.support.actuation_reconciliation import synthetic_completed_reconciliation
    from src.core.actuation_outbox import DispatchResult

    _, _, approved_req = _create_task_proposal(
        programs_root,
        proposal_id="prop-s7-approved",
        intent_id="intent-s7-approved",
        approval_id="approval-s7-approved",
    )
    approval = create_actuation_approval(
        programs_root,
        request=approved_req,
        approver=_operator_identity(),
        approved_at=_NOW - timedelta(minutes=5),
        expires_at=_NOW + timedelta(hours=2),
        approval_id="approval-s7-approved",
    )
    approved_entry = enqueue_approved_actuation_intent(
        programs_root,
        request=approved_req,
        approval=approval,
        now=_NOW,
    )
    provider_calls: list[str] = []

    def _dispatch(retained) -> DispatchResult:
        provider_calls.append(retained.outbox_id)
        authorized = json.loads(retained.payload_json)["authorized_effect"]
        return DispatchResult(
            succeeded=True,
            remote_id=5001,
            remote_rev=1,
            reconciliation=synthetic_completed_reconciliation(
                authorized,
                remote_id=5001,
                remote_rev=1,
            ),
        )

    outcome = dispatch_approved_actuation_intent(
        program_id="acme",
        outbox_id=approved_entry.outbox_id,
        owner="worker-s7",
        programs_root=programs_root,
        preflight_fn=lambda _r: ActuationPreflightObservation(
            evidence_snapshot_id="snap-s7",
            target_count=0,
            current_revision=None,
            current_state=None,
            marker_found=False,
            observed_at=_NOW,
        ),
        dispatch_fn=_dispatch,
        approval_policy_version="pol-s7",
        scope_enabled=True,
        rule_enabled=True,
        now=_NOW,
    )
    assert outcome.status == "completed"
    assert len(provider_calls) == 1


def test_ado_apply_cli_blocks_unapproved_yes_and_batch_rule_and_succeeds_when_approved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root = tmp_path / "programs"
    fake_program = Program(
        schema_version="3.0",
        id="acme",
        name="Acme",
        ado=ADOConfig(
            organization="your-org",
            project="ExampleProject",
            area_paths=(r"ExampleProject\Acme",),
            work_item_types=("Task",),
            date_window_days=14,
            excluded_states=(),
        ),
    )
    monkeypatch.setattr(ado_cmd, "PROGRAMS_ROOT", programs_root)
    monkeypatch.setattr(ado_cmd.gather_command_helpers, "_load_program_context", lambda *_a, **_kw: (fake_program, ()))
    monkeypatch.setattr(ado_cmd.getpass, "getuser", lambda: "tester")

    def _write_cli_task_proposal(proposal_id: str, intent_id: str) -> None:
        task_doc = {
            "title": "Follow up on rollout gate",
            "area_path": r"ExampleProject\Acme\Deployment",
            "assigned_to": "alice@example.test",
            "authorized_effect": {
                "program_id": "acme",
                "intent_id": intent_id,
                "approval_id": f"approval-{intent_id}",
                "provider": "ado",
                "tenant_id": "your-org",
                "project": "ExampleProject",
                "operation": "create_task.v1",
                "target_identity": "ExampleProject:new",
                "desired_value": {
                    "System.Title": "Follow up on rollout gate",
                    "System.AreaPath": r"ExampleProject\Acme\Deployment",
                    "System.AssignedTo": "alice@example.test",
                    "System.Tags": f"vertex-intent-{intent_id}",
                },
                "execution_principal": r"CONTOSO\reviewer",
                "audience_manifest": {
                    "generated_at": _NOW.isoformat(),
                    "program_id": "acme",
                    "entries": [],
                },
                "intended_recipients": [],
                "preflight_revision": 1,
                "precondition_observed_at": _NOW.isoformat(),
                "evidence_version": "snap-s7",
                "policy_version": "pol-s7",
                "rollback_mechanism": "none",
            },
        }
        write_proposal_manifest(
            ADOUpdateProposal(
                id=proposal_id,
                program_id="acme",
                edition_id="acme_weekly",
                issue_number=1,
                update_type="action_item",
                created_at=datetime.now(timezone.utc) - timedelta(hours=1),
                expires_at=datetime.now(timezone.utc) + timedelta(hours=48),
                entries=(
                    ADOUpdateEntry(
                        work_item_id=0,
                        action="create_task",
                        field_or_tag="Task",
                        current_value=None,
                        proposed_value=json.dumps(task_doc),
                        reason="action-s7",
                        operation_intent_id=intent_id,
                    ),
                ),
            ),
            programs_root=programs_root,
        )

    # 1. Interactive decline -> zero provider calls.
    _write_cli_task_proposal("prop-cli-decline", "intent-cli-decline")
    decline_client = _fake_ado_client()
    monkeypatch.setattr(ado_cmd, "ADOClient", lambda **_: decline_client)
    decline_res = CliRunner().invoke(app, ["ado", "apply", "--proposal", "prop-cli-decline"], input="n\n")
    assert decline_res.exit_code == 1
    assert decline_client._mutation_session.calls == []

    # 2. --yes without durable approval -> zero provider calls (closes TSB-G01).
    _write_cli_task_proposal("prop-cli-yes", "intent-cli-yes")
    yes_client = _fake_ado_client()
    monkeypatch.setattr(ado_cmd, "ADOClient", lambda **_: yes_client)
    CliRunner().invoke(app, ["ado", "apply", "--proposal", "prop-cli-yes", "--yes"])
    assert yes_client._mutation_session.calls == []

    # 3. Promoted batch rule without durable approval -> zero provider calls (closes TSB-G01).
    _write_cli_task_proposal("prop-cli-batch", "intent-cli-batch")
    monkeypatch.setattr(
        ado_cmd,
        "_batch_approval_rule_for_action_type",
        lambda *_a, **_kw: SimpleNamespace(
            proposal=SimpleNamespace(rule_id="approval:action_item", action_type="action_item")
        ),
        raising=False,
    )
    batch_client = _fake_ado_client()
    monkeypatch.setattr(ado_cmd, "ADOClient", lambda **_: batch_client)
    CliRunner().invoke(app, ["ado", "apply", "--proposal", "prop-cli-batch"])
    assert batch_client._mutation_session.calls == []

    # 4. Interactive human approval ('y') with durable approval -> succeeds with one provider POST.
    import hashlib
    from src.core._db import open_program_db_with_retry
    from src.core.actuation_approval_store import _APPROVAL_SCHEMA_SQL
    from src.core.actuation_outbox import outbox_db_path
    from src.core.ledger.durable_outbox_store import enqueue_with_effect
    from src.core.workspace_lease import ACTUATION_DISPATCH_DOMAIN
    from src.m365.ado_writer import _authorized_create_effect_binding, _create_remote_tags

    monkeypatch.setattr(ado_cmd, "_batch_approval_rule_for_action_type", lambda *_a, **_kw: None, raising=False)
    policy_path = programs_root / "acme" / "policies" / "actuation_rules.yaml"
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    policy_path.write_text(
        "\n".join(
            (
                "actuation:",
                "  enabled: true",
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
    cli_now = datetime.now(timezone.utc)
    cli_tags = _create_remote_tags(
        base_tags=None,
        operation_intent_id="intent-cli-approved",
        approved_marker=None,
    )
    cli_target = "ExampleProject:new"
    cli_authorized_seed = {
        "program_id": "acme",
        "intent_id": "intent-cli-approved",
        "approval_id": "approval-s7",
        "provider": "ado",
        "tenant_id": "your-org",
        "project": "ExampleProject",
        "operation": "create_task.v1",
        "target_identity": cli_target,
        "desired_value": {
            "System.Title": "Follow up on rollout gate",
            "System.AreaPath": r"ExampleProject\Acme\Deployment",
            "System.AssignedTo": "alice@example.test",
            "System.Tags": cli_tags,
        },
        "execution_principal": r"CONTOSO\reviewer",
        "audience_manifest": {"generated_at": cli_now.isoformat(), "program_id": "acme", "entries": []},
        "intended_recipients": [],
        "preflight_revision": 1,
        "precondition_observed_at": cli_now.isoformat(),
        "evidence_version": "snap-s7",
        "policy_version": "pol-s7",
        "rollback_mechanism": "none",
    }
    cli_task = {
        "title": "Follow up on rollout gate",
        "area_path": r"ExampleProject\Acme\Deployment",
        "assigned_to": "alice@example.test",
        "authorized_effect": cli_authorized_seed,
    }
    cli_authorized, cli_effect = _authorized_create_effect_binding({
        **cli_task,
        "program_id": "acme",
        "org": "your-org",
        "project": "ExampleProject",
        "operation_intent_id": "intent-cli-approved",
        "tags": cli_tags,
        "causal_occurrence_id": "action-s7",
    })
    cli_outbox_payload = {
        "program_id": "acme",
        "operation": "create_task.v1",
        "operation_intent_id": "intent-cli-approved",
        "proposal_id": "prop-cli-approved",
        "causal_occurrence_id": "action-s7",
        "org": "your-org",
        "project": "ExampleProject",
        "title": "Follow up on rollout gate",
        "description": None,
        "assigned_to": "alice@example.test",
        "area_path": r"ExampleProject\Acme\Deployment",
        "iteration_path": None,
        "parent_work_item_id": None,
        "priority": None,
        "target_date": None,
        "tags": cli_tags,
        "approved_remote_marker": None,
        "authorized_effect": cli_authorized_seed,
        "semantic_effect_id": cli_effect,
        "target_identity": cli_authorized.target_identity,
    }
    cli_payload_json = json.dumps(cli_outbox_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    cli_approval_payload = dict(cli_outbox_payload)
    cli_approval_payload.pop("semantic_effect_id")
    cli_approval_payload.pop("target_identity")
    cli_approval_payload.pop("causal_occurrence_id")
    cli_sha = hashlib.sha256(
        json.dumps(cli_approval_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    cli_db = outbox_db_path("acme", programs_root=programs_root)
    cli_enqueued, _ = enqueue_with_effect(
        cli_db,
        outbox_id=create_task_idempotency_key(
            program_id="acme",
            org="your-org",
            project="ExampleProject",
            operation_intent_id="intent-cli-approved",
        ),
        domain=ACTUATION_DISPATCH_DOMAIN,
        correlation_id=create_task_idempotency_key(
            program_id="acme",
            org="your-org",
            project="ExampleProject",
            operation_intent_id="intent-cli-approved",
        ),
        payload_json=cli_payload_json,
        effect_id=cli_effect,
    )
    approved_at = cli_now - timedelta(minutes=5)
    expires_at = cli_now + timedelta(hours=2)
    with open_program_db_with_retry(cli_db, durability="strict") as connection:
        connection.executescript(_APPROVAL_SCHEMA_SQL)
        connection.execute(
            """
            INSERT INTO outbox_approvals (
                approval_id, intent_id, revision, semantic_effect_key, payload_sha256,
                approval_policy_version, approver_actor, approver_principal,
                approver_machine, approver_session, evidence_snapshot_id,
                evidence_expires_at, approved_at, expires_at
            ) VALUES (?, ?, 1, ?, ?, 'pol-s7', 'tester', 'CONTOSO\\reviewer',
                      'reviewer-host', 'session-s7', 'snap-s7', ?, ?, ?)
            """,
            (
                "approval-s7",
                "intent-cli-approved",
                cli_effect,
                cli_sha,
                (cli_now + timedelta(hours=24)).isoformat(),
                approved_at.isoformat(),
                expires_at.isoformat(),
            ),
        )
        connection.execute(
            "INSERT INTO outbox_current_approvals (intent_id, approval_id, revision) VALUES (?, ?, 1)",
            ("intent-cli-approved", "approval-s7"),
        )
        connection.execute(
            """
            INSERT INTO outbox_admissions (
                outbox_id, intent_id, approval_id, approval_revision,
                semantic_effect_key, payload_sha256, desired_effect_hash,
                provider, tenant, project, operation, target_identity,
                causal_occurrence_id, expected_revision, expected_state,
                rate_key, rate_limit, blast_radius, admitted_at
            ) VALUES (?, ?, ?, 1, ?, ?, 'fixture-desired', 'ado', 'your-org', 'ExampleProject',
                      'create_task.v1', ?, 'action-s7', NULL, NULL, 'prop-cli-approved', 1, 1, ?)
            """,
            (
                cli_enqueued.outbox_id,
                "intent-cli-approved",
                "approval-s7",
                cli_effect,
                cli_sha,
                cli_authorized.target_identity,
                approved_at.isoformat(),
            ),
        )
    manifest_path = write_proposal_manifest(
        ADOUpdateProposal(
            id="prop-cli-approved",
            program_id="acme",
            edition_id="acme_weekly",
            issue_number=1,
            update_type="action_item",
            created_at=cli_now - timedelta(hours=1),
            expires_at=cli_now + timedelta(hours=48),
            entries=(
                ADOUpdateEntry(
                    work_item_id=0,
                    action="create_task",
                    field_or_tag="Task",
                    current_value=None,
                    proposed_value=json.dumps(cli_task),
                    reason="action-s7",
                    operation_intent_id="intent-cli-approved",
                ),
            ),
        ),
        programs_root=programs_root,
    )
    approved_client = _fake_ado_client()
    monkeypatch.setattr(ado_cmd, "ADOClient", lambda **_: approved_client)
    approved_res = CliRunner().invoke(
        app,
        ["ado", "apply", "--proposal", "prop-cli-approved"],
        input="y\n",
    )
    applied_prop, _ = read_proposal_manifest(manifest_path)
    assert approved_res.exit_code == 0, f"{approved_res.output}\nstatus_reason={applied_prop.entries[0].status_reason}"
    assert len(approved_client._mutation_session.calls) == 1


def test_non_create_ado_mutations_and_rollback_make_zero_provider_writes(tmp_path: Path) -> None:
    programs_root = tmp_path / "programs"
    proposal = ADOUpdateProposal(
        id="prop-non-create",
        program_id="acme",
        edition_id="acme_weekly",
        issue_number=1,
        update_type="comment",
        created_at=_NOW,
        expires_at=_NOW + timedelta(hours=48),
        entries=(
            ADOUpdateEntry(
                work_item_id=1001,
                action="add_comment",
                field_or_tag="comment",
                current_value=None,
                proposed_value="Synthetic comment",
                reason="r",
                revision_id=1,
            ),
            ADOUpdateEntry(
                work_item_id=1002,
                action="add_tag",
                field_or_tag="System.Tags",
                current_value="alpha",
                proposed_value="Needs-Review",
                reason="r",
                revision_id=1,
            ),
            ADOUpdateEntry(
                work_item_id=1003,
                action="set_field",
                field_or_tag="Custom.Risk",
                current_value="low",
                proposed_value="high",
                reason="r",
                revision_id=1,
            ),
        ),
    )
    manifest_path = write_proposal_manifest(proposal, programs_root=programs_root)
    client = _fake_ado_client()
    writer = ADOWriter(client, programs_root=programs_root)
    apply_res = writer.apply_manifest(manifest_path, applied_at=_NOW)
    assert apply_res.applied_count == 0
    assert client._mutation_session.calls == []

    rb_res = writer.rollback_manifest(manifest_path, action_id="act-1", rolled_back_at=_NOW)
    assert rb_res.rolled_back_count == 0
    assert client._mutation_session.calls == []


def test_actuate_execute_and_meeting_close_denial_make_zero_provider_calls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    from src.core.actuation_engine import ActuationPolicy, ActuationRule
    from src.core.program_reality import ActuationProposal

    unapproved_proposal = ActuationProposal(
        proposal_id="act-prop-1",
        rule_id="rule-1",
        adapter="ado",
        operation="comment",
        entity_ref="wi:1001",
        payload={"work_item_id": 1001, "comment": "synthetic"},
        proposed_at=datetime.now(timezone.utc),
        approved=False,
    )
    enabled_policy = ActuationPolicy(
        schema_version="1.0",
        enabled=True,
        approval_ttl_hours=24,
        per_adapter_per_run_cap=5,
        rules=(
            ActuationRule(
                id="rule-1",
                adapter="ado",
                operation="comment",
                gate="same_system",
                enabled=True,
            ),
        ),
    )
    dispatch_mock = Mock()
    monkeypatch.setattr(
        "src.core.program_reality.ProgramReality.load",
        lambda *_a, **_kw: SimpleNamespace(pending_actuations=lambda: (unapproved_proposal,)),
    )
    monkeypatch.setattr("src.core.actuation_engine.load_actuation_policy", lambda *_a, **_kw: enabled_policy)
    monkeypatch.setattr("src.commands.actuate._dispatch_execution", dispatch_mock)
    provider_mock = Mock()
    monkeypatch.setattr("src.m365.ado_writer.ADOWriter.apply_manifest", provider_mock)
    actuate_res = CliRunner().invoke(
        app,
        [
            "actuate",
            "execute",
            "--program",
            "acme",
            "--proposal-id",
            "act-prop-1",
            "--programs-root",
            str(programs_root),
        ],
    )
    assert actuate_res.exit_code == 2
    dispatch_mock.assert_not_called()
    provider_mock.assert_not_called()

    # meeting-close --apply-ado with unresolved pending actions -> zero provider calls.
    transcript = SimpleNamespace(
        meeting_id="mtg-1",
        title="Weekly Sync",
        captured_at=_NOW.isoformat(),
        web_url="https://example.test/mtg-1",
        content="Follow up on rollout.",
    )
    action = ActionItem(
        id="act-1",
        program_id="acme",
        text="Follow up on rollout",
        owner_alias="demo",
        due_date=None,
        status=ActionStatus.OPEN,
        source_signal_id="sig-1",
        source_type=ActionSourceType.MEETING_TRANSCRIPT,
        linked_work_item_ids=(1001,),
        linked_claim_id=None,
        linked_risk_id=None,
        workstream_id="deployment_readiness",
        created_at=_NOW,
        resolved_at=None,
        resolution_note=None,
    )
    monkeypatch.setattr(
        meeting_close_cmd,
        "_build_transcript_reader",
        lambda: SimpleNamespace(get_transcript=lambda **_kw: transcript),
    )
    monkeypatch.setattr(
        meeting_close_cmd,
        "_extract_actions_from_transcript",
        lambda *_a, **_kw: ((action,), "deterministic"),
    )
    monkeypatch.setattr(
        meeting_close_cmd,
        "_load_work_item_rows",
        lambda *_a, **_kw: {
            1001: {
                "rev": 1,
                "fields": {
                    "System.Id": 1001,
                    "System.Rev": 1,
                    "System.Title": "Item 1001",
                    "System.State": "Active",
                },
            }
        },
    )
    with pytest.raises(ValueError, match="--approve-action/--dismiss-action"):
        generate_meeting_close_artifacts(
            program_id="acme",
            meeting_id="mtg-1",
            title_override=None,
            emit_html=False,
            emit_teams=False,
            apply_ado=True,
            dry_run=False,
            programs_root=programs_root,
        )
    provider_mock.assert_not_called()


def test_send_entry_points_block_or_abort_without_provider_calls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    archive_root = workspace / "archive"

    send_mail_mock = Mock()
    post_card_mock = Mock()
    monkeypatch.setattr("src.m365.graph_send_client.GraphSendClient.send_mail", send_mail_mock)
    monkeypatch.setattr("src.m365.teams_webhook_client.TeamsWebhookClient.post_card", post_card_mock)

    # 1. Direct outbound dispatchers and all callers fail closed without provider calls.
    msg = GraphMailMessage(to=("alice@example.test",), cc=(), subject="Test", html_body="<p>hi</p>")
    with pytest.raises(StateError):
        dispatch_email_via_outbox(msg)
    with pytest.raises(StateError):
        _send_draft_email(msg)
    with pytest.raises(StateError):
        _send_escalation_email(
            EscalationPreview(
                rule_name="stale",
                dimension_name="Delivery",
                consecutive_high=2,
                workstream_ids=("deployment_readiness",),
                workstream_names=("Deployment Readiness",),
                recipients=("alice@example.test",),
                subject="Escalation",
                md_body="Body",
                html_body="<p>Body</p>",
                detail_label="Detail",
                detail_text="Detail text",
                signal_text="Signal",
                cooldown_key="cd-1",
            ),
            author_email="owner@example.test",
        )
    with pytest.raises(StateError):
        dispatch_teams_card_via_outbox({"type": "AdaptiveCard"})
    with pytest.raises(StateError):
        _build_section_review_teams_sender("https://example.invalid/webhook")("exec_summary", {"type": "AdaptiveCard"})

    fake_bundle = SimpleNamespace(
        program=SimpleNamespace(id="acme"),
        config=SimpleNamespace(
            edition=SimpleNamespace(type="detailed", cadence="weekly"),
            m365=SimpleNamespace(teams_incoming_webhook_url="https://example.invalid/webhook"),
        ),
    )
    fake_report = SimpleNamespace(
        edition_name=EDITION_NAME,
        issue_number=1,
        generated_at=_NOW,
        as_of=_NOW,
        program_name="Acme",
        overall_risk=RiskLevel.LOW,
        overall_risk_reason="ok",
        exec_summary_text="ok",
        top_3_now=(),
        scorecards=(),
        workstream_blurbs={},
        items=(),
    )
    fake_archive = SimpleNamespace(html_path=archive_root / "issue_001.html")
    _card_path, posted, warning = post_confirm_weekly_summary_card(
        bundle=fake_bundle,
        edition_name=EDITION_NAME,
        issue_number=1,
        report=fake_report,
        programs_root=programs_root,
        archive_paths=fake_archive,
        webhook_url="https://example.invalid/webhook",
    )
    assert posted is False
    assert warning

    # 2. notify CLI decline on eml, adaptive-card, email -> exit 1, zero sends.
    monkeypatch.setattr(notify_cmd, "REPORTS_ROOT", reports_root)
    monkeypatch.setattr(notify_cmd, "PROGRAMS_ROOT", programs_root)
    monkeypatch.setattr(notify_cmd, "ARCHIVE_ROOT", archive_root)
    fake_artifacts = SimpleNamespace(
        notify_previews=(
            NotifyPreview(
                to=("alice@example.test",),
                cc=(),
                subject="Notify",
                html_body="<p>Body</p>",
                md_body="Body",
                attachments=(),
            ),
        ),
        dri_summaries=(),
        items=(),
        item_urls={},
        issue_number=1,
        md_path=tmp_path / "notify.md",
        html_path=tmp_path / "notify.html",
    )
    monkeypatch.setattr(notify_cmd, "build_notify_artifacts", lambda **_kw: fake_artifacts)
    monkeypatch.setattr(notify_cmd, "assess_notify_communication_budgets", lambda **_kw: ())
    monkeypatch.setattr(notify_cmd, "enforce_notify_communication_budgets", lambda **_kw: None)
    monkeypatch.setattr(
        notify_cmd,
        "load_bundle",
        lambda *_a, **_kw: SimpleNamespace(
            config=SimpleNamespace(
                m365=SimpleNamespace(teams_incoming_webhook_url="https://example.invalid/webhook")
            )
        ),
    )
    for channel in ("eml", "adaptive-card", "email"):
        res = CliRunner().invoke(
            app,
            ["notify", "--edition", EDITION_NAME, "--issue", "1", "--channel", channel],
            input="n\n",
        )
        assert res.exit_code == 1

    send_mail_mock.assert_not_called()
    post_card_mock.assert_not_called()

    # 3. nudge --mark-sent without --approve-draft -> refused, nothing copied to published_eml.
    nudge_dir = programs_root / "acme" / "nudge"
    drafts_dir = nudge_dir / "drafts"
    published_dir = nudge_dir / "published_eml"
    drafts_dir.mkdir(parents=True, exist_ok=True)
    published_dir.mkdir(parents=True, exist_ok=True)
    (programs_root / "acme" / "editions" / "acme_nudge.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "2.1",
                "id": "acme_nudge",
                "program_id": "acme",
                "type": "nudge",
                "full_hygiene": {
                    "recipient": "owner@example.test",
                    "audience_policy": {"new_recipient_approval": True},
                    "sections": [
                        {
                            "id": "stale_eta",
                            "title": "Stale ETA",
                            "stale_business_days": 5,
                            "criteria": {
                                "source": "registry",
                            },
                        }
                    ],
                },
            }
        ),
        encoding="utf-8",
    )
    draft_file = drafts_dir / "run_s7_test.eml"
    draft_file.write_text(
        "From: owner@example.test\nTo: alice@example.test\nSubject: Test\nX-Unsent: 1\n\nBody\n",
        encoding="utf-8",
    )
    nudge_res = CliRunner().invoke(
        app,
        [
            "nudge",
            "--program",
            "acme",
            "--mark-sent",
            "run_s7_test.eml",
            "--programs-root",
            str(programs_root),
        ],
    )
    assert nudge_res.exit_code != 0
    assert not (published_dir / "run_s7_test.eml").exists()
