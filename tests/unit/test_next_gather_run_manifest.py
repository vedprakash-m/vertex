from datetime import datetime, timezone
from pathlib import Path

from src.core.gather_run_manifest import (
    GatherRunManifest, GatherRunStatus, RequiredScopeStatus, get_failed_run_dir, read_manifest,
    record_failed_gather_run,
)


def _manifest() -> GatherRunManifest:
    now = datetime(2026, 1, 15, 12, tzinfo=timezone.utc)
    return GatherRunManifest(
        run_id="gather-01ABCXYZ", status=GatherRunStatus.RUNNING, program_id="acme",
        actor_identity_type="interactive", lease_owner="casey", lease_fencing_token=1,
        started_at=now, scope_as_of=now, required_scope_status=RequiredScopeStatus.FULL,
    )


def test_failed_writer_falls_back_to_failed_manifest_and_keeps_original_error(tmp_path: Path) -> None:
    manifest = _manifest()
    original = RuntimeError("synthetic gather failure")

    def fail_writer(*args, **kwargs):
        raise OSError("synthetic writer failure")

    record_failed_gather_run(manifest, original, "signals", finished_at=manifest.started_at,
                             programs_root=tmp_path, fail_writer=fail_writer)
    failed = read_manifest(get_failed_run_dir("acme", manifest.run_id, programs_root=tmp_path))
    assert failed.status is GatherRunStatus.FAILED
    assert failed.failure_step == "signals"
    assert failed.finished_at == manifest.started_at
    assert failed.manifest_hash
    assert "synthetic writer failure" in original.__notes__[0]


def test_failed_writer_and_failed_fallback_keep_both_errors(tmp_path: Path) -> None:
    manifest = _manifest()
    original = RuntimeError("synthetic gather failure")
    blocked = get_failed_run_dir("acme", manifest.run_id, programs_root=tmp_path).parent
    blocked.parent.mkdir(parents=True)
    blocked.write_text("not a directory", encoding="utf-8")

    def fail_writer(*args, **kwargs):
        raise OSError("synthetic writer failure")

    record_failed_gather_run(manifest, original, "signals", finished_at=manifest.started_at,
                             programs_root=tmp_path, fail_writer=fail_writer)
    assert any("synthetic writer failure" in note for note in original.__notes__)
    assert any("Gather failure fallback failed" in note for note in original.__notes__)
