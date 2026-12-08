from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest

from src.ai.structured_feature_runner import (
    BatchProviderResult,
    CallCeilingLedger,
    ContextBuildResult,
    DeterministicResultCache,
    FeatureOutcome,
    FeatureOutcomeStatus,
    ReleasedResultCache,
    RunnerContext,
    StructuredFeatureRunner,
    StructuredFeatureSpec,
    Tier,
    TierResult,
    ValidationResult,
)
from src.ai.tiered_router import reset_sink_failure_count, route_through_tiers, use_invocation_sink
from src.core.alerts import read_alerts
from src.core.context_compiler import (
    ContentOrigin,
    ContextRequiredOverflow,
    ContextCompileRequest,
    DeterministicContextCompiler,
    EvidenceSpan,
    ValidationContext,
)
from src.core.measurement_store import TierDecisionSinkConfig, make_tier_decision_sink


class _FixedTokenEstimator:
    tokenizer_id = "fixed-1-token-per-char"

    def estimate(self, text: str) -> int:
        return len(text)


def _span(
    evidence_id: str,
    text: str,
    *,
    required: bool,
    authority: float = 0.5,
) -> EvidenceSpan:
    return EvidenceSpan(
        evidence_id=evidence_id,
        source_family="ado",
        text=text,
        required=required,
        origin=ContentOrigin.SYSTEM,
        trust_level="high",
        verification_state="verified",
        injection_screen="pass",
        salience_inputs={"source_authority": authority},
        token_estimate=len(text),
    )


def _validation_context() -> ValidationContext:
    return ValidationContext(
        program_id="acme",
        run_id="run-i8",
        execution_mode="observe",
        classification="internal",
    )


def _runner(
    tmp_path: Path,
    *,
    decision_sink: object | None = None,
) -> StructuredFeatureRunner:
    return StructuredFeatureRunner(
        context=RunnerContext(
            program_id="acme",
            run_id="run-i8",
            policy_version="v1",
            snapshot_id="snap-i8",
            principal="test-user",
            execution_class="ai_assisted",
            model_id="gpt-4o",
            deployment_id="dep-1",
        ),
        frontier_eligible=True,
        ceiling_ledger=CallCeilingLedger(tmp_path / "call_ceilings.sqlite3"),
        released_cache=ReleasedResultCache(tmp_path / "released_cache.sqlite3"),
        deterministic_cache=DeterministicResultCache(tmp_path / "det_cache.sqlite3"),
        decision_sink=decision_sink,  # type: ignore[arg-type]
    )


def test_context_compiler_step2_merges_provenance_on_duplicate_collapse(tmp_path: Path) -> None:
    compiler = DeterministicContextCompiler(
        token_estimator=_FixedTokenEstimator(),
        programs_root=tmp_path / "programs",
    )
    shared_text = "Deployment milestone completed on 2026-06-01 for ADO#101."
    high_span = _span("ev-high-auth", shared_text, required=False, authority=0.9)
    low_span = _span("ev-low-auth", shared_text, required=False, authority=0.2)

    compiled = compiler.compile(
        ContextCompileRequest(
            program_id="acme",
            edition_id=None,
            feature="test_feature",
            prompt_version="v1",
            system_instructions="",
            output_schema_text="",
            required_evidence=(),
            optional_evidence=(low_span, high_span),
            max_input_tokens=2000,
            reserved_output_tokens=0,
        ),
        validation_context=_validation_context(),
    )

    assert len(compiled.included) == 1
    kept = compiled.included[0]
    assert kept.evidence_id == "ev-high-auth"
    assert "ev-low-auth" in repr(asdict(kept)), (
        "Step 2 duplicate collapse must merge collapsed span provenance onto the kept span"
    )


def test_context_compiler_step3_refuses_nonduplicate_required_background(tmp_path: Path) -> None:
    compiler = DeterministicContextCompiler(
        token_estimator=_FixedTokenEstimator(),
        programs_root=tmp_path / "programs",
    )
    filler = " ".join(["background narrative context without specific metrics"] * 12)
    long_required = f"ADO#12345 target date 2026-06-30 at 95% completion. {filler}"
    req = ContextCompileRequest(
        program_id="acme",
        edition_id=None,
        feature="test_feature",
        prompt_version="v1",
        system_instructions="",
        output_schema_text="",
        required_evidence=(_span("req-long", long_required, required=True),),
        optional_evidence=(),
        max_input_tokens=160,
        reserved_output_tokens=20,
    )

    with pytest.raises(ContextRequiredOverflow) as refusal:
        compiler.compile(req, validation_context=_validation_context())

    assert refusal.value.reason == "context_required_overflow"
    for literal in ("ADO#12345", "2026-06-30", "95%"):
        assert literal in long_required


def test_runner_step4_splits_overflowing_batch_by_stable_item_id(tmp_path: Path) -> None:
    programs_root = tmp_path / "programs"
    compiler = DeterministicContextCompiler(
        token_estimator=_FixedTokenEstimator(),
        programs_root=programs_root,
    )
    runner = _runner(tmp_path)

    def _build_batch_context(items: list[dict[str, str]]) -> ContextBuildResult:
        spans = tuple(
            _span(f"req-{item['id']}", f"ADO#{item['id']} {item['text']}", required=True)
            for item in items
        )
        compiled = compiler.compile(
            ContextCompileRequest(
                program_id="acme",
                edition_id=None,
                feature="batch_feature",
                prompt_version="v1",
                system_instructions="",
                output_schema_text="",
                required_evidence=spans,
                optional_evidence=(),
                max_input_tokens=120,
                reserved_output_tokens=0,
            ),
            validation_context=_validation_context(),
        )
        return ContextBuildResult(compiled=compiled)

    def _call_batch(items: list[dict[str, str]], _compiled: object) -> BatchProviderResult[str]:
        return BatchProviderResult(responses={item["id"]: f"done:{item['id']}" for item in items})

    spec = StructuredFeatureSpec(
        feature="batch_feature",
        task_class="summary",
        prompt_version="v1",
        schema_version="1",
        response_type=str,
        deterministic_handler=None,
        local_router_name=None,
        fallback_handler=lambda item: FeatureOutcome(
            status=FeatureOutcomeStatus.DETERMINISTIC_FALLBACK,
            value=f"fb:{item['id']}",
            tier=Tier.LOCAL,
        ),
        semantic_validator=lambda _item, _val: ValidationResult(valid=True),
        item_id=lambda item: item["id"],
        build_batch_context=_build_batch_context,
        call_provider_batch=_call_batch,
    )

    items = [
        {"id": "101", "text": "12345678901234567890"},
        {"id": "102", "text": "12345678901234567890"},
    ]
    outcomes = runner.run_batch(spec, items)

    assert set(outcomes.keys()) == {"101", "102"}
    assert outcomes["101"].status == FeatureOutcomeStatus.RELEASED
    assert outcomes["102"].status == FeatureOutcomeStatus.RELEASED
    assert outcomes["101"].value == "done:101"
    assert outcomes["102"].value == "done:102"


def test_runner_step5_returns_context_required_overflow_evidence_gap(tmp_path: Path) -> None:
    programs_root = tmp_path / "programs"
    compiler = DeterministicContextCompiler(
        token_estimator=_FixedTokenEstimator(),
        programs_root=programs_root,
    )
    provider = Mock()
    runner = _runner(tmp_path)

    def _build_context(_req: object) -> ContextBuildResult:
        compiled = compiler.compile(
            ContextCompileRequest(
                program_id="acme",
                edition_id=None,
                feature="test_feature",
                prompt_version="v1",
                system_instructions="System prompt",
                output_schema_text="Schema",
                required_evidence=(_span("req-1", "ADO#101 2026-06-01 99% critical milestone", required=True),),
                optional_evidence=(),
                max_input_tokens=10,
                reserved_output_tokens=5,
            ),
            validation_context=_validation_context(),
        )
        return ContextBuildResult(compiled=compiled)

    spec = StructuredFeatureSpec(
        feature="test_feature",
        task_class="summary",
        prompt_version="v1",
        schema_version="1",
        response_type=str,
        deterministic_handler=None,
        local_router_name=None,
        fallback_handler=lambda _req: FeatureOutcome(
            status=FeatureOutcomeStatus.DETERMINISTIC_FALLBACK,
            value="fallback",
            tier=Tier.LOCAL,
        ),
        semantic_validator=lambda _req, _val: ValidationResult(valid=True),
        build_context=_build_context,
        call_provider=provider,
    )

    outcome = runner.run(spec, {"id": 1})

    provider.assert_not_called()
    assert outcome.status == FeatureOutcomeStatus.EVIDENCE_GAP
    assert any(
        "context_required_overflow" in limitation
        for limitation in outcome.limitations
    )


def test_tier_telemetry_sink_failure_degrades_health_and_records_durable_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root = tmp_path / "programs"
    (programs_root / "acme").mkdir(parents=True)
    reset_sink_failure_count()

    sink = make_tier_decision_sink(
        TierDecisionSinkConfig(
            program_id="acme",
            edition_id="acme_weekly",
            run_id="run-i8",
            policy_version="v1",
            execution_mode="observe",
            programs_root=programs_root,
        )
    )
    monkeypatch.setattr(
        "src.core.measurement_store.append_measurement",
        Mock(side_effect=OSError("simulated telemetry disk full")),
    )

    with use_invocation_sink(sink):
        outcome = route_through_tiers(
            "test_feature",
            deterministic_fn=lambda: None,
            frontier_fn=None,
        )

    assert outcome.value is None
    alerts = read_alerts("acme", programs_root=programs_root)
    assert alerts, "Tier-telemetry sink failure must emit a durable alert degrading health"
    stored_text = "\n".join(
        path.read_text(encoding="utf-8", errors="ignore")
        for path in (programs_root / "acme").rglob("*")
        if path.is_file()
    )
    assert "tier_measurement_failure_count" in stored_text


def test_runner_result_surfaces_double_tier_persistence_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root = tmp_path / "programs"
    reset_sink_failure_count()
    sink = make_tier_decision_sink(
        TierDecisionSinkConfig(
            program_id="acme",
            edition_id="acme_weekly",
            run_id="run-i8",
            policy_version="v1",
            execution_mode="observe",
            programs_root=programs_root,
        )
    )
    monkeypatch.setattr(
        "src.core.measurement_store.append_measurement",
        Mock(side_effect=OSError("simulated telemetry disk full")),
    )
    monkeypatch.setattr(
        "src.core.measurement_store.append_jsonl_line",
        Mock(side_effect=RuntimeError("simulated failure-store error")),
    )
    monkeypatch.setattr(
        "src.core.alerts.append_or_suppress_alert",
        Mock(side_effect=RuntimeError("simulated alert error")),
    )
    runner = _runner(tmp_path, decision_sink=sink)
    spec = StructuredFeatureSpec(
        feature="deterministic_feature",
        task_class="routing",
        prompt_version="v1",
        schema_version="1",
        response_type=str,
        deterministic_handler=lambda _request: TierResult(value="deterministic", confidence=1.0),
        local_router_name=None,
        fallback_handler=lambda _request: FeatureOutcome(
            status=FeatureOutcomeStatus.DETERMINISTIC_FALLBACK,
            value="fallback",
            tier=Tier.LOCAL,
        ),
        semantic_validator=lambda _request, _value: ValidationResult(valid=True),
    )

    outcome = runner.run(spec, {"id": 1})

    assert outcome.status == FeatureOutcomeStatus.RELEASED
    assert outcome.value == "deterministic"
    assert "tier_measurement_health_degraded" in outcome.limitations
