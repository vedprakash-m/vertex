from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path
import sqlite3

import pytest
import typer

from src.commands.metric import _render_metric_history, _serialize_metric_observation, metric_history_command

from src.core import _db
from src.core.hypothesis_models import (
    AssertionOperator,
    ChallengeKind,
    ChallengeSeverity,
    ChallengeState,
    CompositeAssertion,
    CompositeAssertionOperator,
    Hypothesis,
    HypothesisKind,
    HypothesisStatus,
    RealityChallenge,
    TelemetryAssertion,
)
from src.core.metric_models import MetricAggregation, MetricObservation, MetricQualityState, MetricSourceBinding, ObservationWindow
from src.core.reality_store import RealityStore, _connect_reality_db, get_program_reality_db_path
from src.core.source_models import MetricBindingHealth, SourceKind, SourceRef


def test_get_program_reality_db_path_defaults_to_home_vertex_dir(tmp_path: Path) -> None:
    home_root = tmp_path / "home"

    path = get_program_reality_db_path("acme", home_root=home_root)

    assert path == home_root / ".vertex" / "acme" / "vertex.sqlite3"


def test_connect_reality_db_uses_strict_local_shared_db_policy(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(_db, "_is_network_filesystem_path", lambda _path: False)

    with _connect_reality_db(tmp_path / "vertex.sqlite3") as connection:
        journal_mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
        busy_timeout = connection.execute("PRAGMA busy_timeout").fetchone()[0]
        synchronous = connection.execute("PRAGMA synchronous").fetchone()[0]

    assert str(journal_mode).lower() == "wal"
    assert busy_timeout == 5000
    assert synchronous == 2  # SQLite FULL


def test_connect_reality_db_uses_network_safe_delete_journal(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(_db, "_is_network_filesystem_path", lambda _path: True)

    with _connect_reality_db(tmp_path / "vertex.sqlite3") as connection:
        journal_mode = connection.execute("PRAGMA journal_mode").fetchone()[0]

    assert str(journal_mode).lower() == "delete"


def test_connect_reality_db_rolls_back_failed_transaction_and_recovers(tmp_path: Path) -> None:
    db_path = tmp_path / "vertex.sqlite3"

    with pytest.raises(RuntimeError, match="simulate interruption"):
        with _connect_reality_db(db_path) as connection:
            connection.execute(
                "INSERT INTO schema_versions (migration_id, applied_at, applied_by) VALUES (?, ?, ?)",
                ("interrupted", "2026-07-22T00:00:00+00:00", "test"),
            )
            raise RuntimeError("simulate interruption")

    with _connect_reality_db(db_path) as connection:
        rows = connection.execute("SELECT migration_id FROM schema_versions").fetchall()

    assert rows == []


@pytest.mark.parametrize(("original_unit", "corrected_unit"), [("ms", "s"), (" ms ", " s ")])
def test_observation_correction_updates_lineage_and_duplicate_keeps_existing_lineage(
    tmp_path: Path, original_unit: str, corrected_unit: str,
) -> None:
    store = RealityStore("demo", db_root=tmp_path / "db")
    store.initialize()
    store.upsert_metric_source_binding(MetricSourceBinding(
        binding_id="binding-001",
        metric_id="demo.latency",
        program_id="demo",
        source_kind="kusto",
    ))
    observed_at = datetime(2026, 10, 25, tzinfo=timezone.utc)
    original = MetricObservation(
        observation_id="obs-001",
        program_id="demo",
        metric_id="demo.latency",
        dimensions_json="{}",
        measurement_period_start=observed_at,
        measurement_period_end=observed_at,
        observed_at=observed_at,
        value_num=5000.0,
        value_text=None,
        sample_count=1,
        source_binding_id="binding-001",
        binding_version=1,
        observed_unit=original_unit,
        definition_fingerprint="sha256:latency-v1",
    )
    store.write_metric_observation(original)
    corrected = replace(
        original,
        observation_id="obs-correction",
        observed_at=observed_at.replace(hour=1),
        value_num=5.0,
        observed_unit=corrected_unit,
        definition_fingerprint="sha256:latency-v2",
    )
    store.write_metric_observation(corrected, corrected_reason="synthetic correction")
    duplicate = replace(
        corrected,
        observation_id="obs-duplicate",
        observed_unit="ms",
        definition_fingerprint="sha256:latency-v1",
    )
    store.write_metric_observation(duplicate)

    observation, = store.list_metric_observations("demo.latency")

    assert observation.value_num == 5.0
    assert observation.observed_unit == corrected_unit
    assert observation.definition_fingerprint == "sha256:latency-v2"


def test_metric_history_labels_certified_and_unknown_lineage() -> None:
    observed_at = datetime(2026, 10, 25, tzinfo=timezone.utc)
    certified = MetricObservation(
        observation_id="obs-certified",
        program_id="demo",
        metric_id="demo.latency",
        dimensions_json="{}",
        measurement_period_start=observed_at,
        measurement_period_end=observed_at,
        observed_at=observed_at,
        value_num=5.0,
        value_text=None,
        sample_count=1,
        source_binding_id="binding-001",
        binding_version=1,
        observed_unit="ms",
        definition_fingerprint="sha256:latency-v1",
    )
    legacy = replace(
        certified,
        observation_id="obs-legacy",
        observed_unit=None,
        definition_fingerprint=None,
    )

    serialized = _serialize_metric_observation(certified)
    text = _render_metric_history("demo", "demo.latency", (certified, legacy))

    assert serialized["observed_unit"] == "ms"
    assert serialized["definition_fingerprint"] == "sha256:latency-v1"
    assert serialized["comparability"] == "certified"
    assert "unit=ms" in text
    assert "comparability=unknown" in text


def test_read_only_metric_history_does_not_upgrade_old_observation_schema(tmp_path: Path) -> None:
    db_root = tmp_path / "db"
    store = RealityStore("demo", db_root=db_root)
    store.initialize()
    observed_at = datetime(2026, 10, 25, tzinfo=timezone.utc)
    store.write_metric_observation(MetricObservation(
        observation_id="obs-legacy",
        program_id="demo",
        metric_id="demo.latency",
        dimensions_json="{}",
        measurement_period_start=observed_at,
        measurement_period_end=observed_at,
        observed_at=observed_at,
        value_num=5.0,
        value_text=None,
        sample_count=1,
    ))
    with sqlite3.connect(store.db_path) as connection:
        connection.execute("ALTER TABLE reality_metric_observations DROP COLUMN observed_unit")
        connection.execute("ALTER TABLE reality_metric_observations DROP COLUMN definition_fingerprint")
        before = tuple(row[1] for row in connection.execute(
            "PRAGMA table_info(reality_metric_observations)"
        ).fetchall())

    with pytest.raises(typer.BadParameter, match="Metric history is unavailable"):
        metric_history_command(
            metric="demo.latency",
            program="demo",
            format="json",
            db_root=db_root,
        )

    with sqlite3.connect(store.db_path) as connection:
        after = tuple(row[1] for row in connection.execute(
            "PRAGMA table_info(reality_metric_observations)"
        ).fetchall())
    assert before == after
    assert "observed_unit" not in after
    assert "definition_fingerprint" not in after

    store.initialize()
    with sqlite3.connect(store.db_path) as connection:
        upgraded = tuple(row[1] for row in connection.execute(
            "PRAGMA table_info(reality_metric_observations)"
        ).fetchall())
    assert "observed_unit" in upgraded
    assert "definition_fingerprint" in upgraded
    legacy, = store.list_metric_observations("demo.latency")
    assert (legacy.observed_unit, legacy.definition_fingerprint) == (None, None)


def test_get_program_reality_db_path_with_no_config_resolves_to_vertex_db_convention(
    tmp_path: Path, monkeypatch
) -> None:
    """ADF root-cause fix: a caller supplying neither db_root nor
    VERTEX_DB_PATH nor an explicit home_root must land on the same
    programs_root.parent/'vertex-db' convention doctor.py's storage check
    treats as canonical -- never silently on ~/.vertex (the exact PS-14
    split-brain mechanism)."""
    monkeypatch.delenv("VERTEX_DB_PATH", raising=False)
    programs_root = tmp_path / "programs"

    path = get_program_reality_db_path("acme", programs_root=programs_root)

    assert path == tmp_path / "vertex-db" / "acme" / "vertex.sqlite3"


def test_get_program_reality_db_path_env_var_still_wins_over_the_default(tmp_path: Path, monkeypatch) -> None:
    configured = tmp_path / "configured-db-root"
    monkeypatch.setenv("VERTEX_DB_PATH", str(configured))

    path = get_program_reality_db_path("acme", programs_root=tmp_path / "programs")

    assert path == configured / "acme" / "vertex.sqlite3"


def test_get_program_reality_db_path_reads_programs_root_after_import(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root = tmp_path / "selected-workspace" / "programs"
    monkeypatch.delenv("VERTEX_DB_PATH", raising=False)
    monkeypatch.setenv("VERTEX_PROGRAMS_ROOT", str(programs_root))

    path = get_program_reality_db_path("acme")

    assert path == programs_root.parent / "vertex-db" / "acme" / "vertex.sqlite3"


def test_get_program_reality_db_path_explicit_db_root_wins_over_everything(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("VERTEX_DB_PATH", str(tmp_path / "should-not-be-used"))
    explicit = tmp_path / "explicit-db-root"

    path = get_program_reality_db_path("acme", db_root=explicit, programs_root=tmp_path / "programs")

    assert path == explicit / "acme" / "vertex.sqlite3"


def test_reality_store_round_trips_foundation_entities(tmp_path: Path) -> None:
    store = RealityStore("acme", db_root=tmp_path / "reality-root")
    store.initialize()

    binding = MetricSourceBinding(
        binding_id="binding-001",
        metric_id="acme.cluster_count",
        program_id="acme",
        source_kind="kusto",
        cluster="https://adventure.kusto.windows.net",
        database="ExampleDb4",
        kql_template="Metrics | summarize count()",
        result_column="cluster_count",
        dimension_defaults=(("region", "eastus2"),),
        validated=True,
        last_validated_at=datetime(2026, 5, 20, 12, 0, tzinfo=timezone.utc),
        binding_version=2,
        kql_template_hash="hash-001",
        evidence_url_template="https://kusto/{metric_id}",
    )
    store.upsert_metric_source_binding(binding)

    assertion = TelemetryAssertion(
        id="assertion-001",
        program_id="acme",
        metric_id="acme.cluster_count",
        window=ObservationWindow(days=7, aggregation=MetricAggregation.LAST),
        operator=AssertionOperator.GTE,
        threshold=150.0,
        linked_hypothesis_id="hyp-001",
    )
    store.upsert_telemetry_assertion(assertion)

    hypothesis = Hypothesis(
        id="hyp-001",
        short_id="H-001",
        program_id="acme",
        kind=HypothesisKind.SCALAR_FACT,
        statement="We have at least 150 healthy clusters.",
        expected_value=150.0,
        as_of_date=date(2026, 5, 20),
        telemetry_assertion_id="assertion-001",
        source_refs=(SourceRef(kind=SourceKind.CLAIM, ref="claim:001"),),
        proposed_by="pm",
        proposed_at=datetime(2026, 5, 20, 12, 5, tzinfo=timezone.utc),
        status=HypothesisStatus.CONFIRMED,
        confirmed_by="pm",
        confirmed_at=datetime(2026, 5, 20, 12, 6, tzinfo=timezone.utc),
        linked_claim_id="claim-001",
    )
    store.upsert_hypothesis(hypothesis)

    challenge = RealityChallenge(
        id="challenge-001",
        program_id="acme",
        hypothesis_id="hyp-001",
        assertion_id="assertion-001",
        observation_id=None,
        challenge_kind=ChallengeKind.THRESHOLD_BREACH,
        observed_value=120.0,
        expected_value=150.0,
        delta_magnitude=2.0,
        severity=ChallengeSeverity.WARN,
        source="kusto:binding-001",
        detected_at=datetime(2026, 5, 20, 12, 10, tzinfo=timezone.utc),
        current_state=ChallengeState.OPEN,
    )
    store.upsert_challenge(challenge)

    health = MetricBindingHealth(
        program_id="acme",
        binding_id="binding-001",
        metric_id="acme.cluster_count",
        last_success_at=datetime(2026, 5, 20, 12, 0, tzinfo=timezone.utc),
        last_attempt_at=datetime(2026, 5, 20, 12, 10, tzinfo=timezone.utc),
        last_successful_observation_at=datetime(2026, 5, 20, 12, 0, tzinfo=timezone.utc),
        last_failure_at=None,
        consecutive_failures=0,
        is_degraded=False,
    )
    store.upsert_binding_health(health)

    assert store.get_metric_source_binding(binding.binding_id) == binding
    assert store.get_telemetry_assertion(assertion.id) == assertion
    assert store.get_hypothesis(hypothesis.id) == hypothesis
    assert store.get_challenge(challenge.id) == challenge
    assert store.get_binding_health(binding.binding_id) == health


def test_reality_store_round_trips_composite_assertion(tmp_path: Path) -> None:
    store = RealityStore("acme", db_root=tmp_path / "reality-root")
    store.initialize()

    composite = CompositeAssertion(
        id="composite-001",
        program_id="acme",
        operator=CompositeAssertionOperator.AND,
        child_assertion_ids=("assertion-001", "assertion-002"),
        description="Both readiness guards must hold.",
        linked_hypothesis_id="hyp-001",
    )

    store.upsert_composite_assertion(composite)

    assert store.get_composite_assertion(composite.id) == composite
    assert store.list_active_composite_assertions() == (composite,)


def test_write_metric_observation_late_correction_preserves_identity(tmp_path: Path) -> None:
    store = RealityStore("acme", db_root=tmp_path / "reality-root")
    store.initialize()
    store.upsert_metric_source_binding(
        MetricSourceBinding(
            binding_id="binding-001",
            metric_id="acme.cluster_count",
            program_id="acme",
            source_kind="kusto",
            kql_template="Metrics | summarize count()",
            result_column="Count",
        )
    )

    original = MetricObservation(
        observation_id="obs-001",
        program_id="acme",
        metric_id="acme.cluster_count",
        dimensions_json='{"region":"eastus2"}',
        measurement_period_start=datetime(2026, 5, 19, 0, 0, tzinfo=timezone.utc),
        measurement_period_end=datetime(2026, 5, 19, 23, 59, tzinfo=timezone.utc),
        observed_at=datetime(2026, 5, 20, 12, 0, tzinfo=timezone.utc),
        value_num=148.0,
        value_text=None,
        sample_count=1,
        quality_state=MetricQualityState.OK,
        source_binding_id="binding-001",
        binding_version=1,
    )
    inserted_id = store.write_metric_observation(original)

    corrected = MetricObservation(
        observation_id="obs-999",
        program_id="acme",
        metric_id="acme.cluster_count",
        dimensions_json='{"region":"eastus2"}',
        measurement_period_start=datetime(2026, 5, 19, 0, 0, tzinfo=timezone.utc),
        measurement_period_end=datetime(2026, 5, 19, 23, 59, tzinfo=timezone.utc),
        observed_at=datetime(2026, 5, 20, 13, 0, tzinfo=timezone.utc),
        value_num=152.0,
        value_text=None,
        sample_count=1,
        quality_state=MetricQualityState.OK,
        source_binding_id="binding-001",
        binding_version=1,
    )
    corrected_id = store.write_metric_observation(corrected, corrected_reason="late source correction")

    observations = store.list_metric_observations("acme.cluster_count")

    assert inserted_id == "obs-001"
    assert corrected_id == "obs-001"
    assert len(observations) == 1
    assert observations[0].observation_id == "obs-001"
    assert observations[0].value_num == 152.0
    assert observations[0].quality_state == MetricQualityState.LATE_CORRECTED
    assert observations[0].corrected_reason == "late source correction"

def _seed_single_observation(store: RealityStore, *, program_id: str, metric_id: str, value: float) -> None:
    store.initialize()
    store.upsert_metric_source_binding(
        MetricSourceBinding(
            binding_id="binding-obs",
            metric_id=metric_id,
            program_id=program_id,
            source_kind="kusto",
            kql_template="Metrics | summarize count()",
            result_column="Count",
        )
    )
    store.write_metric_observation(
        MetricObservation(
            observation_id="obs-latest",
            program_id=program_id,
            metric_id=metric_id,
            dimensions_json="{}",
            measurement_period_start=datetime(2026, 5, 19, 0, 0, tzinfo=timezone.utc),
            measurement_period_end=datetime(2026, 5, 19, 23, 59, tzinfo=timezone.utc),
            observed_at=datetime(2026, 5, 20, 12, 0, tzinfo=timezone.utc),
            value_num=value,
            value_text=None,
            sample_count=1,
            quality_state=MetricQualityState.OK,
            source_binding_id="binding-obs",
            binding_version=1,
        )
    )


def test_read_latest_metric_observation_accepts_matching_program_id(tmp_path: Path) -> None:
    store = RealityStore("acme", db_root=tmp_path / "reality-root")
    _seed_single_observation(store, program_id="acme", metric_id="acme.cluster_count", value=200.0)

    # Passing the matching program_id is an explicit, allowed assertion.
    observation = store.read_latest_metric_observation("acme.cluster_count", program_id="acme")
    assert observation is not None
    assert observation.value_num == 200.0
    # Omitting it preserves backward-compatible behavior.
    assert store.read_latest_metric_observation("acme.cluster_count") is not None


def test_read_latest_metric_observation_rejects_mismatched_program_id(tmp_path: Path) -> None:
    import pytest

    store = RealityStore("acme", db_root=tmp_path / "reality-root")
    _seed_single_observation(store, program_id="acme", metric_id="acme.cluster_count", value=200.0)

    # A mismatched program_id must fail loudly rather than silently returning acme data.
    with pytest.raises(ValueError):
        store.read_latest_metric_observation("acme.cluster_count", program_id="contoso")
