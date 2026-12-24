from __future__ import annotations

import ast
import json
from dataclasses import FrozenInstanceError, asdict, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.support.confirm_test_flow import confirm_test_flow  # noqa: F401
from typer import BadParameter

from src.commands import confirm
from src.commands.confirm_stages import draft_loaders
from src.commands.confirm_stages.deserialization import deserialize_retained_blocking_charts
from src.core.exceptions import ConfigError
from src.core.manifest_writer import hash_jsonable
from src.core.overrides_store import OverridesDocument
from src.core.quality_gates import evaluate_chart_gates
from tests.unit.test_run_evidence_contracts import _capture, _wire


def _manifest(root: Path, payload: object) -> Path:
    path = root / "fixture" / "publications" / "fixture" / "issue_007" / "issue_007.manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, dict):
        payload = {"config_hash": hash_jsonable({}), **payload}
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_capture_reads_one_revision_for_identity_and_both_metadata_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = {"manifest_id": "first", "config_hash": hash_jsonable({"revision": "first"}), "qg_results": {"QG-21": False}, "metadata": {"ai_safety": {"revision": "first"}, "draft_readiness": {"revision": "first"}}}
    second = {"manifest_id": "second", "config_hash": hash_jsonable({"revision": "second"}), "qg_results": {"QG-22": False}, "metadata": {"ai_safety": {"revision": "second"}, "draft_readiness": {"revision": "second"}}}
    path = _manifest(tmp_path, first)
    original = Path.read_text
    reads = []

    def read_text(self: Path, encoding: str | None = None, errors: str | None = None) -> str:
        text = original(self, encoding=encoding, errors=errors)
        if self == path:
            reads.append(self)
            path.write_text(json.dumps(second), encoding="utf-8")
        return text

    monkeypatch.setattr(Path, "read_text", read_text)
    captured = draft_loaders.load_confirm_draft_manifest("fixture", 7, draft_state={}, programs_root=tmp_path)
    assert captured.manifest_id == "first"
    assert captured.config_hash == first["config_hash"]
    assert captured.ai_safety == {"revision": "first"}
    assert captured.draft_readiness == {"revision": "first"}
    assert captured.chart_hard_gate_failures == ("QG-21",)
    assert reads == [path]
    with pytest.raises(FrozenInstanceError):
        setattr(captured, "manifest_id", "changed")
    newer = draft_loaders.load_confirm_draft_manifest("fixture", 7, draft_state={}, programs_root=tmp_path)
    assert newer.manifest_id == "second"
    assert newer.config_hash == second["config_hash"]
    assert newer.chart_hard_gate_failures == ("QG-22",)
    assert reads == [path, path]


@pytest.mark.parametrize("payload", [
    [], {"manifest_id": 1}, {"manifest_id": " "}, {"manifest_id": "id", "metadata": []},
    {"manifest_id": "id", "metadata": {"ai_safety": False}},
    {"manifest_id": "id", "metadata": {"draft_readiness": []}},
])
def test_invalid_capture_is_required_and_explicit(tmp_path: Path, payload: object) -> None:
    _manifest(tmp_path, payload)
    with pytest.raises(BadParameter):
        draft_loaders.load_confirm_draft_manifest("fixture", 7, draft_state={}, programs_root=tmp_path)


@pytest.mark.parametrize("metadata", [None, {}, {"ai_safety": None, "draft_readiness": None}])
def test_capture_preserves_optional_legacy_metadata(tmp_path: Path, metadata: object) -> None:
    with pytest.raises(BadParameter):
        draft_loaders.load_confirm_draft_manifest("fixture", 7, draft_state={}, programs_root=tmp_path)
    _manifest(tmp_path, {"manifest_id": "id", "metadata": metadata})
    captured = draft_loaders.load_confirm_draft_manifest("fixture", 7, draft_state={}, programs_root=tmp_path)
    assert captured.manifest_id == "id"
    assert captured.ai_safety is None
    assert captured.draft_readiness is None
    assert captured.milestone_assessments is None
    assert captured.milestone_trajectory_snapshot is None


@pytest.mark.parametrize("qg_results", [None, [], "invalid", {"QG-21": 0}, {"QG-22": None}])
def test_invalid_recorded_chart_gate_results_are_refused(tmp_path: Path, qg_results: object) -> None:
    _manifest(tmp_path, {"manifest_id": "id", "qg_results": qg_results})

    with pytest.raises(BadParameter, match="chart gate"):
        draft_loaders.load_confirm_draft_manifest("fixture", 7, draft_state={}, programs_root=tmp_path)


@pytest.mark.parametrize("evidence", [
    None, {}, [None], [{}],
    [{"query_id": "chart", "chart_blocks_publish": False, "is_degraded": True,
      "chart_cache_ttl_hours": 26, "captured_at": None, "cache_captured_at": None}],
    [{"query_id": "chart", "chart_blocks_publish": True, "is_degraded": False,
      "chart_cache_ttl_hours": 26, "captured_at": None, "cache_captured_at": None}],
])
def test_invalid_manifest_chart_freshness_evidence_is_refused(tmp_path: Path, evidence: object) -> None:
    _manifest(tmp_path, {"manifest_id": "id", "metadata": {"chart_freshness_evidence": evidence}})
    with pytest.raises(BadParameter, match="chart freshness evidence"):
        draft_loaders.load_confirm_draft_manifest("fixture", 7, draft_state={}, programs_root=tmp_path)


def _bound_chart_payload() -> tuple[dict[str, object], dict[str, object]]:
    evidence = [{
        "query_id": "chart", "chart_blocks_publish": True, "is_degraded": True,
        "chart_cache_ttl_hours": 26, "captured_at": "2026-01-01T00:00:00+00:00",
        "cache_captured_at": None,
    }]
    gates = {"QG-21": True, "QG-22": True}
    sections = [{"query_id": "standalone"}]
    payload: dict[str, object] = {
        "manifest_id": "id", "qg_results": gates,
        "metadata": {"chart_freshness_evidence": evidence},
    }
    state: dict[str, object] = {
        "kusto_sections": sections,
        "chart_gate_evidence_sha256": hash_jsonable({
            "manifest_id": "id", "chart_gate_results": gates,
            "chart_freshness_evidence": evidence, "kusto_sections": sections,
        }),
    }
    return payload, state


@pytest.mark.parametrize("change", (
    "evidence", "missing_evidence", "gate", "missing_gate", "manifest_id", "sections",
    "missing_sections", "missing_reference", "invalid_reference",
))
def test_chart_evidence_binding_refuses_mismatched_artifacts(
    tmp_path: Path, change: str,
) -> None:
    payload, state = _bound_chart_payload()
    metadata = payload["metadata"]
    assert isinstance(metadata, dict)
    if change == "evidence":
        metadata["chart_freshness_evidence"] = []
    elif change == "missing_evidence":
        del metadata["chart_freshness_evidence"]
    elif change == "gate":
        payload["qg_results"] = {"QG-21": True, "QG-22": False}
    elif change == "missing_gate":
        payload["qg_results"] = {"QG-21": True}
    elif change == "manifest_id":
        payload["manifest_id"] = "other"
    elif change == "sections":
        state["kusto_sections"] = []
    elif change == "missing_sections":
        del state["kusto_sections"]
    elif change == "missing_reference":
        del state["chart_gate_evidence_sha256"]
    else:
        state["chart_gate_evidence_sha256"] = "invalid"
    _manifest(tmp_path, payload)

    with pytest.raises(BadParameter, match="chart.*binding"):
        draft_loaders.load_confirm_draft_manifest("fixture", 7, draft_state=state, programs_root=tmp_path)


def test_matching_chart_evidence_binding_is_accepted(tmp_path: Path) -> None:
    payload, state = _bound_chart_payload()
    _manifest(tmp_path, payload)
    captured = draft_loaders.load_confirm_draft_manifest(
        "fixture", 7, draft_state=state, programs_root=tmp_path,
    )
    assert captured.recorded_qg22_passed
    assert len(captured.chart_freshness_evidence) == 1


def test_chart_binding_refuses_changed_effective_edition_type(tmp_path: Path) -> None:
    payload, state = _bound_chart_payload()
    metadata = payload["metadata"]
    assert isinstance(metadata, dict)
    metadata["chart_binding_edition_type"] = "detailed"
    state["edition_type"] = "lookback"
    _manifest(tmp_path, payload)

    with pytest.raises(BadParameter, match="chart.*binding"):
        draft_loaders.load_confirm_draft_manifest(
            "fixture", 7, draft_state=state, programs_root=tmp_path,
        )


@pytest.mark.parametrize("edition_type", ("detailed", "focused"))
def test_chart_binding_accepts_matching_effective_edition_type(tmp_path: Path, edition_type: str) -> None:
    payload, state = _bound_chart_payload()
    metadata = payload["metadata"]
    assert isinstance(metadata, dict)
    metadata["chart_binding_edition_type"] = edition_type
    state["edition_type"] = edition_type
    state["chart_gate_evidence_sha256"] = hash_jsonable({
        "manifest_id": "id", "chart_gate_results": payload["qg_results"],
        "chart_freshness_evidence": metadata["chart_freshness_evidence"],
        "kusto_sections": state["kusto_sections"], "edition_type": edition_type,
    })
    _manifest(tmp_path, payload)

    captured = draft_loaders.load_confirm_draft_manifest(
        "fixture", 7, draft_state=state, programs_root=tmp_path,
    )
    assert captured.recorded_qg22_passed

    del metadata["chart_binding_edition_type"]
    _manifest(tmp_path, payload)
    with pytest.raises(BadParameter, match="chart.*binding"):
        draft_loaders.load_confirm_draft_manifest(
            "fixture", 7, draft_state=state, programs_root=tmp_path,
        )


def test_unbound_empty_chart_evidence_is_refused(tmp_path: Path) -> None:
    _manifest(tmp_path, {
        "manifest_id": "id", "metadata": {"chart_freshness_evidence": []},
    })
    with pytest.raises(BadParameter, match="chart.*binding"):
        draft_loaders.load_confirm_draft_manifest("fixture", 7, draft_state={}, programs_root=tmp_path)


@pytest.mark.parametrize("edition_type", ("detailed", "focused", "condensed", "narrative", "deck"))
def test_unbound_ordinary_qg22_pass_is_refused(tmp_path: Path, edition_type: str) -> None:
    _manifest(tmp_path, {"manifest_id": "id", "qg_results": {"QG-22": True}})
    with pytest.raises(BadParameter, match="chart.*binding"):
        draft_loaders.load_confirm_draft_manifest(
            "fixture", 7, draft_state={"edition_type": edition_type, "kusto_sections": []}, programs_root=tmp_path,
        )


def test_legacy_lookback_qg22_pass_remains_unqualified(tmp_path: Path) -> None:
    _manifest(tmp_path, {"manifest_id": "id", "qg_results": {"QG-22": True}})
    captured = draft_loaders.load_confirm_draft_manifest(
        "fixture", 7, draft_state={"edition_type": "lookback", "kusto_sections": []}, programs_root=tmp_path,
    )
    assert captured.recorded_qg22_passed
    assert not captured.chart_freshness_evidence


@pytest.mark.parametrize(
    ("qg_results", "failures"),
    [(None, ()), ({}, ()), ({"QG-21": True, "QG-22": True}, ()), ({"QG-21": True, "QG-22": False}, ("QG-22",))],
)
def test_capture_records_only_explicit_hard_chart_failures(
    tmp_path: Path, qg_results: object, failures: tuple[str, ...],
) -> None:
    payload: dict[str, object] = {"manifest_id": "id"}
    if qg_results is not None:
        payload["qg_results"] = qg_results
    _manifest(tmp_path, payload)

    captured = draft_loaders.load_confirm_draft_manifest("fixture", 7, draft_state={}, programs_root=tmp_path)

    assert captured.chart_hard_gate_failures == failures
    assert captured.recorded_qg22_passed is (
        isinstance(qg_results, dict) and qg_results.get("QG-22") is True
    )


def _retained_chart() -> dict[str, object]:
    return {
        "section_id": "chart", "title": "Chart", "query_id": "chart",
        "render_mode": "chart_image", "source_label": "Synthetic", "confidence": "high",
        "is_degraded": True, "chart_blocks_publish": True, "chart_cache_ttl_hours": 26,
        "captured_at": "2026-01-01T00:00:00+00:00",
        "cache_captured_at": "2026-01-01T00:00:00+00:00",
    }


@pytest.mark.parametrize(("field", "value"), [
    ("chart_blocks_publish", "true"), ("is_degraded", 1),
    ("chart_cache_ttl_hours", 0), ("chart_cache_ttl_hours", True),
    ("chart_cache_ttl_hours", None), ("captured_at", "invalid"),
    ("cache_captured_at", []), ("query_id", None), ("query_id", " "),
])
def test_invalid_retained_blocking_chart_evidence_is_refused(field: str, value: object) -> None:
    chart = _retained_chart()
    chart[field] = value
    with pytest.raises(BadParameter, match="retained chart|retained blocking chart"):
        deserialize_retained_blocking_charts((chart,))


@pytest.mark.parametrize(("age", "passed"), [
    (timedelta(hours=26), True),
    (timedelta(hours=26, seconds=1), False),
    (timedelta(seconds=-1), False),
])
def test_retained_blocking_chart_freshness_uses_cache_timestamp(age: timedelta, passed: bool) -> None:
    chart = _retained_chart()
    chart["captured_at"] = "2026-01-03T00:00:00+00:00"
    captured = datetime(2026, 1, 1, tzinfo=timezone.utc)
    gates = evaluate_chart_gates(
        deserialize_retained_blocking_charts((chart,)), current_time=captured + age,
    )
    assert next(gate for gate in gates.results if gate.gate_id == "QG-22").passed is passed


def test_missing_timestamp_blocks_and_nonblocking_or_legacy_sections_are_not_evidence() -> None:
    chart = _retained_chart()
    chart["captured_at"] = None
    chart["cache_captured_at"] = None
    sections = deserialize_retained_blocking_charts((
        chart, {**chart, "chart_blocks_publish": False}, {"section_id": "legacy"},
    ))
    assert len(sections) == 1
    gates = evaluate_chart_gates(sections, current_time=datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert next(gate for gate in gates.results if gate.gate_id == "QG-22").passed is False


@pytest.mark.parametrize("capture_version", ["absent", "v1", "v2-unbound"])
def test_program_backed_confirmation_rejects_unbound_historical_capture_without_writes(
    tmp_path: Path, capture_version: str,
) -> None:
    root = tmp_path / "programs"
    draft = {
        "program_fact_snapshot": {"snapshot_id": "pfs_legacy", "program_id": "fixture"},
    }
    if capture_version == "absent":
        payload = {"manifest_id": "legacy", "metadata": {}}
    else:
        capture = _capture()
        payload, draft = _wire(capture)
        payload = json.loads(json.dumps(payload, default=lambda value: value.isoformat()))
        raw = payload["metadata"]["run_evidence_snapshot"]
        raw.pop("source_scope_sha256")
        raw.pop("binding_set_sha256")
        raw.pop("selector_sha256")
        if capture_version == "v1":
            raw.pop("effective_family_modes")
            raw["schema_version"] = "run-evidence-capture.v1"
        else:
            raw["schema_version"] = "run-evidence-capture.v2"
            raw["effective_family_modes"] = []
        raw.pop("sha256")
        raw["sha256"] = hash_jsonable(raw)
        draft["run_evidence_snapshot_sha256"] = raw["sha256"]
    payload["manifest_id"] = "legacy"
    path = _manifest(root, payload)
    original = path.read_bytes()

    with pytest.raises(BadParameter, match="source-selector-bound"):
        draft_loaders.load_confirm_draft_manifest(
            "fixture", 7, draft_state=draft, programs_root=root,
        )

    assert path.read_bytes() == original
    assert tuple(path.parent.iterdir()) == (path,)


@pytest.mark.parametrize(("dry_run", "force"), [(True, False), (False, True)])
@pytest.mark.parametrize("family", ["judgment", "workitem.state"])
def test_confirm_rejects_conflicting_captured_modes_before_artifact_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dry_run: bool, force: bool, family: str,
) -> None:
    root = tmp_path / "programs"
    payload, draft = _wire(_capture())
    payload = json.loads(json.dumps(payload, default=lambda value: value.isoformat()))
    raw = payload["metadata"]["run_evidence_snapshot"]
    current = dict(raw["effective_family_modes"])[family]
    other = "legacy" if current != "legacy" else "primary"
    raw["effective_family_modes"] = sorted((*raw["effective_family_modes"], [family, other]))
    raw.pop("sha256")
    raw["sha256"] = hash_jsonable(raw)
    draft["run_evidence_snapshot_sha256"] = raw["sha256"]
    payload["manifest_id"] = "synthetic"
    path = _manifest(root, payload)
    original = path.read_bytes()

    monkeypatch.setattr(confirm, "load_bundle", lambda *_args, **_kwargs: SimpleNamespace(
        program=SimpleNamespace(id="fixture"), program_id="fixture", config={},
    ))
    monkeypatch.setattr(confirm, "_load_draft_state", lambda *_args, **_kwargs: draft)
    monkeypatch.setattr(confirm, "_assert_state_authority_for_confirm", lambda *_args, **_kwargs: None)

    def forbidden(*_args, **_kwargs):
        pytest.fail("Conflicting capture must stop before overrides or artifact construction.")

    monkeypatch.setattr(confirm, "_load_confirm_overrides", forbidden)
    monkeypatch.setattr(confirm, "_build_confirm_artifacts", forbidden)
    with pytest.raises(BadParameter, match="Declared run evidence capture is invalid"):
        confirm.confirm_issue(
            "fixture", 7, dry_run=dry_run, force=force, programs_root=root,
            reports_root=tmp_path / "reports", archive_root=tmp_path / "archive",
        )

    assert path.read_bytes() == original
    assert tuple(path.parent.iterdir()) == (path,)
    assert not (tmp_path / "archive").exists()


def test_capture_projects_milestone_assessment_scope_and_trajectory_snapshot(tmp_path: Path) -> None:
    assessments = [
        {"milestone_id": "m1", "linked_work_item_ids": [11, 12]},
        {"milestone_id": "m2", "linked_work_item_ids": []},
    ]
    trajectory_snapshot = {
        "schema_version": "1",
        "program_id": "fixture",
        "backend": "file",
        "items": [],
        "sha256": hash_jsonable({
            "schema_version": "1",
            "program_id": "fixture",
            "backend": "file",
            "items": [],
        }),
    }
    _manifest(tmp_path, {
        "manifest_id": "id",
        "metadata": {
            "milestone_assessments": assessments,
            "milestone_trajectory_snapshot": trajectory_snapshot,
        },
    })
    captured = draft_loaders.load_confirm_draft_manifest("fixture", 7, draft_state={}, programs_root=tmp_path)
    assert captured.milestone_assessments == assessments
    assert captured.milestone_trajectory_snapshot == trajectory_snapshot


def test_trajectory_metadata_projection_handles_absent_and_invalid_payload() -> None:
    assert draft_loaders._project_draft_metadata_value(None, "milestone_assessments", "fixture", 7) is None
    with pytest.raises(BadParameter, match="expected a JSON object"):
        draft_loaders._project_draft_metadata_value(
            {"metadata": []}, "milestone_assessments", "fixture", 7,
        )


def test_confirm_passes_its_captured_manifest_to_artifact_construction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "programs"
    _manifest(root, {"manifest_id": "id", "metadata": {"ai_safety": {"enabled": False}}})
    bundle = SimpleNamespace(program=SimpleNamespace(id="fixture"), program_id="fixture", config={})
    monkeypatch.setattr(confirm, "load_bundle", lambda *_args, **_kwargs: bundle)
    monkeypatch.setattr(confirm, "_load_draft_state", lambda *_args, **_kwargs: {})
    override_roots = []

    def load_overrides(*_args, **kwargs):
        override_roots.append(kwargs.get("programs_root"))
        return OverridesDocument(issue_number=7, top_3_now=(), scorecards=())

    monkeypatch.setattr(
        confirm, "_load_confirm_overrides",
        load_overrides,
    )
    captured = []

    def build(**kwargs):
        captured.append(kwargs["draft_manifest"])
        raise RuntimeError("stop before rendering or writes")

    monkeypatch.setattr(confirm, "_build_confirm_artifacts", build)
    with pytest.raises(RuntimeError, match="stop before rendering"):
        confirm.confirm_issue(
            "fixture", 7, dry_run=True, programs_root=root,
            reports_root=tmp_path / "reports", archive_root=tmp_path / "archive",
        )
    assert len(captured) == 1
    assert captured[0].manifest_id == "id"
    assert captured[0].ai_safety == {"enabled": False}
    assert override_roots == [root]


def test_invalid_capture_stops_before_overrides_or_artifact_construction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "programs"
    _manifest(root, {"manifest_id": "id", "metadata": {"draft_readiness": False}})
    monkeypatch.setattr(confirm, "load_bundle", lambda *_args, **_kwargs: SimpleNamespace())
    monkeypatch.setattr(confirm, "_load_draft_state", lambda *_args, **_kwargs: {})

    def forbidden(*_args: object, **_kwargs: object) -> None:
        pytest.fail("Invalid capture must stop before overrides, rendering or downstream effects.")

    monkeypatch.setattr(confirm, "_load_confirm_overrides", forbidden)
    monkeypatch.setattr(confirm, "_build_confirm_artifacts", forbidden)
    with pytest.raises(BadParameter):
        confirm.confirm_issue(
            "fixture", 7, dry_run=True, programs_root=root,
            reports_root=tmp_path / "reports", archive_root=tmp_path / "archive",
        )


def test_direct_artifact_construction_uses_capture_without_rereading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "programs"
    path = _manifest(root, {"manifest_id": "id", "metadata": {"draft_readiness": {}}})
    captured = draft_loaders.load_confirm_draft_manifest("fixture", 7, draft_state={}, programs_root=root)
    path.write_bytes(b"new-invalid-revision")

    def stop_before_stores(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("stop before other evidence")

    monkeypatch.setattr(confirm, "resolve_edition", stop_before_stores)
    with pytest.raises(RuntimeError, match="stop before other evidence"):
        confirm._build_confirm_artifacts(
            "fixture", 7, SimpleNamespace(), OverridesDocument(issue_number=7, top_3_now=(), scorecards=()),
            {}, tmp_path / "reports", tmp_path / "archive", programs_root=root, draft_manifest=captured,
        )
    with pytest.raises(BadParameter):
        confirm._build_confirm_artifacts(
            "fixture", 7, SimpleNamespace(), OverridesDocument(issue_number=7, top_3_now=(), scorecards=()),
            {}, tmp_path / "reports", tmp_path / "archive", programs_root=root,
        )


def test_direct_program_artifact_construction_rejects_absent_capture_before_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "programs"
    _manifest(root, {"manifest_id": "id"})
    captured = draft_loaders.load_confirm_draft_manifest("fixture", 7, draft_state={}, programs_root=root)
    monkeypatch.setattr(confirm, "validate_report_workspace", lambda **_kwargs: None)
    monkeypatch.setattr(confirm, "resolve_edition", lambda *_args, **_kwargs: SimpleNamespace(
        program=SimpleNamespace(id="fixture"),
    ))
    monkeypatch.setattr(
        confirm, "load_trusted_baseline_issue",
        lambda *_args, **_kwargs: pytest.fail("Unbound capture must fail before archive/history reads."),
    )

    with pytest.raises(ConfigError, match="source-selector-bound"):
        confirm._build_confirm_artifacts(
            "fixture", 7, SimpleNamespace(),
            OverridesDocument(issue_number=7, top_3_now=(), scorecards=()),
            {}, tmp_path / "reports", tmp_path / "archive",
            programs_root=root, draft_manifest=captured,
        )


def test_standalone_artifacts_forward_selected_root_to_scorecard_history_and_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = tmp_path / "workspace"
    programs_root = workspace / "programs"
    reports_root = workspace / "reports"
    archive_root = workspace / "archive"
    manifest_path = _manifest(programs_root, {"manifest_id": "id"})
    draft_manifest = draft_loaders.load_confirm_draft_manifest("fixture", 7, draft_state={}, programs_root=programs_root)
    capture = replace(
        _capture(), effective_family_modes=(("judgment", "legacy"), ("workitem.state", "legacy")),
    )
    capture_content = asdict(capture)
    capture_content.pop("sha256")
    draft_manifest = replace(
        draft_manifest, run_evidence_snapshot=replace(capture, sha256=hash_jsonable(capture_content)),
    )
    resolved = SimpleNamespace(
        program=SimpleNamespace(id="fixture", maturity_level=0),
        workstreams=(),
        scorecards=(),
        raw_program={},
    )
    captured: dict[str, object] = {}

    monkeypatch.setattr(confirm, "resolve_edition", lambda *_args, **_kwargs: resolved)
    monkeypatch.setattr(confirm, "load_trusted_baseline_issue", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(confirm, "_load_previous_snapshot", lambda **_kwargs: (None, None))
    monkeypatch.setattr(
        confirm, "build_signal_store_for_program_id",
        lambda *_args, **_kwargs: SimpleNamespace(read=lambda *_args, **_kwargs: (), read_reviews=lambda *_args: ()),
    )
    monkeypatch.setattr(confirm, "_build_continuity_deltas", lambda **_kwargs: ())
    monkeypatch.setattr(confirm, "_build_scorecard_packets", lambda *_args, **_kwargs: {})

    def scorecards(**kwargs):
        captured["scorecard_root"] = kwargs.get("programs_root")
        return (), (), ()

    monkeypatch.setattr(confirm, "_build_scorecard_data", scorecards)
    monkeypatch.setattr(confirm, "_build_exec_summary_text", lambda *_args, **_kwargs: "summary")
    monkeypatch.setattr(confirm, "read_archive_index", lambda *_args, **_kwargs: SimpleNamespace(issues=()))
    monkeypatch.setattr(confirm, "_visible_continuity_chapters", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(confirm, "_build_auto_suggested_top_items", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(confirm, "_build_exec_summary_template", lambda *_args, **_kwargs: "")
    monkeypatch.setattr(confirm, "_build_workstream_templates", lambda *_args, **_kwargs: {})

    def load_narratives(*_args, **kwargs):
        captured["narrative_root"] = kwargs.get("programs_root")
        return {}

    monkeypatch.setattr(confirm, "load_narratives", load_narratives)
    monkeypatch.setattr(confirm, "_build_top_items", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(confirm, "_visible_detail_section_ids", lambda *_args, **_kwargs: set())
    monkeypatch.setattr(confirm, "build_bridge_section_roster_ids", lambda **_kwargs: (set(), set()))
    monkeypatch.setattr(confirm, "load_latest_notification_state", lambda **_kwargs: None)

    def history(**kwargs):
        captured["history_root"] = kwargs.get("programs_root")
        return {}

    monkeypatch.setattr(confirm, "build_workstream_narrative_history", history)
    monkeypatch.setattr(confirm, "build_freshness_report", lambda **_kwargs: object())

    class StopAtReview(Exception):
        pass

    def load_review(*_args, **kwargs):
        captured["review_root"] = kwargs.get("programs_root")
        raise StopAtReview

    monkeypatch.setattr(confirm, "_load_confirm_review_status", load_review)

    with pytest.raises(StopAtReview):
        confirm._build_confirm_artifacts(
            "fixture",
            7,
            SimpleNamespace(
                config=SimpleNamespace(
                    ado=SimpleNamespace(date_window_days=30),
                    edition=SimpleNamespace(type="weekly"),
                    layout_mode="detailed",
                ),
                editorial_rules=SimpleNamespace(stale_warn_days=7, stale_block_days=30),
                program_context=SimpleNamespace(workstreams=()),
            ),
            OverridesDocument(issue_number=7, top_3_now=(), scorecards=()),
            {
                "ado_data_as_of": "2026-06-05T12:00:00+00:00",
                "items": [],
                "kusto_sections": [],
                "edition_type": "detailed",
            },
            reports_root,
            archive_root,
            programs_root=programs_root,
            draft_manifest=draft_manifest,
        )

    assert manifest_path.exists()
    assert captured == {
        "scorecard_root": programs_root,
        "narrative_root": programs_root,
        "history_root": programs_root,
        "review_root": programs_root,
    }


@pytest.mark.parametrize("mismatch", ["edition", "issue", "workspace"])
def test_capture_cannot_be_reused_for_another_confirmation_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mismatch: str,
) -> None:
    root = tmp_path / "programs"
    _manifest(root, {"manifest_id": "id"})
    captured = draft_loaders.load_confirm_draft_manifest("fixture", 7, draft_state={}, programs_root=root)
    selected_workspace = tmp_path / "other" if mismatch == "workspace" else tmp_path

    def forbidden(*_args: object, **_kwargs: object) -> None:
        pytest.fail("Mismatched captured evidence must fail before other store reads.")

    monkeypatch.setattr(confirm, "resolve_edition", forbidden)
    with pytest.raises(BadParameter, match="scope"):
        confirm._build_confirm_artifacts(
            "other" if mismatch == "edition" else "fixture", 8 if mismatch == "issue" else 7,
            SimpleNamespace(), OverridesDocument(issue_number=7, top_3_now=(), scorecards=()),
            {}, selected_workspace / "reports", selected_workspace / "archive",
            programs_root=selected_workspace / "programs",
            draft_manifest=captured,
        )


@pytest.mark.parametrize("invalid", [False, True])
def test_capture_checks_supplied_draft_reference_without_another_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, invalid: bool,
) -> None:
    capture = replace(_capture(), config_hash=hash_jsonable({}))
    content = asdict(capture)
    content.pop("sha256")
    capture = replace(capture, sha256=hash_jsonable(content))
    payload, draft = _wire(capture)
    payload = json.loads(json.dumps(payload, default=lambda value: value.isoformat()))
    path = _manifest(tmp_path / "programs", {"manifest_id": "original", **payload})
    if invalid:
        draft["run_evidence_snapshot_sha256"] = "other"
    reads = []
    original = Path.read_text

    def read(self, *args, **kwargs):
        value = original(self, *args, **kwargs)
        if self == path:
            reads.append(self)
            path.write_text("changed after capture", encoding="utf-8")
        return value

    draft_reads = []

    def load_draft(*args, **kwargs):
        draft_reads.append(kwargs)
        return draft

    monkeypatch.setattr(Path, "read_text", read)
    monkeypatch.setattr(confirm, "_load_draft_state", load_draft)
    monkeypatch.setattr(confirm, "load_bundle", lambda *args, **kwargs: SimpleNamespace(
        program=SimpleNamespace(id="fixture"), program_id="fixture", config={},
    ))

    def overrides(*args, **kwargs):
        assert not invalid
        return OverridesDocument(issue_number=7, top_3_now=(), scorecards=())

    def build(**kwargs):
        assert kwargs["draft_manifest"].run_evidence_snapshot == capture
        assert kwargs["draft_state"] is draft
        raise RuntimeError("verified immutable original capture")

    monkeypatch.setattr(confirm, "_load_confirm_overrides", overrides)
    monkeypatch.setattr(confirm, "_build_confirm_artifacts", build)
    with pytest.raises(BadParameter if invalid else RuntimeError):
        confirm.confirm_issue(
            "fixture", 7, dry_run=True, programs_root=tmp_path / "programs",
            reports_root=tmp_path / "reports", archive_root=tmp_path / "archive",
        )
    assert reads == [path]
    assert len(draft_reads) == 1


def test_confirm_uses_captured_identity_and_metadata_not_path_based_readers() -> None:
    path = Path(confirm.__file__)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    forbidden = {"_load_current_draft_manifest_id", "_load_draft_ai_safety_metadata", "_load_draft_readiness_metadata"}
    assert not any(
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in forbidden
        for node in ast.walk(tree)
    )
    projections = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "deepcopy"
        and len(node.args) == 1 and isinstance(node.args[0], ast.Attribute)
        and isinstance(node.args[0].value, ast.Name) and node.args[0].value.id == "draft_manifest"
    ]
    assert sorted(node.args[0].attr for node in projections) == [
        "draft_readiness",
        "program_verdict_comparison",
        "program_verdict_observation",
    ]
    metadata_assignments = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "manifest_metadata" for target in node.targets)
    ]
    assert len(metadata_assignments) == 1
    metadata = metadata_assignments[0].value
    assert isinstance(metadata, ast.Dict)
    metadata_keys = {key.value for key in metadata.keys if isinstance(key, ast.Constant)}
    assert {"ai_safety", "milestone_assessments", "milestone_trajectory_snapshot"} <= metadata_keys
    assert sum(
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "deepcopy"
        and len(node.args) == 1 and isinstance(node.args[0], ast.Name)
        and node.args[0].id == "manifest_metadata"
        for node in ast.walk(tree)
    ) == 2
    assert any(
        isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "current_draft_manifest_id" for target in node.targets)
        and isinstance(node.value, ast.Attribute) and isinstance(node.value.value, ast.Name)
        and node.value.value.id == "draft_manifest" and node.value.attr == "manifest_id"
        for node in ast.walk(tree)
    )
