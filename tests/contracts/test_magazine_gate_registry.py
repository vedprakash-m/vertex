from src.core.magazine.gates import GATE_EVALUATORS


def test_magazine_gate_registry_has_one_evaluator_per_gate() -> None:
    assert tuple(evaluator.__name__ for evaluator in GATE_EVALUATORS) == (
        "evaluate_mg1",
        "evaluate_mg2",
        "evaluate_mg3",
        "evaluate_mg4",
        "evaluate_mg5",
        "evaluate_mg6",
    )
    assert all(callable(evaluator) for evaluator in GATE_EVALUATORS)
