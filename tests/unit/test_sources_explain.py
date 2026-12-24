import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from cli import app
from src.commands.sources import explain_sources


def _run(root: Path, run_id: str, payload: object, *, state: str = "committed") -> Path:
    directory = root / "demo" / "runtime" / "gather_runs" / state / run_id
    directory.mkdir(parents=True)
    (directory / "manifest.json").write_text(json.dumps(payload), encoding="utf-8")
    return directory


def _query(scope: str, count: int, *, completeness: str = "FULL", failure: str | None = None) -> dict:
    return {"query_id": "query-" + scope, "scope_id": scope, "raw_count": count,
            "membership_ids": [] if not count else ["1"], "completeness_state": completeness,
            "cap_reached": False, "failure_category": failure, "page_count": 1}


def _manifest(run_id: str, queries: list, outcomes: list | None = None, **extra) -> dict:
    return {"program_id": "demo", "run_id": run_id, "status": "committed", "started_at": run_id,
            "query_results": queries, "channel_outcomes": outcomes or [], **extra}


def test_explain_judges_empty_per_scope_and_uses_saved_codes(tmp_path):
    _run(tmp_path, "2026-01-01", _manifest("2026-01-01", [_query("a", 1), _query("b", 1)]))
    _run(tmp_path, "2026-01-02", _manifest("2026-01-02", [
        _query("a", 0), _query("b", 0, completeness="PARTIAL", failure="denied"),
    ], [{"channel": "kusto", "degraded": True, "degrade_reason": "sensitive provider text"},
        {"channel": "workiq", "degraded": False, "degrade_reason": None}],
        failed_refs=[{"ref_kind": "kusto", "ref_id": "query", "reason": "sensitive provider text",
                      "failure_category": "query_timeout"}]))
    result = explain_sources("demo", programs_root=tmp_path)
    assert result["run_id"] == "2026-01-02"
    assert result["previous_run_id"] == "2026-01-01"
    ado = next(item for item in result["sources"] if item["source"] == "ado")
    assert ado["read"] == "read partly" and ado["failure"] == "denied"
    assert ado["queries"] == 2 and ado["items"] == 0
    assert ado["empty"] == "empty but not proven, earlier data may still be shown"
    assert {item["scope"]: item["empty"] for item in ado["scopes"]} == {
        "ADO scope 1": "empty and proven complete", "ADO scope 2": "empty but not proven, earlier data may still be shown",
    }
    assert next(item for item in result["sources"] if item["source"] == "kusto")["failure"] == "timeout"
    assert next(item for item in result["sources"] if item["source"] == "workiq")["read"] == "no failure recorded; completeness not recorded"
    assert "sensitive" not in json.dumps(result)


def test_explain_missing_and_malformed_are_warnings_without_creating_files(tmp_path):
    before = set(tmp_path.rglob("*"))
    assert explain_sources("demo", programs_root=tmp_path)["sources"] == []
    assert set(tmp_path.rglob("*")) == before
    directory = _run(tmp_path, "2026-01-01", {})
    (directory / "query_results.json").write_text("[]", encoding="utf-8")
    result = explain_sources("demo", programs_root=tmp_path)
    assert result["warnings"] == ["Malformed gather manifest: not recorded."]
    assert result["sources"] == []
    assert set(tmp_path.rglob("*")) == set(tmp_path.rglob("*"))


def test_explain_reports_incremental_without_failure_and_missing_scope_as_not_recorded(tmp_path):
    _run(tmp_path, "2026-01-01", _manifest("2026-01-01", [_query("a", 1)]))
    _run(tmp_path, "2026-01-02", _manifest("2026-01-02", [
        _query("a", 0, completeness="INCREMENTAL"), {"scope_id": "b"},
    ], [{"channel": "sharepoint", "degraded": False}]))
    result = explain_sources("demo", programs_root=tmp_path)
    ado = next(item for item in result["sources"] if item["source"] == "ado")
    assert ado["read"] == "read partly" and ado["failure"] is None
    assert ado["scopes"][1]["empty"] == "not recorded"
    assert ado["scopes"][0]["empty"] == "empty but not proven, earlier data may still be shown"
    assert "Malformed query results: not recorded." in result["warnings"]
    assert next(item for item in result["sources"] if item["source"] == "sharepoint")["read"] == "no failure recorded; completeness not recorded"


def test_explain_not_configured_and_unknown_code_are_safe(tmp_path):
    _run(tmp_path, "2026-01-01", _manifest("2026-01-01", [], [
        {"channel": "kusto", "degraded": True, "degrade_reason": "not_configured"},
        {"channel": "workiq", "degraded": True, "degrade_reason": "private payload"},
    ]))
    result = explain_sources("demo", programs_root=tmp_path)
    assert next(item for item in result["sources"] if item["source"] == "kusto")["read"] == "not configured"
    assert next(item for item in result["sources"] if item["source"] == "workiq")["failure"] == "other"
    assert "private payload" not in json.dumps(result)


def test_explain_explicit_run_sidecars_bindings_and_warnings(tmp_path):
    _run(tmp_path, "2026-01-01", _manifest("2026-01-01", [_query("a", 1)]))
    directory = _run(tmp_path, "2026-01-02", _manifest("2026-01-02", [], [
        {"channel": "workiq", "degraded": True, "plan_receipts": [
            {"query_name": "query-a", "status": "error", "error_code": "malformed"},
        ]},
    ]))
    (directory / "query_results.json").write_text(json.dumps([_query("a", 0)]), encoding="utf-8")
    (directory / "evidence_bindings.json").write_text(json.dumps([
        {"source": "workiq", "entity_refs": ["MAIL:1"]}, {"entity_refs": ["WI:1"]},
    ]), encoding="utf-8")
    result = explain_sources("demo", run="2026-01-01", programs_root=tmp_path)
    assert result["run_id"] == "2026-01-01" and result["previous_run_id"] is None
    result = explain_sources("demo", run="2026-01-02", programs_root=tmp_path)
    ado = next(item for item in result["sources"] if item["source"] == "ado")
    workiq = next(item for item in result["sources"] if item["source"] == "workiq")
    assert ado["empty"] == "empty and proven complete" and ado["evidence_bindings"] == 1
    assert workiq["queries"] == 1 and workiq["evidence_bindings"] == 1 and workiq["failure"] == "malformed"


def test_explain_malformed_shapes_do_not_raise(tmp_path):
    directory = _run(tmp_path, "2026-01-01", _manifest("2026-01-01", [], [
        {"channel": "kusto", "degraded": "wrong"},
    ], failed_refs=[{}], evidence_bindings={}))
    (directory / "query_results.json").write_text("{", encoding="utf-8")
    (directory / "evidence_bindings.json").write_text("{}", encoding="utf-8")
    result = explain_sources("demo", run="2026-01-01", programs_root=tmp_path)
    assert result["sources"][0]["read"] == "not recorded"
    assert set(result["warnings"]) == {
        "Malformed query results: not recorded.", "Malformed evidence bindings: not recorded.",
        "Malformed channel outcomes: not recorded.", "Malformed failed references: not recorded.",
    }
    assert explain_sources("demo", run="missing", programs_root=tmp_path)["warnings"] == [
        "Malformed gather manifest: not recorded.",
    ]


@pytest.mark.parametrize(("code", "expected"), [
    ("403", "denied"), ("408", "timeout"), ("partial_result", "partial"),
    ("schema_drift", "malformed"), ("not_configured", "not configured"), ("network", "other"),
    ("private provider text", None),
])
def test_explain_saved_failure_codes_are_safe(tmp_path, code, expected):
    _run(tmp_path, "2026-01-01", _manifest("2026-01-01", [], [
        {"channel": "kusto", "degraded": True, "degrade_reason": code},
    ]))
    source = explain_sources("demo", programs_root=tmp_path)["sources"][0]
    assert source["failure"] == (expected or "other")
    assert "private provider text" not in json.dumps(source)


def test_explain_mixed_scope_and_cap_do_not_claim_complete(tmp_path):
    capped = _query("b", 0)
    capped["cap_reached"] = True
    _run(tmp_path, "2026-01-01", _manifest("2026-01-01", [_query("a", 1), capped]))
    source = explain_sources("demo", programs_root=tmp_path)["sources"][0]
    assert source["read"] == "read partly" and source["failure"] == "partial"
    assert source["empty"] == "not recorded"
    assert source["scopes"][1]["empty"] == "empty but not proven, earlier data may still be shown"


def test_explain_pointer_sidecar_and_human_output(tmp_path, monkeypatch):
    from src.commands import sources

    first = _run(tmp_path, "2026-01-01", _manifest("2026-01-01", [_query("a", 1)]))
    _run(tmp_path, "2026-01-02", _manifest("2026-01-02", [_query("a", 0)]))
    pointer = first.parent.parent / "latest.json"
    pointer.write_text(json.dumps({"run_id": "2026-01-01"}), encoding="utf-8")
    result = explain_sources("demo", programs_root=tmp_path)
    assert result["run_id"] == "2026-01-01"
    pointer.write_text("[]", encoding="utf-8")
    result = explain_sources("demo", programs_root=tmp_path)
    assert result["run_id"] == "2026-01-02" and "Malformed gather pointer: not recorded." in result["warnings"]
    monkeypatch.setattr(sources, "PROGRAMS_ROOT", tmp_path)
    output = CliRunner().invoke(app, ["sources", "explain", "--program", "demo"])
    assert output.exit_code == 0 and "ADO scope 1: empty and proven complete" in output.stdout


def test_explain_malformed_manifests_and_missing_runs(tmp_path):
    root = tmp_path / "demo" / "runtime" / "gather_runs" / "committed" / "2026-01-01"
    root.mkdir(parents=True)
    assert explain_sources("demo", run="2026-01-01", programs_root=tmp_path)["warnings"] == [
        "Malformed gather manifest: not recorded.",
    ]
    (root / "manifest.json").write_text("[]", encoding="utf-8")
    assert explain_sources("demo", programs_root=tmp_path)["warnings"] == [
        "Malformed gather manifest: not recorded.",
    ]
    (root / "manifest.json").write_text("{", encoding="utf-8")
    assert explain_sources("demo", programs_root=tmp_path)["warnings"] == [
        "Malformed gather manifest: not recorded.",
    ]
    with pytest.raises(ValueError, match="Invalid program"):
        explain_sources("../unsafe", programs_root=tmp_path)
    with pytest.raises(ValueError, match="Invalid run"):
        explain_sources("demo", run="../unsafe", programs_root=tmp_path)


def test_explain_unusual_records_warn_once_and_keep_safe_fields(tmp_path):
    directory = _run(tmp_path, "2026-01-01", _manifest("wrong", [], [
        {"channel": "unknown", "degraded": False},
    ], failed_refs=[{"ref_kind": "other", "ref_id": 5}]))
    (directory.parent / "stray").write_text("", encoding="utf-8")
    (directory / "query_results.json").write_text("{}", encoding="utf-8")
    result = explain_sources("demo", programs_root=tmp_path)
    assert result["sources"][0]["source"] == "other"
    assert "Malformed failed references: not recorded." in result["warnings"]
    assert "Malformed query results: not recorded." in result["warnings"]
    assert "Malformed gather manifest: not recorded." in result["warnings"]
    (directory / "manifest.json").write_text(json.dumps({
        "run_id": "2026-01-01", "started_at": "invalid", "status": "committed",
        "query_results": [], "run_evidence_snapshot": [],
    }), encoding="utf-8")
    result = explain_sources("demo", programs_root=tmp_path)
    assert "Malformed evidence bindings: not recorded." in result["warnings"]


def test_explain_optional_sources_and_missing_counts(tmp_path):
    _run(tmp_path, "2026-01-01", _manifest("2026-01-01", [], [
        {"channel": "kusto", "degraded": False, "source_permission_status": "denied"},
        {"channel": "sharepoint", "degraded": True, "degrade_reason": "not_read"},
        {"channel": "workiq", "degraded": False, "plan_receipts": [{"query_name": "q", "status": "success"}]},
    ], failed_refs=[{"ref_kind": "icm", "ref_id": "q", "reason": "private provider text"}],
        discovered_count=0))
    result = explain_sources("demo", programs_root=tmp_path)
    by_name = {row["source"]: row for row in result["sources"]}
    assert by_name["ado"]["items"] is None and by_name["ado"]["queries"] is None
    assert by_name["kusto"]["read"] == "not read" and by_name["kusto"]["failure"] == "denied"
    assert by_name["sharepoint"]["read"] == "not read"
    assert by_name["workiq"]["queries"] == 1
    assert by_name["icm"]["read"] == "not read" and by_name["icm"]["failure"] == "other"


def test_explain_invalid_pointer_counts_and_nested_binding_capture(tmp_path):
    directory = _run(tmp_path, "2026-01-01", _manifest("2026-01-01", [], discovered_count="wrong",
        run_evidence_snapshot={"binding_declarations": [{"entity_refs": ["WI:1"]}]}))
    pointer = directory.parent.parent / "latest.json"
    pointer.write_text(json.dumps({"run_id": "missing"}), encoding="utf-8")
    (directory / "evidence_bindings.json").write_text("{", encoding="utf-8")
    result = explain_sources("demo", programs_root=tmp_path)
    assert result["sources"][0]["evidence_bindings"] == 1
    assert set(result["warnings"]) == {
        "Malformed gather pointer: not recorded.", "Malformed gather manifest: not recorded.",
        "Malformed evidence bindings: not recorded.",
    }


def test_explain_cli_json_is_read_only_and_exempt_from_startup(tmp_path, monkeypatch):
    import cli
    from src.commands import sources

    monkeypatch.setattr(sources, "PROGRAMS_ROOT", tmp_path)
    monkeypatch.setattr(cli, "_maybe_run_scheduled_db_maintenance", lambda *_: (_ for _ in ()).throw(AssertionError()))
    monkeypatch.setattr(cli, "_maybe_run_session_catchup", lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError()))
    monkeypatch.setattr(cli, "_maybe_register_tier_decision_sink", lambda *_: (_ for _ in ()).throw(AssertionError()))
    before = set(tmp_path.rglob("*"))
    result = CliRunner().invoke(app, ["sources", "explain", "--program", "demo", "--format", "json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["sources"] == []
    assert set(tmp_path.rglob("*")) == before


def test_sources_group_exempts_resolved_command_before_snapshot(tmp_path, monkeypatch):
    import cli
    from src.commands import sources

    monkeypatch.setattr(sources, "PROGRAMS_ROOT", tmp_path)
    monkeypatch.setattr(cli, "database_read_snapshot", lambda: (_ for _ in ()).throw(AssertionError("snapshot")))
    monkeypatch.setattr(cli, "_set_invocation_ai_mode", lambda *_: (_ for _ in ()).throw(AssertionError("startup")))
    monkeypatch.setattr(cli, "_maybe_run_scheduled_db_maintenance", lambda *_: (_ for _ in ()).throw(AssertionError("maintenance")))
    runner = CliRunner()
    for args in (["sources", "--", "explain", "--program", "demo", "--run", "--dry-run"],
                 ["sources", "explain", "--program", "demo", "--format", "json", "--dry-run"]):
        result = runner.invoke(app, args)
        assert "snapshot" not in result.output and "startup" not in result.output
        assert result.exception is None or isinstance(result.exception, SystemExit)
    result = runner.invoke(app, ["sources", "explain", "--program", "demo", "--run=--dry-run", "--format", "json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["warnings"] == ["Malformed gather manifest: not recorded."]
    result = runner.invoke(app, ["sources", "--", "explain", "--program", "demo", "--format", "json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["sources"] == []


def test_scope_proof_requires_pages_valid_scope_and_no_failure_fields(tmp_path):
    good = _query("private-scope", 0)
    good["page_count"] = 2
    bad = _query("private-other", 0)
    bad["page_count"] = 0
    strange = _query("private-third", 0)
    strange["page_count"] = 2
    strange["failure_category"] = []
    _run(tmp_path, "2026-01-01", _manifest("2026-01-01", [good, bad, strange]))
    result = explain_sources("demo", programs_root=tmp_path)
    scopes = result["sources"][0]["scopes"]
    assert [item["scope"] for item in scopes] == ["ADO scope 1", "ADO scope 2", "ADO scope 3"]
    assert scopes[0]["empty"] == "not recorded"
    assert scopes[1]["empty"] == "empty and proven complete"
    assert scopes[2]["empty"] == "not recorded"
    assert "private" not in json.dumps(result)


@pytest.mark.parametrize(("key", "value"), [
    ("scope_id", ""), ("scope_id", []), ("completeness_state", "complete"),
    ("page_count", None), ("page_count", True), ("page_count", "2"),
    ("cap_reached", None), ("failure_category", False), ("error_code", 0),
])
def test_malformed_scope_or_missing_proof_is_not_recorded(tmp_path, key, value):
    row = _query("private-scope", 0)
    row[key] = value
    _run(tmp_path, "2026-01-01", _manifest("2026-01-01", [row]))
    source = explain_sources("demo", programs_root=tmp_path)["sources"][0]
    assert source["read"] == "not recorded"
    assert source["empty"] == "not recorded"
    assert source["scopes"][0]["scope"] == "ADO scope 1"
    assert source["scopes"][0]["empty"] == "not recorded"
    assert "private" not in json.dumps(source)


def test_optional_sources_without_proof_report_completeness_not_recorded(tmp_path):
    _run(tmp_path, "2026-01-01", _manifest("2026-01-01", [], [
        {"channel": "kusto", "degraded": False}, {"channel": "email", "degraded": False},
        {"channel": "teams", "degraded": False},
    ]))
    result = explain_sources("demo", programs_root=tmp_path)
    assert all(source["read"] == "no failure recorded; completeness not recorded" for source in result["sources"])


def test_read_proof_does_not_require_a_count_but_empty_proof_does(tmp_path):
    row = _query("private-scope", 0)
    del row["raw_count"]
    del row["membership_ids"]
    _run(tmp_path, "2026-01-01", _manifest("2026-01-01", [row]))
    source = explain_sources("demo", programs_root=tmp_path)["sources"][0]
    assert source["read"] == "read completely"
    assert source["empty"] == "not recorded" and source["items"] is None
