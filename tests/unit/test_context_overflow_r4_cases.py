"""R4 adjudication cases for required-evidence preservation under context overflow.

Contract (Tech Spec 12.1b, overflow steps 3-5): bounded extractive compression of
required evidence must preserve every value exactly; filler may be dropped, but a
required value, name or requirement is never dropped or altered. When that cannot be
guaranteed the compiler must reject with a typed ``ContextCompileRejected`` instead of
silently dropping. Each case compiles once with ample budget, then again with a
budget one token short, forcing the overflow path.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.core.context_compiler import (
    ContentOrigin,
    ContextCompileRejected,
    ContextCompileRequest,
    DeterministicContextCompiler,
    EvidenceSpan,
    ValidationContext,
)


class _CharEstimator:
    tokenizer_id = "r4-one-token-per-char"

    def estimate(self, text: str) -> int:
        return len(text)


def _span(evidence_id: str, text: str) -> EvidenceSpan:
    return EvidenceSpan(
        evidence_id=evidence_id,
        source_family="ado",
        text=text,
        required=True,
        origin=ContentOrigin.SYSTEM,
        trust_level="high",
        verification_state="verified",
        injection_screen="pass",
        salience_inputs={},
        token_estimate=len(text),
    )


def _request(spans: tuple[EvidenceSpan, ...], max_input_tokens: int) -> ContextCompileRequest:
    return ContextCompileRequest(
        program_id="acme",
        edition_id=None,
        feature="r4_overflow",
        prompt_version="v1",
        system_instructions="",
        output_schema_text="",
        required_evidence=spans,
        optional_evidence=(),
        max_input_tokens=max_input_tokens,
        reserved_output_tokens=0,
    )


def _compile_short_by(tmp_path: Path, spans: tuple[EvidenceSpan, ...], shortfall: int) -> str | None:
    """Return the overflow-path prompt, or None for a typed rejection."""
    compiler = DeterministicContextCompiler(
        token_estimator=_CharEstimator(), programs_root=tmp_path / "programs"
    )
    context = ValidationContext(
        program_id="acme", run_id="run-r4", execution_mode="observe", classification="internal"
    )
    full = compiler.compile(_request(spans, 100_000), validation_context=context).prompt_text
    try:
        return compiler.compile(
            _request(spans, len(full) - shortfall), validation_context=context
        ).prompt_text
    except ContextCompileRejected:
        return None


# (text, {fragment: minimum occurrences that must survive})
_VALUE_CASES = {
    "risk_a_b_status": (
        "Risk A\n\nStatus is red now.\n\nRisk B\n\nStatus is red now.",
        {"Risk A": 1, "Risk B": 1, "Status is red now.": 2},
    ),
    "same_value_different_labels": (
        "Alpha is red now. Beta is red now. Gamma is red now.",
        {"Alpha is red now.": 1, "Beta is red now.": 1, "Gamma is red now.": 1},
    ),
    "same_value_different_fields": (
        "Owner:\nTBD.\nDate:\nTBD.",
        {"Owner:": 1, "Date:": 1, "TBD.": 2},
    ),
    "case_variants": (
        "Status: RED. status: red.",
        {"Status: RED.": 1, "status: red.": 1},
    ),
    "whitespace_variants": (
        "Budget   $1,000.  Budget $1,000.",
        {"Budget   $1,000.": 1, "Budget $1,000.": 1},
    ),
    "value_spanning_paragraphs": (
        "Alpha value\n\nis High\n\nBeta value\n\nis High",
        {"Alpha value": 1, "Beta value": 1, "is High": 2},
    ),
    "same_budget_two_teams": (
        "Budget is $5,000 for team Alpha.\n\nBudget is $5,000 for team Beta.",
        {"team Alpha": 1, "team Beta": 1},
    ),
}


@pytest.mark.parametrize("case", sorted(_VALUE_CASES))
@pytest.mark.parametrize("shortfall", [1, 8])
def test_required_values_preserved_or_typed_rejection(tmp_path: Path, case: str, shortfall: int) -> None:
    text, expected = _VALUE_CASES[case]
    prompt = _compile_short_by(tmp_path, (_span("req-1", text),), shortfall)
    if prompt is None:
        return
    for fragment, minimum in expected.items():
        assert prompt.count(fragment) >= minimum, (
            f"required value {fragment!r} dropped or altered; kept {prompt.count(fragment)}/{minimum}"
        )


_NAMED_CASES = {
    "named_approver": (
        "The approver is Alice Smith. The deadline is 2026-06-30. This is background filler text here.",
        ("Alice Smith", "2026-06-30"),
    ),
    "repeated_free_text_requirement": (
        "Customer Acme requires encryption at rest. Customer Acme requires encryption at rest. Ship 2026-06-30.",
        ("requires encryption at rest", "2026-06-30"),
    ),
    "named_vendor_with_status": (
        "The vendor is Contoso Ltd. Release is blocked until Friday. Ship 2026-06-30.",
        ("Contoso Ltd", "blocked until Friday", "2026-06-30"),
    ),
}


@pytest.mark.parametrize("case", sorted(_NAMED_CASES))
@pytest.mark.parametrize("shortfall", [1, 8])
def test_named_and_free_text_requirements_survive_or_typed_rejection(
    tmp_path: Path, case: str, shortfall: int
) -> None:
    text, must_survive = _NAMED_CASES[case]
    prompt = _compile_short_by(tmp_path, (_span("req-1", text),), shortfall)
    if prompt is None:
        return
    for fragment in must_survive:
        assert fragment in prompt, f"required fragment {fragment!r} silently dropped"


def test_required_span_keeps_trust_metadata_when_over_budget(tmp_path: Path) -> None:
    # Tech Spec 4810 defines EvidenceSpan.trust_level/verification_state/origin and does not
    # authorize dropping them from the rendered required span; overflow handling must keep
    # them or reject.
    spans = (_span("req-1", "Ship 2026-06-30."), _span("req-2", "Owner is Bob."))
    prompt = _compile_short_by(tmp_path, spans, 5)
    if prompt is None:
        return
    for evidence_id in ("req-1", "req-2"):
        header = next(line for line in prompt.splitlines() if evidence_id in line)
        assert "trust=high" in header, header
        assert "verification=verified" in header, header
        assert "origin=" in header, header
