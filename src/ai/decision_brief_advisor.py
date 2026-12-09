from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from src.ai._pipeline import AIPipelineError, process_generated_text
from src.ai._runner_bridge import build_pinned_runner_context, run_structured_feature_via_runner
from src.ai.client import AIClientError
from src.ai.grounding import GroundingInput, grounding_evidence_from_texts
from src.ai.provider import LLMProvider
from src.ai.structured_feature_runner import RunnerContext
from src.ai.prompt_registry import PromptRegistryError, load_prompt
from src.core.context_budget import estimate_tokens
from src.core.context_compiler import (
    ContentOrigin,
    ContextCompileRejected,
    ContextCompileRequest,
    DeterministicContextCompiler,
    EvidenceSpan,
    ValidationContext,
)
from src.core.decision_brief_engine import DecisionBrief, DecisionItem, DecisionSignal
from src.core.edition_resolver import PROGRAMS_ROOT
from src.core.policy_loader import load_ai_feature_policy
from src.core.exceptions import ConfigError, StateError


PROMPT_VERSION = "decision_brief_advisor.v1"
POLICY_VERSION = "decision_brief_advisor.v1"
_FEATURE = "decision_brief_advisor"
_OUTPUT_SCHEMA_VERSION = "1"
_VALID_VERDICTS = frozenset({"ACCEPT", "REVISE", "REJECT", "DEFER"})

#: ADF-W2.9 P5: ContextCompiler needs a fixed input-token envelope
#: (Section 8.7.2 step 9's "token-budget packing"). `max_tokens` from the
#: feature policy already bounds the *output*; this is the separate input
#: budget the compiler packs required+optional evidence into.
_CONTEXT_MAX_INPUT_TOKENS = 6000
_CONTEXT_OUTPUT_SCHEMA_TEXT = (
    'Respond with JSON: {"verdict": "ACCEPT|REVISE|REJECT|DEFER", "reasoning": "...", "suggested_text": null}.'
)
_CONTEXT_GATEWAY_SYSTEM = "Respond only with the JSON object described below -- no prose, no markdown fences."


@dataclass(frozen=True, slots=True)
class DecisionAdvice:
    verdict: str  # ACCEPT | REVISE | REJECT | DEFER
    reasoning: str
    suggested_text: str | None


def _program_synthesis_context_lines(
    program_id: str, programs_root: Path, *, limit: int = 3,
) -> tuple[str, ...]:
    """ADF-W2.9: program-level risk/contradiction/active-milestone
    context, mirroring ``report_ai._program_synthesis_exec_summary_context_
    lines`` (same three ``assemble_program_synthesis_request`` categories,
    same formatting). Unlike that helper's workstream-scoped blurb sibling,
    ``DecisionItem`` carries no workstream field
    (``decision_brief_engine.py``), so this stays program-wide -- every item
    in a brief gets the same handful of lines, same reasoning as the exec
    summary (which is also program-wide, not per-item). Best-effort: any
    accessor failure degrades to today's item-only advice, never blocks
    generation."""
    try:
        from src.core.program_synthesis import assemble_program_synthesis_request

        request = assemble_program_synthesis_request(program_id, programs_root=programs_root)
    except Exception:
        return ()

    lines: list[str] = []
    for item in [item for item in request.items if item.category == "strategic_risk"][:limit]:
        severity = f" [{item.severity}]" if item.severity else ""
        lines.append(f"Open strategic risk{severity}: {item.summary}")
    for item in [item for item in request.items if item.category == "contradiction"][:limit]:
        lines.append(f"Unresolved contradiction: {item.summary}")
    for item in [item for item in request.items if item.category == "critical_path_milestone"][:limit]:
        lines.append(f"Active milestone: {item.summary}")
    return tuple(lines)


def advise_on_decision_brief(
    *,
    context: RunnerContext | None = None,
    client: LLMProvider,
    brief: DecisionBrief,
    program_id: str,
    programs_root: Path = PROGRAMS_ROOT,
) -> DecisionBrief:
    """Populate decision advice through the governed structured-feature runner."""
    resolved_context = context or build_pinned_runner_context(
        program_id,
        programs_root=programs_root,
        caller="decision-brief-advisor",
        feature=_FEATURE,
        policy_version=POLICY_VERSION,
    )
    return advise_on_decision_brief_via_runner(
        context=resolved_context,
        client=client,
        brief=brief,
        program_id=program_id,
        programs_root=programs_root,
    )


def advise_on_decision_brief_via_runner(
    *,
    context: RunnerContext,
    client: LLMProvider,
    brief: DecisionBrief,
    program_id: str,
    programs_root: Path = PROGRAMS_ROOT,
) -> DecisionBrief:
    """RVX-D09 runner path for ``decision_brief_advisor`` via StructuredFeatureRunner."""
    prompt_template = _load_prompt_template()
    policy = load_ai_feature_policy(_FEATURE)
    supplemental_context = _program_synthesis_context_lines(program_id, programs_root)
    enriched_items: list[DecisionItem] = []
    for item in brief.items:
        user_prompt = _build_user_prompt(item, supplemental_context=supplemental_context)
        allowed_items = _decision_grounding(
            item,
            supplemental_context=supplemental_context,
        )
        request_payload: dict[str, Any] = {
            "program_id": program_id,
            "section_id": item.section_id,
            "current_text": item.current_text,
            "evidence_delta_lines": list(item.evidence_delta_lines),
            "top_signal_texts": [signal.text for signal in item.top_signals],
            "kpi_summary": item.kpi_summary or "",
            "vitality_summary": item.vitality_summary,
            "stale_claims": list(item.stale_claims),
            "proposed_text": item.proposed_text or "",
            "supplemental_context": list(supplemental_context),
        }

        def call_provider(compiled: Any) -> Any:
            return client.structured(
                compiled.prompt_text,
                "",
                parser=lambda payload: payload,
                max_tokens=policy.max_tokens,
                prompt_version=PROMPT_VERSION,
            )

        try:
            advice = run_structured_feature_via_runner(
                feature=_FEATURE,
                task_class="classification",
                context=context,
                program_id=program_id,
                prompt_version=PROMPT_VERSION,
                policy_version=POLICY_VERSION,
                schema_version=_OUTPUT_SCHEMA_VERSION,
                programs_root=programs_root,
                system_prompt=prompt_template,
                user_prompt=user_prompt,
                output_schema_text=_CONTEXT_OUTPUT_SCHEMA_TEXT,
                request_payload=request_payload,
                deployment_fingerprint=_resolve_model_deployment(client),
                validator_version=POLICY_VERSION,
                invoke_provider=call_provider,
                parse_and_validate=lambda raw: _parse_advice(
                    raw,
                    allowed_items=allowed_items,
                ),
                serialize_result=lambda _raw, val: {
                    "verdict": val.verdict,
                    "reasoning": val.reasoning,
                    "suggested_text": val.suggested_text,
                },
                error_factory=ValueError,
                raise_on_rejection=False,
                empty_value=None,
                provider_error_map=lambda _err: None,
            )
        except AIClientError:
            advice = None
        if advice is not None:
            enriched_items.append(
                replace(
                    item,
                    verdict=advice.verdict,
                    verdict_reasoning=advice.reasoning,
                    suggested_text=advice.suggested_text,
                )
            )
        else:
            enriched_items.append(item)
    return replace(brief, items=tuple(enriched_items), ai_enriched=True)


def advise_on_decision_brief_via_context_gateway(
    *,
    context: RunnerContext | None = None,
    client: LLMProvider,
    brief: DecisionBrief,
    program_id: str,
    programs_root: Path = PROGRAMS_ROOT,
) -> DecisionBrief:
    """ADF-W2.9 P5 (specs/arch-data-fix.md Sections 8.7/8.9): the pilot
    candidate path -- same input/output shape as ``advise_on_decision_brief``
    (a drop-in for blind comparison), but evidence assembly runs through
    ``DeterministicContextCompiler`` (ADF-W2.7) instead of the ad hoc
    ``_build_user_prompt``/``[:6]`` truncation above, and the raw response
    is bounds-checked through ``validate_bounded_payload`` (ADF-W2.8)
    before ``_parse_advice`` runs. Not wired into any production command --
    only the blind A/B comparison harness (``src/commands/decision_brief_pilot.py``)
    calls this, pending real evidence before any production swap."""
    resolved_context = context or build_pinned_runner_context(
        program_id,
        programs_root=programs_root,
        caller="decision-brief-advisor-context-gateway",
        feature=_FEATURE,
        policy_version=POLICY_VERSION,
    )
    prompt_template = _load_prompt_template()
    enriched_items: list[DecisionItem] = []
    for item in brief.items:
        advice = _advise_on_item_via_context_gateway(
            context=resolved_context,
            client=client,
            item=item,
            prompt_template=prompt_template,
            program_id=program_id,
            edition_id=brief.edition_name,
            programs_root=programs_root,
        )
        if advice is not None:
            enriched_items.append(
                replace(
                    item,
                    verdict=advice.verdict,
                    verdict_reasoning=advice.reasoning,
                    suggested_text=advice.suggested_text,
                )
            )
        else:
            enriched_items.append(item)
    return replace(brief, items=tuple(enriched_items), ai_enriched=True)


def _advise_on_item_via_context_gateway(
    *,
    context: RunnerContext,
    client: LLMProvider,
    item: DecisionItem,
    prompt_template: str,
    program_id: str,
    edition_id: str | None,
    programs_root: Path,
) -> DecisionAdvice | None:
    supplemental_context = _program_synthesis_context_lines(program_id, programs_root)
    required, optional = _build_evidence_spans(item, supplemental_context=supplemental_context)
    request = ContextCompileRequest(
        program_id=program_id,
        edition_id=edition_id,
        feature=_FEATURE,
        prompt_version=PROMPT_VERSION,
        system_instructions=prompt_template,
        output_schema_text=_CONTEXT_OUTPUT_SCHEMA_TEXT,
        required_evidence=required,
        optional_evidence=optional,
        max_input_tokens=_CONTEXT_MAX_INPUT_TOKENS,
        reserved_output_tokens=load_ai_feature_policy(_FEATURE).max_tokens or 800,
    )
    validation_context = ValidationContext(
        program_id=program_id,
        run_id=context.run_id,
        execution_mode="advisory",
        classification="internal",
    )
    try:
        compiled = DeterministicContextCompiler(programs_root=programs_root).compile(
            request, validation_context=validation_context
        )
    except ContextCompileRejected:
        return None

    policy = load_ai_feature_policy(_FEATURE)

    def call_provider(compiled_context: Any) -> Any:
        return client.structured(
            _CONTEXT_GATEWAY_SYSTEM,
            compiled_context.prompt_text,
            parser=lambda payload: payload,
            max_tokens=policy.max_tokens,
            prompt_version=PROMPT_VERSION,
        )

    try:
        return run_structured_feature_via_runner(
            feature=_FEATURE,
            task_class="classification",
            context=context,
            program_id=program_id,
            prompt_version=PROMPT_VERSION,
            policy_version=POLICY_VERSION,
            schema_version=_OUTPUT_SCHEMA_VERSION,
            programs_root=programs_root,
            system_prompt=_CONTEXT_GATEWAY_SYSTEM,
            user_prompt=compiled.prompt_text,
            output_schema_text=_CONTEXT_OUTPUT_SCHEMA_TEXT,
            request_payload={
                "program_id": program_id,
                "section_id": item.section_id,
                "current_text": item.current_text,
                "evidence_delta_lines": list(item.evidence_delta_lines),
                "top_signal_texts": [signal.text for signal in item.top_signals],
                "stale_claims": list(item.stale_claims),
            },
            deployment_fingerprint=_resolve_model_deployment(client),
            validator_version=f"{POLICY_VERSION}:context-gateway",
            invoke_provider=call_provider,
            parse_and_validate=lambda raw: _parse_advice_with_gateway(
                raw,
                allowed_items=_decision_grounding(
                    item,
                    supplemental_context=supplemental_context,
                ),
            ),
            serialize_result=lambda raw, _advice: dict(raw),
            error_factory=ValueError,
            raise_on_rejection=False,
            empty_value=None,
            provider_error_map=lambda _error: None,
        )
    except (
        AIClientError, AIPipelineError, ConfigError, StateError, OSError,
        RuntimeError, TypeError, ValueError,
    ):
        return None


def _parse_advice_with_gateway(
    raw: dict[str, Any],
    *,
    allowed_items: Sequence[GroundingInput],
) -> DecisionAdvice | None:
    return _parse_advice(raw, allowed_items=allowed_items)


def _build_evidence_spans(
    item: DecisionItem, *, supplemental_context: tuple[str, ...] = (),
) -> tuple[tuple[EvidenceSpan, ...], tuple[EvidenceSpan, ...]]:
    """Section 8.7.3's required-evidence list -- "evidence referenced by an
    authoritative proposed claim" and "conflict/counter-evidence for a
    disputed fact" -- maps onto this item's own text/delta/prior-proposal/
    stale-claims; everything else (ranked signals, KPI/vitality summaries,
    program-level synthesis context) is optional and subject to the
    compiler's salience ranking, quotas, and token-budget packing rather
    than the old hardcoded ``[:6]`` truncation."""
    required: list[EvidenceSpan] = []
    if item.current_text:
        required.append(_span("current_text", item.current_text, required=True))
    if item.evidence_delta_lines:
        text = "\n".join(f"- {line}" for line in item.evidence_delta_lines)
        required.append(_span("evidence_delta", text, required=True))
    if item.proposed_text:
        required.append(_span("prior_ai_proposal", item.proposed_text, required=True))
    if item.stale_claims:
        text = "\n".join(f"- {claim}" for claim in item.stale_claims)
        required.append(_span("stale_claims", text, required=True))

    optional: list[EvidenceSpan] = []
    for index, signal in enumerate(item.top_signals):
        optional.append(_signal_span(index, signal))
    if item.kpi_summary:
        optional.append(_span("kpi_summary", item.kpi_summary, salience_inputs={"materiality": 0.6}))
    if item.vitality_summary:
        optional.append(_span("vitality_summary", item.vitality_summary, salience_inputs={"materiality": 0.5}))
    for index, line in enumerate(supplemental_context):
        optional.append(
            EvidenceSpan(
                evidence_id=f"program_synthesis_{index}",
                source_family="program_synthesis",
                text=line,
                required=False,
                origin=ContentOrigin.SYSTEM,
                trust_level="medium",
                verification_state="unverified",
                injection_screen="pass",
                salience_inputs={"materiality": 0.5},
                token_estimate=estimate_tokens(line),
            )
        )
    return tuple(required), tuple(optional)


def _span(
    evidence_id: str,
    text: str,
    *,
    required: bool = False,
    salience_inputs: dict[str, float] | None = None,
) -> EvidenceSpan:
    return EvidenceSpan(
        evidence_id=evidence_id,
        source_family="decision_brief",
        text=text,
        required=required,
        origin=ContentOrigin.AUTHORED,
        trust_level="high",
        verification_state="verified",
        injection_screen="pass",
        salience_inputs=salience_inputs or {},
        token_estimate=estimate_tokens(text),
    )


def _signal_span(index: int, signal: DecisionSignal) -> EvidenceSpan:
    # Signals arrive pre-ordered by the brief builder's own relevance
    # ranking; a decaying recency input lets the compiler's salience
    # ranking approximate that original order rather than discard it,
    # while still letting genuinely low-value trailing signals lose out
    # under quota/token pressure.
    return EvidenceSpan(
        evidence_id=f"signal_{signal.signal_id}",
        source_family="signal",
        text=signal.text,
        required=False,
        origin=ContentOrigin.SYSTEM,
        trust_level="medium",
        verification_state="unverified",
        injection_screen="pass",
        salience_inputs={"recency": max(0.1, 1.0 - index * 0.15)},
        token_estimate=estimate_tokens(signal.text),
    )


def _build_user_prompt(item: DecisionItem, *, supplemental_context: tuple[str, ...] = ()) -> str:
    parts = [
        f"SECTION: {item.section_title}",
        "",
        "CURRENT TEXT:",
        item.current_text or "(empty)",
        "",
        "EVIDENCE DELTA (what changed this cycle):",
    ]
    for line in item.evidence_delta_lines:
        parts.append(f"  - {line}")
    if supplemental_context:
        parts += ["", "PROGRAM CONTEXT:"]
        for line in supplemental_context:
            if line.strip():
                parts.append(f"  - {line}")
    if item.top_signals:
        parts += ["", "TOP SIGNALS:"]
        for sig in item.top_signals[:6]:
            ts = f" [{sig.timestamp}]" if sig.timestamp else ""
            src = f" ({sig.source})" if sig.source else ""
            parts.append(f"  - {sig.text}{ts}{src}")
    if item.kpi_summary:
        parts += ["", f"KPI SUMMARY: {item.kpi_summary}"]
    if item.vitality_summary:
        parts += ["", f"VITALITY: {item.vitality_summary}"]
    if item.stale_claims:
        parts += ["", "STALE CLAIMS (may need resolution):"]
        for claim in item.stale_claims[:3]:
            parts.append(f"  - {claim}")
    parts += [
        "",
        "PRIOR AI PROPOSAL (if any):",
        item.proposed_text or "(none — propose --ai was not run)",
    ]
    return "\n".join(parts)


def _parse_advice(
    raw: dict[str, Any],
    *,
    allowed_items: Sequence[GroundingInput] | None = None,
) -> DecisionAdvice | None:
    verdict = str(raw.get("verdict", "")).strip().upper()
    if verdict not in _VALID_VERDICTS:
        verdict = "DEFER"
    raw_reasoning = str(raw.get("reasoning", "")).strip()
    reasoning = ""
    if raw_reasoning:
        try:
            reasoning = (
                process_generated_text(
                    raw_reasoning,
                    allowed_items=allowed_items,
                ).text
                or ""
            )[:600]
        except AIPipelineError:
            reasoning = ""
    raw_suggested = raw.get("suggested_text")
    suggested_text: str | None = None
    if verdict == "REVISE" and raw_suggested:
        candidate = str(raw_suggested).strip()
        if candidate and candidate.lower() not in {"null", "none", ""}:
            try:
                processed = process_generated_text(
                    candidate,
                    allowed_items=allowed_items,
                )
                suggested_text = processed.text or None
            except AIPipelineError:
                suggested_text = None
    if verdict == "REVISE" and suggested_text is None:
        verdict = "DEFER"
    return DecisionAdvice(
        verdict=verdict,
        reasoning=reasoning,
        suggested_text=suggested_text,
    )


def _decision_grounding(
    item: DecisionItem,
    *,
    supplemental_context: tuple[str, ...] = (),
) -> tuple[GroundingInput, ...]:
    return grounding_evidence_from_texts(
        (
            item.current_text,
            item.proposed_text or "",
            *item.evidence_delta_lines,
            *(signal.text for signal in item.top_signals),
            item.kpi_summary or "",
            item.vitality_summary,
            *item.stale_claims,
            *supplemental_context,
        )
    )


def _load_prompt_template() -> str:
    try:
        return load_prompt(PROMPT_VERSION)
    except PromptRegistryError:
        return _FALLBACK_PROMPT


_FALLBACK_PROMPT = (
    "You are a PM decision advisor. Given section evidence, respond with JSON: "
    '{"verdict": "ACCEPT|REVISE|REJECT|DEFER", "reasoning": "...", "suggested_text": null}.'
)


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
