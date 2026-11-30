from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path

import pytest

from src.core import readiness_engine
from src.core.readiness_engine import (
  ReadinessConfig,
  ReadinessDimensionConfig,
  ReadinessFetchLoaders,
  ReadinessPassCondition,
  ReadinessSourceConfig,
  build_readiness_snapshot,
  load_readiness_config,
  load_readiness_snapshot,
  write_readiness_snapshot,
)
from src.core.models_v2 import Dependency, DependencyScheduleStatus, DependencyStatus, DependencyType, RiskCategory, RiskEntry, RiskImpact, RiskProbability, RiskStatus


def test_build_readiness_snapshot_writes_signed_snapshot_and_rejects_tampering(tmp_path: Path) -> None:
  programs_root = tmp_path / "programs"
  snapshot = build_readiness_snapshot(
    "demo",
    ReadinessConfig(
      program_id="demo",
      snapshot_max_age_days=7,
      dimensions=(
        ReadinessDimensionConfig(
          id="rollback_plan",
          name="Rollback plan",
          gate_id="QG-RD4",
          source=ReadinessSourceConfig(
            type="manual_attestation",
            attested_at=date(2026, 5, 18),
            attested_by="operator",
          ),
          pass_condition=ReadinessPassCondition(kind="attested_within_days", days=30),
        ),
        ReadinessDimensionConfig(
          id="compliance-attestation",
          name="Compliance attestation",
          gate_id="QG-RD-compliance-attestation",
          source=ReadinessSourceConfig(
            type="manual_attestation",
            attested_at=date(2026, 3, 1),
            attested_by="owner",
          ),
          pass_condition=ReadinessPassCondition(kind="attested_within_days", days=30),
        ),
      ),
    ),
    loaders=ReadinessFetchLoaders(),
    fetched_at=datetime(2026, 5, 20, 15, 30, tzinfo=timezone.utc),
  )

  snapshot_path = write_readiness_snapshot("demo", snapshot, programs_root=programs_root)
  loaded = load_readiness_snapshot("demo", programs_root=programs_root)

  assert loaded.snapshot is not None
  assert loaded.snapshot.passed_count == 1
  assert loaded.snapshot.total_count == 2
  assert loaded.snapshot.dimensions[1].gate_id == "QG-RD-compliance-attestation"
  assert not loaded.warnings

  tampered = snapshot_path.read_text(encoding="utf-8").replace("2d old", "3d old")
  snapshot_path.write_text(tampered, encoding="utf-8")

  tampered_load = load_readiness_snapshot("demo", programs_root=programs_root)

  assert tampered_load.snapshot is None
  assert tampered_load.warnings
  assert "hash mismatch" in tampered_load.warnings[0].lower()


def test_build_readiness_snapshot_default_fact_loaders_use_program_facts(monkeypatch) -> None:
  dependency_snapshot = object()
  risk_snapshot = object()
  dependency = Dependency(
    id="dep-1",
    from_program_id="demo",
    from_workstream_id="acme",
    from_item_id=None,
    from_milestone_id=None,
    to_program_id="partner",
    to_workstream_id="buildouts",
    to_item_id=None,
    to_milestone_id=None,
    dependency_type=DependencyType.BLOCKS,
    risk_if_broken="Partner rollout slips.",
    mitigation=None,
    status=DependencyStatus.ACTIVE,
    owner_alias="owner",
    resolution_path="cross_org_compute_exn",
    planned_resolution_date=None,
    schedule_status=DependencyScheduleStatus.OK,
  )
  risk = RiskEntry(
    id="risk-1",
    program_id="demo",
    title="Launch blocker",
    description="Readiness blocker remains open.",
    probability=RiskProbability.LIKELY,
    impact=RiskImpact.HIGH,
    category=RiskCategory.SCHEDULE,
    owner_alias="operator",
    mitigation_plan=None,
    mitigation_due_date=None,
    linked_workstream_ids=("acme",),
    linked_work_item_ids=(),
    linked_milestone_ids=(),
    linked_claim_ids=(),
    linked_action_ids=(),
    status=RiskStatus.OPEN,
    identified_date=date(2026, 5, 1),
    identified_in_vertex_issue=77,
    last_reviewed_date=date(2026, 5, 19),
    entity_refs=("WI:900001",),
  )
  captured: list[tuple[str, tuple[str, ...]]] = []

  def _load_program_facts(program_id: str, *, programs_root: Path, fact_types: tuple[str, ...]):
    captured.append((program_id, fact_types))
    if fact_types == ("dependency.link",):
      return dependency_snapshot
    if fact_types == ("risk.entry",):
      return risk_snapshot
    raise AssertionError(f"unexpected fact_types: {fact_types}")

  monkeypatch.setattr(readiness_engine, "load_program_facts", _load_program_facts)
  monkeypatch.setattr(
    readiness_engine,
    "project_dependencies",
    lambda snapshot: (dependency,) if snapshot is dependency_snapshot else (),
  )
  monkeypatch.setattr(
    readiness_engine,
    "project_risk_entries",
    lambda snapshot: (risk,) if snapshot is risk_snapshot else (),
  )

  snapshot = build_readiness_snapshot(
    "demo",
    ReadinessConfig(
      program_id="demo",
      snapshot_max_age_days=7,
      dimensions=(
        ReadinessDimensionConfig(
          id="dependency_health",
          name="Dependency health",
          gate_id="QG-RD2",
          source=ReadinessSourceConfig(type="dependency_health"),
          pass_condition=ReadinessPassCondition(kind="no_high_risk_first_hop"),
        ),
        ReadinessDimensionConfig(
          id="support_handoff_complete",
          name="Support handoff complete",
          gate_id="QG-RD7",
          source=ReadinessSourceConfig(type="workstream_risk", workstream_id="acme"),
          pass_condition=ReadinessPassCondition(kind="max_risk_level", risk_level="medium"),
        ),
      ),
    ),
    loaders=ReadinessFetchLoaders(),
    fetched_at=datetime(2026, 5, 20, 15, 30, tzinfo=timezone.utc),
  )

  assert [result.source_type for result in snapshot.dimensions] == ["dependency_health", "workstream_risk"]
  assert captured == [
    ("demo", ("dependency.link",)),
    ("demo", ("risk.entry",)),
  ]


def test_load_readiness_config_and_build_snapshot_supports_workstream_risk(tmp_path: Path) -> None:
  programs_root = tmp_path / "programs"
  program_dir = programs_root / "demo"
  program_dir.mkdir(parents=True)
  (program_dir / "readiness.yaml").write_text(
    """schema_version: \"1.0\"
snapshot_max_age_days: 7
dimensions:
  support_handoff_complete:
    source:
      type: workstream_risk
      workstream_id: acme
    pass_condition:
      kind: max_risk_level
      risk_level: medium
""",
    encoding="utf-8",
  )

  config = load_readiness_config("demo", programs_root=programs_root)
  snapshot = build_readiness_snapshot(
    "demo",
    config,
    loaders=ReadinessFetchLoaders(
      load_risk_entries=lambda: (
        RiskEntry(
          id="risk-1",
          program_id="demo",
          title="Launch blocker",
          description="Readiness blocker remains open.",
          probability=RiskProbability.LIKELY,
          impact=RiskImpact.HIGH,
          category=RiskCategory.SCHEDULE,
          owner_alias="operator",
          mitigation_plan=None,
          mitigation_due_date=None,
          linked_workstream_ids=("acme",),
          linked_work_item_ids=(),
          linked_milestone_ids=(),
          linked_claim_ids=(),
          linked_action_ids=(),
          status=RiskStatus.OPEN,
          identified_date=date(2026, 5, 1),
          identified_in_vertex_issue=77,
          last_reviewed_date=date(2026, 5, 19),
          entity_refs=("WI:900001",),
        ),
      ),
    ),
    fetched_at=datetime(2026, 5, 20, 15, 30, tzinfo=timezone.utc),
  )

  assert config.dimensions[0].source.workstream_id == "acme"
  assert config.dimensions[0].pass_condition.risk_level == "medium"
  assert snapshot.dimensions[0].source_type == "workstream_risk"
  assert not snapshot.dimensions[0].passed
  assert snapshot.dimensions[0].observed_value == "high"
  assert snapshot.dimensions[0].details == {
    "workstream_id": "acme",
    "risk_level": "high",
    "threshold_risk_level": "medium",
    "risk_ids": ["risk-1"],
  }


@pytest.mark.operator
def test_nova_readiness_config_covers_full_default_rd_gate_series() -> None:
  programs_root = Path(__file__).resolve().parents[2] / "programs"
  if not (programs_root / "acme" / "readiness.yaml").exists():
      import pytest
      pytest.skip("Requires local acme readiness config data")

  config = load_readiness_config("acme", programs_root=programs_root)

  assert [dimension.id for dimension in config.dimensions[:8]] == [
    "slo_definition_complete",
    "dependency_health",
    "observability_coverage",
    "rollback_plan",
    "capacity_validation",
    "incident_response_owner",
    "support_handoff_complete",
    "dora_change_fail_rate",
  ]
  assert [dimension.gate_id for dimension in config.dimensions[:8]] == [
    "QG-RD1",
    "QG-RD2",
    "QG-RD3",
    "QG-RD4",
    "QG-RD5",
    "QG-RD6",
    "QG-RD7",
    "QG-RD8",
  ]
  assert [dimension.id for dimension in config.dimensions[8:]] == [
    "recent_incident_learning",
    "platform_launch_risk",
    "exd_pilot_readiness_risk",
  ]
  assert {
    dimension.id: dimension.source.query_id
    for dimension in config.dimensions
    if dimension.source.type == "kusto_query"
  } == {
    "observability_coverage": "readiness_observability_coverage",
    "capacity_validation": "readiness_capacity_headroom",
    "dora_change_fail_rate": "readiness_dora_fail_rate",
  }


def test_build_readiness_snapshot_dependency_health_highlights_cross_org_failures() -> None:
  snapshot = build_readiness_snapshot(
    "demo",
    ReadinessConfig(
      program_id="demo",
      snapshot_max_age_days=7,
      dimensions=(
        ReadinessDimensionConfig(
          id="dependency_health",
          name="Dependency health",
          gate_id="QG-RD2",
          source=ReadinessSourceConfig(type="dependency_health"),
          pass_condition=ReadinessPassCondition(kind="no_high_risk_first_hop"),
        ),
      ),
    ),
    loaders=ReadinessFetchLoaders(
      load_dependencies=lambda: (
        Dependency(
          id="dep-cross-org",
          from_program_id="demo",
          from_workstream_id="acme",
          from_item_id=None,
          from_milestone_id=None,
          to_program_id="partner",
          to_workstream_id="buildouts",
          to_item_id=None,
          to_milestone_id=None,
          dependency_type=DependencyType.BLOCKS,
          risk_if_broken="Partner rollout slips.",
          mitigation=None,
          status=DependencyStatus.ACTIVE,
          owner_alias="owner",
          resolution_path="cross_org_compute_exn",
          planned_resolution_date=None,
          schedule_status=DependencyScheduleStatus.BLOCKED,
        ),
      ),
    ),
    fetched_at=datetime(2026, 5, 20, 15, 30, tzinfo=timezone.utc),
  )

  result = snapshot.dimensions[0]

  assert result.source_type == "dependency_health"
  assert not result.passed
  assert result.observed_value == "1 at-risk (1 cross-org)"
  assert "including 1 cross-org dependency" in result.summary
  assert result.details == {
    "failing_dependency_ids": ["dep-cross-org"],
    "cross_org_failing_dependency_ids": ["dep-cross-org"],
  }


def _write_readiness_artifact(program_dir: Path, ref: str, payload: dict[str, object]) -> str:
  path = program_dir / ref
  path.parent.mkdir(parents=True, exist_ok=True)
  content = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
  path.write_bytes(content)
  return f"sha256:{hashlib.sha256(content).hexdigest()}"


def _write_offline_readiness_case(program_dir: Path) -> None:
  scope_hashes = (
    _write_readiness_artifact(
      program_dir,
      "evidence/scope-ado.json",
      {
        "source": "ado",
        "scope_id": "sample_delivery",
        "query_id": "query-17",
        "query_hash": "sha256:scope17",
        "available": True,
      },
    ),
    _write_readiness_artifact(
      program_dir,
      "evidence/scope-kusto.json",
      {
        "source": "kusto",
        "scope_id": "sample_release",
        "query_id": "query-kpi",
        "query_hash": "sha256:kpi17",
        "available": True,
      },
    ),
  )
  approval_hash = _write_readiness_artifact(
    program_dir,
    "approvals/summary.json",
    {
      "feature": "summary",
      "model_id": "vertex-model-1",
      "deployment_id": "vertex-summary-1",
      "approved": True,
    },
  )
  shadow_hash = _write_readiness_artifact(
    program_dir,
    "shadow/cycle-7.json",
    {
      "artifact_type": "ai_shadow",
      "mode": "shadow",
      "released": True,
      "ai_run_id": "run-7",
      "content_sha256": "sha256:shadow7",
      "deployment_ids": ["vertex-summary-1"],
    },
  )
  cycle_hash = _write_readiness_artifact(
    program_dir,
    "evidence/cycle-7.json",
    {
      "status": "complete",
      "shadow_artifact_ref": "shadow/cycle-7.json",
      "measured_cycle_seconds": 12.5,
    },
  )
  (program_dir / "readiness.yaml").write_text(
    f"""
schema_version: "1.0"
dimensions:
  sample_offline_readiness:
    name: Optional source offline readiness
    gate_id: QG-RELO-W3.8
    source:
      type: offline_readiness
      source_scopes:
        - source: ado
          scope_id: sample_delivery
          query_id: query-17
          query_hash: sha256:scope17
          evidence_ref: evidence/scope-ado.json
          evidence_sha256: {scope_hashes[0]}
        - source: kusto
          scope_id: sample_release
          query_id: query-kpi
          query_hash: sha256:kpi17
          evidence_ref: evidence/scope-kusto.json
          evidence_sha256: {scope_hashes[1]}
      deployment_references:
        - feature: summary
          model_id: vertex-model-1
          deployment_id: vertex-summary-1
          approval_ref: approvals/summary.json
          approval_sha256: {approval_hash}
      shadow_artifact_ref: shadow/cycle-7.json
      shadow_artifact_sha256: {shadow_hash}
      measured_cycle_ref: evidence/cycle-7.json
      measured_cycle_sha256: {cycle_hash}
    pass_condition:
      kind: offline_readiness_complete
""".lstrip(),
    encoding="utf-8",
  )


def test_offline_readiness_requires_exact_approved_shadow_cycle_evidence(tmp_path: Path) -> None:
  programs_root = tmp_path / "programs"
  program_dir = programs_root / "sample"
  program_dir.mkdir(parents=True)
  _write_offline_readiness_case(program_dir)

  config = load_readiness_config("sample", programs_root=programs_root)
  snapshot = build_readiness_snapshot(
    "sample",
    config,
    loaders=ReadinessFetchLoaders(),
    fetched_at=datetime(2026, 7, 20, 12, 0, tzinfo=timezone.utc),
  )

  result = snapshot.dimensions[0]
  assert result.passed is True
  assert result.status == "green"
  assert [
    {
      key: value
      for key, value in scope.items()
      if key != "evidence_sha256"
    }
    for scope in result.details["source_scopes"]
  ] == [
    {
      "source": "ado",
      "scope_id": "sample_delivery",
      "query_id": "query-17",
      "query_hash": "sha256:scope17",
      "evidence_ref": "evidence/scope-ado.json",
    },
    {
      "source": "kusto",
      "scope_id": "sample_release",
      "query_id": "query-kpi",
      "query_hash": "sha256:kpi17",
      "evidence_ref": "evidence/scope-kusto.json",
    },
  ]
  assert result.details["deployment_references"][0]["approval_ref"] == "approvals/summary.json"
  assert result.evidence_refs == (
    "ado:sample_delivery",
    "kusto:sample_release",
    "shadow/cycle-7.json",
    "evidence/cycle-7.json",
  )


@pytest.mark.parametrize(
  ("artifact_ref", "payload", "expected_blocker"),
  (
    (
      "evidence/scope-ado.json",
      {"source": "ado", "scope_id": "wrong", "query_id": "query-17", "query_hash": "sha256:scope17", "available": True},
      "source scope evidence invalid",
    ),
    (
      "approvals/summary.json",
      {"feature": "summary", "model_id": "vertex-model-1", "deployment_id": "vertex-summary-1", "approved": False},
      "deployment approval evidence invalid",
    ),
    (
      "shadow/cycle-7.json",
      {"artifact_type": "ai_shadow", "mode": "shadow", "released": False, "ai_run_id": "run-7", "content_sha256": "sha256:x"},
      "shadow artifact unavailable",
    ),
    (
      "evidence/cycle-7.json",
      {"status": "complete", "shadow_artifact_ref": "shadow/wrong.json", "measured_cycle_seconds": 12.5},
      "measured cycle evidence missing",
    ),
  ),
)
def test_offline_readiness_never_passes_without_every_qualification(
  tmp_path: Path, artifact_ref: str, payload: dict[str, object], expected_blocker: str,
) -> None:
  programs_root = tmp_path / "programs"
  program_dir = programs_root / "sample"
  program_dir.mkdir(parents=True)
  _write_offline_readiness_case(program_dir)
  (program_dir / artifact_ref).write_text(
    json.dumps(payload, sort_keys=True, separators=(",", ":")), encoding="utf-8"
  )

  snapshot = build_readiness_snapshot(
    "sample",
    load_readiness_config("sample", programs_root=programs_root),
    loaders=ReadinessFetchLoaders(),
    fetched_at=datetime(2026, 7, 20, 12, 0, tzinfo=timezone.utc),
  )

  result = snapshot.dimensions[0]
  assert result.passed is False
  assert result.status == "red"
  assert result.observed_value == "blocked"
  assert expected_blocker in result.details["blockers"]


@pytest.mark.parametrize(
  ("field", "value", "message"),
  [
    ("source_scopes", {}, "source_scopes must be a list"),
    ("source_scopes", ["bad"], r"source_scopes\[0\] must be a mapping"),
    ("deployment_references", {}, "deployment_references must be a list"),
    ("deployment_references", ["bad"], r"deployment_references\[0\] must be a mapping"),
  ],
)
def test_offline_readiness_parser_rejects_invalid_collection_shapes(
  tmp_path: Path,
  field: str,
  value: object,
  message: str,
) -> None:
  program_dir = tmp_path / "programs" / "sample"
  program_dir.mkdir(parents=True)
  document = {
    "schema_version": "1.0",
    "dimensions": {
      "offline": {
        "source": {
          "type": "offline_readiness",
          field: value,
        },
        "pass_condition": {"kind": "offline_readiness_complete"},
      },
    },
  }
  (program_dir / "readiness.yaml").write_text(
    __import__("yaml").safe_dump(document, sort_keys=False),
    encoding="utf-8",
  )

  with pytest.raises(readiness_engine.ConfigError, match=message):
    load_readiness_config("sample", programs_root=tmp_path / "programs")


def test_offline_readiness_parser_requires_nonempty_scope_fields(tmp_path: Path) -> None:
  program_dir = tmp_path / "programs" / "sample"
  program_dir.mkdir(parents=True)
  (program_dir / "readiness.yaml").write_text(
    """schema_version: "1.0"
dimensions:
  offline:
    source:
      type: offline_readiness
      source_scopes:
        - source: ado
          scope_id: ""
          query_id: q
          query_hash: h
          evidence_ref: e
          evidence_sha256: d
    pass_condition:
      kind: offline_readiness_complete
""",
    encoding="utf-8",
  )

  with pytest.raises(readiness_engine.ConfigError, match="entry 0 is missing scope_id"):
    load_readiness_config("sample", programs_root=tmp_path / "programs")


def test_offline_readiness_reports_missing_duplicate_unavailable_and_unapproved(
  tmp_path: Path,
) -> None:
  program_dir = tmp_path / "programs" / "sample"
  program_dir.mkdir(parents=True)
  _write_offline_readiness_case(program_dir)
  config = load_readiness_config("sample", programs_root=program_dir.parent)
  original = config.dimensions[0]

  missing = replace(
    config,
    dimensions=(
      replace(
        original,
        source=replace(original.source, source_scopes=(), deployment_references=()),
      ),
    ),
  )
  missing_result = build_readiness_snapshot(
    "sample", missing, loaders=ReadinessFetchLoaders(),
    fetched_at=datetime(2026, 7, 20, 12, 0, tzinfo=timezone.utc),
  ).dimensions[0]
  assert "source scopes missing" in missing_result.details["blockers"]
  assert "deployment references missing" in missing_result.details["blockers"]

  duplicate = replace(
    config,
    dimensions=(
      replace(
        original,
        source=replace(
          original.source,
          source_scopes=(original.source.source_scopes[0], original.source.source_scopes[0]),
        ),
      ),
    ),
  )
  duplicate_result = build_readiness_snapshot(
    "sample", duplicate, loaders=ReadinessFetchLoaders(),
    fetched_at=datetime(2026, 7, 20, 12, 0, tzinfo=timezone.utc),
  ).dimensions[0]
  assert "duplicate source scopes" in duplicate_result.details["blockers"]

  scope_payload = {
    "source": "ado",
    "scope_id": "sample_delivery",
    "query_id": "query-17",
    "query_hash": "sha256:scope17",
    "available": False,
  }
  scope_hash = _write_readiness_artifact(program_dir, "evidence/scope-ado.json", scope_payload)
  scope = replace(original.source.source_scopes[0], evidence_sha256=scope_hash)
  approval_payload = {
    "feature": "summary",
    "model_id": "vertex-model-1",
    "deployment_id": "vertex-summary-1",
    "approved": False,
  }
  approval_hash = _write_readiness_artifact(program_dir, "approvals/summary.json", approval_payload)
  approval = replace(original.source.deployment_references[0], approval_sha256=approval_hash)
  unavailable = replace(
    config,
    dimensions=(
      replace(
        original,
        source=replace(
          original.source,
          source_scopes=(scope, original.source.source_scopes[1]),
          deployment_references=(approval,),
        ),
      ),
    ),
  )
  unavailable_result = build_readiness_snapshot(
    "sample", unavailable, loaders=ReadinessFetchLoaders(),
    fetched_at=datetime(2026, 7, 20, 12, 0, tzinfo=timezone.utc),
  ).dimensions[0]
  assert "unavailable source scopes" in unavailable_result.details["blockers"]
  assert "unapproved deployment references" in unavailable_result.details["blockers"]


@pytest.mark.parametrize(
  ("artifact_ref", "digest", "content"),
  [
    ("../outside.json", "sha256:" + "0" * 64, b"{}"),
    ("missing.json", "not-sha256", b"{}"),
    ("missing.json", "sha256:" + "0" * 64, None),
    ("evidence.json", "sha256:" + "0" * 64, b"{}"),
    ("invalid.json", "sha256:" + hashlib.sha256(b"[not-json]").hexdigest(), b"[not-json]"),
    ("list.json", "sha256:" + hashlib.sha256(b"[]").hexdigest(), b"[]"),
  ],
)
def test_verified_readiness_artifact_rejects_unsafe_or_invalid_inputs(
  tmp_path: Path,
  artifact_ref: str,
  digest: str,
  content: bytes | None,
) -> None:
  if content is not None and artifact_ref in {"evidence.json", "invalid.json", "list.json"}:
    (tmp_path / artifact_ref).write_bytes(content)

  payload, valid = readiness_engine._load_verified_readiness_artifact(
    program_root=tmp_path,
    artifact_ref=artifact_ref,
    expected_sha256=digest,
  )

  assert payload is None
  assert valid is False


@pytest.mark.parametrize(
  ("collection", "entry"),
  (
    ("source_scopes", [{"source": "ado"}]),
    ("deployment_references", [{"feature": "summary"}]),
  ),
)
def test_offline_readiness_parser_rejects_missing_exact_identity(
  tmp_path: Path, collection: str, entry: list[dict[str, str]],
) -> None:
  program_dir = tmp_path / "sample"
  program_dir.mkdir()
  (program_dir / "readiness.yaml").write_text(
    json.dumps(
      {
        "schema_version": "1.0",
        "dimensions": {
          "offline": {
            "source": {"type": "offline_readiness", collection: entry},
            "pass_condition": {"kind": "offline_readiness_complete"},
          }
        },
      }
    ),
    encoding="utf-8",
  )

  with pytest.raises(readiness_engine.ConfigError, match="missing"):
    load_readiness_config("sample", programs_root=tmp_path)


def test_offline_readiness_rejects_unsupported_kind_and_missing_artifact_root(
  tmp_path: Path,
) -> None:
  program_dir = tmp_path / "sample"
  program_dir.mkdir()
  _write_offline_readiness_case(program_dir)
  config = load_readiness_config("sample", programs_root=tmp_path)
  dimension = config.dimensions[0]

  with pytest.raises(readiness_engine.ConfigError, match="unsupported offline-readiness"):
    readiness_engine._evaluate_offline_readiness_dimension(
      replace(
        dimension,
        pass_condition=replace(
          dimension.pass_condition, kind="not_offline_readiness_complete"
        ),
      )
    )
  with pytest.raises(readiness_engine.ConfigError, match="no artifact root"):
    readiness_engine._evaluate_offline_readiness_dimension(
      replace(dimension, source=replace(dimension.source, artifact_root=None))
    )


def test_offline_readiness_reports_missing_duplicate_and_unavailable_scope_branches(
  tmp_path: Path,
) -> None:
  program_dir = tmp_path / "sample"
  program_dir.mkdir()
  _write_offline_readiness_case(program_dir)
  dimension = load_readiness_config(
    "sample", programs_root=tmp_path
  ).dimensions[0]
  duplicated = replace(
    dimension.source,
    source_scopes=(dimension.source.source_scopes[0],) * 2,
    deployment_references=(),
  )
  scope_artifact = program_dir / duplicated.source_scopes[0].evidence_ref
  scope_artifact.write_text(
    json.dumps(
      {
        "source": "ado",
        "scope_id": "sample_delivery",
        "query_id": "query-17",
        "query_hash": "sha256:scope17",
        "available": False,
      },
      sort_keys=True,
      separators=(",", ":"),
    ),
    encoding="utf-8",
  )
  changed_hash = "sha256:" + hashlib.sha256(scope_artifact.read_bytes()).hexdigest()
  unavailable_scope = replace(
    duplicated.source_scopes[0], evidence_sha256=changed_hash
  )
  duplicated = replace(
    duplicated,
    source_scopes=(unavailable_scope, unavailable_scope),
  )

  result = readiness_engine._evaluate_offline_readiness_dimension(
    replace(dimension, source=duplicated)
  )

  assert "duplicate source scopes" in result.details["blockers"]
  assert "unavailable source scopes" in result.details["blockers"]
  assert "deployment references missing" in result.details["blockers"]


def test_offline_readiness_reports_explicit_unapproved_deployment_followup(
  tmp_path: Path,
) -> None:
  program_dir = tmp_path / "sample"
  program_dir.mkdir()
  _write_offline_readiness_case(program_dir)
  dimension = load_readiness_config(
    "sample", programs_root=tmp_path
  ).dimensions[0]
  approval = program_dir / dimension.source.deployment_references[0].approval_ref
  approval.write_text(
    json.dumps(
      {
        "feature": "summary",
        "model_id": "vertex-model-1",
        "deployment_id": "vertex-summary-1",
        "approved": False,
      },
      sort_keys=True,
      separators=(",", ":"),
    ),
    encoding="utf-8",
  )
  reference = replace(
    dimension.source.deployment_references[0],
    approval_sha256="sha256:" + hashlib.sha256(approval.read_bytes()).hexdigest(),
  )
  result = readiness_engine._evaluate_offline_readiness_dimension(
    replace(
      dimension,
      source=replace(
        dimension.source,
        deployment_references=(reference,),
      ),
    )
  )

  assert result.details["unapproved_deployment_references"] == [
    "summary:vertex-summary-1"
  ]
  assert "unapproved deployment references" in result.details["blockers"]


@pytest.mark.parametrize(
  ("artifact_ref", "expected_sha256", "raw"),
  (
    ("", "sha256:x", None),
    ("../outside.json", "sha256:x", None),
    ("missing.json", "sha256:x", None),
    ("evidence.json", "", None),
    ("evidence.json", "plain-digest", b"{}"),
    ("evidence.json", "sha256:wrong", b"{}"),
    ("evidence.json", None, b"\xff"),
    ("evidence.json", None, b"[]"),
    ("evidence.json", None, b'{"valid":true}'),
  ),
)
def test_readiness_artifact_verifier_rejects_unsafe_or_invalid_content_followup(
  tmp_path: Path,
  artifact_ref: str,
  expected_sha256: str | None,
  raw: bytes | None,
) -> None:
  if raw is not None:
    (tmp_path / "evidence.json").write_bytes(raw)
  digest = expected_sha256
  if expected_sha256 is None:
    digest = "sha256:" + hashlib.sha256(raw or b"").hexdigest()

  payload, valid = readiness_engine._load_verified_readiness_artifact(
    program_root=tmp_path,
    artifact_ref=artifact_ref,
    expected_sha256=digest or "",
  )

  if raw == b'{"valid":true}':
    assert valid is True
    assert payload == {"valid": True}
  else:
    assert valid is False
    assert payload is None