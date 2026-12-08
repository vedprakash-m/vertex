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
    tokenizer_id = "r4-f1c-f1d-char"

    def estimate(self, text: str) -> int:
        return len(text)


def _span(text: str) -> EvidenceSpan:
    return EvidenceSpan(
        evidence_id="required",
        source_family="ado",
        text=text,
        required=True,
        origin=ContentOrigin.SYSTEM,
        trust_level="high",
        verification_state="verified",
        injection_screen="pass",
    )


def _context() -> ValidationContext:
    return ValidationContext(
        program_id="acme",
        run_id="run-f1c-f1d",
        execution_mode="observe",
        classification="internal",
    )


def _request(text: str, max_input_tokens: int) -> ContextCompileRequest:
    return ContextCompileRequest(
        program_id="acme",
        edition_id=None,
        feature="f1c_f1d",
        prompt_version="v1",
        system_instructions="",
        output_schema_text="",
        required_evidence=(_span(text),),
        optional_evidence=(),
        max_input_tokens=max_input_tokens,
        reserved_output_tokens=0,
    )


def _compile_under_shortfall(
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
def test_f1c_repeated_value_keeps_each_label_value_association(
    tmp_path: Path, shortfall: int
) -> None:
    text = "Risk A. Status is red now. Risk B. Status is red now."
    prompt = _compile_under_shortfall(tmp_path, text, shortfall)

    if prompt is None:
        return
    assert prompt.count("Risk A.") == 1
    assert prompt.count("Risk B.") == 1
    assert prompt.count("Status is red now.") == 2


@pytest.mark.parametrize("shortfall", [1, 8, 24])
def test_f1c_repeated_paragraph_value_keeps_each_label(
    tmp_path: Path, shortfall: int
) -> None:
    text = "Risk A\n\nStatus is red now.\n\nRisk B\n\nStatus is red now."
    prompt = _compile_under_shortfall(tmp_path, text, shortfall)

    if prompt is None:
        return
    assert prompt.count("Risk A") == 1
    assert prompt.count("Risk B") == 1
    assert prompt.count("Status is red now.") == 2


@pytest.mark.parametrize(
    "text",
    [
        "The customer background check is complete.",
        "Background: Alice Smith approved.",
        "Filler: Owner Alice Smith remains accountable.",
    ],
)
@pytest.mark.parametrize("shortfall", [1, 8])
def test_f1d_background_and_filler_words_are_not_drop_triggers(
    tmp_path: Path, text: str, shortfall: int
) -> None:
    prompt = _compile_under_shortfall(tmp_path, text, shortfall)

    if prompt is None:
        return
    assert text in prompt


def test_f1d_only_explicit_exact_filler_marker_is_removed(tmp_path: Path) -> None:
    kept = "Ship 2026-06-30."
    explicit_filler = "[FILLER]background narrative context without specific metrics[/FILLER]"
    text = f"{kept} {explicit_filler}"
    prompt = _compile_under_shortfall(tmp_path, text, len(explicit_filler))

    if prompt is None:
        return
    assert kept in prompt
    assert explicit_filler not in prompt


def test_f1c_f1d_unfittable_values_raise_typed_overflow(tmp_path: Path) -> None:
    text = (
        "Risk A. Status is red now. Risk B. Status is red now. "
        "Background: Alice Smith approved."
    )
    compiler = DeterministicContextCompiler(
        token_estimator=_CharEstimator(), programs_root=tmp_path / "programs"
    )

    with pytest.raises(ContextRequiredOverflow):
        compiler.compile(_request(text, 1), validation_context=_context())
