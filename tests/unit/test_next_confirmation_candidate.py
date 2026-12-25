from types import SimpleNamespace

from src.commands.confirm_stages.confirmation_candidate import render_ready_result


def test_ready_output_shows_warnings_and_distinguishes_overdue_from_fresh(capsys) -> None:
    candidate = {
        "display_name": "Synthetic", "warnings": ["Risk register presentation is stale."],
        "blockers": [{"gate": "QG-9", "items": [{"id": 1}]},
                     {"gate": "QG-1", "items": [{"id": 1}, {"id": 2}]}],
        "exceptions": [], "passed": False,
    }
    render_ready_result(SimpleNamespace(candidate=candidate, issue_number=3), edition="acme_weekly")
    output = capsys.readouterr().out
    assert "Risk register presentation is stale." in output
    assert "1 item has a target date in the past" in output
    assert "1 item needs a current check" in output
    assert "A new preview is needed" in output
