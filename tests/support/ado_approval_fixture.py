from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.core._db import open_program_db_with_retry
from src.core.actuation_approval_store import _APPROVAL_SCHEMA_SQL
from src.core.actuation_outbox import (
    create_task_idempotency_key,
    outbox_db_path,
)
from src.core.ado_proposal import read_proposal_manifest
from src.core.ledger.durable_outbox_store import enqueue_with_effect, load_effect_outbox_id
from src.core.workspace_lease import ACTUATION_DISPATCH_DOMAIN
from src.m365.ado_writer import _authorized_create_effect_binding, _create_remote_tags


def enable_ado_create_policy(programs_root: Path, program_id: str) -> None:
    policy_path = programs_root / program_id / "policies" / "actuation_rules.yaml"
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    policy_path.write_text(
        "\n".join(
            (
                "actuation:",
                "  enabled: true",
                "rules:",
                "  - id: fixture-create",
                "    adapter: ado",
                "    operation: work_item_create",
                "    gate: same_system",
                "    enabled: true",
            )
        ),
        encoding="utf-8",
    )


def admit_ado_create_manifest(
    manifest_path: Path,
    *,
    client: Any,
    programs_root: Path,
    now: datetime | None = None,
) -> None:
    proposal, _ = read_proposal_manifest(manifest_path)
    admitted_at = now or datetime.now(timezone.utc)
    if admitted_at.utcoffset() is None:
        raise ValueError("fixture approval time must be timezone-aware")
    admitted_at = admitted_at.astimezone(timezone.utc)
    enable_ado_create_policy(programs_root, proposal.program_id)
    for entry in proposal.entries:
        if entry.action != "create_task":
            continue
        task_data = json.loads(entry.proposed_value)
        intent_id = entry.operation_intent_id
        if not isinstance(intent_id, str) or not intent_id:
            continue
        try:
            authorized, effect_id = _authorized_create_effect_binding({
                **task_data,
                "program_id": proposal.program_id,
                "org": client.organization,
                "project": client.project,
                "operation_intent_id": intent_id,
                "tags": _create_remote_tags(
                    base_tags=task_data.get("tags"),
                    operation_intent_id=intent_id,
                    approved_marker=task_data.get("approved_remote_marker"),
                ),
                "causal_occurrence_id": entry.reason,
                "approved_remote_marker": task_data.get("approved_remote_marker"),
            })
        except ValueError:
            continue
        outbox_payload = {
            "program_id": proposal.program_id,
            "operation": "create_task.v1",
            "operation_intent_id": intent_id,
            "proposal_id": proposal.id,
            "causal_occurrence_id": entry.reason,
            "org": client.organization,
            "project": client.project,
            "title": task_data.get("title", ""),
            "description": task_data.get("description"),
            "assigned_to": task_data.get("assigned_to"),
            "area_path": task_data.get("area_path"),
            "iteration_path": task_data.get("iteration_path"),
            "parent_work_item_id": task_data.get("parent_work_item_id"),
            "priority": task_data.get("priority"),
            "target_date": task_data.get("target_date"),
            "tags": _create_remote_tags(
                base_tags=task_data.get("tags"),
                operation_intent_id=intent_id,
                approved_marker=task_data.get("approved_remote_marker"),
            ),
            "approved_remote_marker": task_data.get("approved_remote_marker"),
            "authorized_effect": task_data.get("authorized_effect"),
            "semantic_effect_id": effect_id,
            "target_identity": authorized.target_identity,
        }
        payload_json = json.dumps(
            outbox_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        db_path = outbox_db_path(proposal.program_id, programs_root=programs_root)
        existing_id = load_effect_outbox_id(db_path, effect_id)
        if existing_id is None:
            if entry.attempted_at is not None or entry.outbox_id is not None:
                continue
            enqueued, _ = enqueue_with_effect(
                db_path,
                outbox_id=create_task_idempotency_key(
                    program_id=proposal.program_id,
                    org=client.organization,
                    project=client.project,
                    operation_intent_id=intent_id,
                ),
                domain=ACTUATION_DISPATCH_DOMAIN,
                correlation_id=create_task_idempotency_key(
                    program_id=proposal.program_id,
                    org=client.organization,
                    project=client.project,
                    operation_intent_id=intent_id,
                ),
                payload_json=payload_json,
                effect_id=effect_id,
            )
            outbox_id = enqueued.outbox_id
        else:
            outbox_id = existing_id
        approval_payload = dict(outbox_payload)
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
        approved_at = admitted_at - timedelta(minutes=1)
        expires_at = admitted_at + timedelta(hours=1)
        approval_id = authorized.approval_id
        with open_program_db_with_retry(db_path, durability="strict") as connection:
            connection.executescript(_APPROVAL_SCHEMA_SQL)
            existing = connection.execute(
                "SELECT 1 FROM outbox_approvals WHERE approval_id = ?",
                (approval_id,),
            ).fetchone()
            if existing is None:
                connection.execute(
                    """
                    INSERT INTO outbox_approvals (
                        approval_id, intent_id, revision, semantic_effect_key,
                        payload_sha256, approval_policy_version, approver_actor,
                        approver_principal, approver_machine, approver_session,
                        evidence_snapshot_id, evidence_expires_at, approved_at,
                        expires_at
                    ) VALUES (?, ?, 1, ?, ?, ?, 'fixture',
                              ?, 'fixture-host', 'fixture-session', ?,
                              ?, ?, ?)
                    """,
                    (
                        approval_id,
                        intent_id,
                        effect_id,
                        payload_sha256,
                        authorized.policy_version,
                        authorized.execution_principal,
                        authorized.evidence_version,
                        expires_at.isoformat(),
                        approved_at.isoformat(),
                        expires_at.isoformat(),
                    ),
                )
                connection.execute(
                    "INSERT OR REPLACE INTO outbox_current_approvals "
                    "(intent_id, approval_id, revision) VALUES (?, ?, 1)",
                    (intent_id, approval_id),
                )
            connection.execute(
                """
                INSERT OR IGNORE INTO outbox_admissions (
                    outbox_id, intent_id, approval_id, approval_revision,
                    semantic_effect_key, payload_sha256, desired_effect_hash,
                    provider, tenant, project, operation, target_identity,
                    causal_occurrence_id, expected_revision, expected_state,
                    rate_key, rate_limit, blast_radius, admitted_at
                ) VALUES (?, ?, ?, 1, ?, ?, ?, 'ado', ?, ?, 'create_task.v1',
                          ?, ?, NULL, NULL, ?, 1, 1, ?)
                """,
                (
                    outbox_id,
                    intent_id,
                    approval_id,
                    effect_id,
                    payload_sha256,
                    "fixture-desired-effect",
                    client.organization,
                    client.project,
                    authorized.target_identity,
                    entry.reason,
                    proposal.id,
                    approved_at.isoformat(),
                ),
            )
