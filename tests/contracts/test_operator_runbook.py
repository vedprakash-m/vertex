from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
RUNBOOK = REPO_ROOT / "governance" / "runbooks" / "operator-weekly-runbook.md"


def test_tracked_operator_runbook_is_name_free_and_complete() -> None:
    assert RUNBOOK.exists()
    text = RUNBOOK.read_text(encoding="utf-8").lower()

    for heading in ("weekly cycle", "backup and restore", "incident"):
        assert heading in text

    forbidden_fragments = (
        ("ai", "eng"),
        ("xp", "f"),
        ("arm", "ada"),
    )
    for fragments in forbidden_fragments:
        assert "".join(fragments) not in text
