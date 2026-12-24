"""RELO-W5.6 provider-delivery boundary for currently unqualified channels."""
from __future__ import annotations

from typing import Any, Mapping

from src.core.actuation_outbox import require_dispatchable_operation
from src.core.actuation_reconciliation import (
    AuthorizedEffect,
    EffectReconciliation,
    ProviderEffectEvidence,
    reconcile_effect,
)
from src.core.exceptions import StateError
from src.core.ledger.durable_outbox_store import OutboxError
from src.core.operation_capabilities import OperationCapability, lookup_capability
from src.m365.graph_send_client import GraphMailMessage


def dispatch_email_via_outbox(message: GraphMailMessage) -> None:
    del message
    try:
        require_dispatchable_operation("email.v1")
    except OutboxError as error:
        raise StateError(
            "Email delivery is blocked: email.v1 has no qualified durable-outbox "
            "operation, marker or reconciliation capability."
        ) from error
    raise StateError("Email delivery must be driven by the durable outbox, not a direct caller.")


def dispatch_teams_card_via_outbox(payload: Mapping[str, Any]) -> None:
    del payload
    try:
        require_dispatchable_operation("teams_message.v1")
    except OutboxError as error:
        raise StateError(
            "Teams delivery is blocked: teams_message.v1 has no qualified durable-outbox "
            "operation, marker or reconciliation capability."
        ) from error
    raise StateError("Teams delivery must be driven by the durable outbox, not a direct caller.")


def reconcile_outbound_effect(
    expected: AuthorizedEffect, evidence: tuple[ProviderEffectEvidence, ...],
) -> EffectReconciliation:
    """Reconcile supplied observations only; this boundary never contacts a provider."""
    capability = lookup_capability(expected.operation)
    if not isinstance(capability, OperationCapability) or capability.marker_strategy != "provider_correlation":
        return EffectReconciliation(
            status="failed_terminal", receipts=(), mismatches=("operation has no outbound recipient contract",),
        )
    if expected.provider != capability.provider:
        return EffectReconciliation(
            status="failed_terminal", receipts=(), mismatches=("outbound effect does not match registered provider",),
        )
    if not expected.intended_recipients:
        return EffectReconciliation(
            status="failed_terminal", receipts=(),
            mismatches=("outbound effect requires at least one intended recipient",),
        )
    correlation = expected.provider_correlation_id
    if not isinstance(correlation, str) or not correlation.strip():
        return EffectReconciliation(
            status="uncertain_remote_state", receipts=(), mismatches=("outbound provider correlation is inconclusive",),
        )
    if any(item.provider_correlation_id != correlation for item in evidence):
        return EffectReconciliation(
            status="failed_terminal", receipts=(), mismatches=("outbound evidence does not match provider correlation",),
        )
    return reconcile_effect(expected, evidence)
