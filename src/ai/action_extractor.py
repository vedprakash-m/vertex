from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

from src.ai.ai_mode import AIMode, get_ai_mode
from src.ai._pipeline import AIPipelineError, process_generated_text
from src.ai._runner_bridge import build_pinned_runner_context, run_structured_feature_via_runner
from src.ai.client import AIClientError
from src.ai.deployment_fallback import FallbackStructuredClient, LEGACY_DEPLOYMENT_ALIAS_NOTICE, resolve_ai_deployments_for_feature
from src.ai.llm_trace import AITraceContext
from src.ai.provider import DisabledStructuredProvider, LLMProvider
from src.ai.structured_feature_runner import RunnerContext
from src.ai.tiered_router import TierResult, route_through_tiers
from src.core.action_extractor_basic import extract_actions_from_signals, is_meeting_action_source
from src.core.action_tracker import build_action_id
from src.core.edition_resolver import PROGRAMS_ROOT
from src.core.exceptions import StateError
from src.core.meeting_action import parse_action_marker_payload
from src.core.models_v2 import ActionItem, ActionSourceType, ActionStatus, Program, Signal
from src.core.policy_loader import load_ai_feature_policy


PROMPT_VERSION = "action_extractor.v1"
from src.ai.prompt_registry import load_prompt
POLICY_VERSION = "action_extractor.v1"
_FEATURE = "action_extractor"
_OUTPUT_SCHEMA_VERSION = "1"


class ActionExtractorError(Exception):
    """Raised when AI-backed action extraction cannot complete."""


@dataclass(frozen=True, slots=True)
class ExtractedActionCandidate:
    text: str
    owner_alias: str
    due_date: date | None
    linked_work_item_ids: tuple[int, ...]


class ActionExtractor:
    """Extracts proposed action items from transcript-like signals."""

    def __init__(self, *, client: LLMProvider) -> None:
        self._client = client

    @classmethod
    def from_program(
        cls,
        program: Program,
        *,
        trace_context: AITraceContext | None = None,
    ) -> "ActionExtractor":
        if get_ai_mode() == AIMode.DISABLED:
            return cls(client=DisabledStructuredProvider(
                feature_name="ActionExtractor",
                empty_structured_payload={"actions": []},
            ))
        temperature = load_ai_feature_policy(_FEATURE).temperature
        budget_usd = 0.25
        if program.ai is not None:
            temperature = program.ai.temperature if program.ai.temperature is not None else temperature
            budget_usd = program.ai.effective_budget_usd_per_feature
        deployments = resolve_ai_deployments_for_feature(
            feature_name=_FEATURE,
            primary_candidates=(
                program.ai.blurb_deployment if program.ai is not None else None,
                program.ai.exec_summary_deployment if program.ai is not None else None,
            ),
            backup_candidates=(
                program.ai.blurb_backup_deployment if program.ai is not None else None,
                program.ai.exec_summary_backup_deployment if program.ai is not None else None,
            ),
            primary_fallback_envs=("VERTEX_AI_DEPLOYMENT", "AZURE_OPENAI_DEPLOYMENT"),
            backup_fallback_envs=("VERTEX_AI_BACKUP_DEPLOYMENT",),
        )
        if not deployments:
            raise ActionExtractorError(
                "VERTEX_AI_DEPLOYMENT or AZURE_OPENAI_DEPLOYMENT not set. "
                f"{LEGACY_DEPLOYMENT_ALIAS_NOTICE} Configure Azure OpenAI to extract AI actions."
            )
        client = FallbackStructuredClient(
            deployments=deployments,
            temperature=temperature,
            budget_usd=budget_usd,
            requests_per_minute=program.ai.requests_per_minute if program.ai is not None else None,
            trace_context=trace_context,
        )
        return cls(client=client)

    def extract_actions(
        self, *, program_id: str, signals: tuple[Signal, ...], programs_root: Path | None = None,
    ) -> tuple[ActionItem, ...]:
        selected_root = PROGRAMS_ROOT if programs_root is None else programs_root
        transcript_signals = tuple(signal for signal in signals if _supports_ai_extraction(signal))
        if not transcript_signals:
            return ()
        deterministic_actions, deterministic_confidence, preserved_actions, extraction_signals = _extract_deterministic_actions(
            program_id=program_id,
            signals=transcript_signals,
        )

        def _frontier_extract() -> tuple[ActionItem, ...]:
            try:
                context = build_pinned_runner_context(
                    program_id,
                    programs_root=selected_root,
                    caller="action-extractor",
                    feature=_FEATURE,
                    policy_version=POLICY_VERSION,
                )
            except StateError as error:
                raise ActionExtractorError(f"Structured action extraction is unavailable: {error}") from error
            return self._extract_actions_frontier_via_runner(
                context=context,
                program_id=program_id,
                signals=extraction_signals,
                programs_root=selected_root,
            )

        outcome = route_through_tiers(
            _FEATURE,
            deterministic_fn=lambda: (
                TierResult(value=deterministic_actions, confidence=deterministic_confidence)
                if deterministic_actions is not None
                else None
            ),
            frontier_fn=_frontier_extract,
            policy=load_ai_feature_policy(_FEATURE),
        )
        preserved_ids = {action.id for action in preserved_actions}
        return preserved_actions + tuple(action for action in (outcome.value or ()) if action.id not in preserved_ids)

    def extract_actions_via_runner(
        self,
        *,
        context: RunnerContext,
        program_id: str,
        signals: tuple[Signal, ...],
        programs_root: Path = PROGRAMS_ROOT,
    ) -> tuple[ActionItem, ...]:
        """Extract AI actions through StructuredFeatureRunner."""
        transcript_signals = tuple(signal for signal in signals if _supports_ai_extraction(signal))
        if not transcript_signals:
            return ()
        deterministic_actions, _confidence, preserved_actions, extraction_signals = (
            _extract_deterministic_actions(program_id=program_id, signals=transcript_signals)
        )
        if deterministic_actions is not None:
            return preserved_actions + deterministic_actions
        if get_ai_mode() in (AIMode.DISABLED, AIMode.OBSERVE_ONLY):
            return preserved_actions
        actions = self._extract_actions_frontier_via_runner(
            context=context,
            program_id=program_id,
            signals=extraction_signals,
            programs_root=programs_root,
        )
        preserved_ids = {action.id for action in preserved_actions}
        return preserved_actions + tuple(action for action in actions if action.id not in preserved_ids)

    def _extract_actions_frontier_via_runner(
        self,
        *,
        context: RunnerContext,
        program_id: str,
        signals: tuple[Signal, ...],
        programs_root: Path,
    ) -> tuple[ActionItem, ...]:
        system_prompt = _load_prompt()
        policy = load_ai_feature_policy(_FEATURE)
        actions: list[ActionItem] = []
        seen_ids: set[str] = set()
        for signal in signals:
            user_prompt = _build_user_prompt(signal=signal)

            def call_provider(compiled: Any) -> Any:
                return self._client.structured(
                    compiled.prompt_text,
                    "",
                    parser=lambda payload: payload,
                    max_tokens=policy.max_tokens,
                    prompt_version=PROMPT_VERSION,
                )

            candidates = run_structured_feature_via_runner(
                feature=_FEATURE,
                task_class="extraction",
                context=context,
                program_id=program_id,
                prompt_version=PROMPT_VERSION,
                policy_version=POLICY_VERSION,
                schema_version=_OUTPUT_SCHEMA_VERSION,
                programs_root=programs_root,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                output_schema_text='Respond with JSON: {"actions": [...]}.',
                request_payload={
                    "program_id": program_id,
                    "signal_id": signal.id,
                    "signal_text": signal.text,
                    "entity_refs": list(signal.entity_refs),
                },
                deployment_fingerprint=_resolve_model_deployment(self._client),
                validator_version=POLICY_VERSION,
                invoke_provider=call_provider,
                parse_and_validate=lambda raw: _parse_extracted_actions(
                    payload=raw,
                    signal=signal,
                ),
                serialize_result=lambda raw, _result: dict(raw),
                error_factory=lambda message: ActionExtractorError(
                    "AI action payload must be an object."
                    if "response payload must be an object" in message
                    else message
                ),
                provider_error_map=lambda error: (
                    ActionExtractorError(f"AI action extraction failed: {error}")
                    if isinstance(error, AIClientError)
                    else error
                ),
            )
            for candidate in candidates or ():
                action = _to_action_item(candidate=candidate, program_id=program_id, signal=signal)
                if action.id in seen_ids:
                    continue
                seen_ids.add(action.id)
                actions.append(action)
        return tuple(actions)


def _extract_deterministic_actions(
    *,
    program_id: str,
    signals: tuple[Signal, ...],
) -> tuple[tuple[ActionItem, ...] | None, float, tuple[ActionItem, ...], tuple[Signal, ...]]:
    actions: list[ActionItem] = []
    remaining_signals: list[Signal] = []
    malformed = False
    for signal in signals:
        remaining_lines: list[str] = []
        for raw_line in signal.text.splitlines(keepends=True):
            line = raw_line.strip()
            if not line or not _starts_with_action_marker(line):
                remaining_lines.append(raw_line)
                continue
            candidate = _parse_deterministic_action_line(line=line, signal=signal)
            if candidate is None:
                malformed = True
                remaining_lines.append(raw_line)
                continue
            actions.append(_to_action_item(candidate=candidate, program_id=program_id, signal=signal))
        remaining_signals.append(replace(signal, text="".join(remaining_lines)))
    if actions and not malformed:
        return tuple(actions), 1.0, (), signals
    preserved_actions = tuple(actions) if malformed else ()
    extraction_signals = tuple(remaining_signals) if malformed and actions else signals
    heuristic_actions = extract_actions_from_signals(extraction_signals, program_id)
    if heuristic_actions:
        signals_by_id = {signal.id: signal for signal in extraction_signals}
        return (
            tuple(
                _normalize_heuristic_action_item(
                    action,
                    signal=(
                        signals_by_id.get(action.source_signal_id)
                        if action.source_signal_id is not None
                        else None
                    ),
                )
                for action in heuristic_actions
            ),
            0.95,
            preserved_actions,
            extraction_signals,
        )
    return None, 0.0, preserved_actions, extraction_signals


def observe_deterministic_actions(
    *, program_id: str, signals: tuple[Signal, ...],
) -> tuple[ActionItem, ...]:
    """Observe the generic deterministic path without routing or calling AI."""
    actions, _confidence, preserved, _remaining = _extract_deterministic_actions(
        program_id=program_id, signals=signals,
    )
    return preserved + tuple(action for action in (actions or ()) if action.id not in {item.id for item in preserved})


def _normalize_heuristic_action_item(
    action: ActionItem,
    *,
    signal: Signal | None,
) -> ActionItem:
    return ActionItem(
        id=action.id,
        program_id=action.program_id,
        text=action.text,
        owner_alias=action.owner_alias,
        due_date=action.due_date,
        status=action.status,
        source_signal_id=action.source_signal_id,
        source_type=_action_source_type(signal),
        linked_work_item_ids=action.linked_work_item_ids,
        linked_claim_id=action.linked_claim_id,
        linked_risk_id=action.linked_risk_id,
        workstream_id=action.workstream_id,
        created_at=action.created_at,
        resolved_at=action.resolved_at,
        resolution_note=action.resolution_note,
    )


def _starts_with_action_marker(line: str) -> bool:
    return line[:7].lower() == "action:"


def _parse_deterministic_action_line(*, line: str, signal: Signal) -> ExtractedActionCandidate | None:
    payload = parse_action_marker_payload(line)
    if payload is None:
        return None
    try:
        return ExtractedActionCandidate(
            text=_parse_action_text(payload["text"]),
            owner_alias=_parse_optional_owner_alias(payload.get("owner")) or "unknown",
            due_date=_parse_optional_date(payload.get("due")),
            linked_work_item_ids=(
                _parse_ref_ids(payload.get("refs") or payload.get("wi"))
                or _work_item_ids_from_signal(signal)
            ),
        )
    except ActionExtractorError:
        return None


def _parse_ref_ids(value: object) -> tuple[int, ...]:
    if value is None:
        return ()
    if not isinstance(value, str):
        return ()
    work_item_ids: list[int] = []
    for part in value.split(","):
        normalized = part.strip().upper()
        if not normalized:
            continue
        if not normalized.startswith("WI:"):
            raise ActionExtractorError("Deterministic action refs must use WI:<id> syntax.")
        try:
            work_item_id = int(normalized.split(":", 1)[1])
        except ValueError as error:
            raise ActionExtractorError("Deterministic action refs must use WI:<id> syntax.") from error
        if work_item_id not in work_item_ids:
            work_item_ids.append(work_item_id)
    return tuple(work_item_ids)


def _supports_ai_extraction(signal: Signal) -> bool:
    del signal
    return True


def _load_prompt() -> str:
    return load_prompt(PROMPT_VERSION, error_factory=ActionExtractorError)


def _resolve_model_deployment(client: LLMProvider) -> str:
    return getattr(client, "deployment", None) or getattr(client, "model", None) or type(client).__name__


def _build_user_prompt(*, signal: Signal) -> str:
    entity_refs = ", ".join(signal.entity_refs) if signal.entity_refs else "(none)"
    sender_alias = None
    if signal.metadata is not None:
        metadata_sender = signal.metadata.get("sender_alias")
        if isinstance(metadata_sender, str) and metadata_sender.strip():
            sender_alias = metadata_sender.strip()

    lines = [
        f"Signal id: {signal.id}",
        f"Signal source: {signal.source}",
        f"Workstream id: {signal.workstream_id or '(none)'}",
        f"Entity refs: {entity_refs}",
        f"Sender alias: {sender_alias or '(unknown)'}",
        "",
        "Signal text:",
        signal.text.strip(),
    ]
    return "\n".join(lines)


def _parse_extracted_actions(
    *,
    payload: dict[str, object],
    signal: Signal,
) -> tuple[ExtractedActionCandidate, ...]:
    if not isinstance(payload, dict):
        raise ActionExtractorError("AI action payload must be an object.")
    raw_actions = payload.get("actions")
    if not isinstance(raw_actions, list):
        raise ActionExtractorError("AI action payload must include an actions list.")

    fallback_owner_alias = _owner_alias_from_signal(signal)
    fallback_work_item_ids = _work_item_ids_from_signal(signal)
    extracted: list[ExtractedActionCandidate] = []
    for raw_action in raw_actions:
        if not isinstance(raw_action, dict):
            raise ActionExtractorError("AI action entries must be objects.")
        text = _parse_action_text(raw_action.get("text"))
        if "owner_alias" not in raw_action:
            raise ActionExtractorError("AI action entries must include owner_alias as an alias string or null.")
        owner_alias = _parse_optional_owner_alias(raw_action.get("owner_alias")) or fallback_owner_alias or "unknown"
        if "due_date" not in raw_action:
            raise ActionExtractorError("AI action entries must include due_date as a YYYY-MM-DD string or null.")
        due_date = _parse_optional_date(raw_action.get("due_date"))
        if "linked_work_item_ids" not in raw_action:
            raise ActionExtractorError("AI action entries must include linked_work_item_ids as a list of integers.")
        linked_work_item_ids = _parse_linked_work_item_ids(
            raw_action.get("linked_work_item_ids"),
            allowed_work_item_ids=fallback_work_item_ids,
        ) or fallback_work_item_ids
        extracted.append(
            ExtractedActionCandidate(
                text=text,
                owner_alias=owner_alias,
                due_date=due_date,
                linked_work_item_ids=linked_work_item_ids,
            )
        )
    return tuple(extracted)


def _to_action_item(*, candidate: ExtractedActionCandidate, program_id: str, signal: Signal) -> ActionItem:
    action_id = build_action_id(
        program_id,
        text=candidate.text,
        owner_alias=candidate.owner_alias,
        due_date=candidate.due_date,
        source_signal_id=signal.id,
        workstream_id=signal.workstream_id,
        linked_work_item_ids=candidate.linked_work_item_ids,
    )
    return ActionItem(
        id=action_id,
        program_id=program_id,
        text=candidate.text,
        owner_alias=candidate.owner_alias,
        due_date=candidate.due_date,
        status=ActionStatus.PROPOSED,
        source_signal_id=signal.id,
        source_type=_action_source_type(signal),
        linked_work_item_ids=candidate.linked_work_item_ids,
        linked_claim_id=None,
        linked_risk_id=None,
        workstream_id=signal.workstream_id,
        created_at=signal.timestamp,
        resolved_at=None,
        resolution_note=None,
    )


def _action_source_type(signal: Signal | None) -> ActionSourceType:
    if signal is not None and is_meeting_action_source(signal):
        return ActionSourceType.MEETING_TRANSCRIPT
    return ActionSourceType.SIGNAL


def _owner_alias_from_signal(signal: Signal) -> str | None:
    if signal.metadata is None:
        return None
    sender_alias = signal.metadata.get("sender_alias")
    return _normalize_alias(sender_alias)


def _work_item_ids_from_signal(signal: Signal) -> tuple[int, ...]:
    work_item_ids: list[int] = []
    for ref in signal.entity_refs:
        if not ref.upper().startswith("WI:"):
            continue
        try:
            work_item_id = int(ref.split(":", 1)[1])
        except ValueError:
            continue
        if work_item_id not in work_item_ids:
            work_item_ids.append(work_item_id)
    return tuple(work_item_ids)


def _normalize_alias(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    alias = value.strip().lower()
    if not alias:
        return None
    if "@" in alias:
        alias = alias.split("@", 1)[0]
    normalized = "".join(character for character in alias if character.isalnum() or character in {".", "_", "-"})
    return normalized or None


def _parse_action_text(value: object) -> str:
    if not isinstance(value, str):
        raise ActionExtractorError("AI action entries must include text as a string.")
    normalized = " ".join(value.split()).strip(" -\t")
    if not normalized:
        raise ActionExtractorError("AI action entries must include non-empty text.")
    try:
        processed = process_generated_text(normalized, allowed_items=None)
    except AIPipelineError as error:
        raise ActionExtractorError(f"AI action text rejected by safety pipeline: {error}") from error
    if not processed.text:
        raise ActionExtractorError("AI action entries must include non-empty text.")
    return processed.text


def _parse_optional_owner_alias(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ActionExtractorError("AI action owner_alias must be a non-empty alias string when provided.")
    normalized = _normalize_alias(value)
    if not normalized:
        raise ActionExtractorError("AI action owner_alias must be a non-empty alias string when provided.")
    return normalized


def _parse_optional_date(value: object) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ActionExtractorError("AI action due_date must be a YYYY-MM-DD string when provided.")
    normalized = value.strip()
    if not normalized:
        raise ActionExtractorError("AI action due_date must be a YYYY-MM-DD string when provided.")
    try:
        return date.fromisoformat(normalized)
    except ValueError:
        raise ActionExtractorError("AI action due_date must be a YYYY-MM-DD string when provided.")


def _parse_linked_work_item_ids(
    value: object,
    *,
    allowed_work_item_ids: tuple[int, ...],
) -> tuple[int, ...]:
    if not isinstance(value, list):
        raise ActionExtractorError("AI action linked_work_item_ids must be a list of integers when provided.")
    allowed_work_item_id_set = set(allowed_work_item_ids)
    work_item_ids: list[int] = []
    for raw_id in value:
        if isinstance(raw_id, bool):
            raise ActionExtractorError("AI action linked_work_item_ids must contain integers only.")
        try:
            work_item_id = int(raw_id)
        except (TypeError, ValueError):
            raise ActionExtractorError("AI action linked_work_item_ids must contain integers only.")
        if work_item_id not in allowed_work_item_id_set:
            raise ActionExtractorError(
                f"AI action linked_work_item_ids contains work item {work_item_id} outside the allowed signal refs."
            )
        if work_item_id not in work_item_ids:
            work_item_ids.append(work_item_id)
    return tuple(work_item_ids)
