from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner
import yaml

from src.commands import enrich as enrich_mod
from src.core.evidence_models import SourceRef, WorkstreamEvidence
from src.core.journal import read_signals
from src.core.models import RiskLevel
from tests.support.report_test_setup import disable_kusto_in_report_copy, stage_v2_report_workspace
from tests.support.synthetic_report_source import EDITION_NAME, build_synthetic_report_source


def _snapshot_hashes(root: Path) -> dict[str, str]:
    if not root.exists():
        return {}
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _setup_enrich_workspace(tmp_path: Path) -> tuple[Path, Path, Path]:
    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    editions_root = programs_root / "acme" / "editions"

    program_path = programs_root / "acme" / "program.yaml"
    program_doc = yaml.safe_load(program_path.read_text(encoding="utf-8"))
    program_doc["ai"] = {
        "enabled": True,
        "blurb_deployment": "fake-blurb",
        "exec_summary_deployment": "fake-exec",
        "temperature": 0.2,
        "budget_usd_per_run": 1.0,
    }
    program_path.write_text(yaml.safe_dump(program_doc, sort_keys=False), encoding="utf-8")
    (programs_root / "acme" / "milestones.yaml").write_text("schema_version: '1.0'\nmilestones: []\n", encoding="utf-8")

    (programs_root / "acme" / "workstream_registry.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "1.0",
                "workstreams": [
                    {
                        "id": "deployment_readiness",
                        "name": "Deployment Readiness",
                        "lifecycle_state": "active",
                        "signal_sources": {
                            "teams_meeting_series": [{"display_name": "Weekly Readiness Sync"}],
                        },
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return workspace, programs_root, editions_root


def test_enrich_uses_run_scoped_identity_instead_of_legacy_lane_date(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, programs_root, editions_root = _setup_enrich_workspace(tmp_path)
    monkeypatch.setattr(enrich_mod, "_PROGRAMS_ROOT", programs_root)
    monkeypatch.setattr(enrich_mod, "_EDITIONS_ROOT", editions_root)
    monkeypatch.setenv("VERTEX_DB_PATH", str(workspace / "vertex-db"))

    captured_source_ids: list[str] = []

    class _FakeBridge:
        def __init__(self, **_kwargs: object) -> None:
            pass

        def probe(self) -> SimpleNamespace:
            return SimpleNamespace(available=True, has_workiq=True)

        def ask_workiq(self, _prompt: str, **_kwargs: object) -> str:
            return "Weekly sync update: readiness milestone is on track."

    class _FakeExtractor:
        def __init__(self, **_kwargs: object) -> None:
            pass

        def extract(self, ctx: object) -> WorkstreamEvidence:
            for item in getattr(ctx, "enrichments", ()):
                captured_source_ids.append(item.source_id)
            return WorkstreamEvidence(
                lane_id="deployment_readiness",
                synthesized_at=datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc),
                risk_level=RiskLevel.LOW,
                etas=(),
                blocking_items=(),
                owners=("owner1",),
                source_refs=(
                    SourceRef(
                        source_type="workiq_email",
                        description="Weekly Readiness Sync",
                        source_date=date(2026, 6, 1),
                        author="owner1@example.test",
                        canonical_id=captured_source_ids[-1] if captured_source_ids else None,
                    ),
                ),
                raw_excerpts=("readiness milestone is on track",),
                confidence=0.85,
                narrative_summary="Weekly sync update: readiness milestone is on track.",
            )

    from src.commands.gather_pipeline import evidence_extraction_stage

    monkeypatch.setattr("src.m365.agency_bridge.AgencyBridge", _FakeBridge)
    monkeypatch.setattr("src.ai.content_extractor.ContentExtractionAgent", _FakeExtractor)
    monkeypatch.setattr(evidence_extraction_stage, "ContentExtractionAgent", _FakeExtractor)

    import typer
    cli_app = typer.Typer()
    cli_app.command()(enrich_mod.enrich_command)
    result = CliRunner().invoke(
        cli_app,
        ["--edition", EDITION_NAME, "--lane", "deployment_readiness", "--no-batch", "--format", "json"],
    )
    assert result.exit_code == 0, result.output + repr(result.exception)
    assert captured_source_ids, "Expected ContentExtractionAgent.extract to receive an enrichment"
    assert not captured_source_ids[0].startswith("enrich:deployment_readiness:"), (
        f"Legacy enrich:<lane>:<date> source_id must not be used: {captured_source_ids[0]!r}"
    )

    signals = read_signals("acme", programs_root=programs_root)
    assert signals, "Expected enrich run to append a pending journal signal"
    assert not (signals[-1].raw_ref or "").startswith("enrich:deployment_readiness:"), (
        f"Legacy enrich:<lane>:<date> raw_ref must not be used: {signals[-1].raw_ref!r}"
    )


def test_enrich_dry_run_writes_no_cost_guard_breaker_or_state_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, programs_root, editions_root = _setup_enrich_workspace(tmp_path)
    monkeypatch.setattr(enrich_mod, "_PROGRAMS_ROOT", programs_root)
    monkeypatch.setattr(enrich_mod, "_EDITIONS_ROOT", editions_root)
    monkeypatch.setenv("VERTEX_DB_PATH", str(workspace / "vertex-db"))

    class _FakeBridge:
        def __init__(self, *, workiq_breaker=None, **_kwargs: object) -> None:
            self._breaker = workiq_breaker

        def probe(self) -> SimpleNamespace:
            return SimpleNamespace(available=True, has_workiq=True)

        def ask_workiq(self, _prompt: str, **_kwargs: object) -> str:
            if self._breaker is not None:
                self._breaker.record_success()
            return "Weekly sync update: dry-run preview."

    class _FakeExtractor:
        def __init__(self, **_kwargs: object) -> None:
            pass

        def extract(self, _ctx: object) -> WorkstreamEvidence:
            return WorkstreamEvidence(
                lane_id="deployment_readiness",
                synthesized_at=datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc),
                risk_level=RiskLevel.LOW,
                etas=(),
                blocking_items=(),
                owners=("owner1",),
                source_refs=(
                    SourceRef(
                        source_type="workiq_email",
                        description="Weekly Readiness Sync",
                        source_date=date(2026, 6, 1),
                        author="owner1@example.test",
                    ),
                ),
                raw_excerpts=("dry-run preview",),
                confidence=0.85,
                narrative_summary="Weekly sync update: dry-run preview.",
            )

    from src.commands.gather_pipeline import evidence_extraction_stage

    monkeypatch.setattr("src.m365.agency_bridge.AgencyBridge", _FakeBridge)
    monkeypatch.setattr("src.ai.content_extractor.ContentExtractionAgent", _FakeExtractor)
    monkeypatch.setattr(evidence_extraction_stage, "ContentExtractionAgent", _FakeExtractor)

    before = _snapshot_hashes(workspace)

    import typer
    cli_app = typer.Typer()
    cli_app.command()(enrich_mod.enrich_command)
    result = CliRunner().invoke(
        cli_app,
        ["--edition", EDITION_NAME, "--lane", "deployment_readiness", "--no-batch", "--dry-run", "--format", "json"],
    )
    assert result.exit_code == 0, result.output + repr(result.exception)

    after = _snapshot_hashes(workspace)
    changed = {
        path for path in (before.keys() | after.keys()) if before.get(path) != after.get(path)
    }
    assert changed == set(), f"enrich --dry-run wrote durable state: {sorted(changed)}"
