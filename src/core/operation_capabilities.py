"""RELO-W5.8: operation capability contract and the three-tier effect key.

Tier 1 -- ``semantic_effect_key``: what the effect *means* (program,
provider/tenant/project, versioned operation, stable target, causal occurrence
and canonical desired effect). It excludes approval policy/identity and the
per-attempt ``operation_intent_id``, so retries and policy revalidation do not
create a second effect.

Tier 2 -- ``provider_request_key``: the provider-scoped request identity used
as the outbox idempotency key. It delegates to
``actuation_idempotency_key`` so existing outbox keys stay byte-identical.

Tier 3 -- ``OperationCapability``: the per-operation contract (effect class,
remote marker, reconciliation, compensation, blast radius). Unregistered
operations get a typed ``unknown_capability`` refusal, never a default.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from enum import Enum
from types import MappingProxyType
from typing import Literal, Mapping

SEMANTIC_EFFECT_KEY_PREFIX = "sek1:"


class EffectClass(str, Enum):
    CREATE = "create"
    APPEND = "append"
    MUTATE = "mutate"


@dataclass(frozen=True, slots=True)
class OperationCapability:
    operation: str
    effect_class: EffectClass
    supports_remote_marker: bool
    reconcilable: bool
    compensable: bool
    max_blast_radius: int
    dispatchable: bool = False
    compensation_operation: str | None = None
    marker_strategy: Literal["ado_tag_or_custom_field", "hidden_comment", "provider_correlation"] | None = None
    provider: str | None = None
    api_version: str | None = None
    principal_binding: str = "operator_identity_required"
    required_scopes: tuple[str, ...] = ()
    native_idempotency: str | None = None
    semantic_dedupe_window: str = "causal_occurrence"
    marker_readback: str | None = None
    consistency_bound_seconds: int | None = None
    lookup_predicate: str | None = None
    compare_and_set: bool = False
    error_taxonomy: tuple[str, ...] = ("definite", "ambiguous")
    safe_retry_predicate: bool | None = None
    rate_limit: int | None = None
    receipt_evidence: str | None = None
    compensation_policy: str | None = None


@dataclass(frozen=True, slots=True)
class CapabilityRefusal:
    operation: str
    reason: Literal["unknown_capability"] = "unknown_capability"


# Create uses an ADO tag/custom field; when governance does not permit one,
# ADR-0020 ratifies a hidden comment marker for the same stable intent/effect.
# Non-create mutations are compensated by ADOWriter rollback but do not yet
# claim marker-reconciliation qualification.
OPERATION_CAPABILITIES: Mapping[str, OperationCapability] = MappingProxyType({
    capability.operation: capability
    for capability in (
        OperationCapability(
            "create_task.v1",
            EffectClass.CREATE,
            True,
            True,
            False,
            1,
            dispatchable=True,
            marker_strategy="ado_tag_or_custom_field",
            marker_readback="exact_marker_and_authorized_effect",
            lookup_predicate="exact_marker_and_desired_effect",
            receipt_evidence="remote_id_and_authorized_effect",
        ),
        OperationCapability(
            "add_comment.v1",
            EffectClass.APPEND,
            True,
            True,
            True,
            1,
            compensation_operation="delete_comment.v1",
            marker_strategy="hidden_comment",
            marker_readback="unqualified_hidden_comment",
            lookup_predicate="unqualified_hidden_comment_and_desired_effect",
        ),
        OperationCapability(
            "add_tag.v1",
            EffectClass.MUTATE,
            True,
            True,
            True,
            1,
            compensation_operation="remove_tag.v1",
            marker_strategy="hidden_comment",
            marker_readback="unqualified_hidden_comment",
            lookup_predicate="unqualified_hidden_comment_and_desired_effect",
            compare_and_set=True,
        ),
        OperationCapability(
            "set_field.v1",
            EffectClass.MUTATE,
            True,
            True,
            True,
            1,
            compensation_operation="restore_field.v1",
            marker_strategy="hidden_comment",
            marker_readback="unqualified_hidden_comment",
            lookup_predicate="unqualified_hidden_comment_and_desired_effect",
            compare_and_set=True,
        ),
        OperationCapability(
            "teams_message.v1",
            EffectClass.APPEND,
            False,
            False,
            False,
            1,
            marker_strategy="provider_correlation",
        ),
        OperationCapability(
            "email_message.v1",
            EffectClass.APPEND,
            False,
            False,
            False,
            1,
            marker_strategy="provider_correlation",
        ),
        OperationCapability(
            "email.v1",
            EffectClass.APPEND,
            False,
            False,
            False,
            1,
            marker_strategy="provider_correlation",
        ),
        OperationCapability(
            "delete_comment.v1",
            EffectClass.MUTATE,
            False,
            False,
            False,
            1,
        ),
        OperationCapability(
            "remove_tag.v1",
            EffectClass.MUTATE,
            False,
            False,
            False,
            1,
        ),
        OperationCapability(
            "restore_field.v1",
            EffectClass.MUTATE,
            False,
            False,
            False,
            1,
        ),
    )
})
OPERATION_CAPABILITIES = MappingProxyType({
    operation: replace(
        capability,
        provider=(
            "teams" if operation == "teams_message.v1"
            else "graph" if operation in {"email_message.v1", "email.v1"}
            else "ado"
        ),
        compensation_policy=(
            "offline_inverse" if capability.compensable else "escalate_only"
        ),
    )
    for operation, capability in OPERATION_CAPABILITIES.items()
})


def lookup_capability(operation: str) -> OperationCapability | CapabilityRefusal:
    """Return the registered capability, or an ``unknown_capability`` refusal."""
    return OPERATION_CAPABILITIES.get(operation) or CapabilityRefusal(operation=operation)


def automatic_retry_allowed(
    operation: str, *, native_idempotency: bool, complete_readback: bool,
) -> bool:
    """No HTTP status alone can authorize another provider attempt."""
    capability = lookup_capability(operation)
    if not isinstance(capability, OperationCapability):
        return False
    return bool(
        capability.dispatchable
        and capability.safe_retry_predicate
        and (
            (capability.native_idempotency == "qualified" and native_idempotency)
            or (
                capability.consistency_bound_seconds is not None
                and capability.consistency_bound_seconds >= 0
                and capability.lookup_predicate is not None
                and complete_readback
            )
        )
    )


def semantic_effect_key(
    *,
    program_id: str,
    provider: str,
    tenant: str,
    project: str,
    operation: str,
    target_identity: str,
    causal_occurrence_id: str,
    payload: Mapping[str, object],
) -> str:
    """Bind one semantic effect independently of approval or attempt identity."""
    for name, value in (
        ("program_id", program_id),
        ("provider", provider),
        ("tenant", tenant),
        ("project", project),
        ("operation", operation),
        ("target_identity", target_identity),
        ("causal_occurrence_id", causal_occurrence_id),
    ):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} must be a nonempty string")
    canonical = json.dumps(
        {
            "program_id": program_id,
            "provider": provider,
            "tenant": tenant,
            "project": project,
            "operation": operation,
            "target_identity": target_identity,
            "causal_occurrence_id": causal_occurrence_id,
            "desired_effect_hash": desired_effect_hash(payload),
        },
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return SEMANTIC_EFFECT_KEY_PREFIX + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def desired_effect_hash(payload: Mapping[str, object]) -> str:
    """Return the order/format-insensitive hash of one normalized desired effect."""
    try:
        canonical = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as error:
        raise ValueError("desired effect must be JSON serializable") from error
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def create_target_identity(
    *,
    provider: str,
    tenant: str,
    project: str,
    causal_occurrence_id: str,
    payload: Mapping[str, object],
) -> str:
    """Stable create target derived from origin, destination and desired effect."""
    canonical = json.dumps(
        {
            "provider": provider,
            "tenant": tenant,
            "project": project,
            "causal_occurrence_id": causal_occurrence_id,
            "desired_effect_hash": desired_effect_hash(payload),
        },
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return "origin1:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def provider_request_key(
    *, program_id: str, org: str, project: str, operation: str, target_identity: str, operation_intent_id: str,
) -> str:
    """Byte-identical to ``actuation_idempotency_key``:
    ``program_id:org/project:operation:target_identity:operation_intent_id``."""
    return f"{program_id}:{org}/{project}:{operation}:{target_identity}:{operation_intent_id}"


def approved_remote_marker(
    *,
    operation: str,
    semantic_effect_key: str,
) -> str | None:
    """Return the approved local marker identity for a reconcilable effect."""
    capability = lookup_capability(operation)
    if not isinstance(capability, OperationCapability) or not capability.supports_remote_marker:
        return None
    if not semantic_effect_key.startswith(SEMANTIC_EFFECT_KEY_PREFIX):
        raise ValueError("semantic effect key is invalid")
    marker = semantic_effect_key.removeprefix(SEMANTIC_EFFECT_KEY_PREFIX)
    return f"vertex-effect-{marker}"


def provider_marker_evidence(
    operation: str, payload: Mapping[str, object], *, post_dispatch: bool = False,
) -> dict[str, object]:
    """Bound Teams/email evidence without claiming a provider marker exists."""
    capability = lookup_capability(operation)
    if not isinstance(capability, OperationCapability) or capability.marker_strategy != "provider_correlation":
        raise ValueError("Operation does not use provider correlation markers")
    authorized = payload.get("authorized_effect")
    if authorized is not None and not isinstance(authorized, Mapping):
        raise ValueError("Provider marker approved effect is invalid")
    target = payload.get("target_identity") or payload.get("target_channel") or payload.get("channel_id")
    if isinstance(authorized, Mapping) and authorized.get("target_identity") is not None:
        if target is not None and target != authorized["target_identity"]:
            raise ValueError("Provider marker target identity differs from the approved effect")
        target = authorized["target_identity"]
    if not isinstance(target, str) or not target.strip():
        raise ValueError("Provider marker requires a target identity")
    if any(payload.get(key) is not None and payload[key] != target
           for key in ("target_identity", "target_channel", "channel_id")):
        raise ValueError("Provider marker target identity does not match the destination")
    manifest = payload.get("audience_manifest")
    if isinstance(authorized, Mapping) and authorized.get("audience_manifest") is not None:
        approved_manifest = authorized["audience_manifest"]
        if manifest is not None and manifest != approved_manifest:
            raise ValueError("Provider marker audience manifest differs from the approved effect")
        manifest = approved_manifest
    if not isinstance(manifest, Mapping) or not isinstance(manifest.get("entries"), list):
        raise ValueError("Provider marker requires an audience manifest")
    entries = manifest["entries"]
    if not entries:
        raise ValueError("Provider marker audience manifest must not be empty")
    if any(not isinstance(entry, Mapping) or not isinstance(entry.get("person_entity_id"), str)
           or not isinstance(entry.get("disposition"), str) for entry in entries):
        raise ValueError("Provider marker audience manifest entries are invalid")
    dispositions: dict[str, str] = {}
    for entry in entries:
        person, disposition = entry["person_entity_id"], entry["disposition"]
        if person in dispositions and dispositions[person] != disposition:
            raise ValueError("Provider marker audience manifest has conflicting duplicates")
        dispositions[person] = disposition
    if "included" not in dispositions.values():
        raise ValueError("Provider marker audience manifest has no included recipients")
    recipients = payload.get("intended_recipients")
    if isinstance(authorized, Mapping):
        approved_recipients = authorized.get("intended_recipients")
        if not isinstance(approved_recipients, (list, tuple)) or not approved_recipients:
            raise ValueError("Provider marker requires approved intended recipients")
        if recipients is not None and recipients != approved_recipients:
            raise ValueError("Provider marker recipients differ from the approved effect")
        recipients = approved_recipients
    else:
        raise ValueError("Provider marker requires approved intended recipients")
    if not isinstance(recipients, (list, tuple)) or not recipients or any(
        not isinstance(value, str) or not value.strip() for value in recipients
    ):
        raise ValueError("Provider marker intended recipients are invalid")
    included = {entry["person_entity_id"] for entry in entries if entry["disposition"] == "included"}
    if not set(recipients).issubset(included):
        raise ValueError("Provider marker audience manifest does not authorize intended recipients")
    content = {key: payload[key] for key in ("text", "subject", "body", "content") if key in payload}
    if isinstance(authorized, Mapping) and isinstance(authorized.get("desired_value"), Mapping):
        approved_content = {key: authorized["desired_value"][key] for key in ("text", "subject", "body", "content")
                            if key in authorized["desired_value"]}
        if content and approved_content and content != approved_content:
            raise ValueError("Provider marker content differs from the approved effect")
        if approved_content:
            content = approved_content
    content_hash = payload.get("content_hash")
    if content:
        computed = desired_effect_hash(content)
        if content_hash is not None and content_hash != computed:
            raise ValueError("Provider marker content hash does not match content")
        content_hash = computed
    if not isinstance(content_hash, str) or not content_hash.strip():
        raise ValueError("Provider marker requires content hash evidence")
    correlation = payload.get("provider_correlation") or payload.get("provider_correlation_id")
    if correlation is not None and (not isinstance(correlation, str) or not correlation.strip()):
        raise ValueError("Provider marker correlation is invalid")
    if post_dispatch and correlation is None:
        raise ValueError("Provider marker requires provider correlation after dispatch")
    return {
        "content_hash": content_hash,
        "target_identity": target,
        "audience_manifest": dict(manifest),
        "provider_correlation": correlation,
    }


def _normalized_tags(value: object, *, allow_empty: bool = False) -> tuple[str, ...]:
    if not isinstance(value, str):
        raise TypeError("tags must be a string")
    normalized = tuple(sorted({
        part.strip().casefold()
        for part in value.split(";")
        if part.strip()
    }))
    if not normalized and not allow_empty:
        raise ValueError("tags must contain at least one value")
    return normalized


def _patch_write(
    payload: Mapping[str, object], required_path: str
) -> Mapping[str, object]:
    body = payload.get("body", payload)
    if not isinstance(body, list):
        raise ValueError("operation requires a JSON Patch body")
    for item in body:
        if (
            isinstance(item, Mapping)
            and item.get("op") in {"add", "replace"}
            and isinstance(item.get("path"), str)
            and (
                not required_path
                or item["path"].casefold().endswith(required_path.casefold())
            )
        ):
            return item
    raise ValueError(
        f"operation payload is missing a {required_path or '/fields/'} write"
    )


def normalize_semantic_payload(
    operation: str, payload: Mapping[str, object]
) -> dict[str, object]:
    if isinstance(lookup_capability(operation), CapabilityRefusal):
        raise ValueError(f"Operation {operation!r} has no semantic normalization")
    if operation == "create_task.v1":
        semantic: dict[str, object] = {}
        for field in (
            "title",
            "description",
            "assigned_to",
            "area_path",
            "iteration_path",
            "target_date",
            "parent_work_item_id",
        ):
            value = payload.get(field)
            if value:
                semantic[field] = value
        if payload.get("priority") is not None:
            semantic["priority"] = payload["priority"]
        if payload.get("tags"):
            semantic_tags = tuple(
                tag
                for tag in _normalized_tags(payload["tags"], allow_empty=True)
                if not tag.startswith("vertex-intent-")
                and not tag.startswith("vertex-effect-")
            )
            if semantic_tags:
                semantic["tags"] = semantic_tags
        return semantic
    if operation == "add_comment.v1":
        text = payload.get("text", payload.get("proposed_value"))
        body = payload.get("body")
        if text is None and isinstance(body, Mapping):
            text = body.get("text")
        if not isinstance(text, str):
            raise ValueError("Operation add_comment.v1 requires comment text")
        return {"text": text}
    if operation == "add_tag.v1":
        if "tag" in payload:
            value = payload["tag"]
        elif "proposed_value" in payload:
            value = payload["proposed_value"]
        else:
            value = _patch_write(payload, "/fields/System.Tags").get("value")
        return {"tags": _normalized_tags(value)}
    if operation == "set_field.v1":
        if "field" in payload or "value" in payload:
            if "field" not in payload or "value" not in payload:
                raise ValueError("Operation set_field.v1 requires field and value")
            field_name = payload["field"]
            value = payload["value"]
        else:
            patch = _patch_write(payload, "")
            path = patch.get("path")
            if not isinstance(path, str) or not path.casefold().startswith("/fields/"):
                raise ValueError("Operation set_field.v1 requires an ADO field path")
            field_name = path[len("/fields/"):]
            value = patch.get("value")
        if not isinstance(field_name, str) or not field_name.strip():
            raise ValueError("Operation set_field.v1 requires a field")
        return {"field": field_name.strip().casefold(), "value": value}
    if operation in {"teams_message.v1", "email_message.v1", "email.v1"}:
        fields = {
            name: payload[name]
            for name in ("text", "subject", "body", "channel", "thread", "recipient", "recipients")
            if name in payload
        }
        if not fields:
            raise ValueError(f"Operation {operation!r} requires message content or target")
        return fields
    if operation in {"delete_comment.v1", "remove_tag.v1", "restore_field.v1"}:
        fields = {
            name: payload[name]
            for name in ("comment_id", "tag", "field", "value")
            if name in payload
        }
        if not fields:
            raise ValueError(f"Operation {operation!r} requires an inverse target")
        return fields
    raise ValueError(f"Registered operation {operation!r} lacks semantic normalization")


__all__ = [
    "CapabilityRefusal",
    "EffectClass",
    "OPERATION_CAPABILITIES",
    "OperationCapability",
    "approved_remote_marker",
    "automatic_retry_allowed",
    "create_target_identity",
    "desired_effect_hash",
    "lookup_capability",
    "normalize_semantic_payload",
    "provider_marker_evidence",
    "provider_request_key",
    "semantic_effect_key",
]
