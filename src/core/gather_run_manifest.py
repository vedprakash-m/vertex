"""Gather-run manifest: the ``gather-run.v1`` model, canonical hashing, and the
atomic staged/committed/failed/quarantine artifact layout.

This module owns:

* The immutable ``GatherRunManifest`` model and its nested ``query_results[]``
  / ``channel_outcomes[]`` / ``failed_refs[]`` rows (Sec 4.6 field list).
* Canonical-JSON manifest hashing that reuses ``manifest_writer.hash_content``
  and follows D-16's array-sort-before-hash rules.
* The ``programs/<program>/runtime/gather_runs/{staging,committed,failed,
  quarantine}/<run_id>/`` layout (D-14), including the ``latest.json`` /
  ``latest_full.json`` pointers and their corrupt-pointer fallback scan.
* The commit/fail lifecycle helpers implementing Sec 4.6's numbered commit
  algorithm, and the D-13 rule-8 recovery scan that quarantines abandoned
  ``running`` manifests once their lease is confirmed no longer current.

Wiring this into ``vertex gather`` itself (lease acquisition, ULID minting,
stamping signals/facts with ``gather_run_id``) is separate integration work
(``arm-gather-run-lifecycle``); this module provides the primitive only, the
same layering ``workspace_lease.py`` uses for the lease primitive it exposes.
"""
from __future__ import annotations

import json
import logging
import math
import os
import time
from dataclasses import dataclass, fields, is_dataclass, replace
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Any, Callable

from src.core.failure_taxonomy import FailureCategory, classify_safely
from src.core.manifest_writer import hash_content
from src.core.program_paths import PROGRAMS_ROOT, get_runtime_dir
from src.core.workspace_lease import is_lease_expired, read_lease_state
from src.core.workspace_paths import is_bare_identifier

_LOG = logging.getLogger(__name__)

SCHEMA_VERSION = "gather-run.v1"

#: D-13's mutation domain for the gather workspace lease (workspace_lease.py).
GATHER_MUTATION_DOMAIN = "gather"

#: D-14 directory layout, all rooted at ``runtime/gather_runs/``.
GATHER_RUNS_SUBDIR = "gather_runs"
STAGING_SUBDIR = "staging"
COMMITTED_SUBDIR = "committed"
FAILED_SUBDIR = "failed"
QUARANTINE_SUBDIR = "quarantine"

MANIFEST_FILENAME = "manifest.json"
ADO_ITEMS_FILENAME = "ado_items.jsonl"
QUERY_RESULTS_FILENAME = "query_results.json"
ORPHAN_INDEX_FILENAME = "orphan_index.json"
LATEST_POINTER_FILENAME = "latest.json"
LATEST_FULL_POINTER_FILENAME = "latest_full.json"
FACT_PROMOTION_CANDIDATES_FILENAME = "fact_promotion_candidates.json"

# Windows can transiently hold a just-closed file handle while the directory
# promotion happens. Retrying only the atomic rename (never a copy/delete)
# retains the all-or-nothing promotion contract.
_PROMOTION_RETRY_ATTEMPTS = 3
_PROMOTION_RETRY_DELAY_SECONDS = 0.05

#: Sec 4.6 ``actor_identity_type`` values — not yet a closed enum in the spec,
#: but these two are the only identities gather can run under today.
ACTOR_IDENTITY_INTERACTIVE = "interactive"
ACTOR_IDENTITY_SCHEDULED = "scheduled"
#: §4.17 step 5's synthetic legacy-cutoff manifest is not produced by a real
#: gather invocation, so it carries its own actor identity rather than
#: pretending to be an interactive/scheduled run.
ACTOR_IDENTITY_SYNTHETIC = "synthetic"

#: §4.17 step 5: prefix for the synthetic legacy-cutoff run ID
#: (``gather-legacy-<ULID>``), distinguishing it from real ``gather-<ULID>``
#: runs at a glance.
LEGACY_CUTOFF_RUN_ID_PREFIX = "gather-legacy-"


class GatherRunStatus(str, Enum):
    """D-13's four run states: ``running -> {committed, failed, quarantined}``."""

    RUNNING = "running"
    COMMITTED = "committed"
    FAILED = "failed"
    QUARANTINED = "quarantined"


class RequiredScopeStatus(str, Enum):
    """D-18: ``PARTIAL`` when first-to-last query capture skew exceeds 5 minutes."""

    FULL = "FULL"
    PARTIAL = "PARTIAL"


@dataclass(frozen=True, slots=True)
class QueryResultEntry:
    """One ``query_results[]`` row: D-14's per-``(query_id, scope_id)`` capture."""

    query_id: str
    scope_id: str
    wiql_hash: str
    captured_at: datetime
    raw_count: int
    membership_ids: tuple[str, ...]
    membership_hash: str
    cap_reached: bool
    completeness_state: str
    oracle_result: str | None = None
    failure_category: str | None = None
    page_count: int | None = None


# D-19/AG-2.12: the closed set of completeness-oracle outcomes a
# ``QueryResultEntry.oracle_result`` may carry. §4.3's preferred order is
# (1) an independent Kusto/OData validation query -- deferred pending
# ARM-GATHER-15 qualification, not yet a usable oracle; (2) a sanitized ADO
# query export/UI membership count the operator explicitly records; (3) a
# same-endpoint rerun, which is only a weak consistency check and must never
# be the *silent* sole completeness proof. ``resolve_oracle_result`` records
# outcome (3) explicitly (rather than leaving the field ``None``, which would
# read as "not evaluated") so doctor can surface exactly which scopes still
# rest on the weak proof alone.
ORACLE_RESULT_SAME_ENDPOINT_RERUN = "same_endpoint_rerun"
ORACLE_RESULT_OPERATOR_EXPORT_MATCH = "operator_source_export:match"
_ORACLE_RESULT_OPERATOR_EXPORT_MISMATCH_PREFIX = "operator_source_export:mismatch"


def resolve_oracle_result(
    scope_id: str,
    raw_count: int,
    operator_source_export_counts: dict[str, int],
) -> str:
    """D-19/AG-2.12: classify one scope's completeness-oracle evidence.

    Returns ``ORACLE_RESULT_OPERATOR_EXPORT_MATCH`` when the operator
    recorded a sanitized source-export count for ``scope_id`` (e.g. via
    ``vertex gather --source-export <scope_id>=<count>``) and it agrees with
    the discovered ``raw_count``; a descriptive mismatch string (still
    prefixed ``operator_source_export:mismatch``) when it disagrees; or the
    explicit ``ORACLE_RESULT_SAME_ENDPOINT_RERUN`` default when no operator
    export was recorded for this scope.
    """
    if scope_id not in operator_source_export_counts:
        return ORACLE_RESULT_SAME_ENDPOINT_RERUN
    reported_count = operator_source_export_counts[scope_id]
    if reported_count == raw_count:
        return ORACLE_RESULT_OPERATOR_EXPORT_MATCH
    return f"{_ORACLE_RESULT_OPERATOR_EXPORT_MISMATCH_PREFIX}:reported={reported_count}:observed={raw_count}"


def is_weak_oracle_result(oracle_result: str | None) -> bool:
    """True when ``oracle_result`` reflects only the weak same-endpoint
    rerun proof (including the legacy/unset ``None`` case, which predates
    this field being populated)."""
    return oracle_result is None or oracle_result == ORACLE_RESULT_SAME_ENDPOINT_RERUN


def is_mismatched_oracle_result(oracle_result: str | None) -> bool:
    """True when an operator-recorded source export disagreed with the
    discovered raw count for that scope."""
    return oracle_result is not None and oracle_result.startswith(_ORACLE_RESULT_OPERATOR_EXPORT_MISMATCH_PREFIX)


@dataclass(frozen=True, slots=True)
class WorkIQPlanReceipt:
    """One bounded WorkIQ plan lifecycle receipt."""

    plan_index: int
    query_name: str
    transport: str
    status: str
    elapsed_seconds: float
    error: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    reason_category: str | None = None
    received: int | None = None
    kept: int | None = None
    discarded: int | None = None
    discard_reasons: tuple[tuple[str, int], ...] = ()
    no_transcript: int | None = None
    mcp_failure_category: str | None = None
    route: str | None = None
    pages: int | None = None
    coverage: str | None = None


@dataclass(frozen=True, slots=True)
class ChannelOutcomeEntry:
    """One ``channel_outcomes[]`` row, mirroring ``BudgetedCallOutcome``."""

    channel: str
    degraded: bool
    degrade_reason: str | None
    elapsed_seconds: float
    ado_call_count: int = 0
    retry_count: int = 0
    throttle_count: int = 0
    source_permission_status: str = "unknown"
    exact_target_status: str = "unknown"
    quarantine_status: str = "none"
    checkpoint_status: str = "unknown"
    checkpoint_reseed_reasons: tuple[tuple[int, str], ...] = ()
    plan_receipts: tuple[WorkIQPlanReceipt, ...] = ()


@dataclass(frozen=True, slots=True)
class FailedRefEntry:
    """One ``failed_refs[]`` row."""

    ref_kind: str
    ref_id: str
    reason: str


@dataclass(frozen=True, slots=True)
class GatherRunManifest:
    """The ``gather-run.v1`` manifest (Sec 4.6). Immutable — status transitions
    (``commit_staging_run`` / ``fail_staging_run`` / the quarantine recovery
    scan below) return a new instance rather than mutating this one."""

    run_id: str
    status: GatherRunStatus
    program_id: str
    actor_identity_type: str
    lease_owner: str
    lease_fencing_token: int
    started_at: datetime
    scope_as_of: datetime
    required_scope_status: RequiredScopeStatus
    schema_version: str = SCHEMA_VERSION
    replayed_from_run_id: str | None = None
    finished_at: datetime | None = None
    data_as_of: datetime | None = None
    first_query_captured_at: datetime | None = None
    last_query_captured_at: datetime | None = None
    query_capture_skew_seconds: float | None = None
    query_results: tuple[QueryResultEntry, ...] = ()
    discovered_count: int = 0
    hydrated_count: int = 0
    failed_refs: tuple[FailedRefEntry, ...] = ()
    cap_reached: bool = False
    shrinkage_classification: str | None = None
    channel_outcomes: tuple[ChannelOutcomeEntry, ...] = ()
    latency: float = 0.0
    ado_call_count: int = 0
    retry_count: int = 0
    throttle_count: int = 0
    last_successful_full_discovery_at: datetime | None = None
    last_attempt_at: datetime | None = None
    next_expected_run_at: datetime | None = None
    consecutive_failed_runs: int = 0
    freshness_state: str = ""
    alert_ids: tuple[str, ...] = ()
    alert_delivery_failed: bool = False
    privacy_classification: str = ""
    ado_items_hash: str | None = None
    query_results_hash: str | None = None
    manifest_hash: str | None = None
    #: §4.17 step 5: set only on the synthetic legacy-cutoff manifest. Records
    #: with no ``gather_run_id`` are attributed to this run at read time (never
    #: by rewriting historical JSONL) when their timestamp is at or before this
    #: cutoff. ``None`` on every real gather-run manifest.
    legacy_cutoff_at: datetime | None = None
    failure_step: str | None = None
    failure_category: FailureCategory | None = None


# ---------------------------------------------------------------------------
# Canonical JSON + hashing (D-16)
# ---------------------------------------------------------------------------


def _to_jsonable(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: _to_jsonable(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (tuple, list)):
        return [_to_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {key: _to_jsonable(item) for key, item in value.items()}
    return value


def canonical_json(value: Any) -> str:
    """Deterministic JSON text: sorted keys, no incidental whitespace."""
    return json.dumps(_to_jsonable(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sorted_query_results(entries: tuple[QueryResultEntry, ...]) -> tuple[QueryResultEntry, ...]:
    return tuple(sorted(entries, key=lambda e: (e.query_id, e.scope_id)))


def _query_result_hash_json(entry: QueryResultEntry) -> dict[str, Any]:
    payload = _to_jsonable(entry)
    if entry.page_count is None:
        payload.pop("page_count", None)
    return payload


def _sorted_channel_outcomes(entries: tuple[ChannelOutcomeEntry, ...]) -> tuple[ChannelOutcomeEntry, ...]:
    return tuple(sorted(entries, key=lambda e: e.channel))


def _channel_outcome_hash_json(entry: ChannelOutcomeEntry) -> dict[str, Any]:
    payload = _to_jsonable(entry)
    if entry.plan_receipts:
        payload["plan_receipts"] = [_plan_receipt_hash_json(receipt) for receipt in entry.plan_receipts]
    for key, default in (
        ("source_permission_status", "unknown"),
        ("exact_target_status", "unknown"),
        ("quarantine_status", "none"),
        ("checkpoint_status", "unknown"),
        ("checkpoint_reseed_reasons", ()),
        ("plan_receipts", ()),
    ):
        if payload[key] == _to_jsonable(default):
            payload.pop(key)
    return payload


def _plan_receipt_hash_json(receipt: WorkIQPlanReceipt) -> dict[str, Any]:
    payload = _to_jsonable(receipt)
    for key in ("reason_category", "received", "kept", "discarded", "no_transcript", "mcp_failure_category", "route", "pages", "coverage"):
        if getattr(receipt, key) is None:
            payload.pop(key, None)
    if not receipt.discard_reasons:
        payload.pop("discard_reasons", None)
    return payload


def _sorted_failed_refs(entries: tuple[FailedRefEntry, ...]) -> tuple[FailedRefEntry, ...]:
    return tuple(sorted(entries, key=lambda e: (e.ref_kind, e.ref_id)))


def compute_manifest_hash(manifest: GatherRunManifest) -> str:
    """D-16: sort arrays, exclude ``manifest_hash`` itself, hash the rest."""
    payload = _to_jsonable(manifest)
    payload.pop("manifest_hash", None)
    payload["query_results"] = [
        _query_result_hash_json(entry)
        for entry in _sorted_query_results(manifest.query_results)
    ]
    payload["channel_outcomes"] = [
        _channel_outcome_hash_json(entry)
        for entry in _sorted_channel_outcomes(manifest.channel_outcomes)
    ]
    payload["failed_refs"] = _to_jsonable(_sorted_failed_refs(manifest.failed_refs))
    payload["alert_ids"] = sorted(manifest.alert_ids)
    if manifest.legacy_cutoff_at is None:
        # §4.17 step 5 backward compatibility: manifests written before this
        # field existed never had it in their hashed payload. Omitting the
        # key when unset (the default for every ordinary gather run) keeps
        # this computation byte-identical to the pre-field version, so
        # historical manifest_hash values keep verifying. The one manifest
        # type that actually sets this field (the synthetic legacy-cutoff
        # manifest) still gets it covered by the hash below.
        payload.pop("legacy_cutoff_at", None)
    if manifest.failure_step is None:
        payload.pop("failure_step", None)
    if manifest.failure_category is None:
        payload.pop("failure_category", None)
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hash_content(text)


def hash_ado_items(rows: list[dict[str, Any]]) -> str:
    """D-14/D-16: ``ado_items.jsonl`` is sorted by numeric work-item ID and
    hashed as one canonical JSON document (the persisted file is JSONL; this
    hash covers the same rows in the same sorted order)."""
    sorted_rows = sorted(rows, key=lambda row: int(row["work_item_id"]))
    return hash_content(canonical_json(sorted_rows))


def hash_query_results(entries: tuple[QueryResultEntry, ...]) -> str:
    """D-16: ``query_results.json`` is sorted by query ID/scope ID and hashed
    separately from the manifest's own (also-sorted) ``query_results[]``."""
    return hash_content(
        canonical_json(
            tuple(_query_result_hash_json(entry) for entry in _sorted_query_results(entries))
        )
    )


# ---------------------------------------------------------------------------
# D-14 artifact layout
# ---------------------------------------------------------------------------


def get_gather_runs_dir(program_id: str, *, programs_root: Path = PROGRAMS_ROOT) -> Path:
    return get_runtime_dir(program_id, programs_root=programs_root) / GATHER_RUNS_SUBDIR


def get_staging_run_dir(program_id: str, run_id: str, *, programs_root: Path = PROGRAMS_ROOT) -> Path:
    return get_gather_runs_dir(program_id, programs_root=programs_root) / STAGING_SUBDIR / run_id


def get_committed_run_dir(program_id: str, run_id: str, *, programs_root: Path = PROGRAMS_ROOT) -> Path:
    return get_gather_runs_dir(program_id, programs_root=programs_root) / COMMITTED_SUBDIR / run_id


def get_failed_run_dir(program_id: str, run_id: str, *, programs_root: Path = PROGRAMS_ROOT) -> Path:
    return get_gather_runs_dir(program_id, programs_root=programs_root) / FAILED_SUBDIR / run_id


def get_quarantine_run_dir(program_id: str, run_id: str, *, programs_root: Path = PROGRAMS_ROOT) -> Path:
    return get_gather_runs_dir(program_id, programs_root=programs_root) / QUARANTINE_SUBDIR / run_id


def get_committed_root(program_id: str, *, programs_root: Path = PROGRAMS_ROOT) -> Path:
    return get_gather_runs_dir(program_id, programs_root=programs_root) / COMMITTED_SUBDIR


def get_verified_committed_run_state(
    program_id: str,
    *,
    programs_root: Path = PROGRAMS_ROOT,
) -> tuple[frozenset[str], datetime | None]:
    """Return verified committed run IDs and the legacy cutoff from one scan.

    Read paths use this rather than trusting a directory name or status field:
    a partially written, corrupt, or tampered manifest must never make
    gather-stamped signals or facts visible. Invalid entries are ignored so a
    bad historical artifact cannot take down a program reader. Candidate
    identity, schema, status, and hash must match the containing directory.
    The cutoff is the earliest valid value, preserving conservative
    grandfathering.
    """
    committed_root = get_committed_root(program_id, programs_root=programs_root)
    if not committed_root.exists():
        return frozenset(), None

    run_ids: set[str] = set()
    cutoffs: list[datetime] = []
    for run_dir in committed_root.iterdir():
        if not run_dir.is_dir():
            continue
        try:
            manifest = _read_committed_candidate(program_id, run_dir)
        except ValueError:
            _LOG.warning("Invalid committed gather manifest; ignoring candidate.")
            continue
        if manifest is not None:
            run_ids.add(manifest.run_id)
            if manifest.legacy_cutoff_at is not None:
                cutoffs.append(manifest.legacy_cutoff_at)
    return frozenset(run_ids), min(cutoffs) if cutoffs else None


def get_verified_committed_run_ids(
    program_id: str,
    *,
    programs_root: Path = PROGRAMS_ROOT,
) -> frozenset[str]:
    """Return committed run IDs whose manifests pass identity and hash verification."""
    return get_verified_committed_run_state(program_id, programs_root=programs_root)[0]


def list_recent_committed_manifests(
    program_id: str, *, limit: int = 20, programs_root: Path = PROGRAMS_ROOT,
) -> tuple[GatherRunManifest, ...]:
    root = get_committed_root(program_id, programs_root=programs_root)
    if limit <= 0 or not root.exists():
        return ()
    manifests = []
    for run_dir in root.iterdir():
        if not run_dir.is_dir():
            continue
        try:
            manifest = _read_committed_candidate(program_id, run_dir)
        except (OSError, ValueError):
            continue
        if manifest is not None:
            manifests.append(manifest)
    manifests.sort(key=lambda item: (item.finished_at or item.started_at, item.run_id), reverse=True)
    return tuple(manifests[:limit])


def get_legacy_cutoff_at(
    program_id: str,
    *,
    programs_root: Path = PROGRAMS_ROOT,
) -> datetime | None:
    """§4.17 step 5: return the program's ratified legacy-cutoff timestamp, or
    ``None`` if no legacy-cutoff manifest has been created yet.

    Only an identity- and hash-valid, committed manifest with
    ``legacy_cutoff_at`` set counts — the same verification rule as
    ``get_verified_committed_run_ids``. Creation is idempotent
    (``create_legacy_cutoff_manifest``), so normally at most one such manifest
    exists; if more than one is somehow present, the earliest cutoff is used
    so grandfathering stays maximally conservative.
    """
    return get_verified_committed_run_state(program_id, programs_root=programs_root)[1]


def create_legacy_cutoff_manifest(
    program_id: str,
    *,
    legacy_cutoff_at: datetime,
    programs_root: Path = PROGRAMS_ROOT,
) -> GatherRunManifest:
    """§4.17 step 5: create (once) the synthetic committed
    ``gather-legacy-<ULID>`` manifest that bounds how far back an unstamped
    (pre-run-lifecycle) signal/fact may be attributed to "legacy" at read
    time. This never rewrites historical JSONL — attribution happens only in
    the read path (``journal.read_signals`` / ``program_fact_store.load_program_facts``).

    Idempotent: if a valid legacy-cutoff manifest already exists, it is
    returned unchanged rather than creating a duplicate.
    """
    existing_cutoff = get_legacy_cutoff_at(program_id, programs_root=programs_root)
    if existing_cutoff is not None:
        committed_root = get_committed_root(program_id, programs_root=programs_root)
        try:
            for run_dir in committed_root.iterdir():
                if not run_dir.is_dir() or not run_dir.name.startswith(LEGACY_CUTOFF_RUN_ID_PREFIX):
                    continue
                try:
                    manifest = _read_committed_candidate(program_id, run_dir)
                except ValueError:
                    _LOG.warning("Invalid committed gather manifest; ignoring candidate.")
                    continue
                if (
                    manifest is not None
                    and manifest.actor_identity_type == ACTOR_IDENTITY_SYNTHETIC
                    and manifest.legacy_cutoff_at == existing_cutoff
                ):
                    return manifest
        except FileNotFoundError:
            raise ValueError("verified legacy cutoff could not be revalidated") from None
        raise ValueError("verified legacy cutoff could not be revalidated")

    from src.core.ledger.ulid import new_ulid

    run_id = f"{LEGACY_CUTOFF_RUN_ID_PREFIX}{new_ulid(legacy_cutoff_at)}"
    manifest = GatherRunManifest(
        run_id=run_id,
        status=GatherRunStatus.COMMITTED,
        program_id=program_id,
        actor_identity_type=ACTOR_IDENTITY_SYNTHETIC,
        lease_owner="legacy-cutoff-bootstrap",
        lease_fencing_token=0,
        started_at=legacy_cutoff_at,
        scope_as_of=legacy_cutoff_at,
        required_scope_status=RequiredScopeStatus.FULL,
        finished_at=legacy_cutoff_at,
        legacy_cutoff_at=legacy_cutoff_at,
    )
    manifest_hash = compute_manifest_hash(manifest)
    manifest = _with_manifest_hash(manifest, manifest_hash)

    committed_dir = get_committed_run_dir(program_id, run_id, programs_root=programs_root)
    write_manifest(committed_dir, manifest)
    return manifest


def get_latest_pointer_path(program_id: str, *, programs_root: Path = PROGRAMS_ROOT) -> Path:
    return get_gather_runs_dir(program_id, programs_root=programs_root) / LATEST_POINTER_FILENAME


def get_latest_full_pointer_path(program_id: str, *, programs_root: Path = PROGRAMS_ROOT) -> Path:
    return get_gather_runs_dir(program_id, programs_root=programs_root) / LATEST_FULL_POINTER_FILENAME


def _manifest_path(run_dir: Path) -> Path:
    return run_dir / MANIFEST_FILENAME


def _ado_items_path(run_dir: Path) -> Path:
    return run_dir / ADO_ITEMS_FILENAME


def _query_results_path(run_dir: Path) -> Path:
    return run_dir / QUERY_RESULTS_FILENAME


def _orphan_index_path(run_dir: Path) -> Path:
    return run_dir / ORPHAN_INDEX_FILENAME


# ---------------------------------------------------------------------------
# Atomic file I/O (temp file + fsync + os.replace, matching manifest_writer.py)
# ---------------------------------------------------------------------------


def _write_atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    with temp_path.open("w", encoding="utf-8") as handle:
        handle.write(text)
        if not text.endswith("\n"):
            handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp_path, path)


def _write_atomic_json(path: Path, payload: Any) -> None:
    _write_atomic_text(path, json.dumps(_to_jsonable(payload), indent=2, sort_keys=True, ensure_ascii=False))


def write_manifest(run_dir: Path, manifest: GatherRunManifest) -> Path:
    path = _manifest_path(run_dir)
    _write_atomic_json(path, manifest)
    return path


def read_manifest(run_dir: Path) -> GatherRunManifest:
    path = _manifest_path(run_dir)
    payload = json.loads(path.read_text(encoding="utf-8"))
    return _manifest_from_payload(payload)


def _parse_datetime(value: str | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromisoformat(value)


def _parse_required_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _receipt_count(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("invalid receipt count")
    if isinstance(value, float) and (not math.isfinite(value) or not value.is_integer()):
        raise ValueError("invalid receipt count")
    if value < 0:
        raise ValueError("invalid receipt count")
    return int(value)


def _parse_workiq_receipt(receipt: Any) -> WorkIQPlanReceipt | None:
    if not isinstance(receipt, dict):
        return None
    try:
        elapsed = receipt["elapsed_seconds"]
        if isinstance(elapsed, bool) or not isinstance(elapsed, (int, float)) or elapsed < 0:
            return None
        if isinstance(elapsed, float) and not math.isfinite(elapsed):
            return None
        reasons = receipt.get("discard_reasons", ())
        if not isinstance(reasons, (list, tuple)):
            return None
        parsed_reasons = []
        for reason, count in reasons:
            parsed = _receipt_count(count)
            if parsed is None or not isinstance(reason, str):
                return None
            parsed_reasons.append((reason, parsed))
        return WorkIQPlanReceipt(
            plan_index=int(receipt["plan_index"]), query_name=str(receipt["query_name"]),
            transport=str(receipt["transport"]), status=str(receipt["status"]), elapsed_seconds=elapsed,
            error=receipt.get("error"), started_at=_parse_datetime(receipt.get("started_at")),
            finished_at=_parse_datetime(receipt.get("finished_at")), reason_category=receipt.get("reason_category"),
            received=_receipt_count(receipt.get("received")), kept=_receipt_count(receipt.get("kept")),
            discarded=_receipt_count(receipt.get("discarded")), discard_reasons=tuple(parsed_reasons),
            no_transcript=_receipt_count(receipt.get("no_transcript")),
            mcp_failure_category=receipt.get("mcp_failure_category"),
            route=receipt.get("route"), pages=_receipt_count(receipt.get("pages")),
            coverage=receipt.get("coverage"),
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def _manifest_from_payload(payload: dict[str, Any]) -> GatherRunManifest:
    query_results = tuple(
        QueryResultEntry(
            query_id=row["query_id"],
            scope_id=row["scope_id"],
            wiql_hash=row["wiql_hash"],
            captured_at=_parse_required_datetime(row["captured_at"]),
            raw_count=row["raw_count"],
            membership_ids=tuple(row["membership_ids"]),
            membership_hash=row["membership_hash"],
            cap_reached=row["cap_reached"],
            completeness_state=row["completeness_state"],
            oracle_result=row.get("oracle_result"),
            failure_category=row.get("failure_category"),
            page_count=row.get("page_count"),
        )
        for row in payload.get("query_results", [])
    )
    channel_outcomes = tuple(
        ChannelOutcomeEntry(
            channel=row["channel"],
            degraded=row["degraded"],
            degrade_reason=row.get("degrade_reason"),
            elapsed_seconds=row["elapsed_seconds"],
            ado_call_count=row.get("ado_call_count", 0),
            retry_count=row.get("retry_count", 0),
            throttle_count=row.get("throttle_count", 0),
            source_permission_status=row.get("source_permission_status", "unknown"),
            exact_target_status=row.get("exact_target_status", "unknown"),
            quarantine_status=row.get("quarantine_status", "none"),
            checkpoint_status=row.get("checkpoint_status", "unknown"),
            checkpoint_reseed_reasons=tuple(
                (int(work_item_id), str(reason))
                for work_item_id, reason in row.get(
                    "checkpoint_reseed_reasons", ()
                )
            ),
            plan_receipts=tuple(parsed for receipt in row.get("plan_receipts", ())
                                if (parsed := _parse_workiq_receipt(receipt)) is not None),
        )
        for row in payload.get("channel_outcomes", [])
    )
    failed_refs = tuple(
        FailedRefEntry(ref_kind=row["ref_kind"], ref_id=row["ref_id"], reason=row["reason"])
        for row in payload.get("failed_refs", [])
    )
    return GatherRunManifest(
        run_id=payload["run_id"],
        status=GatherRunStatus(payload["status"]),
        program_id=payload["program_id"],
        actor_identity_type=payload["actor_identity_type"],
        lease_owner=payload["lease_owner"],
        lease_fencing_token=payload["lease_fencing_token"],
        started_at=_parse_required_datetime(payload["started_at"]),
        scope_as_of=_parse_required_datetime(payload["scope_as_of"]),
        required_scope_status=RequiredScopeStatus(payload["required_scope_status"]),
        schema_version=payload["schema_version"],
        replayed_from_run_id=payload.get("replayed_from_run_id"),
        finished_at=_parse_datetime(payload.get("finished_at")),
        data_as_of=_parse_datetime(payload.get("data_as_of")),
        first_query_captured_at=_parse_datetime(payload.get("first_query_captured_at")),
        last_query_captured_at=_parse_datetime(payload.get("last_query_captured_at")),
        query_capture_skew_seconds=payload.get("query_capture_skew_seconds"),
        query_results=query_results,
        discovered_count=payload.get("discovered_count", 0),
        hydrated_count=payload.get("hydrated_count", 0),
        failed_refs=failed_refs,
        cap_reached=payload.get("cap_reached", False),
        shrinkage_classification=payload.get("shrinkage_classification"),
        channel_outcomes=channel_outcomes,
        latency=payload.get("latency", 0.0),
        ado_call_count=payload.get("ado_call_count", 0),
        retry_count=payload.get("retry_count", 0),
        throttle_count=payload.get("throttle_count", 0),
        last_successful_full_discovery_at=_parse_datetime(payload.get("last_successful_full_discovery_at")),
        last_attempt_at=_parse_datetime(payload.get("last_attempt_at")),
        next_expected_run_at=_parse_datetime(payload.get("next_expected_run_at")),
        consecutive_failed_runs=payload.get("consecutive_failed_runs", 0),
        freshness_state=payload.get("freshness_state", ""),
        alert_ids=tuple(payload.get("alert_ids", ())),
        alert_delivery_failed=payload.get("alert_delivery_failed", False),
        privacy_classification=payload.get("privacy_classification", ""),
        ado_items_hash=payload.get("ado_items_hash"),
        query_results_hash=payload.get("query_results_hash"),
        manifest_hash=payload.get("manifest_hash"),
        legacy_cutoff_at=_parse_datetime(payload.get("legacy_cutoff_at")),
        failure_step=payload.get("failure_step"),
        failure_category=FailureCategory(payload["failure_category"]) if payload.get("failure_category") is not None else None,
    )


def write_ado_items(run_dir: Path, rows: list[dict[str, Any]]) -> Path:
    """Write D-14's ``ado_items.jsonl``: one globally deduplicated row per work
    item, sorted by numeric work-item ID, written atomically."""
    path = _ado_items_path(run_dir)
    sorted_rows = sorted(rows, key=lambda row: int(row["work_item_id"]))
    text = "\n".join(canonical_json(row) for row in sorted_rows)
    _write_atomic_text(path, text)
    return path


def write_query_results_sidecar(run_dir: Path, entries: tuple[QueryResultEntry, ...]) -> Path:
    """Write D-14's ``query_results.json`` sidecar, sorted by query/scope ID."""
    path = _query_results_path(run_dir)
    _write_atomic_json(path, list(_sorted_query_results(entries)))
    return path


# ---------------------------------------------------------------------------
# Lifecycle (Sec 4.6 commit algorithm)
# ---------------------------------------------------------------------------


def create_staging_manifest(
    manifest: GatherRunManifest,
    *,
    programs_root: Path = PROGRAMS_ROOT,
) -> Path:
    """Sec 4.6 steps 1-2: atomically create the ``status=running`` manifest in
    the staging directory. Callers mint ``run_id`` via
    ``"gather-" + new_ulid(started_at)`` and acquire the lease beforehand."""
    if manifest.status is not GatherRunStatus.RUNNING:
        raise ValueError(f"staging manifest must be status=running, got {manifest.status!r}")
    run_dir = get_staging_run_dir(manifest.program_id, manifest.run_id, programs_root=programs_root)
    return write_manifest(run_dir, manifest)


def _promote_dir(src_dir: Path, dst_dir: Path) -> None:
    dst_dir.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(_PROMOTION_RETRY_ATTEMPTS):
        try:
            os.replace(src_dir, dst_dir)
            return
        except PermissionError:
            if attempt + 1 >= _PROMOTION_RETRY_ATTEMPTS:
                raise
            time.sleep(_PROMOTION_RETRY_DELAY_SECONDS)


def _write_pointer(path: Path, *, run_id: str, manifest_hash: str) -> None:
    _write_atomic_json(path, {"run_id": run_id, "manifest_hash": manifest_hash})


def write_staging_fact_promotion_candidates(
    program_id: str,
    run_id: str,
    candidates: tuple[tuple[str, str], ...],
    *,
    programs_root: Path = PROGRAMS_ROOT,
) -> Path | None:
    run_dir = get_staging_run_dir(program_id, run_id, programs_root=programs_root)
    if not run_dir.exists():
        return None
    path = run_dir / FACT_PROMOTION_CANDIDATES_FILENAME
    _write_atomic_json(
        path,
        {
            "schema_version": "1.0",
            "program_id": program_id,
            "run_id": run_id,
            "facts": [
                {"fact_type": fact_type, "natural_key": natural_key}
                for fact_type, natural_key in sorted(set(candidates))
            ],
        },
    )
    return path


def read_committed_fact_promotion_candidates(
    program_id: str,
    run_id: str,
    *,
    programs_root: Path = PROGRAMS_ROOT,
) -> tuple[tuple[str, str], ...]:
    path = get_committed_run_dir(program_id, run_id, programs_root=programs_root) / FACT_PROMOTION_CANDIDATES_FILENAME
    if not path.exists():
        return ()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Invalid fact promotion candidates in {path}.") from error
    if not isinstance(payload, dict):
        raise ValueError(f"Invalid fact promotion candidates in {path}.")
    if payload.get("program_id") != program_id or payload.get("run_id") != run_id:
        raise ValueError(f"Fact promotion candidates do not match committed run {run_id}.")
    raw_facts = payload.get("facts")
    if not isinstance(raw_facts, list):
        raise ValueError(f"Invalid fact promotion candidates in {path}.")
    candidates: list[tuple[str, str]] = []
    for raw in raw_facts:
        if not isinstance(raw, dict):
            raise ValueError(f"Invalid fact promotion candidate in {path}.")
        fact_type = raw.get("fact_type")
        natural_key = raw.get("natural_key")
        if not isinstance(fact_type, str) or not fact_type or not isinstance(natural_key, str) or not natural_key:
            raise ValueError(f"Invalid fact promotion candidate in {path}.")
        candidates.append((fact_type, natural_key))
    return tuple(sorted(set(candidates)))


def commit_staging_run(
    manifest: GatherRunManifest,
    *,
    finished_at: datetime,
    programs_root: Path = PROGRAMS_ROOT,
) -> GatherRunManifest:
    """Sec 4.6 steps 5-8: hash, finalize as ``committed``, atomically promote
    ``staging/<run_id>`` to ``committed/<run_id>``, and update the pointers.
    Step 9 (lease release) is the caller's responsibility — this function has
    no lease dependency beyond recording ``lease_owner``/``lease_fencing_token``
    already present on *manifest*. ``finished_at`` is caller-supplied (this
    Zone-A module never reads the wall clock itself). Callers must set
    *manifest*'s ``ado_items_hash``/``query_results_hash`` (via
    ``hash_ado_items``/``hash_query_results``) before calling this, and must
    have already written any ``ado_items.jsonl``/``query_results.json``
    sidecars into the staging directory so they are carried over by the
    directory promotion."""
    committed = _finalize(manifest, GatherRunStatus.COMMITTED, finished_at=finished_at)
    committed_hash = compute_manifest_hash(committed)
    committed = _with_manifest_hash(committed, committed_hash)

    staging_dir = get_staging_run_dir(manifest.program_id, manifest.run_id, programs_root=programs_root)
    from src.core.gather_unfinished import fence_gather_write
    fence_gather_write("manifest")
    write_manifest(staging_dir, committed)

    committed_dir = get_committed_run_dir(manifest.program_id, manifest.run_id, programs_root=programs_root)
    fence_gather_write("staging_move")
    _promote_dir(staging_dir, committed_dir)

    fence_gather_write("latest_pointer")
    _write_pointer(
        get_latest_pointer_path(manifest.program_id, programs_root=programs_root),
        run_id=committed.run_id,
        manifest_hash=committed_hash,
    )
    if committed.required_scope_status is RequiredScopeStatus.FULL:
        fence_gather_write("full_pointer")
        _write_pointer(
            get_latest_full_pointer_path(manifest.program_id, programs_root=programs_root),
            run_id=committed.run_id,
            manifest_hash=committed_hash,
        )
    from src.core.program_fact_store import promote_uncommitted_gather_signal_facts

    fact_candidates = read_committed_fact_promotion_candidates(
        manifest.program_id,
        manifest.run_id,
        programs_root=programs_root,
    )
    fence_gather_write("fact_promotion")
    promote_uncommitted_gather_signal_facts(
        manifest.program_id,
        gather_run_id=manifest.run_id,
        promoted_at=finished_at,
        programs_root=programs_root,
        fact_candidates=fact_candidates,
    )
    return committed


def fail_staging_run(
    manifest: GatherRunManifest,
    *,
    finished_at: datetime,
    programs_root: Path = PROGRAMS_ROOT,
) -> GatherRunManifest:
    """Sec 4.6's handled-failure path: write ``status=failed`` and move the
    staging directory to ``failed/<run_id>``. Failed/quarantined runs never
    advance either pointer (D-14). ``finished_at`` is caller-supplied."""
    failed = _finalize(manifest, GatherRunStatus.FAILED, finished_at=finished_at)
    failed = _with_manifest_hash(failed, compute_manifest_hash(failed))

    staging_dir = get_staging_run_dir(manifest.program_id, manifest.run_id, programs_root=programs_root)
    write_manifest(staging_dir, failed)

    failed_dir = get_failed_run_dir(manifest.program_id, manifest.run_id, programs_root=programs_root)
    _promote_dir(staging_dir, failed_dir)
    return failed


def record_failed_gather_run(
    manifest: GatherRunManifest,
    exc: BaseException,
    step: str | None,
    *,
    finished_at: datetime,
    programs_root: Path,
    fail_writer: Callable[..., GatherRunManifest],
) -> None:
    try:
        category = classify_safely(exc)
        fail_writer(
            replace(manifest, failure_step=step, failure_category=category),
            finished_at=finished_at,
            programs_root=programs_root,
        )
    except BaseException as failure:
        exc.add_note(f"Gather failure recording failed: {failure}")
        staging = get_staging_run_dir(manifest.program_id, manifest.run_id, programs_root=programs_root)
        if not staging.exists():
            try:
                failed = _finalize(replace(manifest, failure_step=step, failure_category=classify_safely(exc)), GatherRunStatus.FAILED, finished_at=finished_at)
                failed = _with_manifest_hash(failed, compute_manifest_hash(failed))
                write_manifest(get_failed_run_dir(manifest.program_id, manifest.run_id, programs_root=programs_root), failed)
            except BaseException as fallback:
                exc.add_note(f"Gather failure fallback failed: {fallback}")


def _finalize(manifest: GatherRunManifest, status: GatherRunStatus, *, finished_at: datetime) -> GatherRunManifest:
    return replace(manifest, status=status, finished_at=finished_at)


def _with_manifest_hash(manifest: GatherRunManifest, manifest_hash: str) -> GatherRunManifest:
    return replace(manifest, manifest_hash=manifest_hash)


# ---------------------------------------------------------------------------
# Pointer reads with corrupt-pointer fallback scan (D-14)
# ---------------------------------------------------------------------------


def _read_pointer(path: Path) -> tuple[str, str] | None:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        run_id = payload["run_id"]
        if not isinstance(run_id, str) or not is_bare_identifier(run_id):
            return None
        return run_id, str(payload["manifest_hash"])
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        return None


def _scan_newest_hash_valid_committed(program_id: str, *, programs_root: Path = PROGRAMS_ROOT) -> GatherRunManifest | None:
    committed_root = get_committed_root(program_id, programs_root=programs_root)
    if not committed_root.exists():
        return None
    candidates: list[GatherRunManifest] = []
    for run_dir in committed_root.iterdir():
        if not run_dir.is_dir():
            continue
        candidate = _read_committed_candidate(program_id, run_dir)
        if candidate is not None:
            candidates.append(candidate)
    if not candidates:
        return None
    return max(candidates, key=lambda m: (m.finished_at or m.started_at))


class _RecoverableCommittedCandidateError(ValueError):
    pass


def _read_committed_candidate(
    program_id: str, run_dir: Path, *, pointer_selected: bool = False,
) -> GatherRunManifest | None:
    try:
        payload = json.loads(_manifest_path(run_dir).read_text(encoding="utf-8"))
        if not pointer_selected and isinstance(payload, dict) and payload.get("status") in {
            GatherRunStatus.RUNNING.value, GatherRunStatus.FAILED.value, GatherRunStatus.QUARANTINED.value,
        }:
            return None
        candidate = _manifest_from_payload(payload)
    except (OSError, KeyError, ValueError, TypeError, AttributeError, RecursionError) as exc:
        raise _RecoverableCommittedCandidateError(
            f"Invalid committed gather evidence at {run_dir}: unreadable manifest."
        ) from exc
    if (
        candidate.program_id != program_id
        or candidate.run_id != run_dir.name
        or candidate.status is not GatherRunStatus.COMMITTED
        or candidate.schema_version != SCHEMA_VERSION
    ):
        raise ValueError(f"Invalid committed gather evidence at {run_dir}: program/run/status/schema mismatch.")
    try:
        computed_hash = compute_manifest_hash(candidate) if candidate.manifest_hash else None
    except (TypeError, ValueError, RecursionError) as exc:
        raise _RecoverableCommittedCandidateError(
            f"Invalid committed gather evidence at {run_dir}: hash verification failed."
        ) from exc
    if not candidate.manifest_hash or computed_hash != candidate.manifest_hash:
        raise _RecoverableCommittedCandidateError(
            f"Invalid committed gather evidence at {run_dir}: hash verification failed."
        )
    return candidate


def resolve_latest_committed_manifest(
    program_id: str, *, programs_root: Path = PROGRAMS_ROOT
) -> GatherRunManifest | None:
    """D-14: resolve verified committed evidence; corrupt manifests fail visibly.

    Missing, malformed or stale pointers recover by scanning committed runs.
    Ordinary noncommitted runs are excluded from the scan.
    """
    pointer = _read_pointer(get_latest_pointer_path(program_id, programs_root=programs_root))
    if pointer is not None:
        run_id, manifest_hash = pointer
        run_dir = get_committed_run_dir(program_id, run_id, programs_root=programs_root)
        if run_dir.exists():
            candidate = _read_committed_candidate(program_id, run_dir, pointer_selected=True)
            if candidate is not None and candidate.manifest_hash == manifest_hash:
                return candidate
    return _scan_newest_hash_valid_committed(program_id, programs_root=programs_root)


def resolve_latest_full_committed_manifest(
    program_id: str, *, programs_root: Path = PROGRAMS_ROOT
) -> GatherRunManifest | None:
    """D-14: newest committed run whose required scope was ``FULL`` at commit
    time. Same corrupt-pointer fallback as ``resolve_latest_committed_manifest``,
    restricted to ``required_scope_status == FULL`` candidates."""
    pointer = _read_pointer(get_latest_full_pointer_path(program_id, programs_root=programs_root))
    if pointer is not None:
        run_id, manifest_hash = pointer
        run_dir = get_committed_run_dir(program_id, run_id, programs_root=programs_root)
        candidate = None
        if run_dir.exists():
            try:
                candidate = _read_committed_candidate(program_id, run_dir, pointer_selected=True)
            except _RecoverableCommittedCandidateError:
                pass
        if (
            candidate is not None
            and candidate.manifest_hash == manifest_hash
            and candidate.required_scope_status is RequiredScopeStatus.FULL
        ):
            return candidate
    committed_root = get_committed_root(program_id, programs_root=programs_root)
    if not committed_root.exists():
        return None
    candidates: list[GatherRunManifest] = []
    for run_dir in committed_root.iterdir():
        if not run_dir.is_dir():
            continue
        try:
            candidate = _read_committed_candidate(program_id, run_dir)
        except ValueError:
            continue
        if candidate is not None and candidate.required_scope_status is RequiredScopeStatus.FULL:
            candidates.append(candidate)
    if not candidates:
        return None
    return max(candidates, key=lambda m: (m.finished_at or m.started_at))


def validate_pinned_gather_run(
    program_id: str,
    *,
    gather_run_id: str | None,
    gather_run_hash: str | None,
    programs_root: Path = PROGRAMS_ROOT,
) -> tuple[str, ...]:
    """D-17/ARM-GATHER-11 (AG-6.2): confirm must reject invalid/stale/partial
    pinned gather runs rather than silently archiving against one. Returns a
    tuple of ``BLOCKED: ...`` failure messages in the same convention confirm
    already uses for QG/stale-approval failures; empty means the pinned run
    (if any) is valid.

    A ``None`` gather_run_id is treated as not-applicable (not a failure) --
    this covers drafts created before D-17 and programs with no gather-run
    pipeline wired in yet, so pre-existing editions keep working unchanged.
    """
    if gather_run_id is None:
        return ()
    if not isinstance(gather_run_id, str) or not is_bare_identifier(gather_run_id):
        return (
            "BLOCKED: Pinned gather run has an invalid identifier. "
            "Re-run 'vertex report' to pin a current, verified run.",
        )

    run_dir = get_committed_run_dir(program_id, gather_run_id, programs_root=programs_root)
    try:
        pinned = read_manifest(run_dir)
    except (OSError, json.JSONDecodeError, KeyError, ValueError, TypeError, AttributeError, RecursionError):
        return (
            f"BLOCKED: Pinned gather run {gather_run_id} is invalid: no readable "
            "committed manifest found. Re-run 'vertex report' to pin a current run.",
        )

    if (
        pinned.program_id != program_id
        or pinned.run_id != gather_run_id
        or pinned.status is not GatherRunStatus.COMMITTED
        or pinned.schema_version != SCHEMA_VERSION
    ):
        return (
            f"BLOCKED: Pinned gather run {gather_run_id} has a program/run/status/schema mismatch. "
            "Re-run 'vertex report' to pin a current, verified run.",
        )

    try:
        hash_valid = compute_manifest_hash(pinned) == pinned.manifest_hash
    except (TypeError, ValueError, RecursionError):
        hash_valid = False

    if not hash_valid or (
        gather_run_hash is not None and pinned.manifest_hash != gather_run_hash
    ):
        return (
            f"BLOCKED: Pinned gather run {gather_run_id} failed hash verification -- the "
            "committed manifest may have been altered or corrupted. Re-run 'vertex report' "
            "to pin a current, verified run.",
        )

    if pinned.required_scope_status is RequiredScopeStatus.PARTIAL:
        causes: list[str] = []
        if not pinned.query_results:
            causes.append(
                "no authoritative ADO query capture was recorded; discovery may have been skipped because it was still fresh"
            )
        else:
            if any(
                result.cap_reached or result.completeness_state != "FULL" or result.failure_category is not None
                for result in pinned.query_results
            ):
                causes.append("query capture was incomplete")
            skew = pinned.query_capture_skew_seconds
            if not isinstance(skew, (int, float)) and len(pinned.query_results) >= 2:
                captured = tuple(result.captured_at for result in pinned.query_results)
                try:
                    skew = (max(captured) - min(captured)).total_seconds()
                except (TypeError, ValueError):
                    skew = None
            if isinstance(skew, (int, float)) and skew > 300:
                causes.append("query capture skew exceeded the D-18 tolerance")
        if any(outcome.channel == "ado" and outcome.degraded for outcome in pinned.channel_outcomes):
            causes.append("ADO channel degraded")
        if not causes:
            causes.append("the manifest does not identify the degradation cause")
        return (
            f"BLOCKED: Pinned gather run {gather_run_id} was PARTIAL scope ({'; '.join(causes)}). "
            "Confirm requires a FULL-scope committed run; re-run "
            f"'vertex gather --program {program_id} --force-discovery' then 'vertex report' before confirming.",
        )

    latest_full = resolve_latest_full_committed_manifest(program_id, programs_root=programs_root)
    if latest_full is not None and latest_full.run_id != gather_run_id:
        return (
            f"BLOCKED: Pinned gather run {gather_run_id} is stale -- a newer FULL-scope "
            f"committed run ({latest_full.run_id}) exists. Re-run 'vertex report' to refresh "
            "the draft's pinned run before confirming.",
        )

    return ()


# ---------------------------------------------------------------------------
# D-13 rule 8: recovery scan for abandoned ``running`` manifests
# ---------------------------------------------------------------------------


def _default_is_lease_current(manifest: GatherRunManifest, *, programs_root: Path) -> bool:
    lease = read_lease_state(
        manifest.program_id,
        mutation_domain=GATHER_MUTATION_DOMAIN,
        programs_root=programs_root,
    )
    if lease is None:
        return False
    if lease.owner != manifest.lease_owner or lease.fencing_token != manifest.lease_fencing_token:
        return False
    return not is_lease_expired(lease)


def quarantine_abandoned_staging_runs(
    program_id: str,
    *,
    finished_at: datetime,
    programs_root: Path = PROGRAMS_ROOT,
    is_lease_current_fn: Callable[[GatherRunManifest], bool] | None = None,
) -> list[GatherRunManifest]:
    """D-13 rule 8: at startup, scan ``staging/*`` for ``running`` manifests
    whose lease is no longer current and move them to ``quarantine/<run_id>``,
    writing an ``orphan_index.json`` sidecar and returning the quarantined
    manifests. Manifests whose lease is still current (a genuinely in-flight
    run on another process) are left untouched.

    ``is_lease_current_fn`` defaults to checking the shared ``workspace_lease``
    store for the ``gather`` mutation domain; callers may inject a fake for
    tests or an alternate lease backend. ``finished_at`` is caller-supplied.
    """
    check_fn = is_lease_current_fn or (lambda m: _default_is_lease_current(m, programs_root=programs_root))

    staging_root = get_gather_runs_dir(program_id, programs_root=programs_root) / STAGING_SUBDIR
    if not staging_root.exists():
        return []

    quarantined: list[GatherRunManifest] = []
    for run_dir in sorted(staging_root.iterdir()):
        if not run_dir.is_dir():
            continue
        try:
            manifest = read_manifest(run_dir)
        except (OSError, json.JSONDecodeError, KeyError, ValueError):
            continue
        if manifest.status is not GatherRunStatus.RUNNING:
            continue
        if check_fn(manifest):
            continue  # lease still current: a genuinely in-flight run elsewhere

        quarantined_manifest = _finalize(manifest, GatherRunStatus.QUARANTINED, finished_at=finished_at)
        quarantined_manifest = _with_manifest_hash(quarantined_manifest, compute_manifest_hash(quarantined_manifest))
        write_manifest(run_dir, quarantined_manifest)
        _write_atomic_json(
            _orphan_index_path(run_dir),
            {
                "run_id": manifest.run_id,
                "lease_owner": manifest.lease_owner,
                "lease_fencing_token": manifest.lease_fencing_token,
                "reason": "abandoned_running_manifest_lease_not_current",
            },
        )
        quarantine_dir = get_quarantine_run_dir(program_id, manifest.run_id, programs_root=programs_root)
        _promote_dir(run_dir, quarantine_dir)
        quarantined.append(quarantined_manifest)
    return quarantined
