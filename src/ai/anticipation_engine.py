from __future__ import annotations

from dataclasses import dataclass, replace
import logging
from pathlib import Path
from typing import Any, cast

from src.ai._pipeline import AIPipelineError, process_generated_text
from src.ai._runner_bridge import build_pinned_runner_context, run_structured_feature_via_runner
from src.ai.client import AIClientError
from src.ai.grounding import GroundingInput, grounding_evidence_from_refs
from src.ai.provider import LLMProvider
from src.ai.structured_feature_runner import RunnerContext
from src.core.anticipation_detector import detect_anticipated_questions
from src.core.edition_resolver import PROGRAMS_ROOT
from src.core.exceptions import ConfigError, StateError
from src.core.models import Confidence
from src.core.models_v2 import Dependency, LeadershipReader, LegacyDependency, Signal
from src.core.trajectory_analyzer import DriftPattern
from src.core.policy_loader import load_ai_feature_policy
from src.core.view_models import WorkstreamData


logger = logging.getLogger(__name__)

PROMPT_VERSION = "anticipation_question.v1"
from src.ai.prompt_registry import load_prompt
POLICY_VERSION = "anticipation_question.v1"
_FEATURE = "anticipation_engine"
_OUTPUT_SCHEMA_VERSION = "1"


@dataclass(frozen=True, slots=True)
class AnticipatedQuestion:
    reader: str
    question: str
    evidence: tuple[str, ...]
    suggested_response: str
    confidence: Confidence


def anticipate_questions(
    *,
    readers: tuple[LeadershipReader, ...],
    signals: tuple[Signal, ...],
    drift_patterns: tuple[DriftPattern, ...],
    summaries: dict[str, str],
    workstreams: tuple[WorkstreamData, ...] = (),
    dependencies: tuple[Dependency | LegacyDependency, ...] = (),
    client: LLMProvider | None = None,
    max_questions: int = 5,
    program_id: str | None = None,
    programs_root: Path = PROGRAMS_ROOT,
) -> tuple[AnticipatedQuestion, ...]:
    """Generate anticipation questions, using AI only with a pinned identity."""
    bound_program_id = program_id.strip() if isinstance(program_id, str) else ""
    if bound_program_id and client is not None:
        try:
            context = build_pinned_runner_context(
                bound_program_id,
                programs_root=programs_root,
                caller="vertex-anticipation-engine",
                feature=_FEATURE,
                policy_version=POLICY_VERSION,
            )
        except StateError:
            logger.warning("AI anticipation skipped: runner identity could not be pinned.")
            client = None
            context = RunnerContext(
                program_id="unbound-anticipation",
                run_id="unbound-anticipation-run",
                policy_version=POLICY_VERSION,
                snapshot_id="0" * 64,
                principal="system",
                classification="internal",
            )
    else:
        context = RunnerContext(
            program_id="unbound-anticipation",
            run_id="unbound-anticipation-run",
            policy_version=POLICY_VERSION,
            snapshot_id="0" * 64,
            principal="system",
            classification="internal",
        )
    return anticipate_questions_via_runner(
        context=context,
        readers=readers,
        signals=signals,
        drift_patterns=drift_patterns,
        summaries=summaries,
        workstreams=workstreams,
        dependencies=dependencies,
        client=(client if bound_program_id else None),
        max_questions=max_questions,
        program_id=bound_program_id or None,
        programs_root=programs_root,
    )


def anticipate_questions_via_runner(
    *,
    context: RunnerContext,
    readers: tuple[LeadershipReader, ...],
    signals: tuple[Signal, ...],
    drift_patterns: tuple[DriftPattern, ...],
    summaries: dict[str, str],
    workstreams: tuple[WorkstreamData, ...],
    dependencies: tuple[Dependency | LegacyDependency, ...] = (),
    client: LLMProvider | None = None,
    max_questions: int = 5,
    program_id: str | None = None,
    programs_root: Path = PROGRAMS_ROOT,
) -> tuple[AnticipatedQuestion, ...]:
    """RVX-D09 runner path for ``anticipation_engine`` via StructuredFeatureRunner."""
    valid_reader_names = {reader.name for reader in readers}
    findings = detect_anticipated_questions(
        readers=readers,
        workstreams=workstreams,
        drift_patterns=drift_patterns,
        approved_signals=signals,
        summaries=summaries,
        dependencies=dependencies,  # type: ignore[arg-type]
        max_questions=max_questions,
    )
    if not findings:
        return ()

    bound_program_id = program_id.strip() if isinstance(program_id, str) else ""
    active_provider = client if bound_program_id else None
    policy = load_ai_feature_policy(_FEATURE)
    prompt_template = _load_prompt_template() if active_provider is not None else None
    anticipated: list[AnticipatedQuestion] = []
    for finding_index, finding in enumerate(findings[:max_questions]):
        if finding.reader not in valid_reader_names:
            raise ValueError(f"Anticipation finding reader is not in provided readers: {finding.reader}")
        question_text = finding.question_seed
        response_text = finding.suggested_response_seed
        allowed_items = grounding_evidence_from_refs(
            finding.evidence,
            finding.evidence,
        )
        finding_provider = active_provider if allowed_items else None
        if finding_provider is not None and prompt_template is not None:
            active_client = finding_provider
            user_prompt = prompt_template.format(
                reader=finding.reader,
                question_seed=finding.question_seed,
                response_seed=finding.suggested_response_seed,
                evidence="; ".join(finding.evidence),
            )
            request_payload: dict[str, Any] = {
                "reader": finding.reader,
                "question_seed": finding.question_seed,
                "response_seed": finding.suggested_response_seed,
                "evidence": list(finding.evidence),
            }

            def _validate_pair(raw: dict[str, Any]) -> tuple[str, str] | None:
                q_text, r_text = _parse_ai_rendered_question(
                    raw,
                    allowed_items=allowed_items,
                )
                sem_findings = _validate_semantics(q_text, r_text)
                if sem_findings:
                    raise ValueError("; ".join(sem_findings))
                return _validated_rendered_pair((q_text, r_text))

            def call_provider(compiled: Any) -> Any:
                return active_client.structured(
                    compiled.prompt_text,
                    "",
                    parser=lambda payload: payload,
                    max_tokens=policy.max_tokens,
                    prompt_version=PROMPT_VERSION,
                )

            try:
                rendered = run_structured_feature_via_runner(
                    feature=_FEATURE,
                    task_class="synthesis",
                    context=replace(context, run_id=f"{context.run_id}:{finding_index}"),
                    program_id=program_id,
                    prompt_version=PROMPT_VERSION,
                    policy_version=POLICY_VERSION,
                    schema_version=_OUTPUT_SCHEMA_VERSION,
                    programs_root=programs_root,
                    system_prompt="You generate concise leadership anticipation questions as strict JSON.",
                    user_prompt=user_prompt,
                    output_schema_text='Respond with JSON: {"question": str, "suggested_response": str}.',
                    request_payload=request_payload,
                    deployment_fingerprint=_resolve_model_deployment(active_client),
                    validator_version=POLICY_VERSION,
                    invoke_provider=call_provider,
                    parse_and_validate=_validate_pair,
                    serialize_result=lambda _raw, pair: {
                        "question": pair[0],
                        "suggested_response": pair[1],
                    },
                    error_factory=ValueError,
                    raise_on_rejection=False,
                    empty_value=None,
                    provider_error_map=lambda _err: None,
                )
            except (
                AIClientError, AIPipelineError, ConfigError, StateError,
                OSError, RuntimeError, TypeError, ValueError,
            ) as error:
                if "program must match" in str(error) or "policy version" in str(error) or "release audit" in str(error):
                    raise
                logger.warning("AI anticipation runner failed; using deterministic fallback: %s", error)
                rendered = None
            if rendered is not None:
                question_text, response_text = rendered
        anticipated.append(
            AnticipatedQuestion(
                reader=finding.reader,
                question=question_text,
                evidence=finding.evidence,
                suggested_response=response_text,
                confidence=finding.confidence,
            )
        )
    return tuple(anticipated)


def _validated_rendered_pair(rendered: tuple[str, str] | None) -> tuple[str, str] | None:
    if rendered is None:
        return None
    question_text, response_text = rendered
    if not question_text or not response_text:
        return None
    return question_text, response_text


def _validate_semantics(question_text: str, response_text: str) -> tuple[str, ...]:
    """AISchemaGateway's per-feature ``SemanticValidator`` (Section 8.9.3)
    for anticipation questions: a rendered "question" that lost its
    question-mark, or an empty response after sanitization, is a finding
    the QG-29 release decision must see rather than a silent pass-through."""
    findings: list[str] = []
    if not question_text.strip():
        findings.append("Anticipation question text must be non-empty.")
    elif not question_text.strip().endswith("?"):
        findings.append("Anticipation question text does not read as a question.")
    if not response_text.strip():
        findings.append("Anticipation suggested_response text must be non-empty.")
    return tuple(findings)


def _resolve_model_deployment(client: LLMProvider) -> str:
    """Best-effort model/deployment identifier for the cache key (Section
    8.8.3), same degrade-to-sentinel discipline as
    ``risk_proposal_generator.py``/``meeting_action_extractor.py``: a
    wrong/missing deployment id only under-shares the cache (never
    over-shares, since program_id/feature/input hash are still
    exact-matched), so this never raises."""
    for attr in ("deployment", "primary_deployment", "model", "deployment_id"):
        value = getattr(client, attr, None)
        if isinstance(value, str) and value:
            return value
    return "unknown"


def _parse_ai_rendered_question(
    payload: dict[str, object],
    *,
    allowed_items: tuple[GroundingInput, ...] = (),
) -> tuple[str, str]:
    if not isinstance(payload, dict):
        raise ValueError("Anticipation payload must be an object.")
    question_value = payload.get("question")
    if not isinstance(question_value, str):
        raise ValueError("Anticipation payload must include question as a string.")
    response_value = payload.get("suggested_response")
    if not isinstance(response_value, str):
        raise ValueError("Anticipation payload must include suggested_response as a string.")
    question_text = _sanitize(question_value, allowed_items=allowed_items)
    response_text = _sanitize(response_value, allowed_items=allowed_items)
    if not question_text:
        raise ValueError("Anticipation payload question must be non-empty.")
    if not response_text:
        raise ValueError("Anticipation payload suggested_response must be non-empty.")
    return question_text, response_text


def _sanitize(
    text: str,
    *,
    allowed_items: tuple[GroundingInput, ...],
) -> str:
    processed = process_generated_text(text, allowed_items=allowed_items)
    return processed.text.strip()


def _load_prompt_template() -> str:
    return load_prompt(PROMPT_VERSION, error_factory=ValueError)