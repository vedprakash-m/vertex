"""RELO-W2.4/W2.5: effective completeness projection (downgrade-only) and
dual-surface consistency between `vertex doctor --rev-health` and cockpit."""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.core.gather_run_manifest import (
    ChannelOutcomeEntry,
    FailedRefEntry,
    GatherRunManifest,
    GatherRunStatus,
    QueryResultEntry,
    RequiredScopeStatus,
    ORACLE_RESULT_OPERATOR_EXPORT_MATCH,
    compute_manifest_hash,
    get_committed_run_dir,
    write_manifest,
)
from src.core.reality_completeness import (
    ContextCoverageArea,
    ModelCalibrationArea,
    RealityCompletenessVector,
    RealityIntegrityArea,
    SourceVisibility,
)

T0 = datetime(2026, 6, 25, 12, 0, 0, tzinfo=timezone.utc)
PROGRAM = "test-prog"


def _vector(completeness: float | None = 1.0, visibility: tuple[SourceVisibility, ...] | None = None) -> RealityCompletenessVector:
    visibility = visibility if visibility is not None else (
        SourceVisibility("eml", "complete"),
        SourceVisibility("ado", "complete"),
    )
    return RealityCompletenessVector(
        program_id=PROGRAM,
        computed_at=T0,
        schema_version="test",
        context_coverage=ContextCoverageArea(
            source_visibility=visibility,
            observed_required_surfaces=1,
            expected_required_surfaces=1,
            enumeration_completeness=completeness,
            oldest_unprocessed_source_age_seconds=None,
        ),
        reality_integrity=RealityIntegrityArea(0, 0, None, {}, None),
        model_calibration=ModelCalibrationArea(False, None, None, None, None, None, None),
        unknown_metrics=(),
    )


def _manifest(**overrides) -> GatherRunManifest:
    base = GatherRunManifest(
        run_id="gather-test",
        status=GatherRunStatus.COMMITTED,
        program_id=PROGRAM,
        actor_identity_type="interactive",
        lease_owner="test",
        lease_fencing_token=1,
        started_at=T0,
        scope_as_of=T0,
        required_scope_status=RequiredScopeStatus.FULL,
        finished_at=T0,
        query_results=(
            QueryResultEntry(
                "q",
                "scope-a",
                "wiql",
                T0,
                0,
                (),
                "empty",
                False,
                "FULL",
                ORACLE_RESULT_OPERATOR_EXPORT_MATCH,
                None,
                1,
            ),
        ),
        channel_outcomes=(ChannelOutcomeEntry(
            "icm", False, None, 0.0, source_permission_status="verified",
            exact_target_status="verified", checkpoint_status="current",
        ),),
    )
    return replace(base, **overrides)


def _record_failed_ado_run(programs_root: Path) -> GatherRunManifest:
    from src.core.gather_run_manifest import commit_staging_run, create_staging_manifest

    manifest = _manifest(
        program_id="acme",
        run_id="gather-failed-ado",
        status=GatherRunStatus.RUNNING,
        required_scope_status=RequiredScopeStatus.PARTIAL,
        query_results=(),
        channel_outcomes=(ChannelOutcomeEntry(
            "ado", True, "synthetic ADO failure", 0.0, source_permission_status="denied",
            exact_target_status="unknown", checkpoint_status="unknown",
        ),),
    )
    create_staging_manifest(manifest, programs_root=programs_root)
    return commit_staging_run(manifest, finished_at=T0, programs_root=programs_root)


_TRUNCATED = (QueryResultEntry("q", "scope-a", "wiql", T0, 200, (), "h", True, "FULL", page_count=1),)
_ERRORED = (QueryResultEntry("q", "scope-a", "wiql", T0, 0, (), "h", False, "ERROR", None, "timeout", 1),)
_DEGRADED = (ChannelOutcomeEntry(
    "icm", True, "source failure", 0.0, source_permission_status="verified",
    exact_target_status="verified", checkpoint_status="current",
),)

_DOWNGRADE_CASES = [
    ({"query_results": _TRUNCATED}, "query_truncated:scope-a"),
    ({"query_results": _ERRORED}, "query_incomplete:scope-a:ERROR"),
    ({"query_results": _ERRORED}, "query_failed:scope-a"),
    ({"channel_outcomes": _DEGRADED}, "channel_degraded:icm"),
    ({"status": GatherRunStatus.FAILED}, "manifest_status:failed"),
    ({"status": GatherRunStatus.QUARANTINED}, "manifest_status:quarantined"),
    ({"required_scope_status": RequiredScopeStatus.PARTIAL}, "required_scope_partial"),
    ({"failed_refs": (FailedRefEntry("work_item", "1", "boom"),)}, "failed_refs:1"),
    (
        {
            "query_results": (
                QueryResultEntry(
                    "q",
                    "scope-a",
                    "wiql",
                    T0,
                    0,
                    (),
                    "h",
                    False,
                    "FULL",
                    "operator_source_export:mismatch:reported=1:observed=0",
                ),
            )
        },
        "query_oracle_mismatch:scope-a",
    ),
]


class TestProjection:
    def test_fully_complete_run_is_unchanged(self) -> None:
        from src.core.effective_completeness import project_effective_completeness

        result = project_effective_completeness(_vector(), _manifest())
        assert (result.value, result.reasons, result.downgraded) == (1.0, (), False)

    def test_no_manifest_downgrades_full_vector_to_unknown(self) -> None:
        from src.core.effective_completeness import project_effective_completeness

        result = project_effective_completeness(_vector(), None)
        assert result.base == 1.0
        assert result.value is None
        assert result.reasons == ("manifest_missing", "population_unknown:ado")
        assert result.downgraded is True

    def test_missing_manifest_cannot_render_partial_population_as_known(self) -> None:
        from src.core.effective_completeness import (
            project_effective_completeness,
            source_completeness_notice,
        )

        result = project_effective_completeness(_vector(0.5), None)
        assert result.value is None
        assert "population_unknown:ado" in result.reasons
        assert "50%" not in source_completeness_notice(result)
        assert "ADO" in source_completeness_notice(result)

    @pytest.mark.parametrize(("overrides", "reason"), _DOWNGRADE_CASES)
    def test_partial_sources_downgrade_full(self, overrides: dict, reason: str) -> None:
        from src.core.effective_completeness import project_effective_completeness

        result = project_effective_completeness(_vector(), _manifest(**overrides))
        assert result.base == 1.0
        assert result.value is None
        assert result.downgraded is True
        assert reason in result.reasons

    def test_unverified_one_page_and_configured_only_paths_are_not_full(self) -> None:
        from src.core.effective_completeness import project_effective_completeness

        one_page = replace(
            _manifest().query_results[0],
            page_count=None,
        )
        result = project_effective_completeness(
            _vector(),
            _manifest(query_results=(one_page,)),
        )
        assert result.value is None
        assert "query_page_evidence_missing:scope-a" in result.reasons

        configured_only = project_effective_completeness(
            _vector(),
            _manifest(query_results=()),
        )
        assert configured_only.value is None
        assert "query_evidence_missing" in configured_only.reasons
        assert "population_unknown:ado" in configured_only.reasons

    def test_partial_visibility_is_a_reason(self) -> None:
        from src.core.effective_completeness import project_effective_completeness

        vector = _vector(None, (SourceVisibility("ado", "partial", "x"), SourceVisibility("kusto", "unknown", "y")))
        result = project_effective_completeness(vector, _manifest())
        assert result.reasons == ("source_partial:ado", "source_unknown:kusto")
        assert (result.value, result.downgraded) == (None, False)

    @pytest.mark.parametrize("base", [0.5, None])
    def test_never_upgrades_non_full_value(self, base: float | None) -> None:
        from src.core.effective_completeness import project_effective_completeness

        result = project_effective_completeness(_vector(base), _manifest(channel_outcomes=_DEGRADED))
        assert result.value == base
        assert result.downgraded is False
        assert "channel_degraded:icm" in result.reasons

    def test_no_vector_has_no_value(self) -> None:
        from src.core.effective_completeness import project_effective_completeness

        result = project_effective_completeness(None, _manifest(query_results=_TRUNCATED))
        assert (result.base, result.value, result.downgraded) == (None, None, False)
        assert result.reasons == (
            "population_unknown:ado:scope-a",
            "query_oracle_weak:scope-a",
            "query_truncated:scope-a",
            "vector_unavailable",
        )

    def test_unreadable_manifest_and_missing_vector_mean_unknown_population(self) -> None:
        from src.core.effective_completeness import (
            project_effective_completeness,
            render_effective_completeness,
            source_completeness_notice,
        )

        result = project_effective_completeness(None, None, extra_reasons=("manifest_unreadable",))
        assert "population_unknown:ado" in result.reasons
        assert result.value is None
        assert render_effective_completeness(result).startswith("unknown")
        assert "ADO" in source_completeness_notice(result)

    def test_unknown_population_cannot_render_a_percentage_or_count(self) -> None:
        from src.core.effective_completeness import (
            project_effective_completeness,
            render_effective_completeness,
        )

        query = replace(_manifest().query_results[0], page_count=None, raw_count=0)
        result = project_effective_completeness(_vector(0.5), _manifest(query_results=(query,)))
        assert result.base == 0.5
        assert result.value is None
        assert result.downgraded
        assert "population_unknown:ado:scope-a" in result.reasons
        assert "50%" not in render_effective_completeness(result)
        assert "unknown" in render_effective_completeness(result)
        assert "ado" in render_effective_completeness(result)
        from src.core.effective_completeness import source_completeness_notice
        assert "ADO" in source_completeness_notice(result)

    def test_known_empty_population_is_not_unknown(self) -> None:
        from src.core.effective_completeness import (
            project_effective_completeness,
            render_effective_completeness,
        )

        result = project_effective_completeness(_vector(), _manifest())
        assert result.value == 1.0
        assert result.reasons == ()
        assert render_effective_completeness(result) == "100%"

    @pytest.mark.parametrize(("field", "value", "reason"), [
        ("source_permission_status", "unknown", "source_permission_unknown:icm"),
        ("exact_target_status", "unknown", "exact_target_unknown:icm"),
        ("quarantine_status", "unknown", "source_quarantine_unknown:icm"),
        ("checkpoint_status", "unknown", "checkpoint_unknown:icm"),
        ("checkpoint_reseed_reasons", ((7, "invalid"),), "checkpoint_reseed:icm"),
    ])
    def test_unverified_channel_fields_lower_confidence(self, field: str, value: object, reason: str) -> None:
        from src.core.effective_completeness import project_effective_completeness

        channel = replace(_manifest().channel_outcomes[0], **{field: value})
        result = project_effective_completeness(_vector(), _manifest(channel_outcomes=(channel,)))
        assert result.value is None
        assert reason in result.reasons

    def test_snapshot_round_trip_and_legacy_default(self, tmp_path: Path) -> None:
        from src.core.effective_completeness import project_effective_completeness
        from src.core.models import EditionType, Snapshot
        from src.core.snapshot_store import read_snapshot, write_confirmed

        effective = project_effective_completeness(_vector(), None)
        snapshot = Snapshot(1, T0, T0, EditionType.DETAILED, (), (), source_completeness=effective)
        path = write_confirmed("synthetic", 1, snapshot, archive_root=tmp_path)
        assert read_snapshot(path).source_completeness == effective
        payload = json.loads(path.read_text(encoding="utf-8"))
        del payload["source_completeness"]
        path.write_text(json.dumps(payload), encoding="utf-8")
        assert read_snapshot(path).source_completeness is None

    def test_draft_source_round_trip(self) -> None:
        from src.core.effective_completeness import (
            parse_effective_completeness,
            project_effective_completeness,
            render_effective_completeness,
            source_completeness_notice,
        )

        effective = project_effective_completeness(_vector(), None)
        assert parse_effective_completeness({
            "base": effective.base, "value": effective.value, "downgraded": effective.downgraded,
            "reasons": list(effective.reasons),
        }) == effective
        assert parse_effective_completeness(None) is None
        assert render_effective_completeness(None).startswith("unknown")
        assert source_completeness_notice(None) is None
        assert source_completeness_notice(project_effective_completeness(_vector(), _manifest())) is None

    def test_query_reason_without_explicit_source_names_ado(self) -> None:
        from src.core.effective_completeness import (
            EffectiveCompleteness,
            source_completeness_notice,
        )

        assert source_completeness_notice(
            EffectiveCompleteness(None, None, False, ("query_evidence_missing",))
        ) == "Some ADO items may be missing, because we could not confirm that all of them were read."

    @pytest.mark.parametrize("value", [False, {}, {"base": "private", "value": None, "downgraded": False, "reasons": []},
                                          {"base": None, "value": "private", "downgraded": False, "reasons": []},
                                          {"base": None, "value": None, "downgraded": False, "reasons": [3]}])
    def test_invalid_draft_source_is_unknown(self, value: object) -> None:
        from src.core.effective_completeness import parse_effective_completeness

        assert parse_effective_completeness(value) is None


def _write_committed(programs_root: Path, manifest: GatherRunManifest) -> None:
    manifest = replace(manifest, manifest_hash=compute_manifest_hash(manifest))
    run_dir = get_committed_run_dir(PROGRAM, manifest.run_id, programs_root=programs_root)
    run_dir.mkdir(parents=True)
    write_manifest(run_dir, manifest)


def _doctor_surface(rendered: str) -> tuple[str, tuple[str, ...]] | None:
    for line in rendered.splitlines():
        if line.strip().startswith("effective_completeness="):
            value = line.strip().split("=", 1)[1].split(" ", 1)[0]
            reasons = tuple(line.split("reasons: ", 1)[1].rstrip(")").split(", "))
            return value, reasons
    return None


def _cockpit_surface(snapshot) -> tuple[str, tuple[str, ...]] | None:
    for finding in snapshot.findings:
        if finding.finding_id == "source.completeness.downgraded":
            return "unknown", finding.evidence_refs
    return None


def test_reader_wording_and_unmapped_sources() -> None:
    from src.core.ban_list_validator import find_ban_list_violations
    from src.core.effective_completeness import (
        EffectiveCompleteness,
        source_completeness_notice,
    )

    def notice(*reasons: str) -> str | None:
        return source_completeness_notice(EffectiveCompleteness(None, None, False, reasons))

    assert notice("source_permission_denied:ado") == "ADO could not be read for this issue, so its items may be missing."
    assert notice("population_unknown:ado:scope-a") == "Some ADO items may be missing, because we could not confirm that all of them were read."
    assert notice("population_unknown:ado:scope-a", "channel_degraded:kusto") == "Some items from ADO and Kusto may be missing, because we could not confirm that all of them were read."
    assert notice("channel_degraded:workiq", "population_unknown:ado:scope-a") == "Some items from ADO, email and meetings may be missing, because we could not confirm that all of them were read."
    assert notice("channel_degraded:workiq") == "Some items from email and meetings may be missing, because we could not confirm that all of them were read."
    assert notice("channel_degraded:workiq", "source_unknown:kusto") == "Some items from Kusto, email and meetings may be missing, because we could not confirm that all of them were read."
    assert notice("channel_degraded:engms") == "Some Engineering docs items may be missing, because we could not confirm that all of them were read."
    assert notice("source_partial:eml") == "Some Email items may be missing, because we could not confirm that all of them were read."
    assert notice("source_partial:ics") == "Some Calendar items may be missing, because we could not confirm that all of them were read."
    assert notice("source_partial:teams") == "Some Teams items may be missing, because we could not confirm that all of them were read."
    assert notice("source_partial:icm") == "Some IcM items may be missing, because we could not confirm that all of them were read."
    assert notice("channel_degraded:optional") == "Some items from another source may be missing, because we could not confirm that all of them were read."
    assert notice("channel_degraded:manual") is None
    assert notice("channel_degraded:waived") == "Some items from another source may be missing, because we could not confirm that all of them were read."
    assert notice("channel_degraded:unexpected") == "Some items from another source may be missing, because we could not confirm that all of them were read."
    assert notice("source_permission_denied:unexpected") == "Another source could not be read for this issue, so its items may be missing."
    assert not find_ban_list_violations({
        "not_read": notice("source_permission_denied:ado"),
        "partial": notice("population_unknown:ado:scope-a"),
        "several": notice("population_unknown:ado:scope-a", "channel_degraded:kusto"),
    }, None)


@pytest.mark.parametrize("source", (
    "ado", "kusto", "icm", "eml", "ics", "teams", "workiq", "engms", "sharepoint",
    "analytics", "sprints", "pipelines", "charts", "email", "calendar", "transcript",
    "m365", "manual", "outlook", "lt_deck", "newsletters", "artha_kb",
))
def test_every_known_source_has_a_reader_name(source: str) -> None:
    from src.core.effective_completeness import _SOURCE_NAMES

    assert source in _SOURCE_NAMES


def test_successful_kusto_default_partial_is_diagnostic_only() -> None:
    from src.core.effective_completeness import (
        project_effective_completeness,
        source_completeness_notice,
    )

    vector = _vector(1.0, (SourceVisibility("kusto", "partial", "kusto execution recorded; bounded scope completeness unproven"),))
    manifest = _manifest(channel_outcomes=(ChannelOutcomeEntry("kusto", False, None, 0),))
    effective = project_effective_completeness(vector, manifest)
    assert effective.value == 1.0
    assert "source_partial:kusto" in effective.reasons
    assert source_completeness_notice(effective) is None


def test_direct_gather_default_fields_and_unconfigured_sources_are_silent() -> None:
    from src.core.effective_completeness import (
        project_effective_completeness,
        source_completeness_notice,
    )

    vector = _vector(1.0, (SourceVisibility("ado", "unavailable"), SourceVisibility("eml", "complete")))
    result = project_effective_completeness(vector, _manifest(query_results=(), channel_outcomes=(ChannelOutcomeEntry("workiq", False, None, 0),)))
    assert not result.reasons
    assert source_completeness_notice(result) is None
    missing = project_effective_completeness(vector, None)
    assert not any("ado" in reason for reason in missing.reasons)
    assert source_completeness_notice(missing) is None
    vector = _vector(1.0, (SourceVisibility("ado", "unknown"),))
    known = project_effective_completeness(vector, _manifest(channel_outcomes=()))
    assert not known.reasons
    from src.core.effective_completeness import ado_population_known
    assert ado_population_known(known)


def test_query_oracle_mismatch_hides_population_through_real_health(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core.effective_completeness import (
        ado_population_known,
        source_completeness_notice,
    )
    from src.core.rev.health import build_program_effective_completeness

    programs_root = tmp_path / "programs"
    (programs_root / PROGRAM).mkdir(parents=True)
    query = replace(_manifest().query_results[0], oracle_result="operator_source_export:mismatch:reported=1:observed=0")
    _write_committed(programs_root, _manifest(query_results=(query,)))
    monkeypatch.setattr("src.core.rev.health.compute_reality_completeness_vector", lambda *args, **kwargs: _vector())
    result = build_program_effective_completeness(PROGRAM, programs_root=programs_root)
    assert "query_oracle_mismatch:scope-a" in result.reasons
    assert not ado_population_known(result)
    assert source_completeness_notice(result) == "Some ADO items may be missing, because we could not confirm that all of them were read."


def test_successful_ado_query_and_default_channel_are_silent_through_real_health(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core.effective_completeness import (
        ado_population_known,
        source_completeness_notice,
    )
    from src.core.rev.health import build_program_effective_completeness

    programs_root = tmp_path / "programs"
    (programs_root / PROGRAM).mkdir(parents=True)
    query = replace(_manifest().query_results[0], oracle_result=None)
    channel = ChannelOutcomeEntry("ado", False, None, 0)
    _write_committed(programs_root, _manifest(query_results=(query,), channel_outcomes=(channel,)))
    monkeypatch.setattr("src.core.rev.health.compute_reality_completeness_vector", lambda *args, **kwargs: _vector(1.0, (SourceVisibility("ado", "partial", "ado execution recorded; bounded scope completeness unproven"),)))
    result = build_program_effective_completeness(PROGRAM, programs_root=programs_root)
    assert result.value == 1.0
    assert set(result.reasons) == {"query_oracle_weak:scope-a", "source_partial:ado", "source_scope_unproven:ado"}
    assert ado_population_known(result)
    assert source_completeness_notice(result) is None


def test_configured_optional_and_waived_failures_are_silent_through_real_health(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core.effective_completeness import source_completeness_notice
    from src.core.rev.health import build_program_effective_completeness

    programs_root = tmp_path / "programs"
    program = programs_root / PROGRAM
    program.mkdir(parents=True)
    (program / "source_contracts.yaml").write_text(
        "launch_manifest:\n  optional_sources: [kusto]\n  source_roles:\n    icm:\n      role: waived\n",
        encoding="utf-8",
    )
    channels = (ChannelOutcomeEntry("kusto", True, "failed", 0), ChannelOutcomeEntry("icm", True, "failed", 0))
    _write_committed(programs_root, _manifest(channel_outcomes=channels))
    monkeypatch.setattr("src.core.rev.health.compute_reality_completeness_vector", lambda *args, **kwargs: _vector())
    result = build_program_effective_completeness(PROGRAM, programs_root=programs_root)
    assert {"channel_degraded:kusto", "channel_degraded:icm"} <= set(result.reasons)
    assert source_completeness_notice(result) is None


def test_active_source_wide_waiver_is_silent_but_narrow_waiver_is_not(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core.effective_completeness import source_completeness_notice
    from src.core.rev.health import build_program_effective_completeness

    programs_root = tmp_path / "programs"
    program = programs_root / PROGRAM
    program.mkdir(parents=True)
    (program / "source_waivers.yaml").write_text(
        "schema_version: '1.0'\nwaivers:\n"
        "  - contract_id: test-prog.kusto\n    role: telemetry\n    owner: test@example.invalid\n"
        "    reason: synthetic\n    granted: '2000-01-01'\n    expires: '2999-01-01'\n"
        "  - contract_id: test-prog.workiq.graph_only\n    role: advisory\n    owner: test@example.invalid\n"
        "    reason: synthetic\n    granted: '2000-01-01'\n    expires: '2999-01-01'\n",
        encoding="utf-8",
    )
    channels = (ChannelOutcomeEntry("kusto", True, "failed", 0), ChannelOutcomeEntry("workiq", True, "failed", 0))
    _write_committed(programs_root, _manifest(channel_outcomes=channels))
    monkeypatch.setattr("src.core.rev.health.compute_reality_completeness_vector", lambda *args, **kwargs: _vector())
    result = build_program_effective_completeness(PROGRAM, programs_root=programs_root)
    assert "source_optional:kusto" in result.reasons
    assert "source_optional:workiq" not in result.reasons
    assert source_completeness_notice(result) == "Some items from email and meetings may be missing, because we could not confirm that all of them were read."


@pytest.mark.parametrize(("status", "reseed", "reason"), [
    ("current", ((1, "synthetic"),), "checkpoint_reseed:ado"),
    ("partial", (), "checkpoint_incomplete:ado"),
    ("unknown", (), "checkpoint_unknown:ado"),
])
def test_checkpoint_reasons_follow_proven_reads_through_health(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: str, reseed: tuple[tuple[int, str], ...], reason: str,
) -> None:
    from src.core.effective_completeness import source_completeness_notice
    from src.core.rev.health import build_program_effective_completeness

    programs_root = tmp_path / "programs"
    (programs_root / PROGRAM).mkdir(parents=True)
    ado = ChannelOutcomeEntry(
        "ado", False, None, 0, source_permission_status="verified", exact_target_status="verified",
        checkpoint_status=status, checkpoint_reseed_reasons=reseed,
    )
    _write_committed(programs_root, _manifest(channel_outcomes=(ado,)))
    monkeypatch.setattr("src.core.rev.health.compute_reality_completeness_vector", lambda *args, **kwargs: _vector())
    result = build_program_effective_completeness(PROGRAM, programs_root=programs_root)
    assert reason in result.reasons
    assert result.value == 1.0
    assert source_completeness_notice(result) is None


def test_unproven_checkpoint_still_warns_and_proven_checkpoint_does_not_hide_workiq() -> None:
    from src.core.effective_completeness import (
        EffectiveCompleteness,
        project_effective_completeness,
        source_completeness_notice,
    )

    raw = EffectiveCompleteness(1.0, None, True, ("checkpoint_reseed:ado",))
    assert source_completeness_notice(raw) == "Some ADO items may be missing, because we could not confirm that all of them were read."
    ado = ChannelOutcomeEntry(
        "ado", False, None, 0, source_permission_status="verified", exact_target_status="verified",
        checkpoint_status="current", checkpoint_reseed_reasons=((1, "synthetic"),),
    )
    workiq = ChannelOutcomeEntry("workiq", True, "failure", 0)
    result = project_effective_completeness(_vector(), _manifest(channel_outcomes=(ado, workiq)))
    assert "checkpoint_reseed:ado" in result.reasons
    assert source_completeness_notice(result) == "Some items from email and meetings may be missing, because we could not confirm that all of them were read."


@pytest.mark.parametrize("visibility", ["complete", "unknown"])
def test_non_ado_checkpoint_is_diagnostic_only_for_proven_source(visibility: str) -> None:
    from src.core.effective_completeness import (
        project_effective_completeness,
        source_completeness_notice,
    )

    vector = _vector(1.0, (SourceVisibility("icm", visibility),))
    outcome = ChannelOutcomeEntry(
        "icm", False, None, 0, source_permission_status="verified", exact_target_status="verified",
        checkpoint_status="current", checkpoint_reseed_reasons=((1, "synthetic"),),
    )
    result = project_effective_completeness(vector, _manifest(channel_outcomes=(outcome,)))
    assert "checkpoint_reseed:icm" in result.reasons
    assert ("source_reads_complete:icm" in result.reasons) is (visibility == "complete")
    assert (source_completeness_notice(result) is None) is (visibility == "complete")


def test_unreadable_latest_manifest_retains_diagnostic_without_reader_exception(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core.effective_completeness import load_effective_completeness

    def unreadable(*args, **kwargs):
        raise OSError("private detail")

    monkeypatch.setattr("src.core.effective_completeness.resolve_latest_committed_manifest", unreadable)
    effective = load_effective_completeness(_vector(), PROGRAM, programs_root=tmp_path)
    assert effective.reasons == ("manifest_unreadable", "population_unknown:ado")


class TestDualSurfaceConsistency:
    def test_cockpit_silences_diagnostic_only_or_optional_sources(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from src.core.cockpit_builder import build_cockpit_snapshot
        from src.core.effective_completeness import EffectiveCompleteness

        programs_root = tmp_path / "programs"
        (programs_root / PROGRAM).mkdir(parents=True)
        effective = EffectiveCompleteness(1.0, 1.0, False, ("source_optional:kusto", "query_oracle_weak:scope-a"))
        monkeypatch.setattr("src.core.rev.health.build_program_effective_completeness", lambda *args, **kwargs: effective)
        snapshot = build_cockpit_snapshot(PROGRAM, programs_root=programs_root, now=T0)
        assert all(not item.finding_id.startswith("source.completeness.") for item in snapshot.findings)

    def test_doctor_vector_keeps_already_unknown_enumeration(self) -> None:
        from src.core.effective_completeness import project_effective_completeness
        from src.core.rev.health import _surface_completeness_vector

        vector = _vector(None)
        effective = project_effective_completeness(vector, None)
        assert _surface_completeness_vector(vector, effective) is vector

    def test_doctor_json_preserves_shared_projection(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        import typer

        from src.commands.doctor_checks.context_checks import run_rev_health
        from src.core.effective_completeness import project_effective_completeness

        programs_root = tmp_path / "programs"
        (programs_root / PROGRAM).mkdir(parents=True)
        manifest = _manifest(query_results=_TRUNCATED)
        _write_committed(programs_root, manifest)
        monkeypatch.setattr(
            "src.core.rev.health.compute_reality_completeness_vector",
            lambda *args, **kwargs: _vector(),
        )

        with pytest.raises(typer.Exit):
            run_rev_health(
                edition=None,
                rev_program=PROGRAM,
                programs_root=programs_root,
                editions_root=tmp_path / "editions",
                format="json",
                resolve_edition_paths_fn=lambda *args, **kwargs: None,
            )

        expected = project_effective_completeness(_vector(), manifest)
        output = json.loads(capsys.readouterr().out)
        assert output["effective_completeness"] == {
            "base": expected.base,
            "value": expected.value,
            "downgraded": expected.downgraded,
            "reasons": list(expected.reasons),
        }
        assert output["completeness_vector"]["context_coverage"]["enumeration_completeness"] is None

    def test_partial_numeric_projection_keeps_value_and_reasons_in_both_surfaces(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from src.core.cockpit_builder import build_cockpit_snapshot
        from src.core.rev.health import build_rev_health_report, render_rev_health_human

        programs_root = tmp_path / "programs"
        (programs_root / PROGRAM).mkdir(parents=True)
        manifest = _manifest(channel_outcomes=_DEGRADED)
        _write_committed(programs_root, manifest)
        monkeypatch.setattr(
            "src.core.rev.health.compute_reality_completeness_vector",
            lambda *args, **kwargs: _vector(0.5),
        )

        report = build_rev_health_report(PROGRAM, programs_root=programs_root)
        snapshot = build_cockpit_snapshot(PROGRAM, programs_root=programs_root, now=T0)
        finding = next(
            item
            for item in snapshot.findings
            if item.finding_id == "source.completeness.downgraded"
        )

        assert report.effective_completeness is not None
        assert report.effective_completeness.value == 0.5
        assert _doctor_surface(render_rev_health_human(report)) == (
            "50%",
            ("channel_degraded:icm",),
        )
        assert "50%" in finding.detail
        assert finding.evidence_refs == ("channel_degraded:icm",)
        assert "channel_degraded" not in finding.summary + finding.detail

    def test_missing_manifest_surfaces_unknown_on_doctor_and_cockpit(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from src.core.cockpit_builder import build_cockpit_snapshot
        from src.core.rev.health import build_rev_health_report, render_rev_health_human

        programs_root = tmp_path / "programs"
        (programs_root / PROGRAM).mkdir(parents=True)
        monkeypatch.setattr(
            "src.core.rev.health.compute_reality_completeness_vector",
            lambda *args, **kwargs: _vector(),
        )

        report = build_rev_health_report(PROGRAM, programs_root=programs_root)
        snapshot = build_cockpit_snapshot(PROGRAM, programs_root=programs_root, now=T0)

        assert report.effective_completeness is not None
        assert report.effective_completeness.value is None
        assert report.effective_completeness.reasons == ("manifest_missing", "population_unknown:ado")
        assert _doctor_surface(render_rev_health_human(report)) == ("unknown", ("manifest_missing", "population_unknown:ado"))
        assert "enumeration_completeness=100%" not in render_rev_health_human(report)
        assert _cockpit_surface(snapshot) == ("unknown", ("manifest_missing", "population_unknown:ado"))
        from src.commands.cockpit import _render_finding_explanation
        from src.core.cockpit_html import render_cockpit_html
        from src.core.effective_completeness import source_completeness_notice

        finding = next(item for item in snapshot.findings if item.finding_id == "source.completeness.downgraded")
        assert finding.summary == source_completeness_notice(report.effective_completeness)
        assert "population_unknown" not in _render_finding_explanation(finding)
        assert "population_unknown" not in render_cockpit_html(snapshot)

    def test_cockpit_reports_projection_failure_as_unavailable(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from src.core.cockpit_builder import build_cockpit_snapshot

        programs_root = tmp_path / "programs"
        (programs_root / PROGRAM).mkdir(parents=True)
        monkeypatch.setattr(
            "src.core.rev.health.build_program_effective_completeness",
            lambda *args, **kwargs: (_ for _ in ()).throw(OSError("private detail")),
        )

        snapshot = build_cockpit_snapshot(PROGRAM, programs_root=programs_root, now=T0)
        finding = next(
            finding
            for finding in snapshot.findings
            if finding.finding_id == "source.completeness.unavailable"
        )

        assert finding.status == "warn"
        assert "private detail" not in finding.detail
        assert finding.evidence_refs == ("completeness_projection_unavailable",)

    @pytest.mark.parametrize(
        "overrides",
        [{}] + [case[0] for case in _DOWNGRADE_CASES if "status" not in case[0]],
    )
    def test_doctor_and_cockpit_agree(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, overrides: dict) -> None:
        from src.core.cockpit_builder import build_cockpit_snapshot
        from src.core.effective_completeness import project_effective_completeness
        from src.core.rev.health import build_rev_health_report, render_rev_health_human

        programs_root = tmp_path / "programs"
        (programs_root / PROGRAM).mkdir(parents=True)
        manifest = _manifest(**overrides)
        _write_committed(programs_root, manifest)
        monkeypatch.setattr("src.core.rev.health.compute_reality_completeness_vector", lambda *a, **k: _vector())

        report = build_rev_health_report(PROGRAM, programs_root=programs_root)
        rendered = render_rev_health_human(report)
        snapshot = build_cockpit_snapshot(PROGRAM, programs_root=programs_root, now=T0)

        expected = project_effective_completeness(_vector(), manifest)
        assert report.effective_completeness == expected
        doctor = _doctor_surface(rendered)
        cockpit = _cockpit_surface(snapshot)
        assert doctor == cockpit
        if overrides:
            assert doctor == ("unknown", expected.reasons)
        else:
            assert doctor is None
            assert rendered == render_rev_health_human(replace(report, effective_completeness=None))
            assert "enumeration_completeness=100%" in rendered
