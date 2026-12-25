from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from src.core.incident_journal_store import append_incident_entry, get_incident_journal_path, read_incident_entries
from src.core.models import Confidence
from src.core.models_v2 import IncidentEntry


def _entry(program: str, signal: str) -> IncidentEntry:
    now = datetime(2026, 5, 10, 8, tzinfo=timezone.utc)
    return IncidentEntry(
        program_id=program, incident_id="123", signal_id=signal, observed_at=now,
        recorded_at=now, belief_change_summary="Synthetic incident", workstream_id=None,
        confidence=Confidence.HIGH,
    )


def test_rerun_deduplicates_only_same_program_and_signal(tmp_path: Path) -> None:
    root = tmp_path / "programs"
    first = _entry("acme", "signal-one")
    second = _entry("acme", "signal-two")
    other = _entry("other", "signal-one")
    append_incident_entry(first, programs_root=root)
    append_incident_entry(replace(first, belief_change_summary="Replayed observation"), programs_root=root)
    append_incident_entry(second, programs_root=root)
    append_incident_entry(other, programs_root=root)
    assert read_incident_entries("acme", programs_root=root) == (first, second)
    assert read_incident_entries("other", programs_root=root) == (other,)


def test_invalid_json_is_skipped_on_append_and_read_and_unterminated_row_is_separated(tmp_path: Path) -> None:
    root = tmp_path / "programs"
    first = _entry("acme", "signal-one")
    second = _entry("acme", "signal-two")
    path = append_incident_entry(first, programs_root=root)
    assert path == get_incident_journal_path("acme", programs_root=root)
    content = path.read_text(encoding="utf-8").rstrip("\r\n")
    path.write_text("not json\n" + content, encoding="utf-8")
    append_incident_entry(second, programs_root=root)
    assert read_incident_entries("acme", programs_root=root) == (first, second)
    assert sum(line.startswith("{") for line in path.read_text(encoding="utf-8").splitlines()) == 2
