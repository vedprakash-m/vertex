from dataclasses import dataclass

from src.core.truth_levels import TruthLevel
from src.core.truth_model import exec_summary_corpus_filter


@dataclass(frozen=True, slots=True)
class _Assessment:
    text: str
    truth_level: TruthLevel


def test_exec_summary_corpus_filter_keeps_confirmed_and_locked_facts() -> None:
    corpus = (
        _Assessment("raw", TruthLevel.RAW_OBSERVED),
        _Assessment("validated", TruthLevel.SOURCE_VALIDATED),
        _Assessment("corroborated", TruthLevel.CORROBORATED),
        _Assessment("confirmed", TruthLevel.HUMAN_CONFIRMED),
        _Assessment("locked", TruthLevel.GOVERNANCE_LOCKED),
    )

    filtered = exec_summary_corpus_filter(corpus)

    assert tuple(fact.text for fact in filtered) == ("confirmed", "locked")


def test_exec_summary_corpus_filter_returns_exact_fallback_for_empty_corpus() -> None:
    corpus = (
        _Assessment("raw", TruthLevel.RAW_OBSERVED),
        _Assessment("validated", TruthLevel.SOURCE_VALIDATED),
    )

    filtered = exec_summary_corpus_filter(corpus)

    assert not filtered
    assert exec_summary_corpus_filter(corpus, fallback=True) == "No confirmed facts available for this summary period."
