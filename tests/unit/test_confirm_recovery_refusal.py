from pathlib import Path
from types import SimpleNamespace

import pytest

from src.commands.confirm_stages import recovery
from src.core.exceptions import ConfirmError

VERSION = "sha256:" + "a" * 64


@pytest.mark.parametrize("state", ["missing-path", "bad-manifest", "mismatched-record", "mismatched-program"])
def test_resume_refuses_incomplete_or_mismatched_committed_record(tmp_path: Path, monkeypatch, state: str) -> None:
    edition = tmp_path / "synthetic"
    staging = edition / "staging"
    staging.mkdir(parents=True)
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}", encoding="utf-8")
    snapshot = tmp_path / "snapshot.json"
    snapshot.write_text("{}", encoding="utf-8")
    row = SimpleNamespace(issue_number=7, kind="confirmed", snapshot_path=str(snapshot), manifest_path=str(manifest),
                          html_path="html", md_path="md")
    if state == "missing-path":
        row.md_path = None
    monkeypatch.setattr(recovery, "get_archive_root", lambda *args, **kwargs: edition)
    monkeypatch.setattr(recovery, "recover_staging", lambda *args, **kwargs: 7)
    monkeypatch.setattr(recovery, "read_archive_index", lambda *args, **kwargs: SimpleNamespace(issues=[row]))
    monkeypatch.setattr(recovery, "read_snapshot", lambda *args, **kwargs: object())
    monkeypatch.setattr(recovery, "resolve_edition", lambda *args, **kwargs: None)
    if state != "bad-manifest":
        def restore(value, model):
            if model is recovery.RunManifest:
                return SimpleNamespace(issue_number=7, metadata={"confirmation_version": VERSION})
            return SimpleNamespace(schema_version=1, report=SimpleNamespace(issue_number=8 if state == "mismatched-record" else 7),
                                   program_id="other" if state == "mismatched-program" else None)
        monkeypatch.setattr(recovery, "_restore", restore)
    (staging / recovery.FOLLOWTHROUGH_RECORD).write_text("{}", encoding="utf-8")
    expected = {"missing-path": "missing an archive path", "bad-manifest": "Cannot read",
                "mismatched-record": "does not match", "mismatched-program": "original program"}[state]
    with pytest.raises(ConfirmError, match=expected):
        recovery.resume_confirmation("synthetic", 7, VERSION, programs_root=tmp_path, reports_root=tmp_path, archive_root=tmp_path)
