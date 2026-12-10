from dataclasses import dataclass
from types import SimpleNamespace

from src.core.truth_levels import TruthLevel
from src.core.truth_model import (
    exec_summary_confirmed_facts,
    exec_summary_confirmed_work_item_ids,
    exec_summary_corpus_filter,
)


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


def test_exec_summary_confirmed_facts_collects_confirmed_reality_and_item_ids() -> None:
    confirmed = SimpleNamespace(
        truth_level=TruthLevel.HUMAN_CONFIRMED,
        record=SimpleNamespace(linked_work_item_ids=(101, 102)),
    )
    locked = SimpleNamespace(
        truth_level=TruthLevel.GOVERNANCE_LOCKED,
        record=SimpleNamespace(entity_refs=("ado:103", "WI:104", "workitem:105")),
    )
    reality = SimpleNamespace(
        risks=lambda: (confirmed, SimpleNamespace(truth_level=TruthLevel.CORROBORATED)),
        decisions=lambda: (locked,),
        assumptions=lambda: (),
        milestones=lambda: (),
        dependencies=lambda: (),
    )

    facts = exec_summary_confirmed_facts(reality)

    assert facts == (confirmed, locked)
    assert exec_summary_confirmed_work_item_ids(facts) == frozenset({101, 102, 103, 104, 105})


def test_exec_summary_confirmed_facts_returns_empty_without_reality() -> None:
    assert exec_summary_confirmed_facts(None) == ()
    assert exec_summary_confirmed_work_item_ids(()) == frozenset()


def test_exec_summary_corpus_filter_reads_truth_level_from_dict_and_nested_facts() -> None:
    corpus = (
        {"text": "dict-confirmed", "truth_level": "human_confirmed"},
        SimpleNamespace(text="nested-locked", truth_level={"truth_level": "governance_locked"}),
        {"text": "unknown-level", "truth_level": "not_a_level"},
        {"text": "raw", "truth_level": "raw_observed"},
    )

    filtered = exec_summary_corpus_filter(corpus)

    assert [fact["text"] if isinstance(fact, dict) else fact.text for fact in filtered] == [
        "dict-confirmed",
        "nested-locked",
    ]


def test_exec_summary_confirmed_work_item_ids_reads_dict_records_and_skips_non_integers() -> None:
    corpus = (
        {"linked_work_item_ids": [201, "202", "not-an-id"]},
        {"work_item_ids": (203,), "entity_refs": ["ado:204"]},
    )

    assert exec_summary_confirmed_work_item_ids(corpus) == frozenset({201, 202, 203, 204})
