from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

from src.commands.doctor_checks.privacy_checks import run_privacy_doctor
from src.commands.gather import _signals_from_workiq_payload
from src.core.journal import append_signal


def _write_edition(workspace: Path) -> None:
    program_dir = workspace / "programs" / "synthetic"
    edition_dir = program_dir / "editions"
    edition_dir.mkdir(parents=True)
    (edition_dir / "synthetic_weekly.yaml").write_text(
        "id: synthetic_weekly\n"
        "program_id: synthetic\n"
        "name: Synthetic Weekly\n"
        "type: newsletter\n"
        "altitude: program\n"
        "cadence: weekly\n",
        encoding="utf-8",
    )
    (program_dir / "program.yaml").write_text("id: synthetic\nname: Synthetic\n", encoding="utf-8")
    (program_dir / "workstreams.yaml").write_text("workstreams: []\n", encoding="utf-8")
    (program_dir / "scorecards.yaml").write_text("scorecards: []\n", encoding="utf-8")


def test_doctor_privacy_scans_active_and_archived_journals_without_echoing_secrets(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    programs_root = workspace / "programs"
    _write_edition(workspace)
    active = programs_root / "synthetic" / "journal" / "2026-W49.jsonl"
    archived = programs_root / "synthetic" / "journal_archive" / "2025-W01.jsonl"
    active.parent.mkdir(parents=True)
    archived.parent.mkdir(parents=True)
    pat = "ADO_PAT=abcdefgh123456"
    bearer = "Authorization: Bearer abcdefghijklmnopqrstuvwxyz"
    active.write_text(json.dumps({"text": pat}) + "\n", encoding="utf-8")
    archived.write_text(json.dumps({"text": bearer}) + "\n", encoding="utf-8")

    report = run_privacy_doctor(
        edition_name="synthetic_weekly",
        editions_root=workspace / "editions",
        programs_root=programs_root,
    )

    check = report.checks[0]
    assert check.label == "Privacy Scan"
    assert check.status == "fail"
    assert "ADO_PAT assignment" in check.detail
    assert "Bearer token" in check.detail
    assert pat not in check.detail
    assert bearer not in check.detail


def test_gather_journal_signals_are_scrubbed_and_schema_bounded(tmp_path: Path) -> None:
    as_of = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
    email = "private.person@example.com"
    phone = "(206) 555-0101"
    bearer = "Bearer abcdefghijklmnopqrstuvwxyz"
    raw_preview = f"{'Synthetic body detail ' * 40}{email} {phone} {bearer}"
    signals = _signals_from_workiq_payload(
        payload={
            "emails": [
                {
                    "id": "native-message-1",
                    "receivedDateTime": as_of.isoformat(),
                    "subject": f"Private update for {email}",
                    "bodyPreview": raw_preview,
                }
            ]
        },
        query_name="email",
        question="",
        program_id="synthetic",
        as_of=as_of,
        items_by_id={},
        workstreams=(),
    )

    assert len(signals) == 1
    journal_path = append_signal(signals[0], programs_root=tmp_path / "programs", partition_at=as_of)
    record = json.loads(journal_path.read_text(encoding="utf-8").splitlines()[0])
    assert len(record["text"]) <= 500
    assert email not in record["text"]
    assert phone not in record["text"]
    assert bearer not in record["text"]
