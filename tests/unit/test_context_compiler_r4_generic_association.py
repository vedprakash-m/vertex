from __future__ import annotations

from pathlib import Path

import pytest

from src.core.context_compiler import (
    ContentOrigin,
    ContextCompileRejected,
    ContextCompileRequest,
    ContextRequiredOverflow,
    DeterministicContextCompiler,
    EvidenceSpan,
    ValidationContext,
)


class _CharEstimator:
    tokenizer_id = "r4-generic-association-char"

    def estimate(self, text: str) -> int:
        return len(text)


def _context() -> ValidationContext:
    return ValidationContext(
        program_id="acme",
        run_id="run-generic-association",
        execution_mode="observe",
        classification="internal",
    )


def _request(text: str, max_input_tokens: int) -> ContextCompileRequest:
    return ContextCompileRequest(
        program_id="acme",
        edition_id=None,
        feature="generic_association",
        prompt_version="v1",
        system_instructions="",
        output_schema_text="",
        required_evidence=(
            EvidenceSpan(
                evidence_id="required",
                source_family="ado",
                text=text,
                required=True,
                origin=ContentOrigin.SYSTEM,
                trust_level="high",
                verification_state="verified",
                injection_screen="pass",
            ),
        ),
        optional_evidence=(),
        max_input_tokens=max_input_tokens,
        reserved_output_tokens=0,
    )


def _compile_short_by(
    tmp_path: Path, text: str, shortfall: int
) -> str | None:
    compiler = DeterministicContextCompiler(
        token_estimator=_CharEstimator(), programs_root=tmp_path / "programs"
    )
    full = compiler.compile(
        _request(text, 100_000), validation_context=_context()
    ).prompt_text
    try:
        return compiler.compile(
            _request(text, len(full) - shortfall),
            validation_context=_context(),
        ).prompt_text
    except ContextRequiredOverflow:
        return None
    except ContextCompileRejected as error:
        pytest.fail(f"overflow did not return the typed terminal error: {error}")


@pytest.mark.parametrize("shortfall", [1, 8, 24])
@pytest.mark.parametrize(
    ("text", "required_fragments"),
    [
        (
            "Risk A. Owner is Bob. Risk B. Owner is Bob.",
            ("Risk A.", "Risk B.", "Owner is Bob."),
        ),
        (
            "Alpha Due is Friday. Beta Due is Friday.",
            ("Alpha Due is Friday.", "Beta Due is Friday."),
        ),
        (
            "Alpha Impact is high. Beta Impact is high.",
            ("Alpha Impact is high.", "Beta Impact is high."),
        ),
        (
            "Risk A is ready. Risk B is ready.",
            ("Risk A is ready.", "Risk B is ready."),
        ),
        (
            "Risk A: blocked. Risk B: blocked.",
            ("Risk A: blocked.", "Risk B: blocked."),
        ),
        (
            "Risk A: version 1.2.3. Risk B: version 1.2.3.",
            ("Risk A: version 1.2.3.", "Risk B: version 1.2.3."),
        ),
        (
            "Risk A: score 0.95. Risk B: score 0.95.",
            ("Risk A: score 0.95.", "Risk B: score 0.95."),
        ),
    ],
)
def test_generic_repeated_values_keep_distinct_associations(
    tmp_path: Path,
    shortfall: int,
    text: str,
    required_fragments: tuple[str, ...],
) -> None:
    prompt = _compile_short_by(tmp_path, text, shortfall)

    if prompt is None:
        return
    for fragment in required_fragments:
        assert prompt.count(fragment) >= (
            1
            if "Owner is Bob." not in fragment
            else 2
        )


@pytest.mark.parametrize("shortfall", [1, 8])
def test_explicit_duplicate_association_may_dedupe_safely(
    tmp_path: Path, shortfall: int
) -> None:
    text = "Owner: Alice. Owner: Alice."
    prompt = _compile_short_by(tmp_path, text, shortfall)

    if prompt is None:
        return
    assert prompt.count("Owner: Alice.") >= 1


def test_generic_unfittable_associations_raise_typed_overflow(
    tmp_path: Path,
) -> None:
    text = (
        "Risk A. Owner is Bob. Risk B. Owner is Bob. "
        "Alpha Due is Friday. Beta Due is Friday."
    )
    compiler = DeterministicContextCompiler(
        token_estimator=_CharEstimator(), programs_root=tmp_path / "programs"
    )

    with pytest.raises(ContextRequiredOverflow):
        compiler.compile(_request(text, 1), validation_context=_context())


def test_exact_filler_tail_drops_without_rewriting_other_units(
    tmp_path: Path,
) -> None:
    exact_filler = "background narrative context without specific metrics"
    text = f"Risk A: active. Risk B: active. {exact_filler}"
    prompt = _compile_short_by(tmp_path, text, len(exact_filler))

    if prompt is None:
        return
    assert "Risk A: active." in prompt
    assert "Risk B: active." in prompt
    assert exact_filler not in prompt
