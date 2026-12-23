from pathlib import Path

from src.core.quality_gates import GateEvaluation, QualityGateReport
from src.core.triage import build_readiness_assessment


def test_preview_readiness_golden() -> None:
    def summary(results: tuple[GateEvaluation, ...]) -> str:
        return build_readiness_assessment(
            quality_gate_report=QualityGateReport(results=results),
            unreviewed_signal_count=0, missing_narrative_count=0, total_narrative_count=0,
            missing_override_count=0, total_override_count=0, coverage_gap_count=0,
        ).summary

    rendered = "\n".join((
        summary(()),
        summary((GateEvaluation("QG-8", True, "Passed", 3),)),
        summary((GateEvaluation("QG-8", False, "Blocked", 3),)),
    ))
    assert rendered == (Path(__file__).parent / "triage_readiness.txt").read_text(encoding="utf-8").rstrip("\n")
