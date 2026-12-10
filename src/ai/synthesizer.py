from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from src.ai._pipeline import AIPipelineError, process_generated_text
from src.ai._runner_bridge import build_pinned_runner_context, run_structured_feature_via_runner
from src.ai.client import AIClientError
from src.ai.grounding import GroundingInput, grounding_evidence_from_refs
from src.ai.provider import LLMProvider
from src.ai.structured_feature_runner import RunnerContext
from src.core.edition_resolver import PROGRAMS_ROOT
from src.core.exceptions import StateError
from src.core.models import Confidence, RiskLevel
from src.core.models_v2 import ActionItem, ContradictionPacket, Program, RiskEntry, Signal, Workstream, WorkstreamSynthesis
from src.core.trajectory_analyzer import DriftPattern
from src.core.policy_loader import load_ai_feature_policy


PROMPT_VERSION = "synthesizer.v1"
from src.ai.prompt_registry import load_prompt
POLICY_VERSION = "synthesizer.v1"
_FEATURE = "synthesizer"
_OUTPUT_SCHEMA_VERSION = "1"


class SynthesizerError(Exception):
    """Raised when workstream synthesis cannot complete safely."""


@dataclass(frozen=True, slots=True)
class SynthesizedProposalDraft:
    synthesis: WorkstreamSynthesis
    prompt_version: str


class WorkstreamSynthesizer:
    def __init__(self, *, client: LLMProvider) -> None:
        self._client = client

    def generate(
        self,
        *,
        program: Program,
        workstream: Workstream,
        signals: tuple[Signal, ...],
        drift_patterns: tuple[DriftPattern, ...],
        open_risks: tuple[RiskEntry, ...] = (),
        open_actions: tuple[ActionItem, ...] = (),
        contradictions: tuple[ContradictionPacket, ...] = (),
        programs_root: Path = PROGRAMS_ROOT,
    ) -> SynthesizedProposalDraft | None:
        """Generate a proposal through the governed structured-feature runner."""
        if not signals:
            return None

        try:
            context = build_pinned_runner_context(
                program.id,
                programs_root=programs_root,
                caller="vertex-workstream-synthesizer",
                feature=_FEATURE,
                policy_version=POLICY_VERSION,
            )
        except StateError as error:
            raise SynthesizerError(f"Workstream synthesis runner identity could not be pinned: {error}") from error
        return self.generate_via_runner(
            context=context,
            program=program,
            workstream=workstream,
            signals=signals,
            drift_patterns=drift_patterns,
            open_risks=open_risks,
            open_actions=open_actions,
            contradictions=contradictions,
            programs_root=programs_root,
        )

    def generate_via_runner(
        self,
        *,
        context: RunnerContext,
        program: Program,
        workstream: Workstream,
        signals: tuple[Signal, ...],
        drift_patterns: tuple[DriftPattern, ...],
        open_risks: tuple[RiskEntry, ...] = (),
        open_actions: tuple[ActionItem, ...] = (),
        contradictions: tuple[ContradictionPacket, ...] = (),
        programs_root: Path = PROGRAMS_ROOT,
    ) -> SynthesizedProposalDraft | None:
        """RVX-D09 runner path for ``synthesizer`` via StructuredFeatureRunner."""
        if not signals:
            return None
        program_id = program.id
        valid_signal_ids = tuple(signal.id for signal in signals)
        request_payload: dict[str, Any] = {
            "program_id": program.id,
            "workstream_id": workstream.id,
            "signal_ids": list(valid_signal_ids),
            "signal_texts": [signal.text for signal in signals],
            "drift_pattern_ids": [pattern.work_item_id for pattern in drift_patterns],
            "open_risk_ids": [risk.id for risk in open_risks],
            "open_action_ids": [action.id for action in open_actions],
        }
        system_prompt = _load_prompt()
        user_prompt = _build_user_prompt(
            program=program,
            workstream=workstream,
            signals=signals,
            drift_patterns=drift_patterns,
            open_risks=open_risks,
            open_actions=open_actions,
            contradictions=contradictions,
        )
        policy = load_ai_feature_policy(_FEATURE)
        client = self._client

        def call_provider(compiled: Any) -> Any:
            return client.structured(
                compiled.prompt_text,
                "",
                parser=lambda payload: payload,
                max_tokens=policy.max_tokens,
                prompt_version=PROMPT_VERSION,
            )

        def _validate_synthesis(raw: dict[str, Any]) -> SynthesizedProposalDraft:
            synthesis = _parse_synthesis_payload(
                cast(dict[str, object], raw),
                workstream_id=workstream.id,
                valid_signal_ids=valid_signal_ids,
                allowed_items=_synthesis_grounding(
                    signals=signals,
                    drift_patterns=drift_patterns,
                    open_risks=open_risks,
                    open_actions=open_actions,
                    contradictions=contradictions,
                ),
            )
            return SynthesizedProposalDraft(synthesis=synthesis, prompt_version=PROMPT_VERSION)

        return run_structured_feature_via_runner(
            feature=_FEATURE,
            task_class="synthesis",
            context=context,
            program_id=program_id,
            prompt_version=PROMPT_VERSION,
            policy_version=POLICY_VERSION,
            schema_version=_OUTPUT_SCHEMA_VERSION,
            programs_root=programs_root,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            output_schema_text='Respond with JSON: {"summary": str, "risks": [...], "actions": [...]}.',
            request_payload=request_payload,
            deployment_fingerprint=_resolve_model_deployment(self._client),
            validator_version=POLICY_VERSION,
            invoke_provider=call_provider,
            parse_and_validate=_validate_synthesis,
            serialize_result=lambda raw, _draft: dict(raw),
            error_factory=SynthesizerError,
            raise_on_rejection=True,
            nonretryable_error_map=lambda error: SynthesizerError(
                f"Workstream synthesis stopped: {type(error).__name__}; check AI cost state before retrying."
            ),
            provider_error_map=lambda err: (
                SynthesizerError(f"Workstream synthesis failed for {workstream.id}: {err}")
                if isinstance(err, AIClientError)
                else err
            ),
        )


def build_synthesizer_from_client(client: LLMProvider) -> WorkstreamSynthesizer:
    return WorkstreamSynthesizer(client=client)


def _load_prompt() -> str:
    return load_prompt(PROMPT_VERSION, error_factory=SynthesizerError)


def _build_user_prompt(
    *,
    program: Program,
    workstream: Workstream,
    signals: tuple[Signal, ...],
    drift_patterns: tuple[DriftPattern, ...],
    open_risks: tuple[RiskEntry, ...],
    open_actions: tuple[ActionItem, ...],
    contradictions: tuple[ContradictionPacket, ...],
) -> str:
    lines = [
        f"Program: {program.name}",
        f"Workstream id: {workstream.id}",
        f"Workstream name: {workstream.name}",
    ]
    if workstream.description:
        lines.append(f"Description: {workstream.description}")
    if workstream.why_it_matters:
        lines.append(f"Why it matters: {workstream.why_it_matters}")
    if workstream.current_blocker:
        lines.append(f"Current blocker: {workstream.current_blocker}")

    lines.append("Approved signals (cite only these ids in evidence_refs):")
    for signal in signals:
        lines.append(
            f"- {signal.id} | {signal.timestamp.isoformat()} | {signal.source} | refs={','.join(signal.entity_refs) or '-'} | {signal.text}"
        )

    if drift_patterns:
        lines.append("Drift patterns:")
        for pattern in drift_patterns:
            lines.append(
                f"- WI:{pattern.work_item_id} | {pattern.pattern} | {pattern.severity} | {pattern.detail}"
            )

    if open_risks:
        lines.append("Linked active risks:")
        for risk in open_risks:
            lines.append(
                f"- {risk.id} | {risk.impact.value}/{risk.probability.value} | owner={risk.owner_alias} | {risk.title}"
            )

    if open_actions:
        lines.append("Linked active actions:")
        for action in open_actions:
            due_label = action.due_date.isoformat() if action.due_date is not None else "-"
            lines.append(
                f"- {action.id} | {action.status.value} | due={due_label} | owner={action.owner_alias} | {action.text}"
            )

    if contradictions:
        lines.append("Source contradictions (address the most significant in overall_assessment):")
        for packet in contradictions:
            recommendation = ""
            if packet.recommended_resolution is not None:
                recommendation = (
                    f" | recommended={packet.recommended_resolution.winning_source.value}"
                    f" ({packet.recommended_resolution.confidence.value})"
                )
            for contradiction in packet.contradictions:
                lines.append(
                    f"- WI:{packet.work_item_id} | {contradiction.source_a} vs {contradiction.source_b}"
                    f" | {contradiction.field} | {contradiction.summary}{recommendation}"
                )

    lines.append("Return JSON only.")
    return "\n".join(lines)


def _parse_synthesis_payload(
    payload: dict[str, object],
    *,
    workstream_id: str,
    valid_signal_ids: tuple[str, ...],
    allowed_items: tuple[GroundingInput, ...],
) -> WorkstreamSynthesis:
    if not isinstance(payload, dict):
        raise SynthesizerError("Workstream synthesis returned a non-object payload.")

    overall_assessment = _sanitize_text(
        _require_string(payload, "overall_assessment"),
        field_name="overall_assessment",
        allowed_items=allowed_items,
    )
    if len(overall_assessment.split()) > 200:
        raise SynthesizerError("overall_assessment must be 200 words or fewer.")

    key_findings = _sanitize_list(
        _require_field(payload, "key_findings"),
        field_name="key_findings",
        max_items=5,
        allowed_items=allowed_items,
    )
    evidence_refs = _string_list(_require_field(payload, "evidence_refs"), field_name="evidence_refs")
    _validate_evidence_refs(evidence_refs, valid_signal_ids=valid_signal_ids)
    open_questions = _sanitize_list(
        _require_field(payload, "open_questions"),
        field_name="open_questions",
        max_items=5,
        allowed_items=allowed_items,
    )
    recommended_actions = _sanitize_list(
        _require_field(payload, "recommended_actions"),
        field_name="recommended_actions",
        max_items=3,
        allowed_items=allowed_items,
    )

    if key_findings and not evidence_refs:
        raise SynthesizerError("evidence_refs must include at least one signal id when key_findings are present.")

    proposed_risk = _require_supported_enum_string(
        payload,
        field_name="proposed_risk",
        allowed_values=tuple(level.value for level in RiskLevel),
    )
    confidence = _require_supported_enum_string(
        payload,
        field_name="confidence",
        allowed_values=tuple(level.value for level in Confidence),
    )

    return WorkstreamSynthesis(
        workstream_id=workstream_id,
        overall_assessment=overall_assessment,
        proposed_risk=RiskLevel.from_string(proposed_risk),
        confidence=Confidence.from_string(confidence),
        key_findings=key_findings,
        evidence_refs=evidence_refs,
        open_questions=open_questions,
        recommended_actions=recommended_actions,
    )


def _synthesis_grounding(
    *,
    signals: tuple[Signal, ...],
    drift_patterns: tuple[DriftPattern, ...],
    open_risks: tuple[RiskEntry, ...],
    open_actions: tuple[ActionItem, ...],
    contradictions: tuple[ContradictionPacket, ...],
) -> tuple[GroundingInput, ...]:
    refs: list[str] = []
    texts: list[str] = []
    for signal in signals:
        refs.extend((*signal.entity_refs, signal.text))
        texts.extend((signal.text,) * (len(signal.entity_refs) + 1))
    for pattern in drift_patterns:
        refs.extend((f"WI:{pattern.work_item_id}", pattern.detail))
        texts.extend((pattern.detail, pattern.detail))
    for risk in open_risks:
        text = f"{risk.title}: {risk.description}"
        risk_refs = (
            *(f"WI:{item_id}" for item_id in risk.linked_work_item_ids),
            *risk.entity_refs,
            *risk.source_signal_ids,
            text,
        )
        refs.extend(risk_refs)
        texts.extend((text,) * len(risk_refs))
    for action in open_actions:
        action_refs = (
            *(f"WI:{item_id}" for item_id in action.linked_work_item_ids),
            action.source_signal_id or "",
            action.text,
        )
        refs.extend(action_refs)
        texts.extend((action.text,) * len(action_refs))
    for packet in contradictions:
        for contradiction in packet.contradictions:
            contradiction_refs = (
                f"WI:{packet.work_item_id}",
                *contradiction.evidence_refs,
                contradiction.summary,
            )
            refs.extend(contradiction_refs)
            texts.extend((contradiction.summary,) * len(contradiction_refs))
    return grounding_evidence_from_refs(refs, texts)


def _sanitize_text(
    value: str,
    *,
    field_name: str,
    allowed_items: tuple[GroundingInput, ...],
) -> str:
    try:
        processed = process_generated_text(value, allowed_items=allowed_items)
    except AIPipelineError as error:
        raise SynthesizerError(f"{field_name} failed the AI safety pipeline: {error}") from error
    normalized = processed.text.strip()
    if not normalized:
        raise SynthesizerError(f"{field_name} must not be empty.")
    return normalized


def _sanitize_list(
    value: object,
    *,
    field_name: str,
    max_items: int,
    allowed_items: tuple[GroundingInput, ...],
) -> tuple[str, ...]:
    items = _string_list(value, field_name=field_name)
    if len(items) > max_items:
        raise SynthesizerError(f"{field_name} supports at most {max_items} entries.")
    return tuple(
        _sanitize_text(
            item,
            field_name=field_name,
            allowed_items=allowed_items,
        )
        for item in items
    )


def _string_list(value: object, *, field_name: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise SynthesizerError(f"{field_name} must be a list of strings.")
    items: list[str] = []
    for entry in value:
        if not isinstance(entry, str):
            raise SynthesizerError(f"{field_name} must contain only strings.")
        normalized = entry.strip()
        if not normalized:
            raise SynthesizerError(f"{field_name} must contain non-empty strings only.")
        items.append(normalized)
    return tuple(items)


def _validate_evidence_refs(evidence_refs: tuple[str, ...], *, valid_signal_ids: tuple[str, ...]) -> None:
    allowed = set(valid_signal_ids)
    unknown_refs = [ref for ref in evidence_refs if ref not in allowed]
    if unknown_refs:
        raise SynthesizerError(
            "evidence_refs must cite only approved signal ids; unknown ids: "
            + ", ".join(sorted(dict.fromkeys(unknown_refs)))
        )


def _require_string(payload: dict[str, object], field_name: str) -> str:
    value = payload.get(field_name)
    if not isinstance(value, str) or not value.strip():
        raise SynthesizerError(f"{field_name} must be a non-empty string.")
    return value.strip()


def _require_field(payload: dict[str, object], field_name: str) -> object:
    if field_name not in payload:
        raise SynthesizerError(f"{field_name} must be provided.")
    return payload.get(field_name)


def _require_supported_enum_string(
    payload: dict[str, object],
    *,
    field_name: str,
    allowed_values: tuple[str, ...],
) -> str:
    value = _require_string(payload, field_name)
    normalized = value.lower()
    if normalized not in {entry.lower() for entry in allowed_values}:
        raise SynthesizerError(
            f"{field_name} must be one of: {', '.join(allowed_values)}."
        )
    return value


def _resolve_model_deployment(client: LLMProvider) -> str:
    """Best-effort model/deployment identifier for the cache key (Section
    8.8.3), mirroring ``risk_proposal_generator._resolve_model_deployment``.
    A wrong/missing id only under-shares the cache (never over-shares,
    since program_id/feature/input hash are still exact-matched), so this
    degrades safely rather than raising."""
    for attr in ("deployment", "primary_deployment", "model", "deployment_id"):
        value = getattr(client, attr, None)
        if isinstance(value, str) and value:
            return value
    return "unknown"
