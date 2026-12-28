from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
import pytest

from typer.testing import CliRunner

import cli
from src.commands.reconcile import generate_reconcile_report, render_reconcile_report
from src.core.analytics_store import load_contradiction_state
from src.core.analytics_store import replace_contradiction_state
from src.core.claim_tracker import append_claim_entry
from src.core.journal import append_review_decision, append_signal
from src.core.models import Confidence, RiskLevel, WorkItem
from src.core.models_v2 import ADOConfig, ClaimEntry, ForecastCalibrationModifier, Program, Signal, SignalReviewDecision, Workstream, WorkstreamSignalSources


runner = CliRunner()


def test_generate_reconcile_report_refreshes_and_persists_cache(tmp_path: Path) -> None:
    programs_root = tmp_path / "programs"
    _seed_reconcile_inputs(programs_root)

    artifacts = generate_reconcile_report(
        "demo",
        refresh=True,
        dry_run=False,
        programs_root=programs_root,
        as_of=datetime(2026, 5, 21, 9, 0, tzinfo=timezone.utc),
        program_loader=lambda program_id, root: (_build_program(program_id), _build_workstreams()),
        item_loader=lambda program, workstreams, as_of: (_build_items(), 0),
        calibration_loader=lambda program_id, root: ForecastCalibrationModifier(
            workstream_modifiers={"deployment": 0.18},
            dri_modifiers={"rowan": 0.16},
            confidence=Confidence.HIGH,
        ),
    )

    assert artifacts.cached is False
    assert len(artifacts.packets) == 1
    cached = load_contradiction_state("demo", programs_root=programs_root)
    assert len(cached) == 1
    assert cached[0].recommended_resolution is not None


def test_generate_reconcile_report_wires_dependency_loader_into_contradiction_packets(tmp_path: Path) -> None:
    """ADF-W2.10 P6: `generate_reconcile_report`'s `dependency_loader` DI
    parameter must actually flow into `build_contradiction_packets` so a
    dependency-status claim can surface a second contradiction alongside
    the existing target-date one."""
    from src.core.models_v2 import Dependency, DependencyStatus, DependencyType

    programs_root = tmp_path / "programs"
    _seed_reconcile_inputs(programs_root)
    append_claim_entry(
        ClaimEntry(
            id="claim-dep-1",
            program_id="demo",
            edition_id="demo_weekly",
            issue_number=77,
            workstream_id="deployment",
            text="The dependency on team Rome is now broken.",
            entity_refs=("DEP:dep-rome",),
            claim_date=date(2026, 5, 20),
            owner_alias=None,
            due_date=None,
            claimed_status_family="dependency",
            claimed_status_value="broken",
        ),
        programs_root=programs_root,
    )
    dependency = Dependency(
        id="dep-rome",
        from_program_id="demo",
        from_workstream_id=None,
        from_item_id=1001,
        from_milestone_id=None,
        to_program_id="demo",
        to_workstream_id=None,
        to_item_id=None,
        to_milestone_id=None,
        dependency_type=DependencyType.BLOCKS,
        risk_if_broken="Downstream execution slips.",
        mitigation=None,
        status=DependencyStatus.ACTIVE,
        owner_alias=None,
    )

    artifacts = generate_reconcile_report(
        "demo",
        refresh=True,
        dry_run=True,
        programs_root=programs_root,
        as_of=datetime(2026, 5, 21, 9, 0, tzinfo=timezone.utc),
        program_loader=lambda program_id, root: (_build_program(program_id), _build_workstreams()),
        item_loader=lambda program, workstreams, as_of: (_build_items(), 0),
        calibration_loader=lambda program_id, root: ForecastCalibrationModifier(
            workstream_modifiers={"deployment": 0.18},
            dri_modifiers={"rowan": 0.16},
            confidence=Confidence.HIGH,
        ),
        dependency_loader=lambda program_id, root: (dependency,),
    )

    assert len(artifacts.packets) == 1
    fields = {c.field for c in artifacts.packets[0].contradictions}
    assert "dependency_status" in fields


def test_reconcile_report_matches_golden_fixture(tmp_path: Path) -> None:
    programs_root = tmp_path / "programs"
    _seed_reconcile_inputs(programs_root)

    artifacts = generate_reconcile_report(
        "demo",
        refresh=True,
        dry_run=True,
        programs_root=programs_root,
        as_of=datetime(2026, 5, 21, 9, 0, tzinfo=timezone.utc),
        program_loader=lambda program_id, root: (_build_program(program_id), _build_workstreams()),
        item_loader=lambda program, workstreams, as_of: (_build_items(), 0),
        calibration_loader=lambda program_id, root: ForecastCalibrationModifier(
            workstream_modifiers={"deployment": 0.18},
            dri_modifiers={"rowan": 0.16},
            confidence=Confidence.HIGH,
        ),
    )

    rendered = render_reconcile_report(artifacts)
    fixture_path = Path(__file__).resolve().parents[1] / "golden" / "reconcile_output.txt"

    assert rendered == fixture_path.read_text(encoding="utf-8").rstrip("\n")


def test_reconcile_command_dry_run_renders_without_cache_write(monkeypatch, tmp_path: Path) -> None:
    programs_root = tmp_path / "programs"
    _seed_reconcile_inputs(programs_root)

    monkeypatch.setattr("src.commands.reconcile.PROGRAMS_ROOT", programs_root)
    monkeypatch.setattr("src.commands.reconcile.gather_helpers._load_program_context", lambda program_id, root: (_build_program(program_id), _build_workstreams()))
    monkeypatch.setattr("src.commands.reconcile._load_live_program_items", lambda program, workstreams, as_of, **kwargs: (_build_items(), 0))
    monkeypatch.setattr("src.commands.reconcile.gather_helpers._resolve_uil_channel_binding_for_gather", lambda *_a, **_k: object())
    monkeypatch.setattr("src.commands.reconcile.gather_helpers._ado_item_read_complete", lambda **_k: True)
    monkeypatch.setattr("src.commands.reconcile.load_forecast_calibration_modifier", lambda program_id, programs_root: ForecastCalibrationModifier(
        workstream_modifiers={"deployment": 0.18},
        dri_modifiers={"rowan": 0.16},
        confidence=Confidence.HIGH,
    ))
    monkeypatch.setattr(cli, "_stdout_supports_interactive_catchup", lambda: False)

    result = runner.invoke(cli.app, ["reconcile", "--program", "demo", "--refresh", "--dry-run"])

    assert result.exit_code == 0
    assert "Active Contradictions - demo" in result.stdout
    assert "Dry-run: skipped updating contradiction_state cache." in result.stdout
    assert load_contradiction_state("demo", programs_root=programs_root) == ()


@pytest.mark.parametrize("failure", ["discovery", "hydration", "no_reply", "cap", "category", "partial", "no_binding", "no_ado"])
def test_measure_t2_reconcile_keeps_stored_gate_and_root(monkeypatch, tmp_path: Path, failure: str) -> None:
    from types import SimpleNamespace
    from src.core.integration_types import DiscoveryQueryResult
    from src.core.models_v2 import Contradiction, ContradictionPacket, IntegrationError
    from src.core.quality_gates import evaluate_contradiction_gate
    from src.commands import reconcile
    from dataclasses import replace
    now = datetime(2026, 5, 21, tzinfo=timezone.utc)
    packet = ContradictionPacket(
        work_item_id=123, workstream_id="deployment",
        contradictions=(Contradiction(field="target_date", source_a="ado", source_b="journal",
                                      summary="stored conflict", confidence=Confidence.HIGH, evidence_refs=()),),
        confidence=Confidence.HIGH, recommended_resolution=None, generated_at=now,
    )
    replace_contradiction_state("demo", (packet,), programs_root=tmp_path)
    program = _build_program("demo")
    if failure == "no_ado":
        program = replace(program, ado=None)
    monkeypatch.setattr(reconcile.gather_helpers, "_load_program_context", lambda *_: (program, _build_workstreams()))
    monkeypatch.setattr(reconcile.gather_helpers, "_resolve_uil_channel_binding_for_gather", lambda *_a, **_k: None if failure == "no_binding" else object())
    monkeypatch.setattr(reconcile.gather_helpers, "_load_ado_items_via_uil", lambda *_a, **_k: pytest.fail("unexpected"))
    def loader(*args, **kwargs):
        assert kwargs["programs_root"] == tmp_path
        if failure == "no_reply":
            return (), (), 0
        kwargs["discovery_result_sink"].append(SimpleNamespace(query_results=(
            DiscoveryQueryResult("query", "scope", "h", now, 1, (), "m", failure == "cap",
                                 "PARTIAL" if failure == "partial" else "FULL",
                                 "timeout" if failure == "category" else None),
        )))
        if failure in {"discovery", "hydration"}:
            kwargs["integration_error_sink"].append(IntegrationError(source="ado", stage=failure, message="failed", retryable=True))
        return (), (), 0
    if failure != "no_binding":
        monkeypatch.setattr(reconcile.gather_helpers, "_load_ado_items_via_uil", loader)
    else:
        monkeypatch.setattr(reconcile.gather_helpers, "_load_ado_items_via_uil", lambda *_a, **_k: ((), (), 0))
    artifacts = generate_reconcile_report("demo", refresh=True, dry_run=False, programs_root=tmp_path, as_of=now)
    assert artifacts.packets == (packet,)
    assert "not refreshed" in render_reconcile_report(artifacts)
    assert "stored conflict" in render_reconcile_report(artifacts)
    assert "No active contradictions" not in render_reconcile_report(artifacts)
    assert not evaluate_contradiction_gate(artifacts.packets).passed
    assert load_contradiction_state("demo", programs_root=tmp_path) == (packet,)


def test_measure_t2_reconcile_complete_empty_clears_cache_and_unrelated_errors_do_not_block(
    monkeypatch, tmp_path: Path,
) -> None:
    from types import SimpleNamespace
    from src.core.integration_types import DiscoveryQueryResult
    from src.core.models_v2 import Contradiction, ContradictionPacket, IntegrationError
    from src.commands import reconcile
    now = datetime(2026, 5, 21, tzinfo=timezone.utc)
    packet = ContradictionPacket(
        work_item_id=123, workstream_id="deployment",
        contradictions=(Contradiction(field="target_date", source_a="ado", source_b="journal",
                                      summary="stored", confidence=Confidence.HIGH, evidence_refs=()),),
        confidence=Confidence.HIGH, recommended_resolution=None, generated_at=now,
    )
    replace_contradiction_state("demo", (packet,), programs_root=tmp_path)
    program = _build_program("demo")
    monkeypatch.setattr(reconcile.gather_helpers, "_load_program_context", lambda *_: (program, _build_workstreams()))
    monkeypatch.setattr(reconcile.gather_helpers, "_resolve_uil_channel_binding_for_gather", lambda *_a, **_k: object())
    def loader(*args, **kwargs):
        kwargs["discovery_result_sink"].append(SimpleNamespace(query_results=(
            DiscoveryQueryResult("query", "scope", "h", now, 0, (), "m", False, "FULL"),
        )))
        kwargs["integration_error_sink"].append(IntegrationError(source="ado", stage="analytics", message="failed", retryable=True))
        return (), (), 0
    monkeypatch.setattr(reconcile.gather_helpers, "_load_ado_items_via_uil", loader)
    result = generate_reconcile_report("demo", refresh=True, dry_run=False, programs_root=tmp_path, as_of=now)
    assert result.packets == ()
    assert "No active contradictions" in render_reconcile_report(result)
    assert load_contradiction_state("demo", programs_root=tmp_path) == ()


def test_measure_t2_reconcile_without_stored_packets_reports_not_refreshed(
    monkeypatch, tmp_path: Path,
) -> None:
    from src.commands import reconcile
    now = datetime(2026, 5, 21, tzinfo=timezone.utc)
    monkeypatch.setattr(reconcile.gather_helpers, "_load_program_context", lambda *_: (_build_program("demo"), _build_workstreams()))
    monkeypatch.setattr(reconcile.gather_helpers, "_resolve_uil_channel_binding_for_gather", lambda *_a, **_k: None)
    result = generate_reconcile_report("demo", refresh=True, dry_run=True, programs_root=tmp_path, as_of=now)
    assert "not refreshed" in render_reconcile_report(result)
    assert "No active contradictions" not in render_reconcile_report(result)


@pytest.mark.parametrize("dry_run", [False, True])
@pytest.mark.parametrize("refresh", [False, True])
def test_measure_t2_reconcile_refresh_forces_discovery_and_forwards_dry_run(
    monkeypatch, tmp_path: Path, dry_run: bool, refresh: bool,
) -> None:
    from types import SimpleNamespace
    from src.commands import reconcile
    now = datetime(2026, 5, 21, tzinfo=timezone.utc)
    monkeypatch.setattr(reconcile.gather_helpers, "_load_program_context", lambda *_: (_build_program("demo"), _build_workstreams()))
    monkeypatch.setattr(reconcile.gather_helpers, "_resolve_uil_channel_binding_for_gather", lambda *_a, **_k: object())
    def loader(*args, **kwargs):
        assert kwargs["force_discovery"] is True
        assert kwargs["dry_run"] is True
        kwargs["discovery_result_sink"].append(SimpleNamespace(query_results=()))
        return (), (), 0
    monkeypatch.setattr(reconcile.gather_helpers, "_load_ado_items_via_uil", loader)
    result = generate_reconcile_report("demo", refresh=refresh, dry_run=dry_run, programs_root=tmp_path, as_of=now)
    assert result.not_refreshed is False
    assert "No active contradictions" in render_reconcile_report(result)


@pytest.mark.parametrize("complete,dry_run", [(True, False), (False, False), (True, True), (False, True)])
def test_reconcile_refresh_preserves_real_registry_and_only_dry_run_controls_cache(
    monkeypatch, tmp_path: Path, complete: bool, dry_run: bool,
) -> None:
    from datetime import timedelta
    from dataclasses import replace
    from types import SimpleNamespace
    from src.commands import reconcile
    from src.core.channel_registry_store import ChannelRegistryStore
    from src.core.integration_types import (
        ADOHydrationOutput, ChannelConfig, DiscoveredRef, DiscoveryCompleteness, DiscoveryResult,
        HydrationResult, RegistrationBinding, RegistrationStatus,
    )
    from src.core.integration_types import ChannelRegistration
    from src.core.models_v2 import Contradiction, ContradictionPacket
    from src.core.program_paths import get_channel_registry_path

    root = tmp_path / "programs"
    now = datetime.now(timezone.utc)
    old = now - timedelta(hours=1)
    store = ChannelRegistryStore(get_channel_registry_path("demo", programs_root=root), "demo")
    def discovered(ids, at):
        return DiscoveryResult(
            channel="ado", program_id="demo", discovered_refs=tuple(
                DiscoveredRef(ChannelRegistration(
                    channel="ado", program_id="demo", provider_instance_id="default",
                    ref_id=ref_id, ref_kind="work_item", status=RegistrationStatus.ACTIVE,
                    first_discovered_at=old, last_seen_at=at,
                ), (RegistrationBinding(workstream_id="deployment", scope_id="scope", source_type="manual",
                                        confidence=1.0, confidence_source="manual"),))
                for ref_id in ids
            ),
            completeness=DiscoveryCompleteness.FULL if complete else DiscoveryCompleteness.PARTIAL,
            scope_statuses={}, scope_state_updates={}, errors=(), computed_at=at,
        )
    store.apply_discovery_result(replace(discovered(("101",), old), completeness=DiscoveryCompleteness.FULL))
    before_clock = store.last_discovery_at("ado")
    before_registrations = store.active_registrations("ado")
    assert before_clock == old and not store.is_discovery_stale("ado", 24)
    packet = ContradictionPacket(
        work_item_id=123, workstream_id="deployment",
        contradictions=(Contradiction(field="target_date", source_a="ado", source_b="journal",
                                      summary="stored", confidence=Confidence.HIGH, evidence_refs=()),),
        confidence=Confidence.HIGH, recommended_resolution=None, generated_at=old,
    )
    replace_contradiction_state("demo", (packet,), programs_root=root)
    calls = []
    def discover(*args, **kwargs):
        calls.append(("discovery", kwargs["run_ctx"].dry_run, kwargs["run_ctx"].force_discovery))
        return discovered(("101", "102"), now)
    def hydrate(registrations, *args, **kwargs):
        calls.append(("hydration", tuple(reg.ref_id for reg in registrations), kwargs["run_ctx"].dry_run))
        return HydrationResult(
            channel="ado", resources=ADOHydrationOutput(work_items=()), api_call_count=1,
            errors=(), hydrated_ref_ids=(("101", "work_item"),), failed_ref_ids=(),
        )
    binding = SimpleNamespace(
        config=ChannelConfig(channel="ado", enabled=True, discovery_threshold_hours=24, ttl_days=30),
        discovery_provider=SimpleNamespace(discover=discover), hydration_provider=SimpleNamespace(hydrate=hydrate),
        discovery_config=object(), hydration_config=object(),
    )
    monkeypatch.setattr(reconcile, "PROGRAMS_ROOT", root)
    monkeypatch.setattr(reconcile.gather_helpers, "_load_program_context", lambda *_: (_build_program("demo"), _build_workstreams()))
    monkeypatch.setattr(reconcile.gather_helpers, "_resolve_uil_channel_binding_for_gather", lambda *_a, **_k: binding)
    monkeypatch.setattr(reconcile.gather_helpers, "_gather_v2_enabled", lambda: True)
    monkeypatch.setattr("src.commands.gather_pipeline.channel_runtime.load_arch_data_fix", lambda *_a, **_k: None)
    monkeypatch.setattr(cli, "_stdout_supports_interactive_catchup", lambda: False)
    monkeypatch.setenv("VERTEX_DB_PATH", str(tmp_path / "vertex-db"))

    command = ["reconcile", "--program", "demo", "--refresh"]
    if dry_run:
        command.append("--dry-run")
    result = runner.invoke(cli.app, command)
    assert result.exit_code == 0, result.output
    assert calls == [("discovery", True, True), ("hydration", ("101",), True)]
    assert store.last_discovery_at("ado") == before_clock
    assert store.active_registrations("ado") == before_registrations
    assert not store.is_discovery_stale("ado", 24)
    assert load_contradiction_state("demo", programs_root=root) == (() if complete and not dry_run else (packet,))
    assert ("not refreshed" in result.stdout) is not complete


def _seed_reconcile_inputs(programs_root: Path) -> None:
    append_claim_entry(
        ClaimEntry(
            id="claim-1",
            program_id="demo",
            edition_id="demo_weekly",
            issue_number=77,
            workstream_id="deployment",
            text="Expected by 2026-06-01",
            entity_refs=("WI:1001",),
            claim_date=date(2026, 5, 20),
            owner_alias="rowan",
            due_date=date(2026, 6, 1),
        ),
        programs_root=programs_root,
    )
    signal = Signal(
        id="signal-1",
        timestamp=datetime(2026, 5, 21, 8, 0, tzinfo=timezone.utc),
        source="workiq/risk",
        program_id="demo",
        workstream_id="deployment",
        entity_refs=("WI:1001",),
        text="The team is now talking about June 24 as the likely landing date.",
        raw_ref="workiq:1",
        confidence=Confidence.MEDIUM,
    )
    append_signal(signal, programs_root=programs_root, partition_at=signal.timestamp)
    append_review_decision(
        "demo",
        SignalReviewDecision(
            signal_id="signal-1",
            decision="approved",
            reviewed_at=datetime(2026, 5, 21, 8, 30, tzinfo=timezone.utc),
            reviewed_by="operator",
        ),
        programs_root=programs_root,
    )


def _build_program(program_id: str) -> Program:
    return Program(
        schema_version="2.0",
        id=program_id,
        name="Demo Program",
        ado=ADOConfig(
            organization="org",
            project="proj",
            area_paths=("One\\Demo",),
            work_item_types=("Feature",),
            excluded_states=("Closed",),
            date_window_days=30,
        ),
    )


def _build_workstreams() -> tuple[Workstream, ...]:
    return (
        Workstream(
            id="deployment",
            name="Deployment",
            area_paths=("One\\Demo\\Deployment",),
            signal_sources=WorkstreamSignalSources(),
        ),
    )


def _build_items() -> tuple[WorkItem, ...]:
    return (
        WorkItem(
            id=1001,
            type="Feature",
            title="Deployment chunking",
            state="Active",
            assigned_to="Rowan",
            assigned_to_email="rowan@example.com",
            area_path="One\\Demo\\Deployment",
            iteration_path="Sprint 1",
            target_date=date(2026, 6, 10),
            risk_level=RiskLevel.HIGH,
            tags=[],
            custom_fields={},
        ),
    )