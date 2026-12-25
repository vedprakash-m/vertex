import json
from pathlib import Path

import pytest

from src.commands import gather
from src.commands.gather_pipeline.lifecycle_policy import GatherRuntimePolicy
from src.commands.gather_pipeline.models import GatherArtifacts
from src.core.exceptions import ConfigError
from src.core.gather_unfinished import gather_mark_path, require_finished_gather
from tests.support.gather_config_fixture import seed_gather_program


def _artifacts(program_id: str) -> GatherArtifacts:
    return GatherArtifacts(program_id=program_id, scanned_items=0, discovered_signals=0, new_signals=0,
                           pending_review=0, trajectory_updates=0, auto_reviews_written=0, ado_calls=0)


def test_shadow_deferred_verification_and_trace_run_before_clear(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seed_gather_program(tmp_path)
    monkeypatch.setattr(gather, "load_gather_runtime_policy", lambda *a, **k: GatherRuntimePolicy(run_manifest_mode="shadow"))
    seen = []

    def implementation(program_id, **kwargs):
        def acknowledge():
            seen.append(json.loads(gather_mark_path(program_id, tmp_path).read_text())["step"])
        kwargs["deferred_ado_verifications"].append(acknowledge)
        return _artifacts(program_id)

    def trace(artifacts):
        seen.append(json.loads(gather_mark_path(artifacts.program_id, tmp_path).read_text())["step"])

    monkeypatch.setattr(gather, "_gather_program_impl", implementation)
    result = gather.gather_program("acme", programs_root=tmp_path, finish_trace=trace)
    assert result.program_id == "acme"
    assert seen == ["ado_verification", "verbose_trace"]
    assert require_finished_gather("acme", tmp_path).state == "complete"


def test_shadow_failed_deferred_verification_keeps_marker_after_commit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seed_gather_program(tmp_path)
    monkeypatch.setattr(gather, "load_gather_runtime_policy", lambda *a, **k: GatherRuntimePolicy(run_manifest_mode="shadow"))

    def implementation(program_id, **kwargs):
        def acknowledge():
            raise RuntimeError("synthetic verification failure")
        kwargs["deferred_ado_verifications"].append(acknowledge)
        return _artifacts(program_id)

    monkeypatch.setattr(gather, "_gather_program_impl", implementation)
    with pytest.raises(RuntimeError, match="synthetic verification failure"):
        gather.gather_program("acme", programs_root=tmp_path)
    with pytest.raises(ConfigError, match="ado_verification"):
        require_finished_gather("acme", tmp_path)


def test_facts_only_lease_conflict_explains_owner_and_expiry(tmp_path: Path) -> None:
    from datetime import datetime, timezone
    from src.core.gather_run_manifest import GATHER_MUTATION_DOMAIN
    from src.core.workspace_lease import acquire_lease, release_lease

    seed_gather_program(tmp_path)
    lease = acquire_lease("acme", "casey", mutation_domain=GATHER_MUTATION_DOMAIN, programs_root=tmp_path)
    try:
        with pytest.raises(gather.GatherLeaseConflict, match="casey.*Wait for it"):
            gather._run_facts_only("acme", tmp_path, datetime(2026, 1, 1, tzinfo=timezone.utc))
    finally:
        release_lease(lease, programs_root=tmp_path)
