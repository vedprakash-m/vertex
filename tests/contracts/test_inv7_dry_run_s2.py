from __future__ import annotations

import ast
from datetime import date, datetime, timezone
import hashlib
from pathlib import Path
import sqlite3

import pytest

from src.commands.confirm import confirm_issue
from src.commands.report import generate_report_draft
from src.core.draft_artifact_store import load_draft_state
from src.core.models import Revision, RiskLevel, WorkItem
from src.core.program_fact_store import ProgramFactInput, ProgramFactStore
from tests.support.report_test_setup import disable_kusto_in_report_copy, stage_v2_report_workspace
from tests.support.synthetic_report_source import EDITION_NAME, build_synthetic_report_source


_REPO_ROOT = Path(__file__).resolve().parents[2]


def _sample_items(as_of: datetime) -> tuple[WorkItem, ...]:
    return (
        WorkItem(
            id=900001,
            type="Feature",
            title="Synthetic Deployment Readiness Feature",
            state="Active",
            assigned_to="Owner One",
            assigned_to_email="owner1@example.test",
            area_path="ExampleProject\\Acme\\Deployment",
            iteration_path="ExampleProject\\Sprint 1",
            target_date=date(2026, 6, 15),
            risk_level=RiskLevel.MEDIUM,
            tags=["acme"],
            custom_fields={},
            revisions=[
                Revision(
                    work_item_id=900001,
                    rev_number=1,
                    changed_by="Owner One",
                    changed_by_email="owner1@example.test",
                    changed_date=as_of,
                    fields_changed={"State": ("Proposed", "Active")},
                )
            ],
            comments=[],
            fetched_at=as_of,
        ),
    )


def _snapshot_tree(root: Path) -> dict[str, tuple[str, int]]:
    if not root.exists():
        return {}
    entries: dict[str, tuple[str, int]] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            entries[path.relative_to(root).as_posix()] = (digest, path.stat().st_mtime_ns)
    return entries


def test_pin_snapshot_deduplicates_by_content_sha256(tmp_path: Path) -> None:
    recorded_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    store = ProgramFactStore("acme", db_root=tmp_path)
    store.append_fact(
        ProgramFactInput(
            fact_type="action.item",
            entity_refs=("ACTION:pin-1",),
            payload={"id": "pin-1", "title": "First"},
        ),
        recorded_at=recorded_at,
    )

    pin1 = store.pin_snapshot(
        metadata={"edition_name": EDITION_NAME, "issue_number": 1},
        created_at=recorded_at,
    )
    pin2 = store.pin_snapshot(
        metadata={"edition_name": EDITION_NAME, "issue_number": 1},
        created_at=recorded_at,
    )

    assert pin2.snapshot_id == pin1.snapshot_id
    assert pin2.content_sha256 == pin1.content_sha256
    with sqlite3.connect(store.db_path) as conn:
        pin_count = conn.execute("SELECT COUNT(*) FROM program_fact_snapshot_pins").fetchone()[0]
    assert pin_count == 1

    store.append_fact(
        ProgramFactInput(
            fact_type="action.item",
            entity_refs=("ACTION:pin-2",),
            payload={"id": "pin-2", "title": "Second"},
        ),
        recorded_at=recorded_at,
    )
    pin3 = store.pin_snapshot(
        metadata={"edition_name": EDITION_NAME, "issue_number": 1},
        created_at=recorded_at,
    )
    assert pin3.snapshot_id != pin1.snapshot_id
    assert pin3.content_sha256 != pin1.content_sha256
    with sqlite3.connect(store.db_path) as conn:
        pin_count_after = conn.execute("SELECT COUNT(*) FROM program_fact_snapshot_pins").fetchone()[0]
    assert pin_count_after == 2


def test_generate_report_draft_dry_run_preserves_protected_state_and_avoids_stray_writes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    archive_root = workspace / "archive"
    db_root = workspace / "vertex-db"
    monkeypatch.setenv("VERTEX_DB_PATH", str(db_root))

    as_of = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    store = ProgramFactStore("acme", db_root=db_root)
    store.initialize()

    generate_report_draft(
        edition_name=EDITION_NAME,
        issue_number=1,
        dry_run=False,
        as_of=as_of,
        reports_root=reports_root,
        archive_root=archive_root,
        programs_root=programs_root,
        work_item_loader=lambda _bundle, ts: (_sample_items(ts), 0),
        open_browser=False,
        correlation_id="seed-run",
    )

    stray_candidates = reports_root / EDITION_NAME / "signal_top3_candidates.yaml"
    if stray_candidates.exists():
        stray_candidates.unlink()

    ledger_dir = programs_root / "acme" / "ledger"
    overrides_dir = programs_root / "acme" / "overrides"
    journal_dir = programs_root / "acme" / "journal"
    program_archive_dir = programs_root / "acme" / "archive"
    review_status_file = programs_root / "acme" / "publications" / EDITION_NAME / "review_status.yaml"

    ledger_before = _snapshot_tree(ledger_dir)
    overrides_before = _snapshot_tree(overrides_dir)
    journal_before = _snapshot_tree(journal_dir)
    archive_before = _snapshot_tree(archive_root)
    program_archive_before = _snapshot_tree(program_archive_dir)
    review_status_before = (
        (hashlib.sha256(review_status_file.read_bytes()).hexdigest(), review_status_file.stat().st_mtime_ns)
        if review_status_file.exists()
        else None
    )
    with sqlite3.connect(store.db_path) as conn:
        pins_before = conn.execute("SELECT COUNT(*) FROM program_fact_snapshot_pins").fetchone()[0]
        revs_before = conn.execute("SELECT COUNT(*) FROM program_fact_revisions").fetchone()[0]

    generate_report_draft(
        edition_name=EDITION_NAME,
        issue_number=1,
        dry_run=True,
        offline=True,
        as_of=as_of,
        reports_root=reports_root,
        archive_root=archive_root,
        programs_root=programs_root,
        open_browser=False,
        correlation_id="dry-run-s2",
    )

    assert _snapshot_tree(ledger_dir) == ledger_before, "Dry-run must not write ledger trace links or events"
    assert _snapshot_tree(overrides_dir) == overrides_before, "Dry-run must not rewrite overrides"
    assert _snapshot_tree(journal_dir) == journal_before, "Dry-run must not mutate journal"
    assert _snapshot_tree(archive_root) == archive_before, "Dry-run must not mutate archive root"
    assert _snapshot_tree(program_archive_dir) == program_archive_before, "Dry-run must not mutate program archive"
    assert not stray_candidates.exists(), "Dry-run must not write reports/<edition>/signal_top3_candidates.yaml"

    if review_status_before is not None:
        review_status_after = (
            hashlib.sha256(review_status_file.read_bytes()).hexdigest(),
            review_status_file.stat().st_mtime_ns,
        )
        assert review_status_after == review_status_before, "Dry-run must not rewrite review_status.yaml"

    with sqlite3.connect(store.db_path) as conn:
        pins_after = conn.execute("SELECT COUNT(*) FROM program_fact_snapshot_pins").fetchone()[0]
        revs_after = conn.execute("SELECT COUNT(*) FROM program_fact_revisions").fetchone()[0]
    assert pins_after == pins_before, "Dry-run must not insert fact snapshot pins"
    assert revs_after == revs_before, "Dry-run must not insert fact revisions"


def test_generate_report_draft_fresh_dry_run_does_not_create_protected_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    archive_root = workspace / "archive"
    db_root = workspace / "vertex-db"
    monkeypatch.setenv("VERTEX_DB_PATH", str(db_root))
    protected_paths = (
        db_root,
        programs_root / "acme" / "overrides",
        programs_root / "acme" / "narratives",
        programs_root / "acme" / "ledger",
        programs_root / "acme" / "journal",
        programs_root / "acme" / "archive",
        archive_root,
    )
    before = {path: _snapshot_tree(path) for path in protected_paths}
    review_status_file = programs_root / "acme" / "publications" / EDITION_NAME / "review_status.yaml"

    generate_report_draft(
        edition_name=EDITION_NAME,
        issue_number=1,
        dry_run=True,
        as_of=datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc),
        reports_root=reports_root,
        archive_root=archive_root,
        programs_root=programs_root,
        work_item_loader=lambda _bundle, ts: (_sample_items(ts), 0),
        open_browser=False,
        correlation_id="fresh-dry-run-s2",
    )

    assert {path: _snapshot_tree(path) for path in protected_paths} == before
    assert not review_status_file.exists()


def test_report_and_confirm_dry_run_reuse_legacy_pin_without_touching_live_db(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = build_synthetic_report_source(tmp_path / "synthetic-source")
    workspace = tmp_path / "workspace"
    reports_root = stage_v2_report_workspace(source, workspace)
    disable_kusto_in_report_copy(reports_root)
    programs_root = workspace / "programs"
    archive_root = workspace / "archive"
    db_root = workspace / "vertex-db"
    monkeypatch.setenv("VERTEX_DB_PATH", str(db_root))
    as_of = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    store = ProgramFactStore("acme", db_root=db_root)
    store.initialize()
    pin = store.pin_snapshot(
        metadata={"edition_name": EDITION_NAME, "issue_number": 1},
        created_at=as_of,
    )
    legacy_snapshot_id = "f5b3bd71-8e0a-41b7-bd70-79d4bbf6f8d7"
    with sqlite3.connect(store.db_path) as connection:
        connection.execute(
            "UPDATE program_fact_snapshot_members SET snapshot_id = ? WHERE snapshot_id = ?",
            (legacy_snapshot_id, pin.snapshot_id),
        )
        connection.execute(
            "UPDATE program_fact_snapshot_pins SET snapshot_id = ? WHERE snapshot_id = ?",
            (legacy_snapshot_id, pin.snapshot_id),
        )
    db_before = _snapshot_tree(db_root)
    protected_paths = (
        programs_root / "acme" / "overrides",
        programs_root / "acme" / "narratives",
        programs_root / "acme" / "ledger",
        programs_root / "acme" / "journal",
        programs_root / "acme" / "archive",
        archive_root,
    )
    before = {path: _snapshot_tree(path) for path in protected_paths}

    generate_report_draft(
        edition_name=EDITION_NAME,
        issue_number=1,
        dry_run=True,
        as_of=as_of,
        reports_root=reports_root,
        archive_root=archive_root,
        programs_root=programs_root,
        work_item_loader=lambda _bundle, ts: (_sample_items(ts), 0),
        open_browser=False,
        correlation_id="seeded-dry-run-s2",
    )

    assert _snapshot_tree(db_root) == db_before
    assert {path: _snapshot_tree(path) for path in protected_paths} == before
    draft_state = load_draft_state(
        EDITION_NAME,
        issue_number=1,
        programs_root=programs_root,
    )
    assert draft_state["program_fact_snapshot"]["snapshot_id"] == legacy_snapshot_id
    assert draft_state["program_fact_snapshot"]["ephemeral"] is False
    db_before_confirm = _snapshot_tree(db_root)
    state_before_confirm = {path: _snapshot_tree(path) for path in protected_paths}

    confirm_issue(
        EDITION_NAME,
        issue_number=1,
        dry_run=True,
        reports_root=reports_root,
        archive_root=archive_root,
        programs_root=programs_root,
    )

    assert _snapshot_tree(db_root) == db_before_confirm
    assert {path: _snapshot_tree(path) for path in protected_paths} == state_before_confirm


def _function_guards_call_on_dry_run(fn: ast.FunctionDef, callee_names: set[str]) -> list[str]:
    """Return unguarded durable-write callee names inside *fn* when *fn* runs with dry_run."""
    unguarded: list[str] = []

    def _is_dry_run_guard(test: ast.AST) -> str | None:
        if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
            inner = test.operand
            if isinstance(inner, ast.Name) and inner.id == "dry_run":
                return "not_dry_run"
            if isinstance(inner, ast.Attribute) and inner.attr == "dry_run":
                return "not_dry_run"
        if isinstance(test, ast.Name) and test.id == "dry_run":
            return "dry_run"
        if isinstance(test, ast.Attribute) and test.attr == "dry_run":
            return "dry_run"
        if isinstance(test, ast.BoolOp):
            for value in test.values:
                kind = _is_dry_run_guard(value)
                if kind is not None:
                    return kind
        return None

    early_return_line: int | None = None
    for stmt in fn.body:
        if isinstance(stmt, ast.If) and _is_dry_run_guard(stmt.test) == "dry_run":
            if any(isinstance(sub, ast.Return) for sub in stmt.body):
                early_return_line = stmt.lineno
                break

    def _visit_block(stmts: list[ast.stmt], *, guarded: bool) -> None:
        for stmt in stmts:
            if early_return_line is not None and stmt.lineno > early_return_line:
                effective_guarded = True
            else:
                effective_guarded = guarded

            if isinstance(stmt, ast.If):
                guard_kind = _is_dry_run_guard(stmt.test)
                if guard_kind == "not_dry_run":
                    _visit_block(stmt.body, guarded=True)
                    _visit_block(stmt.orelse, guarded=effective_guarded)
                    continue
                if guard_kind == "dry_run":
                    _visit_block(stmt.body, guarded=effective_guarded)
                    _visit_block(stmt.orelse, guarded=True)
                    continue

            if isinstance(stmt, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try)):
                for child_list_name in ("body", "orelse", "finalbody"):
                    child_list = getattr(stmt, child_list_name, None)
                    if isinstance(child_list, list):
                        _visit_block(child_list, guarded=effective_guarded)
                handlers = getattr(stmt, "handlers", None)
                if isinstance(handlers, list):
                    for handler in handlers:
                        _visit_block(handler.body, guarded=effective_guarded)
                continue

            if not effective_guarded:
                for sub in ast.walk(stmt):
                    if isinstance(sub, ast.Call):
                        name = (
                            sub.func.id
                            if isinstance(sub.func, ast.Name)
                            else sub.func.attr
                            if isinstance(sub.func, ast.Attribute)
                            else None
                        )
                        if name in callee_names:
                            unguarded.append(f"{fn.name}:{sub.lineno}:{name}")

    _visit_block(fn.body, guarded=False)
    return unguarded


def _guarded_in_module(rel_path: str, protected_callees: set[str]) -> list[str]:
    tree = ast.parse((_REPO_ROOT / rel_path).read_text(encoding="utf-8"), filename=rel_path)
    functions = {node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}

    def _calls_any(fn: ast.FunctionDef, names: set[str]) -> bool:
        return any(
            isinstance(sub, ast.Call)
            and (
                (isinstance(sub.func, ast.Name) and sub.func.id in names)
                or (isinstance(sub.func, ast.Attribute) and sub.func.attr in names)
            )
            for sub in ast.walk(fn)
        )

    unguarded_helpers = {
        name: _function_guards_call_on_dry_run(fn, protected_callees)
        for name, fn in functions.items()
        if _calls_any(fn, protected_callees)
    }

    violations: list[str] = []
    for helper_name, helper_violations in unguarded_helpers.items():
        if not helper_violations:
            continue
        callers = [fn for fn in functions.values() if _calls_any(fn, {helper_name})]
        if callers and all(not _function_guards_call_on_dry_run(caller, {helper_name}) for caller in callers):
            continue
        for item in helper_violations:
            violations.append(f"{rel_path}:{item}")
    return violations


def test_inv7_dry_run_entry_points_and_report_stages_guard_protected_writes() -> None:
    targets = {
        "src/core/stages/fetch_stage.py": {"record_trace_link"},
        "src/core/stages/resolution_stage.py": {"pin_snapshot", "seed_overrides_from_prior"},
        "src/commands/report_ai.py": {"_write_top3_candidates"},
    }
    violations: list[str] = []

    for rel_path, protected_callees in targets.items():
        violations.extend(_guarded_in_module(rel_path, protected_callees))

    durable_command_writes = {
        "write_confirmed",
        "write_confirmed_issue",
        "record_adoption",
        "record_trace_link",
        "append_fact",
        "seed_overrides_from_prior",
        "pin_snapshot",
    }
    for path in sorted((_REPO_ROOT / "src" / "commands").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                param_names = {a.arg for a in node.args.args + node.args.kwonlyargs}
                if "dry_run" in param_names:
                    for item in _function_guards_call_on_dry_run(node, durable_command_writes):
                        violations.append(f"{path.relative_to(_REPO_ROOT).as_posix()}:{item}")

    assert violations == [], f"INV-7 unguarded protected writes in dry-run paths: {violations}"
