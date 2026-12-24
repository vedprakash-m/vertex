from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import typer

from src.core.failure_taxonomy import FailureCategory
from src.core.workspace_paths import PROGRAMS_ROOT, is_bare_identifier

app = typer.Typer(help="Explain recorded source evidence.")
_STATES = ("committed", "failed", "staging", "quarantine")
_SOURCES = {
    "ado", "kusto", "workiq", "icm", "sharepoint", "teams", "email", "analytics",
    "sprints", "pipelines", "dependency_scout", "engms", "lt_deck", "ado_uil",
}
_NOT_RECORDED = "not recorded"
_PROVEN = "empty and proven complete"
_UNPROVEN = "empty but not proven, earlier data may still be shown"
_NO_PROOF = "no failure recorded; completeness not recorded"
_FAILURE_FIELDS = ("failure_category", "error_code", "code", "failure", "error", "reason", "degrade_reason")


def _source(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    return value if value in _SOURCES else None


def _identifier(value: object) -> str | None:
    return value if isinstance(value, str) and value == value.strip() and not any(char.isspace() for char in value) and is_bare_identifier(value) else None


def _int(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _list(value: object) -> list[Any] | None:
    return value if isinstance(value, list) else None


def _code(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    code = value.strip().lower().replace("-", "_").replace(" ", "_")
    return code if len(code) <= 64 and code.replace("_", "").isalnum() else None


def _failure(value: object) -> str | None:
    code = _code(value)
    if code is None:
        return None
    if code in {"denied", "permission", "permission_denied", "permissiondenied", "forbidden", "403",
                "auth_error", "authenticationfailed", "transient_auth", "401", "unauthorized"}:
        return "denied"
    if code in {"timeout", "timed_out", "query_timeout", "querytimedout", "requesttimedout",
                "timeout_error", "timeouterror", "per_attempt_timeout", "budget_exceeded", "408", "504"}:
        return "timeout"
    if code in {"partial", "partial_result", "partial_results", "completion", "incomplete",
                "incomplete_completion", "truncated", "cap_reached"}:
        return "partial"
    if code in {"malformed", "schema", "schema_drift", "invalid_schema", "invalid_response",
                "semanticerror", "syntaxerror", "typeerror"}:
        return "malformed"
    if code in {"not_configured", "disabled", "config", "configerror", "missing_config"}:
        return "not configured"
    try:
        category = FailureCategory(code)
    except ValueError:
        return None
    return {
        FailureCategory.PERMISSION: "denied", FailureCategory.TRANSIENT_AUTH: "denied",
        FailureCategory.QUERY_TIMEOUT: "timeout", FailureCategory.COMPLETION: "partial",
        FailureCategory.SCHEMA_DRIFT: "malformed", FailureCategory.CONFIG: "not configured",
    }.get(category) or ("other" if category is not FailureCategory.UNKNOWN else None)


def _state(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    return normalized if normalized in {"full", "partial", "incremental", "error", "failed", "complete",
                                        "success", "not_read", "not_configured", "not_recorded",
                                        "unknown", "timeout", "denied"} else None


def _warning(warnings: list[str], label: str) -> None:
    warning = f"Malformed {label}: not recorded."
    if warning not in warnings:
        warnings.append(warning)


def _query_malformed(row: dict[str, Any]) -> bool:
    state = row.get("completeness_state")
    pages = row.get("page_count")
    page_count = _int(pages)
    membership = row.get("membership_ids")
    return (
        _identifier(row.get("scope_id")) is None
        or (row.get("raw_count") is not None and _int(row.get("raw_count")) is None)
        or state not in {"FULL", "PARTIAL", "INCREMENTAL", "ERROR"} or type(row.get("cap_reached")) is not bool
        or ("page_count" in row and pages is not None and _int(pages) is None)
        or (state == "FULL" and (page_count is None or page_count < 1))
        or ("membership_ids" in row and not isinstance(membership, list))
        or (row.get("raw_count") == 0 and isinstance(membership, list) and bool(membership))
        or any(key in row and row[key] is not None and (not isinstance(row[key], str) or not row[key].strip())
               for key in _FAILURE_FIELDS)
    )


def _load(path: Path, label: str, warnings: list[str]) -> dict[str, Any] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError, RecursionError):
        _warning(warnings, label)
        return None
    if not isinstance(payload, dict) or not payload:
        _warning(warnings, label)
        return None
    return payload


def _runs(program: str, root: Path, warnings: list[str]) -> list[tuple[Path, dict[str, Any]]]:
    runs: list[tuple[Path, dict[str, Any]]] = []
    for state in _STATES:
        directory = root / program / "runtime" / "gather_runs" / state
        if not directory.is_dir():
            continue
        for run_dir in sorted(directory.iterdir()):
            if not run_dir.is_dir():
                continue
            manifest = run_dir / "manifest.json"
            if not manifest.is_file():
                _warning(warnings, "gather manifest")
                continue
            payload = _load(manifest, "gather manifest", warnings)
            if payload is None:
                continue
            if not isinstance(payload.get("run_id"), str) or payload.get("run_id") != run_dir.name:
                _warning(warnings, "gather manifest")
            if payload.get("program_id") != program:
                _warning(warnings, "gather manifest")
                if "program_id" in payload:
                    continue
            if not isinstance(payload.get("started_at"), str) or not isinstance(payload.get("status"), str):
                _warning(warnings, "gather manifest")
            runs.append((run_dir, payload))
    return runs


def _sort_key(run: tuple[Path, dict[str, Any]]) -> tuple[str, str]:
    path, payload = run
    stamp = payload.get("started_at")
    if isinstance(stamp, str):
        try:
            stamp = datetime.fromisoformat(stamp).isoformat()
        except ValueError:
            stamp = ""
    else:
        stamp = ""
    return stamp, path.name


def _rows(value: object, label: str, warnings: list[str]) -> list[dict[str, Any]]:
    if value is None:
        return []
    rows = _list(value)
    if rows is None:
        _warning(warnings, label)
        return []
    result = []
    for row in rows:
        if isinstance(row, dict) and row:
            result.append(row)
            if label == "query results" and _query_malformed(row):
                _warning(warnings, label)
            if label == "channel outcomes" and (_identifier(row.get("channel")) is None or type(row.get("degraded")) is not bool):
                _warning(warnings, label)
            if label == "failed references" and (not isinstance(row.get("ref_kind"), str) or not isinstance(row.get("ref_id"), str)):
                _warning(warnings, label)
        else:
            _warning(warnings, label)
    return result


def _queries(run: tuple[Path, dict[str, Any]], warnings: list[str]) -> list[dict[str, Any]]:
    directory, manifest = run
    rows = _rows(manifest.get("query_results"), "query results", warnings)
    sidecar = directory / "query_results.json"
    if sidecar.exists():
        try:
            raw = json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError, RecursionError):
            _warning(warnings, "query results")
        else:
            if not isinstance(raw, list) or not raw:
                _warning(warnings, "query results")
            elif not rows:
                rows = _rows(raw, "query results", warnings)
    return rows


def _bindings(run: tuple[Path, dict[str, Any]], warnings: list[str]) -> list[dict[str, Any]]:
    directory, manifest = run
    rows = _rows(manifest.get("evidence_bindings"), "evidence bindings", warnings)
    rows += _rows(manifest.get("binding_declarations"), "evidence bindings", warnings)
    capture = manifest.get("run_evidence_snapshot")
    if isinstance(capture, dict):
        rows += _rows(capture.get("binding_declarations"), "evidence bindings", warnings)
    elif capture is not None:
        _warning(warnings, "evidence bindings")
    sidecar = directory / "evidence_bindings.json"
    if sidecar.exists():
        try:
            raw = json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError, RecursionError):
            _warning(warnings, "evidence bindings")
        else:
            if not isinstance(raw, list) or not raw:
                _warning(warnings, "evidence bindings")
            else:
                rows += _rows(raw, "evidence bindings", warnings)
    return rows


def _binding_source(row: dict[str, Any]) -> str | None:
    source = _source(row.get("source"))
    if source is not None:
        return source
    return "ado" if any(isinstance(ref, str) and ref.startswith("WI:") for ref in _list(row.get("entity_refs")) or []) else None


def _row_failure(row: dict[str, Any]) -> str | None:
    for key in (*_FAILURE_FIELDS, "source_permission_status"):
        value = row.get(key)
        if _code(value) is not None:
            result = _failure(value)
            if result is not None:
                return result
            if key in {"failure_category", "error_code", "code", "failure", "error"}:
                return "other"
    return None


def _scope_proof(row: dict[str, Any]) -> bool:
    return (
        not _query_malformed(row)
        and row.get("completeness_state") == "FULL"
        and row.get("cap_reached") is False
        and not any(key in row and row[key] is not None for key in _FAILURE_FIELDS)
    )


def _scope_empty(row: dict[str, Any]) -> tuple[bool, bool]:
    if _query_malformed(row):
        return False, False
    count = _int(row.get("raw_count"))
    membership = row.get("membership_ids")
    if count is None or (membership is not None and not isinstance(membership, list)):
        return False, False
    if count != 0 or (isinstance(membership, list) and membership):
        return False, False
    return True, _scope_proof(row)


def _empty_label(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return _NOT_RECORDED
    known = [_scope_empty(row) for row in rows]
    if any(empty and not proven for empty, proven in known):
        return _UNPROVEN
    if all(proven for empty, proven in known):
        return _PROVEN
    if all(not empty for empty, proven in known):
        return _NOT_RECORDED
    return _NOT_RECORDED


def _read(queries: list[dict[str, Any]], outcomes: list[dict[str, Any]], failures: list[dict[str, Any]]) -> str:
    if outcomes and any(_failure(item.get("source_permission_status")) == "denied" for item in outcomes):
        return "not read"
    if any(_row_failure(item) == "not configured" for item in (*outcomes, *failures)):
        return "not configured"
    if any(_state(item.get("degrade_reason")) == "not_read" for item in outcomes):
        return "not read"
    if queries:
        if all(_query_malformed(item) for item in queries):
            return _NOT_RECORDED
        states = [_state(item.get("completeness_state")) for item in queries]
        if any(state in {"error", "failed", "timeout", "denied"} for state in states):
            return "read partly" if any(state in {"full", "complete", "success", "partial", "incremental"} for state in states) else "not read"
        if any(item.get("cap_reached") is True for item in queries):
            return "read partly"
        if any(state in {"partial", "incremental"} for state in states):
            return "read partly"
        if all(_scope_proof(item) for item in queries):
            return "read partly" if failures or any(item.get("degraded") is True for item in outcomes) else "read completely"
        if any(_scope_proof(item) for item in queries):
            return "read partly"
        return "not recorded"
    if outcomes:
        if any(item.get("degraded") is True for item in outcomes):
            return "read partly"
        if any(item.get("degraded") is False for item in outcomes):
            return _NO_PROOF
    if failures:
        return "not read"
    return _NOT_RECORDED


def explain_sources(program: str, *, run: str | None = None, programs_root: Path = PROGRAMS_ROOT) -> dict[str, Any]:
    warnings: list[str] = []
    if not _identifier(program):
        raise ValueError("Invalid program identifier.")
    if run is not None and not _identifier(run):
        raise ValueError("Invalid run identifier.")
    runs = _runs(program, programs_root, warnings)
    if not runs:
        if run is not None:
            _warning(warnings, "gather manifest")
        return {"program": program, "run_id": run, "previous_run_id": None, "sources": [], "warnings": warnings}
    selected = next((item for item in runs if item[0].name == run), None) if run is not None else None
    if run is not None and selected is None:
        _warning(warnings, "gather manifest")
        return {"program": program, "run_id": run, "previous_run_id": None, "sources": [], "warnings": warnings}
    if selected is None:
        pointer = programs_root / program / "runtime" / "gather_runs" / "latest.json"
        if pointer.exists():
            value = _load(pointer, "gather pointer", warnings)
            if value is not None:
                selected = next((item for item in runs if item[0].name == value.get("run_id")), None)
                if selected is None:
                    _warning(warnings, "gather pointer")
        selected = selected or max(runs, key=_sort_key)
    previous = next((item for item in sorted(runs, key=_sort_key, reverse=True)
                     if _sort_key(item) < _sort_key(selected)), None)
    current_warnings: list[str] = []
    previous_warnings: list[str] = []
    query_rows = _queries(selected, current_warnings)
    previous_queries = _queries(previous, previous_warnings) if previous is not None else []
    manifest = selected[1]
    if any(key in manifest and _int(manifest[key]) is None for key in ("discovered_count", "hydrated_count")):
        _warning(current_warnings, "gather manifest")
    outcomes = _rows(manifest.get("channel_outcomes"), "channel outcomes", current_warnings)
    failed = _rows(manifest.get("failed_refs"), "failed references", current_warnings)
    bindings = _bindings(selected, current_warnings)
    names = {item for item in (_source("ado") if query_rows or "discovered_count" in manifest or "hydrated_count" in manifest else None,
                               *(_source(row.get("channel")) for row in outcomes),
                               *(_source(row.get("ref_kind")) for row in failed)) if item is not None}
    for row in bindings:
        source = _binding_source(row)
        if source is not None:
            names.add(source)
    if any(_source(row.get("channel")) is None for row in outcomes if row.get("channel") is not None):
        names.add("other")
    if any(_source(row.get("ref_kind")) is None for row in failed if row.get("ref_kind") is not None):
        names.add("other")
    sources = []
    for name in sorted(names):
        own_queries = query_rows if name == "ado" else []
        own_outcomes = [row for row in outcomes if _source(row.get("channel")) == name]
        own_failed = [row for row in failed if _source(row.get("ref_kind")) == name]
        if name == "other":
            own_outcomes = [row for row in outcomes if _source(row.get("channel")) is None]
            own_failed = [row for row in failed if _source(row.get("ref_kind")) is None]
        failure = next((result for row in [*own_queries, *own_outcomes, *own_failed]
                        if (result := _row_failure(row)) is not None), None)
        if failure is None and any(_state(row.get("completeness_state")) in {"partial", "error", "failed"} for row in own_queries):
            failure = "partial" if any(_state(row.get("completeness_state")) == "partial" for row in own_queries) else "other"
        if failure is None and any(row.get("cap_reached") is True for row in own_queries):
            failure = "partial"
        if failure is None and own_failed:
            failure = "other"
        if failure is None and name == "workiq":
            receipts = [receipt for row in own_outcomes for receipt in _list(row.get("plan_receipts")) or []]
            for receipt in receipts:
                if isinstance(receipt, dict) and _state(receipt.get("status")) in {"error", "failed", "partial"}:
                    failure = _row_failure(receipt) or "other"
                    break
        if failure is None and any(row.get("degraded") is True for row in own_outcomes):
            failure = "other"
        scope_rows: dict[str, list[dict[str, Any]]] = {}
        invalid_scopes = []
        for row in own_queries:
            scope = _identifier(row.get("scope_id"))
            if scope is None:
                _warning(current_warnings, "query results")
                invalid_scopes.append(row)
                continue
            scope_rows.setdefault(scope, []).append(row)
        scopes = []
        scope_entries: list[tuple[str | None, list[dict[str, Any]]]] = [
            *sorted(scope_rows.items()), *((None, [row]) for row in invalid_scopes),
        ]
        for index, (scope, rows) in enumerate(scope_entries, 1):
            prior = [row for row in previous_queries if scope is not None and row.get("scope_id") == scope]
            if any(_int(row.get("raw_count")) not in (None, 0) for row in prior):
                empty = _empty_label(rows)
                if empty == _NOT_RECORDED and any(_scope_empty(row)[0] for row in rows):
                    empty = _UNPROVEN
            else:
                empty = _empty_label(rows)
            scopes.append({"scope": f"ADO scope {index}", "items": sum(item for item in counts if item is not None) if (counts := [_int(row.get("raw_count")) for row in rows]) and all(item is not None for item in counts) else None,
                           "queries": len(rows), "empty": empty})
        if name == "ado":
            discovered = _int(manifest.get("discovered_count"))
            hydrated = _int(manifest.get("hydrated_count"))
            membership = [row.get("membership_ids") for row in own_queries]
            items = (discovered if discovered is not None else
                     len({value for row in membership if isinstance(row, list) for value in row if isinstance(value, str)})
                     if membership and all(isinstance(row, list) for row in membership) else
                     sum(count_value for row in own_queries if (count_value := _int(row.get("raw_count"))) is not None)
                     if own_queries and all(_int(row.get("raw_count")) is not None for row in own_queries) else None)
            if not own_queries and discovered == 0:
                items = None
            queries = len(own_queries) if own_queries else None
        else:
            items = None
            hydrated = None
            query_names = {item.get("query_name") for row in own_outcomes for item in _list(row.get("plan_receipts")) or []
                           if isinstance(item, dict) and isinstance(item.get("query_name"), str)}
            queries = len(query_names) if query_names else None
        binding_count = sum(1 for row in bindings if _binding_source(row) == name) if bindings else None
        empty = _empty_label(own_queries) if name == "ado" else _NOT_RECORDED
        if any(_int(row.get("raw_count")) not in (None, 0) for row in own_queries):
            empty = _NOT_RECORDED
        elif any(scope["empty"] == _UNPROVEN for scope in scopes):
            empty = _UNPROVEN
        sources.append({"source": name, "read": _read(own_queries, own_outcomes, own_failed),
                        "failure": failure, "items": items, "hydrated_items": hydrated, "queries": queries,
                        "failed_refs": len(own_failed), "evidence_bindings": binding_count,
                        "empty": empty, "scopes": scopes})
    warnings.extend(current_warnings)
    warnings.extend(previous_warnings)
    return {"program": program, "run_id": selected[0].name, "previous_run_id": previous[0].name if previous else None,
            "sources": sources, "warnings": list(dict.fromkeys(warnings))}


@app.command("explain")
def sources_explain(
    program: str = typer.Option(..., "--program"),
    run: str | None = typer.Option(None, "--run"),
    format: str = typer.Option("text", "--format"),
) -> None:
    if format not in {"text", "json"}:
        raise typer.BadParameter("Format must be text or json.")
    try:
        result = explain_sources(program, run=run, programs_root=PROGRAMS_ROOT)
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    if format == "json":
        typer.echo(json.dumps(result, sort_keys=True))
        return
    for source in result["sources"]:
        typer.echo(f"{source['source']}: {source['read']}; failure: {source['failure'] or 'not recorded'}; "
                   f"items: {source['items'] if source['items'] is not None else 'not recorded'}; "
                   f"queries: {source['queries'] if source['queries'] is not None else 'not recorded'}; "
                   f"empty: {source['empty']}")
        for scope in source["scopes"]:
            typer.echo(f"  {scope['scope']}: {scope['empty']}; "
                       f"items: {scope['items'] if scope['items'] is not None else 'not recorded'}; "
                       f"queries: {scope['queries']}")
    for warning in result["warnings"]:
        typer.echo(warning)
