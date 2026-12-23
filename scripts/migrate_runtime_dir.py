#!/usr/bin/env python3
"""Migrate runtime-tier files from the program root into ``runtime/`` (declutter.md §6 Phase 1-C).

Runtime artifacts (T-3 platform-internal files) currently live at
``programs/<id>/<file>``. After Phase 1-B flips the canonical write getters to
``runtime/<file>``, this script moves the legacy root copies into the canonical
``runtime/`` subdir so an already-onboarded program matches the post-1-B layout a
freshly-onboarded program inherits from the scaffold (Phase 2-A).

The artifact set is sourced from the single Zone-A registry
(``src.core.program_paths.RUNTIME_ARTIFACTS``); this script never re-declares a
filename. ``platform_proof_log.yaml`` is deliberately NOT in the set — it is
classified T-4 and stays at root (not purgeable ``runtime/``).

Usage::

    python scripts/migrate_runtime_dir.py --verify
    python scripts/migrate_runtime_dir.py --all                 # dry-run: show moves
    python scripts/migrate_runtime_dir.py --all --execute       # do the moves
    python scripts/migrate_runtime_dir.py --rollback            # dry-run: show rollback
    python scripts/migrate_runtime_dir.py --rollback --execute [--force]
    python scripts/migrate_runtime_dir.py --cleanup-legacy [--program <id>]

Flags:
    --program <id>   Operate on a single program (default with --execute/--rollback/--cleanup-legacy: all).
    --all             Operate on every program under PROGRAMS_ROOT that has legacy runtime files at root.
    --execute         Actually perform writes, including rollback and cleanup application.
    --dry-run         Show what would happen; no writes (default unless --execute).
    --verify          Report which programs have runtime files at root; no moves (read-only).
    --rollback        Reverse the migration using the root manifest.
    --force           --rollback: bypass ONLY the 30-day age check (never the mtime/hash guard).
    --cleanup-legacy  Delete legacy root runtime files that still match the manifest and whose canonical
                      counterpart exists (after 2 clean DC-02 runs). Runtime-legacy cleanup only.
    --registry-dispositions <path>
                      Reconcile an existing channel registry with an approved keyed row manifest.

Safety:
    * The runtime manifest is written to the program **root** at
      ``.runtime_migration_manifest.json`` (NOT inside ``runtime/``) so it
      survives an operator purge of ``runtime/`` (R-11, R-12).
    * SQLite artifacts (``channel_registry.sqlite3``, ``vertex_analytics.sqlite3``)
      are WAL-checkpointed (``PRAGMA wal_checkpoint(TRUNCATE)``) before the move,
      and their ``-wal``/``-shm`` sidecars move together. Moving only the
      ``.sqlite3`` while leaving a meaningful ``-wal`` behind causes data loss on
      the next open (R-2).
    * The script is idempotent: a partial move is safe to re-run.
    * Rollback refuses (without ``--force``) when ``first_migrated_at`` is older
      than 30 days OR any canonical file's current mtime/hash differs from the
      recorded value — a stale rollback would lose live writes (R-13).
    * Run while all ``gather``/``doctor``/analytics processes are idle (R-2′).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.core.program_paths import (  # noqa: E402
    RUNTIME_ARTIFACTS,
    RUNTIME_ARTIFACTS_BY_NAME,
    RUNTIME_SUBDIR,
    get_runtime_dir,
)

# Manifest schema + identity. Bumped only on a breaking manifest-shape change.
MANIFEST_SCHEMA_VERSION = "1.0"
MANIFEST_FILENAME = ".runtime_migration_manifest.json"
# A-11: vertex_analytics rebuild is NOT lossless today (dri_response_log,
# contradiction_state). It is reclassified T-3b checkpointed, so it IS migrated —
# but never relied on as disposable. Keep it in RUNTIME_FILES unconditionally;
# the registry's ``checkpointed`` flag carries the safety contract.
SQLITE_ARTIFACT_NAMES = frozenset(
    name for name, art in RUNTIME_ARTIFACTS_BY_NAME.items() if art.filename.endswith(".sqlite3")
)
ROLLBACK_WINDOW_DAYS = 30


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
        return h.hexdigest()


def _file_record(path: Path) -> dict[str, object]:
    return {
        "size": path.stat().st_size,
        "mtime": path.stat().st_mtime_ns,
        "sha256": _sha256_file(path),
    }


def _quote_identifier(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _sqlite_tables(path: Path) -> tuple[str, ...]:
    connection = sqlite3.connect(str(path))
    try:
        return tuple(
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        )
    finally:
        connection.close()


def _sqlite_table_info(
    connection: sqlite3.Connection,
    table_name: str,
) -> list[sqlite3.Row]:
    return list(connection.execute(f"PRAGMA table_info({_quote_identifier(table_name)})").fetchall())


def _sqlite_backup(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    source_connection = sqlite3.connect(str(source), timeout=3.0)
    try:
        destination_connection = sqlite3.connect(str(destination))
        try:
            source_connection.backup(destination_connection)
        finally:
            destination_connection.close()
    finally:
        source_connection.close()


def _table_rows(
    connection: sqlite3.Connection,
    table_name: str,
    columns: tuple[str, ...],
) -> list[tuple[object, ...]]:
    selected = ", ".join(_quote_identifier(column) for column in columns)
    return [
        tuple(row)
        for row in connection.execute(
            f"SELECT {selected} FROM {_quote_identifier(table_name)}"
        ).fetchall()
    ]


def _table_content_hash(rows: list[tuple[object, ...]]) -> str:
    payload = json.dumps(
        sorted(rows, key=repr),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def _row_content_hash(row: tuple[object, ...]) -> str:
    payload = json.dumps(list(row), separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _read_json_file(path: Path, label: str) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise RuntimeError(f"{label} is missing: {path}") from error
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"cannot read {label} {path}: {error}") from error
    if not isinstance(payload, dict):
        raise RuntimeError(f"{label} must contain a JSON object: {path}")
    return payload


def _is_sha256(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdef" for character in value)
    )


def _registry_reconciliation_report(
    legacy_path: Path,
    canonical_path: Path,
    manifest_path: Path,
    program_id: str,
    *,
    validate_file_hashes: bool = True,
    validate_canonical_rows: bool = True,
) -> dict[str, object]:
    manifest = _read_json_file(manifest_path, "registry disposition manifest")
    if manifest.get("schema_version") != "1.0":
        raise RuntimeError(
            f"unsupported registry disposition manifest schema: {manifest.get('schema_version')!r}"
        )
    if manifest.get("program_id") != program_id:
        raise RuntimeError(
            f"registry disposition manifest program_id {manifest.get('program_id')!r} "
            f"does not match {program_id!r}"
        )
    captured_at = manifest.get("captured_at_utc")
    if not isinstance(captured_at, str):
        raise RuntimeError("registry disposition manifest requires captured_at_utc")
    try:
        datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
    except ValueError as error:
        raise RuntimeError("registry disposition captured_at_utc is invalid") from error
    if not isinstance(manifest.get("decision"), str) or not manifest["decision"].strip():
        raise RuntimeError("registry disposition manifest requires a decision")
    if not isinstance(manifest.get("requires_owner_approval"), bool):
        raise RuntimeError(
            "registry disposition manifest requires requires_owner_approval"
        )
    entries = manifest.get("rows")
    if not isinstance(entries, list):
        raise RuntimeError("registry disposition manifest 'rows' must be a list")

    if validate_file_hashes:
        capture_path = manifest_path.parent / "capture-manifest.json"
        capture = _read_json_file(capture_path, "registry capture manifest")
        capture_files = capture.get("files")
        if not isinstance(capture_files, dict):
            raise RuntimeError("registry capture manifest 'files' must be an object")
        expected_files = (
            ("legacy_channel_registry.sqlite3", legacy_path),
            ("canonical_channel_registry.sqlite3", canonical_path),
        )
        for label, path in expected_files:
            record = capture_files.get(label)
            if not isinstance(record, dict) or not _is_sha256(record.get("sha256")):
                raise RuntimeError(f"registry capture manifest is missing {label}.sha256")
            observed = _sha256_file(path)
            if observed != record["sha256"]:
                raise RuntimeError(
                    f"{label} hash changed: expected {record['sha256']}, observed {observed}"
                )

    dispositions: dict[tuple[str, tuple[tuple[str, object], ...]], dict] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise RuntimeError("registry disposition rows must be objects")
        table_name = entry.get("table")
        primary_key = entry.get("primary_key")
        if (
            not isinstance(table_name, str)
            or not table_name
            or not isinstance(primary_key, dict)
            or not primary_key
        ):
            raise RuntimeError("registry disposition requires table and primary_key")
        manifest_key = (table_name, tuple(sorted(primary_key.items())))
        if manifest_key in dispositions:
            raise RuntimeError(f"duplicate registry disposition for {table_name} {primary_key}")
        kind = entry.get("kind")
        if kind not in {"obsolete", "preserve"}:
            raise RuntimeError(f"unknown registry disposition kind {kind!r}")
        if not isinstance(entry.get("reason"), str) or not entry["reason"].strip():
            raise RuntimeError(f"registry disposition for {table_name} requires a reason")
        if not _is_sha256(entry.get("legacy_row_sha256")):
            raise RuntimeError(f"registry disposition for {table_name} requires legacy_row_sha256")
        canonical_hash = entry.get("canonical_row_sha256")
        if (
            "canonical_row_sha256" not in entry
            or (canonical_hash is not None and not _is_sha256(canonical_hash))
        ):
            raise RuntimeError(
                f"registry disposition for {table_name} requires canonical_row_sha256"
            )
        if not isinstance(entry.get("evidence"), dict):
            raise RuntimeError(
                f"registry disposition for {table_name} requires evidence"
            )
        dispositions[manifest_key] = entry

    legacy_connection = sqlite3.connect(str(legacy_path), timeout=3.0)
    canonical_connection = sqlite3.connect(str(canonical_path), timeout=3.0)
    legacy_connection.row_factory = sqlite3.Row
    canonical_connection.row_factory = sqlite3.Row
    preserve_rows: list[dict[str, object]] = []
    legacy_rows = 0
    exact_rows = 0
    obsolete_rows = 0
    seen: set[tuple[str, tuple[tuple[str, object], ...]]] = set()
    try:
        canonical_tables = set(_sqlite_tables(canonical_path))
        for table_name in _sqlite_tables(legacy_path):
            if table_name not in canonical_tables:
                raise RuntimeError(
                    f"canonical SQLite database is missing table {table_name!r}"
                )
            legacy_info = _sqlite_table_info(legacy_connection, table_name)
            canonical_info = _sqlite_table_info(canonical_connection, table_name)
            legacy_columns = tuple(str(row["name"]) for row in legacy_info)
            canonical_columns = {str(row["name"]) for row in canonical_info}
            missing = tuple(column for column in legacy_columns if column not in canonical_columns)
            if missing:
                raise RuntimeError(
                    f"canonical SQLite table {table_name!r} is missing columns: "
                    + ", ".join(missing)
                )
            primary_key_columns = tuple(
                str(row["name"])
                for row in sorted(
                    (item for item in legacy_info if int(item["pk"]) > 0),
                    key=lambda item: int(item["pk"]),
                )
            )
            rows = _table_rows(legacy_connection, table_name, legacy_columns)
            if rows and not primary_key_columns:
                raise RuntimeError(
                    f"legacy SQLite table {table_name!r} has rows but no primary key"
                )
            legacy_rows += len(rows)
            canonical_rows = _table_rows(canonical_connection, table_name, legacy_columns)
            canonical_by_key = {
                tuple(row[legacy_columns.index(column)] for column in primary_key_columns): row
                for row in canonical_rows
            }
            for row in rows:
                key_values = tuple(
                    row[legacy_columns.index(column)] for column in primary_key_columns
                )
                lookup_key = (
                    table_name,
                    tuple(sorted(zip(primary_key_columns, key_values))),
                )
                canonical_row = canonical_by_key.get(key_values)
                if canonical_row == row:
                    exact_rows += 1
                    if lookup_key in dispositions:
                        if validate_canonical_rows:
                            raise RuntimeError(
                                f"unexpected registry disposition for exact row {table_name} "
                                f"{dict(zip(primary_key_columns, key_values))}"
                            )
                    else:
                        continue
                entry = dispositions.get(lookup_key)
                if entry is None:
                    raise RuntimeError(
                        f"missing registry disposition for {table_name} "
                        f"{dict(zip(primary_key_columns, key_values))}"
                    )
                seen.add(lookup_key)
                if entry["legacy_row_sha256"] != _row_content_hash(row):
                    raise RuntimeError(
                        f"legacy row hash changed for {table_name} "
                        f"{dict(zip(primary_key_columns, key_values))}"
                    )
                if validate_canonical_rows:
                    canonical_hash = (
                        _row_content_hash(canonical_row)
                        if canonical_row is not None
                        else None
                    )
                    if entry["canonical_row_sha256"] != canonical_hash:
                        raise RuntimeError(
                            f"canonical row hash changed for {table_name} "
                            f"{dict(zip(primary_key_columns, key_values))}"
                        )
                    if entry["kind"] == "preserve" and canonical_row is not None:
                        raise RuntimeError(
                            f"preserve disposition cannot replace an existing canonical "
                            f"row for {table_name} {dict(zip(primary_key_columns, key_values))}"
                        )
                elif entry["kind"] == "preserve" and canonical_row != row:
                    raise RuntimeError(
                        f"preserved canonical row changed for {table_name} "
                        f"{dict(zip(primary_key_columns, key_values))}"
                    )
                if entry["kind"] == "obsolete":
                    obsolete_rows += 1
                else:
                    preserve_rows.append(
                        {
                            "table": table_name,
                            "primary_key": dict(zip(primary_key_columns, key_values)),
                            "columns": legacy_columns,
                            "row": row,
                            "values": dict(zip(legacy_columns, row)),
                            "evidence": entry.get("evidence"),
                        }
                    )
        unexpected = set(dispositions) - seen
        if unexpected:
            table_name, key_items = next(iter(unexpected))
            raise RuntimeError(
                f"unexpected registry disposition for {table_name} {dict(key_items)}"
            )
    finally:
        legacy_connection.close()
        canonical_connection.close()

    expected_summary = {
        "legacy_rows": legacy_rows,
        "exact_preserved": exact_rows,
        "non_exact_dispositions": len(entries),
        "rows_to_insert_via_store_api": len(preserve_rows),
        "rows_marked_obsolete": obsolete_rows,
    }
    summary = manifest.get("summary")
    if not isinstance(summary, dict):
        raise RuntimeError("registry disposition manifest 'summary' must be an object")
    for summary_key, expected in expected_summary.items():
        if summary_key == "exact_preserved" and not validate_canonical_rows:
            continue
        if summary.get(summary_key) != expected:
            raise RuntimeError(
                f"registry disposition summary {summary_key} is "
                f"{summary.get(summary_key)!r}; "
                f"expected {expected}"
            )
    return {
        "path": str(manifest_path.resolve()),
        "sha256": _sha256_file(manifest_path),
        "legacy_rows": legacy_rows,
        "exact": exact_rows,
        "obsolete": obsolete_rows,
        "preserve": len(preserve_rows),
        "preserve_rows": preserve_rows,
    }


def _apply_preserved_registry_rows(
    canonical_path: Path,
    program_id: str,
    preserve_rows: list[dict[str, object]],
) -> None:
    from src.core.source_candidate_store import (
        SourceCandidateStore,
        _attempt_from_row,
        _candidate_from_row,
        _intent_from_row,
    )

    store = SourceCandidateStore(canonical_path, program_id, ensure_schema=False)
    table_order = {
        "source_intents": 0,
        "source_candidates": 1,
        "candidate_intent_matches": 2,
        "discovery_attempts": 3,
    }
    for item in sorted(
        preserve_rows,
        key=lambda value: table_order.get(str(value["table"]), len(table_order)),
    ):
        table = str(item["table"])
        values = item["values"]
        if not isinstance(values, dict):
            raise RuntimeError(f"invalid preserved registry row payload for {table}")
        if table == "source_intents":
            store.upsert_intent(_intent_from_row(values))  # type: ignore[arg-type]
        elif table == "source_candidates":
            evidence = item.get("evidence")
            if not isinstance(evidence, dict) or evidence.get("pii_prescrubbed") is not True:
                raise RuntimeError(
                    "preserved source_candidates row requires evidence.pii_prescrubbed=true"
                )
            store.upsert_candidate(
                _candidate_from_row(values),  # type: ignore[arg-type]
                pii_prescrubbed=True,
            )
        elif table == "candidate_intent_matches":
            store.link_candidate_to_intent(
                str(values["candidate_id"]),
                str(values["intent_id"]),
                float(values["match_confidence"]),
            )
        elif table == "discovery_attempts":
            store.record_attempt(_attempt_from_row(values))  # type: ignore[arg-type]
        else:
            raise RuntimeError(
                f"preserved registry table {table!r} has no approved owning-store replay"
            )


def _verify_preserved_registry_rows(
    canonical_path: Path,
    preserve_rows: list[dict[str, object]],
) -> None:
    connection = sqlite3.connect(str(canonical_path), timeout=3.0)
    try:
        for item in preserve_rows:
            table = str(item["table"])
            primary_key = item["primary_key"]
            values = item["values"]
            if not isinstance(primary_key, dict) or not isinstance(values, dict):
                raise RuntimeError(f"invalid preserved registry row for {table}")
            columns = ", ".join(_quote_identifier(column) for column in values)
            predicate = " AND ".join(
                f"{_quote_identifier(column)} IS ?" for column in primary_key
            )
            row = connection.execute(
                f"SELECT {columns} FROM {_quote_identifier(table)} WHERE {predicate}",
                tuple(primary_key.values()),
            ).fetchone()
            if row is None or tuple(row) != tuple(values.values()):
                raise RuntimeError(f"owning store did not preserve exact row for {table}")
    finally:
        connection.close()


def _validate_preserved_registry_replay(
    canonical_path: Path,
    program_id: str,
    preserve_rows: list[dict[str, object]],
) -> None:
    if not preserve_rows:
        return
    with tempfile.TemporaryDirectory(prefix="vertex-registry-preserve-") as temp_root:
        candidate_path = Path(temp_root) / RUNTIME_ARTIFACTS_BY_NAME["channel_registry"].filename
        _sqlite_backup(canonical_path, candidate_path)
        _apply_preserved_registry_rows(candidate_path, program_id, preserve_rows)
        _verify_preserved_registry_rows(candidate_path, preserve_rows)


def _remove_sqlite_sidecars(path: Path) -> None:
    for sidecar in _sqlite_sidecars(path):
        sidecar.unlink(missing_ok=True)


def _sqlite_superset_report(legacy_path: Path, canonical_path: Path) -> dict[str, dict[str, object]]:
    if not canonical_path.exists():
        raise RuntimeError("canonical SQLite database is missing")
    legacy_connection = sqlite3.connect(str(legacy_path), timeout=3.0)
    canonical_connection = sqlite3.connect(str(canonical_path), timeout=3.0)
    legacy_connection.row_factory = sqlite3.Row
    canonical_connection.row_factory = sqlite3.Row
    report: dict[str, dict[str, object]] = {}
    try:
        canonical_tables = set(_sqlite_tables(canonical_path))
        for table_name in _sqlite_tables(legacy_path):
            if table_name not in canonical_tables:
                raise RuntimeError(f"canonical SQLite database is missing table {table_name!r}")
            legacy_info = _sqlite_table_info(legacy_connection, table_name)
            canonical_info = _sqlite_table_info(canonical_connection, table_name)
            legacy_columns = tuple(str(row["name"]) for row in legacy_info)
            canonical_columns = {str(row["name"]) for row in canonical_info}
            missing = tuple(column for column in legacy_columns if column not in canonical_columns)
            if missing:
                raise RuntimeError(
                    f"canonical SQLite table {table_name!r} is missing columns: "
                    + ", ".join(missing)
                )
            legacy_rows = _table_rows(legacy_connection, table_name, legacy_columns)
            canonical_rows = _table_rows(canonical_connection, table_name, legacy_columns)
            missing_rows = sorted(set(legacy_rows) - set(canonical_rows), key=repr)
            if missing_rows:
                raise RuntimeError(
                    f"canonical SQLite table {table_name!r} is missing "
                    f"{len(missing_rows)} legacy row(s)"
                )
            report[table_name] = {
                "legacy_rows": len(legacy_rows),
                "canonical_rows": len(canonical_rows),
                "content_sha256": _table_content_hash(canonical_rows),
            }
        return report
    finally:
        legacy_connection.close()
        canonical_connection.close()


def _validate_analytics_merge(legacy_path: Path, canonical_path: Path) -> dict[str, dict[str, object]]:
    with tempfile.TemporaryDirectory(prefix="vertex-analytics-parity-") as temp_root:
        temp_legacy = Path(temp_root) / "legacy.sqlite3"
        temp_canonical = Path(temp_root) / "canonical.sqlite3"
        _sqlite_backup(legacy_path, temp_legacy)
        _sqlite_backup(canonical_path, temp_canonical)
        return _merge_analytics_databases(temp_legacy, temp_canonical)


def _merge_analytics_databases(
    legacy_path: Path,
    canonical_path: Path,
) -> dict[str, dict[str, object]]:
    if not canonical_path.exists():
        raise RuntimeError("canonical analytics database is missing")
    legacy_connection = sqlite3.connect(str(legacy_path), timeout=3.0)
    canonical_connection = sqlite3.connect(str(canonical_path), timeout=3.0)
    legacy_connection.row_factory = sqlite3.Row
    canonical_connection.row_factory = sqlite3.Row
    revision_columns = (
        "updated_at",
        "recorded_at",
        "generated_at",
        "confirmed_at",
        "applied_at",
        "sent_at",
        "overridden_at",
    )
    reports: dict[str, dict[str, object]] = {}
    try:
        canonical_connection.execute("BEGIN IMMEDIATE")
        for table_name in _sqlite_tables(legacy_path):
            legacy_info = _sqlite_table_info(legacy_connection, table_name)
            legacy_columns = tuple(str(row["name"]) for row in legacy_info)
            canonical_tables = {
                row[0]
                for row in canonical_connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            }
            if table_name not in canonical_tables:
                create_sql = legacy_connection.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
                    (table_name,),
                ).fetchone()
                if create_sql is None or not create_sql[0]:
                    raise RuntimeError(f"cannot recreate analytics table {table_name!r}")
                canonical_connection.execute(str(create_sql[0]))
            canonical_info = _sqlite_table_info(canonical_connection, table_name)
            canonical_columns = tuple(str(row["name"]) for row in canonical_info)
            missing = tuple(column for column in legacy_columns if column not in canonical_columns)
            if missing:
                raise RuntimeError(
                    f"canonical analytics table {table_name!r} is missing legacy columns: "
                    + ", ".join(missing)
                )
            primary_key_columns = tuple(
                str(row["name"])
                for row in sorted(
                    (item for item in legacy_info if int(item["pk"]) > 0),
                    key=lambda item: int(item["pk"]),
                )
            )
            legacy_rows = _table_rows(legacy_connection, table_name, legacy_columns)
            canonical_rows = _table_rows(canonical_connection, table_name, legacy_columns)
            canonical_by_key = {
                tuple(row[legacy_columns.index(column)] for column in primary_key_columns): row
                for row in canonical_rows
            } if primary_key_columns else {row: row for row in canonical_rows}
            placeholders = ", ".join("?" for _ in legacy_columns)
            column_sql = ", ".join(_quote_identifier(column) for column in legacy_columns)
            inserted = 0
            updated = 0
            unchanged = 0
            canonical_wins = 0
            for row in legacy_rows:
                key = (
                    tuple(row[legacy_columns.index(column)] for column in primary_key_columns)
                    if primary_key_columns
                    else row
                )
                existing = canonical_by_key.get(key)
                if existing is None:
                    canonical_connection.execute(
                        f"INSERT INTO {_quote_identifier(table_name)} ({column_sql}) "
                        f"VALUES ({placeholders})",
                        row,
                    )
                    canonical_by_key[key] = row
                    inserted += 1
                    continue
                if tuple(existing) == tuple(row):
                    unchanged += 1
                    continue
                revision_column = next(
                    (
                        column
                        for column in revision_columns
                        if column in legacy_columns
                        and row[legacy_columns.index(column)] is not None
                        and existing[legacy_columns.index(column)] is not None
                    ),
                    None,
                )
                if revision_column is None:
                    raise RuntimeError(
                        f"analytics table {table_name!r} has an ambiguous content conflict for key {key!r}"
                    )
                revision_index = legacy_columns.index(revision_column)
                if str(row[revision_index]) > str(existing[revision_index]):
                    assignments = ", ".join(
                        f"{_quote_identifier(column)} = ?"
                        for column in legacy_columns
                        if column not in primary_key_columns
                    )
                    update_columns = tuple(
                        column for column in legacy_columns if column not in primary_key_columns
                    )
                    predicate = " AND ".join(
                        f"{_quote_identifier(column)} = ?" for column in primary_key_columns
                    )
                    canonical_connection.execute(
                        f"UPDATE {_quote_identifier(table_name)} SET {assignments} WHERE {predicate}",
                        tuple(row[legacy_columns.index(column)] for column in update_columns) + key,
                    )
                    canonical_by_key[key] = row
                    updated += 1
                else:
                    canonical_wins += 1
            final_rows = _table_rows(canonical_connection, table_name, legacy_columns)
            reports[table_name] = {
                "legacy_rows": len(legacy_rows),
                "canonical_rows": len(final_rows),
                "primary_key": list(primary_key_columns),
                "inserted": inserted,
                "updated": updated,
                "unchanged": unchanged,
                "canonical_wins": canonical_wins,
                "content_sha256": _table_content_hash(final_rows),
            }
        canonical_connection.commit()
        return reports
    except Exception:
        canonical_connection.rollback()
        raise
    finally:
        legacy_connection.close()
        canonical_connection.close()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _is_locked_by_sqlite(db_path: Path) -> bool:
    """Best-effort probe for an active SQLite writer.

    Sidecar presence (``-wal``/``-shm``) alone is NOT proof of an active writer —
    SQLite may leave them behind when idle (R-2). We treat a leftover sidecar as
    benign *after* a successful checkpoint; an actual lock surfaces as a failed
    checkpoint or an ``OperationalError("database is locked")`` on connect.
    """
    try:
        conn = sqlite3.connect(str(db_path), timeout=2.0)
    except sqlite3.OperationalError:
        return True
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        conn.commit()
    except sqlite3.OperationalError:
        return True
    finally:
        try:
            conn.close()
        except sqlite3.OperationalError:
            return True
    return False


def _checkpoint_sqlite(db_path: Path) -> tuple[bool, str]:
    """Flush WAL pages into the main file. Returns (ok, reason)."""
    if not db_path.exists():
        return True, "absent"
    try:
        conn = sqlite3.connect(str(db_path), timeout=3.0)
    except sqlite3.OperationalError as exc:
        return False, f"connect failed: {exc}"
    try:
        conn.execute("PRAGMA busy_timeout=3000;")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        conn.commit()
    except sqlite3.OperationalError as exc:
        return False, f"wal_checkpoint failed: {exc}"
    finally:
        try:
            conn.close()
        except sqlite3.OperationalError:
            return False, "close failed (locked on close)"
    return True, "ok"


def _sqlite_sidecars(db_path: Path) -> list[Path]:
    """Return the existing ``-wal``/``-shm`` sidecars for ``db_path``.

    SQLite names sidecars ``<dbfilename>-wal`` / ``<dbfilename>-shm`` (appended
    to the full db filename, not a suffix swap), so construct via ``with_name``.
    """
    candidates = (db_path.with_name(db_path.name + "-wal"), db_path.with_name(db_path.name + "-shm"))
    return [p for p in candidates if p.exists()]


def _move_db_with_sidecars(src_db: Path, dest_db: Path) -> None:
    """Move a SQLite db and its sidecars together (R-2). ``src_db`` must exist."""
    dest_db.parent.mkdir(parents=True, exist_ok=True)
    # Capture sidecar list BEFORE moving the db, so existence is unambiguous.
    sidecars = _sqlite_sidecars(src_db)
    src_db.replace(dest_db)
    for sidecar in sidecars:
        sidecar.replace(dest_db.parent / sidecar.name)


def _list_programs(programs_root: Path) -> list[Path]:
    if not programs_root.exists():
        return []
    return sorted(p for p in programs_root.iterdir() if p.is_dir() and not p.name.startswith("."))


def _legacy_runtime_files(program_dir: Path) -> list[tuple[str, Path]]:
    """Return ``(artifact_name, legacy_path)`` for runtime artifacts still at root."""
    out: list[tuple[str, Path]] = []
    for art in RUNTIME_ARTIFACTS:
        legacy = program_dir / art.filename
        if legacy.exists() and legacy.is_file():
            out.append((art.name, legacy))
    return out


def _manifest_path(program_dir: Path) -> Path:
    return program_dir / MANIFEST_FILENAME


def _read_manifest(program_dir: Path) -> dict | None:
    mp = _manifest_path(program_dir)
    if not mp.exists():
        return None
    try:
        return json.loads(mp.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def _write_manifest(program_dir: Path, manifest: dict) -> None:
    _manifest_path(program_dir).write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------


def _verify(programs_root: Path, program_id: str | None) -> int:
    print(f"[verify] runtime legacy-at-root report (programs_root={programs_root})")
    dirty = 0
    for program_dir in _list_programs(programs_root):
        if program_id and program_dir.name != program_id:
            continue
        files = _legacy_runtime_files(program_dir)
        runtime_dir = get_runtime_dir(program_dir.name, programs_root=programs_root)
        canonical = [a.filename for a in RUNTIME_ARTIFACTS if (runtime_dir / a.filename).exists()]
        status = "clean" if not files else "legacy-at-root"
        print(f"  {program_dir.name}: {status} ({len(files)} legacy, {len(canonical)} canonical)")
        for name, path in files:
            print(f"      legacy  {path.relative_to(programs_root)}")
        for fn in canonical:
            print(f"      canonical runtime/{fn}")
        if files:
            dirty += 1
    print(f"[verify] {dirty} program(s) with legacy runtime files at root")
    return 0


def _plan(programs_root: Path, program_id: str | None) -> list[Path]:
    targets = []
    for program_dir in _list_programs(programs_root):
        if program_id and program_dir.name != program_id:
            continue
        if _legacy_runtime_files(program_dir):
            targets.append(program_dir)
    return targets


def _migrate_program(
    program_dir: Path,
    programs_root: Path,
    execute: bool,
    registry_dispositions: Path | None = None,
) -> list[str]:
    """Move legacy runtime files for one program into runtime/. Returns log lines."""
    log: list[str] = []
    pid = program_dir.name
    files = _legacy_runtime_files(program_dir)
    if not files:
        log.append(f"  {pid}: nothing to move (already canonical or absent)")
        return log
    if registry_dispositions is not None and not any(
        name == "channel_registry" for name, _ in files
    ):
        log.append(f"  {pid}: ABORT registry dispositions require legacy channel registry")
        return log

    runtime_dir = get_runtime_dir(pid, programs_root=programs_root)
    disposition_reports: dict[str, dict[str, object]] = {}
    for name, legacy in files:
        dest = runtime_dir / RUNTIME_ARTIFACTS_BY_NAME[name].filename
        if not dest.exists():
            if name == "channel_registry" and registry_dispositions is not None:
                log.append(
                    f"  {pid}: ABORT registry dispositions require an existing "
                    "canonical channel registry"
                )
                return log
            continue
        if name not in SQLITE_ARTIFACT_NAMES:
            log.append(f"  {pid}: ABORT runtime/{dest.name} already exists (refusing overwrite)")
            return log
        try:
            if name == "vertex_analytics":
                _validate_analytics_merge(legacy, dest)
            elif name == "channel_registry":
                if registry_dispositions is None:
                    _sqlite_superset_report(legacy, dest)
                else:
                    report = _registry_reconciliation_report(
                        legacy,
                        dest,
                        registry_dispositions,
                        pid,
                    )
                    disposition_reports[name] = report
                    preserve_rows = report["preserve_rows"]
                    if not isinstance(preserve_rows, list):
                        raise RuntimeError("invalid preserve row report")
                    _validate_preserved_registry_replay(dest, pid, preserve_rows)
                    log.append(
                        f"  {pid}: disposition preflight exact={report['exact']} "
                        f"obsolete={report['obsolete']} preserve={report['preserve']}"
                    )
        except (OSError, RuntimeError, sqlite3.Error, ValueError) as error:
            log.append(f"  {pid}: ABORT cannot validate runtime/{dest.name}: {error}")
            return log

    # Pre-flight SQLite safety for DB artifacts still at root.
    sqlite_ok = True
    if execute:
        for name, legacy in files:
            if name in SQLITE_ARTIFACT_NAMES:
                ok, reason = _checkpoint_sqlite(legacy)
                if not ok:
                    log.append(
                        f"  {pid}: ABORT sqlite checkpoint failed for "
                        f"{legacy.name}: {reason}"
                    )
                    sqlite_ok = False
                if _is_locked_by_sqlite(legacy):
                    log.append(f"  {pid}: ABORT {legacy.name} appears locked (active writer?)")
                    sqlite_ok = False
    if not sqlite_ok:
        return log
    if execute and registry_dispositions is not None:
        legacy_channel = next(
            (legacy for name, legacy in files if name == "channel_registry"),
            None,
        )
        if legacy_channel is not None:
            canonical_channel = runtime_dir / RUNTIME_ARTIFACTS_BY_NAME["channel_registry"].filename
            try:
                disposition_reports["channel_registry"] = _registry_reconciliation_report(
                    legacy_channel,
                    canonical_channel,
                    registry_dispositions,
                    pid,
                )
            except (OSError, RuntimeError, sqlite3.Error, ValueError) as error:
                log.append(
                    f"  {pid}: ABORT registry evidence changed during checkpoint: {error}"
                )
                return log

    # Build/extend the root manifest. Preserve first_migrated_at on re-runs.
    existing = _read_manifest(program_dir) or {}
    first_migrated_at = existing.get("first_migrated_at") or _now_iso()
    files_record: dict[str, dict] = existing.get("files", {})

    if not execute:
        log.append(f"  {pid}: (dry-run) would create {runtime_dir.relative_to(programs_root)}/ and move:")
        for name, legacy in files:
            log.append(f"      {legacy.relative_to(programs_root)} -> runtime/{legacy.name}")
        return log

    runtime_dir.mkdir(parents=True, exist_ok=True)

    moved: list[tuple[str, Path, Path]] = []
    for name, legacy in files:
        art = RUNTIME_ARTIFACTS_BY_NAME[name]
        dest = runtime_dir / art.filename
        if dest.exists():
            if name not in SQLITE_ARTIFACT_NAMES:
                log.append(f"  {pid}: ABORT runtime/{art.filename} already exists (refusing overwrite)")
                return log
            try:
                if name == "vertex_analytics":
                    _validate_analytics_merge(legacy, dest)
                elif name == "channel_registry" and registry_dispositions is not None:
                    report = disposition_reports[name]
                    preserve_rows = report["preserve_rows"]
                    if not isinstance(preserve_rows, list):
                        raise RuntimeError("invalid preserve row report")
                    if preserve_rows:
                        backup = dest.with_name(dest.name + ".pre_preserve.sqlite3")
                        _sqlite_backup(dest, backup)
                        try:
                            _apply_preserved_registry_rows(dest, pid, preserve_rows)
                            _verify_preserved_registry_rows(dest, preserve_rows)
                        except (
                            KeyError,
                            OSError,
                            RuntimeError,
                            sqlite3.Error,
                            TypeError,
                            ValueError,
                        ):
                            _remove_sqlite_sidecars(dest)
                            _sqlite_backup(backup, dest)
                            raise
                        files_record[name] = {
                            "preserve_backup_rel": str(backup.relative_to(program_dir)),
                            "preserve_backup_sha256": _sha256_file(backup),
                            "canonical_after_preserve": _file_record(dest),
                        }
                else:
                    _sqlite_superset_report(legacy, dest)
            except (OSError, RuntimeError, sqlite3.Error) as error:
                log.append(f"  {pid}: ABORT cannot migrate over runtime/{art.filename}: {error}")
                return log
        # Record the LEGACY mtime+hash observed before/while moving (R-8: stamp
        # at move time so a verify/execute race is detected on the next run).
        files_record[name] = {
            **files_record.get(name, {}),
            "legacy_rel": str(legacy.relative_to(programs_root)),
            "canonical_rel": str(dest.relative_to(programs_root)),
            "legacy_before_move": _file_record(legacy),
        }
        # Move the file plus SQLite sidecars together (R-2).
        if dest.exists():
            merge_report = None
            if name == "vertex_analytics":
                backup = dest.with_name(dest.name + ".pre_merge.sqlite3")
                if not backup.exists():
                    _sqlite_backup(dest, backup)
                merge_report = _merge_analytics_databases(legacy, dest)
                files_record[name]["analytics_merge"] = {
                    "backup_rel": str(backup.relative_to(program_dir)),
                    "backup_sha256": _sha256_file(backup),
                    "canonical_after_merge": _file_record(dest),
                    "tables": merge_report,
                }
                log.append(f"  {pid}: merged {art.filename} into existing runtime copy")
            else:
                if name == "channel_registry" and registry_dispositions is not None:
                    report = disposition_reports[name]
                    files_record[name]["registry_dispositions"] = {
                        key: report[key]
                        for key in ("path", "sha256", "exact", "obsolete", "preserve")
                    }
                else:
                    files_record[name]["sqlite_superset"] = _sqlite_superset_report(
                        legacy, dest
                    )
                files_record[name]["migration_collision"] = True
                log.append(
                    f"  {pid}: verified runtime/{art.filename} supersedes legacy SQLite"
                )
        elif name in SQLITE_ARTIFACT_NAMES:
            _move_db_with_sidecars(legacy, dest)
        else:
            legacy.replace(dest)
        # Stamp canonical mtime+hash immediately after moving.
        merge = files_record[name].get("analytics_merge")
        files_record[name]["canonical_after_move"] = (
            merge["canonical_after_merge"]
            if isinstance(merge, dict)
            else _file_record(dest)
        )
        moved.append((name, legacy, dest))
        log.append(f"  {pid}: moved {legacy.name} -> runtime/{art.filename}")

    manifest = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "migration_id": f"runtime-dir-{first_migrated_at}",
        "program_id": pid,
        "first_migrated_at": first_migrated_at,
        "last_migrated_at": _now_iso(),
        "files": files_record,
    }
    _write_manifest(program_dir, manifest)
    log.append(f"  {pid}: wrote {MANIFEST_FILENAME} ({len(moved)} file(s))")
    return log


def _rollback_program(program_dir: Path, programs_root: Path, force: bool, execute: bool) -> list[str]:
    log: list[str] = []
    pid = program_dir.name
    manifest = _read_manifest(program_dir)
    if not manifest:
        log.append(f"  {pid}: ABORT no manifest at {MANIFEST_FILENAME} (cannot rollback)")
        return log
    files = manifest.get("files", {})
    if not files:
        log.append(f"  {pid}: manifest has no recorded files")
        return log

    first_migrated = manifest.get("first_migrated_at")
    if first_migrated:
        try:
            migrated_dt = datetime.fromisoformat(first_migrated)
        except ValueError:
            log.append(f"  {pid}: ABORT manifest first_migrated_at unparseable: {first_migrated!r}")
            return log
        age_days = (_utcnow() - migrated_dt).days
        if age_days > ROLLBACK_WINDOW_DAYS and not force:
            log.append(
                f"  {pid}: ABORT first_migrated_at is {age_days}d old (> {ROLLBACK_WINDOW_DAYS}d). "
                f"Use --force to bypass ONLY the age check (mtime/hash guard still enforced)."
            )
            return log

    runtime_dir = get_runtime_dir(pid, programs_root=programs_root)
    # Guard: any canonical file changed since migration -> refuse (R-13).
    changed: list[str] = []
    for name, rec in files.items():
        art = RUNTIME_ARTIFACTS_BY_NAME.get(name)
        if not art:
            continue
        canonical = runtime_dir / art.filename
        if not canonical.exists():
            changed.append(f"{name} (canonical missing)")
            continue
        merge = rec.get("analytics_merge")
        cleanup = rec.get("cleanup")
        recorded = (
            merge.get("canonical_after_merge", {})
            if isinstance(merge, dict)
            else rec.get("canonical_after_move", {})
        )
        if isinstance(cleanup, dict) and isinstance(cleanup.get("canonical_after_cleanup"), dict):
            recorded = cleanup["canonical_after_cleanup"]
        cur = _file_record(canonical)
        if cur["sha256"] != recorded.get("sha256") or cur["mtime"] != recorded.get("mtime"):
            changed.append(f"{name} (canonical changed since migration)")
    if changed:
        log.append(
            f"  {pid}: ABORT canonical file(s) changed since migration — a stale rollback would lose live writes:"
        )
        for c in changed:
            log.append(f"      {c}")
        log.append("  (the mtime/hash guard is never bypassed; --force only bypasses the 30-day age check)")
        return log

    for name, rec in files.items():
        merge = rec.get("analytics_merge")
        preserve_backup_rel = rec.get("preserve_backup_rel")
        if name == "channel_registry" and isinstance(preserve_backup_rel, str):
            backup = program_dir / preserve_backup_rel
            if not backup.exists():
                log.append(
                    f"  {pid}: ABORT channel registry pre-preserve backup missing: {backup}"
                )
                return log
            if _sha256_file(backup) != rec.get("preserve_backup_sha256"):
                log.append(
                    f"  {pid}: ABORT channel registry pre-preserve backup hash changed: "
                    f"{backup}"
                )
                return log
        if name == "vertex_analytics" and isinstance(merge, dict):
            backup = program_dir / str(merge["backup_rel"])
            if not backup.exists():
                log.append(f"  {pid}: ABORT analytics pre-merge backup missing: {backup}")
                return log

    if not execute:
        log.append(f"  {pid}: (dry-run) would move {len(files)} file(s) back to root")
        return log

    moved_back = 0
    for name, rec in files.items():
        art = RUNTIME_ARTIFACTS_BY_NAME.get(name)
        if not art:
            continue
        canonical = runtime_dir / art.filename
        legacy = program_dir / art.filename
        cleanup = rec.get("cleanup")
        if isinstance(cleanup, dict):
            legacy_backup = program_dir / str(cleanup["legacy_backup_rel"])
            if not legacy_backup.exists():
                log.append(f"  {pid}: ABORT pre-cleanup legacy backup missing: {legacy_backup}")
                return log
            canonical_backup_rel = cleanup.get("canonical_backup_rel")
            canonical_backup = (
                program_dir / str(canonical_backup_rel)
                if isinstance(canonical_backup_rel, str)
                else None
            )
            if canonical_backup is not None and not canonical_backup.exists():
                log.append(f"  {pid}: ABORT pre-cleanup canonical backup missing: {canonical_backup}")
                return log
            _remove_sqlite_sidecars(legacy)
            legacy_backup.replace(legacy)
            if canonical_backup is not None:
                _remove_sqlite_sidecars(canonical)
                canonical_backup.replace(canonical)
            moved_back += 1
            log.append(f"  {pid}: restored pre-cleanup SQLite copies for {art.filename}")
            continue
        if rec.get("migration_collision"):
            preserve_backup_rel = rec.get("preserve_backup_rel")
            if isinstance(preserve_backup_rel, str):
                backup = program_dir / preserve_backup_rel
                _remove_sqlite_sidecars(canonical)
                backup.replace(canonical)
                log.append(
                    f"  {pid}: restored pre-preserve canonical channel registry "
                    "while retaining legacy"
                )
            else:
                log.append(
                    f"  {pid}: retained pre-existing canonical and legacy copies "
                    f"for {art.filename}"
                )
            moved_back += 1
            continue
        if not canonical.exists():
            continue
        merge = rec.get("analytics_merge")
        if name == "vertex_analytics" and isinstance(merge, dict):
            backup = program_dir / str(merge["backup_rel"])
            _remove_sqlite_sidecars(canonical)
            if not backup.exists():
                log.append(f"  {pid}: ABORT analytics pre-merge backup missing: {backup}")
                return log
            backup.replace(canonical)
            _remove_sqlite_sidecars(legacy)
            moved_back += 1
            log.append(f"  {pid}: restored pre-merge canonical analytics while retaining legacy")
            continue
        if name in SQLITE_ARTIFACT_NAMES:
            _move_db_with_sidecars(canonical, legacy)
        else:
            canonical.replace(legacy)
        moved_back += 1
        log.append(f"  {pid}: rolled back runtime/{art.filename} -> {art.filename}")
    # Keep the manifest (operator may re-rollback or audit); it now reflects root again.
    log.append(f"  {pid}: rolled back {moved_back} file(s); manifest retained at {MANIFEST_FILENAME}")
    return log


def _cleanup_legacy_program(
    program_dir: Path,
    programs_root: Path,
    execute: bool,
    registry_dispositions: Path | None = None,
) -> list[str]:
    log: list[str] = []
    pid = program_dir.name
    manifest = _read_manifest(program_dir)
    if not manifest:
        log.append(f"  {pid}: skip (no manifest — run --all --execute first)")
        return log
    files = manifest.get("files", {})
    runtime_dir = get_runtime_dir(pid, programs_root=programs_root)
    deleted = 0
    skipped = 0
    manifest_changed = False
    for name, rec in files.items():
        art = RUNTIME_ARTIFACTS_BY_NAME.get(name)
        if not art:
            continue
        legacy = program_dir / art.filename
        canonical = runtime_dir / art.filename
        # R-15: cleanup validates only the LEGACY file's recorded hash/mtime PLUS
        # canonical existence. It MUST NOT require the canonical file to still
        # match its migration-time hash — active canonical changes are expected
        # and are evidence that writers moved successfully.
        if not legacy.exists():
            skipped += 1
            continue
        if not canonical.exists():
            log.append(f"  {pid}: skip {art.filename} (canonical missing — would orphan data)")
            skipped += 1
            continue
        recorded = rec.get("legacy_before_move", {})
        cur = _file_record(legacy)
        legacy_changed = (
            cur["sha256"] != recorded.get("sha256")
            or cur["mtime"] != recorded.get("mtime")
        )
        if legacy_changed and name not in SQLITE_ARTIFACT_NAMES:
            log.append(f"  {pid}: skip {art.filename} (legacy changed since migration — not stale)")
            skipped += 1
            continue
        merge_report: dict[str, dict[str, object]] | None = None
        if name == "channel_registry":
            disposition_record = rec.get("registry_dispositions")
            if isinstance(disposition_record, dict):
                manifest_path = registry_dispositions or Path(
                    str(disposition_record.get("path") or "")
                )
                try:
                    recorded_hash = str(disposition_record["sha256"])
                    observed_hash = _sha256_file(manifest_path)
                    if observed_hash != recorded_hash:
                        raise RuntimeError(
                            "registry disposition manifest hash changed since migration"
                        )
                    report = _registry_reconciliation_report(
                        legacy,
                        canonical,
                        manifest_path,
                        pid,
                        validate_file_hashes=False,
                        validate_canonical_rows=False,
                    )
                    for key in ("obsolete", "preserve"):
                        if report[key] != disposition_record.get(key):
                            raise RuntimeError(
                                f"registry disposition {key} count changed during cleanup"
                            )
                except (KeyError, OSError, RuntimeError, sqlite3.Error, ValueError) as error:
                    log.append(
                        f"  {pid}: ABORT registry disposition cleanup validation "
                        f"for {art.filename}: {error}"
                    )
                    return log
                rec["registry_dispositions_cleanup"] = {
                    "path": str(manifest_path.resolve()),
                    "sha256": observed_hash,
                    "validated_at": _now_iso(),
                }
                manifest_changed = True
            else:
                try:
                    sqlite_report = _sqlite_superset_report(legacy, canonical)
                except (OSError, RuntimeError, sqlite3.Error) as error:
                    log.append(
                        f"  {pid}: ABORT SQLite superset check for {art.filename}: {error}"
                    )
                    return log
                rec["sqlite_superset"] = sqlite_report
                manifest_changed = True
        elif name == "vertex_analytics":
            try:
                merge_report = (
                    _validate_analytics_merge(legacy, canonical)
                    if not execute
                    else _validate_analytics_merge(legacy, canonical)
                )
            except (OSError, RuntimeError, sqlite3.Error) as error:
                log.append(f"  {pid}: ABORT analytics parity/merge for {art.filename}: {error}")
                return log
        elif name in SQLITE_ARTIFACT_NAMES:
            try:
                sqlite_report = _sqlite_superset_report(legacy, canonical)
            except (OSError, RuntimeError, sqlite3.Error) as error:
                log.append(f"  {pid}: ABORT SQLite superset check for {art.filename}: {error}")
                return log
            rec["sqlite_superset"] = sqlite_report
            manifest_changed = True
        if name == "vertex_analytics" and not execute:
            log.append(
                f"  {pid}: (dry-run) would verify and merge legacy analytics tables into "
                f"runtime/{art.filename} before cleanup"
            )
        if execute:
            if name in SQLITE_ARTIFACT_NAMES:
                cleanup: dict[str, object] = {
                    "legacy_before_cleanup": _file_record(legacy),
                    "canonical_before_cleanup": _file_record(canonical),
                }
                legacy_backup = legacy.with_name(legacy.name + ".pre_cleanup.sqlite3")
                if not legacy_backup.exists():
                    _sqlite_backup(legacy, legacy_backup)
                cleanup["legacy_backup_rel"] = str(legacy_backup.relative_to(program_dir))
                cleanup["legacy_backup_sha256"] = _sha256_file(legacy_backup)
                if name == "vertex_analytics":
                    canonical_backup = canonical.with_name(canonical.name + ".pre_merge.sqlite3")
                    if not canonical_backup.exists():
                        _sqlite_backup(canonical, canonical_backup)
                    merge_report = _merge_analytics_databases(legacy, canonical)
                    cleanup["canonical_backup_rel"] = str(canonical_backup.relative_to(program_dir))
                    cleanup["canonical_backup_sha256"] = _sha256_file(canonical_backup)
                    cleanup["canonical_after_cleanup"] = _file_record(canonical)
                    rec["analytics_merge"] = {
                        **cleanup,
                        "backup_rel": str(canonical_backup.relative_to(program_dir)),
                        "backup_sha256": _sha256_file(canonical_backup),
                        "canonical_after_merge": cleanup["canonical_after_cleanup"],
                        "tables": merge_report,
                    }
                    inserted = sum(
                        int(str(table["inserted"]))
                        for table in merge_report.values()
                    )
                    log.append(
                        f"  {pid}: merged {inserted} legacy analytics row(s) "
                        f"into runtime/{art.filename}"
                    )
                else:
                    cleanup["canonical_after_cleanup"] = _file_record(canonical)
                rec["cleanup"] = cleanup
                _write_manifest(program_dir, manifest)
                manifest_changed = False
                _remove_sqlite_sidecars(legacy)
            legacy.unlink()
            deleted += 1
            log.append(f"  {pid}: deleted stale legacy {art.filename}")
        else:
            deleted += 1
            log.append(f"  {pid}: (dry-run) would delete stale legacy {art.filename}")
    if manifest_changed and execute:
        _write_manifest(program_dir, manifest)
    remaining_legacy = any(
        (program_dir / RUNTIME_ARTIFACTS_BY_NAME[name].filename).exists()
        for name in files
        if name in RUNTIME_ARTIFACTS_BY_NAME
    )
    if deleted == 0 and not remaining_legacy:
        log.append(f"  {pid}: nothing to do")
    log.append(f"  {pid}: cleanup {deleted} deleted, {skipped} skipped")
    return log


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Migrate runtime-tier files into runtime/ (declutter.md §6 Phase 1-C).")
    parser.add_argument("--program", help="Operate on a single program id.")
    parser.add_argument("--all", action="store_true", help="Operate on every program with legacy runtime files.")
    parser.add_argument("--execute", action="store_true", help="Actually perform writes (default is dry-run).")
    parser.add_argument("--dry-run", action="store_true", help="Show what would happen; no writes.")
    parser.add_argument("--verify", action="store_true", help="Report programs with runtime files at root (read-only).")
    parser.add_argument("--rollback", action="store_true", help="Reverse the migration using the root manifest.")
    parser.add_argument("--force", action="store_true", help="--rollback: bypass ONLY the 30-day age check.")
    parser.add_argument("--cleanup-legacy", action="store_true", help="Delete stale legacy runtime files (after 2 clean DC-02 runs).")
    parser.add_argument(
        "--registry-dispositions",
        help=(
            "Approved channel-registry row disposition manifest. "
            "Requires sibling capture-manifest.json."
        ),
    )
    parser.add_argument(
        "--programs-root",
        default=os.environ.get("VERTEX_PROGRAMS_ROOT", str(REPO_ROOT / "programs")),
        help="Programs root (default: $VERTEX_PROGRAMS_ROOT or <repo>/programs).",
    )
    args = parser.parse_args(argv)

    programs_root = Path(args.programs_root)
    if not programs_root.exists():
        print(f"programs_root does not exist: {programs_root}", file=sys.stderr)
        return 2
    if args.registry_dispositions and args.all:
        parser.error("--registry-dispositions requires --program, not --all")

    if args.verify:
        return _verify(programs_root, args.program)

    if args.rollback:
        execute = args.execute and not args.dry_run
        targets = [programs_root / args.program] if args.program else _list_programs(programs_root)
        rc = 0
        for program_dir in targets:
            if not program_dir.exists():
                continue
            for line in _rollback_program(program_dir, programs_root, args.force, execute):
                print(line)
                if "ABORT" in line:
                    rc = 1
        return rc

    if args.cleanup_legacy:
        execute = args.execute and not args.dry_run
        targets = [programs_root / args.program] if args.program else _list_programs(programs_root)
        rc = 0
        for program_dir in targets:
            if not program_dir.exists():
                continue
            for line in _cleanup_legacy_program(
                program_dir,
                programs_root,
                execute,
                (
                    Path(args.registry_dispositions)
                    if args.registry_dispositions
                    else None
                ),
            ):
                print(line)
                if "ABORT" in line:
                    rc = 1
        return rc

    # Default action: migrate (dry-run unless --execute).
    if not args.all and not args.program:
        parser.error("specify --all or --program <id> (or --verify/--rollback/--cleanup-legacy).")
    execute = args.execute and not args.dry_run
    targets = _plan(programs_root, args.program)
    if not targets:
        print("[migrate] no programs with legacy runtime files at root — nothing to do.")
        return 0
    print(f"[migrate] {'EXECUTE' if execute else 'DRY-RUN'} for {len(targets)} program(s):")
    rc = 0
    for program_dir in targets:
        for line in _migrate_program(
            program_dir,
            programs_root,
            execute,
            (
                Path(args.registry_dispositions)
                if args.registry_dispositions
                else None
            ),
        ):
            print(line)
            if "ABORT" in line:
                rc = 1
    if not execute:
        print("[migrate] dry-run only — re-run with --execute to move files.")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())