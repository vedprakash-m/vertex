from __future__ import annotations

import io
import json
from pathlib import Path
import sys

import scripts.compare_magazine_fidelity as fidelity


def test_comparison_splits_expected_and_unexpected_differences(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        fidelity,
        "compare_projection",
        lambda _expected, _observed: type(
            "Result",
            (),
            {
                "differences": (
                    "title: expected 'New', observed 'Draft'",
                    "summary: expected 'New', observed 'Other'",
                )
            },
        )(),
    )

    comparison = fidelity._comparison(
        "active-baseline",
        object(),
        object(),
    )

    assert comparison.expected_differences == (
        "title: expected 'New', observed 'Draft'",
    )
    assert comparison.unexpected_differences == (
        "summary: expected 'New', observed 'Other'",
    )


class _Cp1252Stream(io.TextIOBase):
    encoding = "cp1252"

    def __init__(self) -> None:
        self.output = bytearray()

    def write(self, value: str) -> int:
        self.output.extend(value.encode("cp1252"))
        return len(value)


def test_main_reports_nonzero_match_under_cp1252_console(
    tmp_path: Path,
    monkeypatch,
) -> None:
    report = fidelity.FidelityReport(
        "digest",
        (
            fidelity.FidelityComparison(
                "active-baseline",
                (),
                ("text: expected 'ok', observed '✓'",),
            ),
        ),
    )
    monkeypatch.setattr(fidelity, "compare_fidelity", lambda **_: report)
    stream = _Cp1252Stream()
    monkeypatch.setattr(sys, "stdout", stream)
    output = tmp_path / "report.json"

    result = fidelity.main(
        [
            "--program-root",
            str(tmp_path),
            "--edition",
            "acme_wins",
            "--issue",
            "1",
            "--oracle",
            str(tmp_path / "oracle.json"),
            "--baseline",
            str(tmp_path / "baseline.json"),
            "--output",
            str(output),
        ]
    )

    assert result == 1
    console = json.loads(bytes(stream.output).decode("cp1252"))
    assert console["matches"] is False
    assert console["comparisons"][0]["unexpected_differences"] == [
        "text: expected 'ok', observed '✓'"
    ]
    assert "✓" in output.read_text(encoding="utf-8")
