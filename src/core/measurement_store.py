"""Append-only measurement stores for the arch-data-fix closure feature (ADF-W0.7).

These stores own high-volume, non-business-fact measurement records: tier
decisions, AI call telemetry, channel execution, and run telemetry. They are
*durable for their declared metric windows* but are not business-fact
authorities (Section 9.6). Gaps or corruption invalidate the affected metric
rather than being silently reconstructed.

Conventions:

- Every row carries a ``record_checksum`` (Appendix A.4): sha256 of the canonical
  JSON payload excluding the ``record_checksum`` field itself.
- Writes route through :mod:`src.core.jsonl_utils` (locking, rotation,
  quarantine) per the PB-37 contract.
- Rotation is sized per Section 9.7 to preserve the declared retention window.
- Schema versions are carried on every row for forward-compatible readers.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any, Iterable

from src.core.exceptions import StateError
from src.core.jsonl_utils import append_jsonl_line, read_jsonl_records

#: Schema version for measurement rows emitted by this module.
MEASUREMENT_SCHEMA_VERSION = "1"

#: Default rotation cap (bytes) per measurement file. Sized so that ~30 days of
#: single-program rows survive rotation; the canonical 45/90-day windows are the
#: retention *floor* enforced by :mod:`src.core.adf_config`, not a rotation size.
#: Phase-0 ratification (ADF-W0.6) may tune this via config without code change.
DEFAULT_MEASUREMENT_MAX_BYTES = 8 * 1024 * 1024  # 8 MiB

#: Store paths relative to ``programs/<id>/`` (Section 9.6).
TIER_DECISIONS_REL = "runtime/tier_decisions.jsonl"
TIER_MEASUREMENT_FAILURES_REL = "runtime/tier_measurement_failures.jsonl"
RUN_TELEMETRY_REL = "runtime/run_telemetry.jsonl"
AI_TELEMETRY_REL = "_state/ai_telemetry.jsonl"

log = logging.getLogger(__name__)


class MeasurementReadError(StateError):
    """A measurement store cannot be read without losing integrity."""


# --------------------------------------------------------------------------------------
# Checksum
# --------------------------------------------------------------------------------------


def compute_record_checksum(payload: dict[str, Any]) -> str:
    """sha256 over the canonical JSON of ``payload`` minus its checksum field.

    Keys are sorted; whitespace is stripped so the digest is stable across
    machines and Python versions.
    """
    body = {k: v for k, v in payload.items() if k != "record_checksum"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def verify_record_checksum(payload: dict[str, Any]) -> bool:
    """Return True if the row's ``record_checksum`` matches its body."""
    stored = payload.get("record_checksum")
    if not isinstance(stored, str):
        return False
    return stored == compute_record_checksum(payload)


# --------------------------------------------------------------------------------------
# Measurement record (TierDecisionRecord, Appendix A.4 / Section 9.4)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TierDecisionRecord:
    """One persisted routing decision (Section 9.4, Appendix A.4).

    Reuses the existing ``Tier`` enum plus the new ``CACHE`` member, and the
    existing ``RouteOutcome`` plus ``CACHE_HIT`` (Appendix A.4). The canonical
    serialization adds ``schema_version``, ``execution_mode``, and
    ``record_checksum`` on top of the W0.7 decision payload.
    """

    schema_version: str
    program_id: str
    edition_id: str | None
    run_id: str
    feature: str
    chosen_tier: str
    outcome: str
    confidence: float | None
    frontier_eligible: bool
    frontier_called: bool
    cache_hit: bool
    policy_version: str
    model_version: str | None
    deployment_id: str | None
    context_hash: str | None
    latency_ms: float | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    execution_mode: str
    recorded_at: str
    execution_class: str | None = None
    intended_model_id: str | None = None

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": self.schema_version,
            "program_id": self.program_id,
            "edition_id": self.edition_id,
            "run_id": self.run_id,
            "feature": self.feature,
            "chosen_tier": self.chosen_tier,
            "outcome": self.outcome,
            "confidence": self.confidence,
            "frontier_eligible": self.frontier_eligible,
            "frontier_called": self.frontier_called,
            "cache_hit": self.cache_hit,
            "policy_version": self.policy_version,
            "model_version": self.model_version,
            "deployment_id": self.deployment_id,
            "context_hash": self.context_hash,
            "latency_ms": self.latency_ms,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": self.cost_usd,
            "execution_mode": self.execution_mode,
            "recorded_at": self.recorded_at,
            "execution_class": self.execution_class,
        }
        if self.intended_model_id is not None:
            payload["intended_model_id"] = self.intended_model_id
        payload["record_checksum"] = compute_record_checksum(payload)
        return payload


@dataclass(frozen=True, slots=True)
class TierMeasurementFailureRecord:
    schema_version: str
    program_id: str
    edition_id: str | None
    run_id: str
    feature: str
    execution_mode: str
    tier_measurement_failure_count: int
    health_status: str
    recorded_at: str
    failure_class: str

    def to_payload(self) -> dict[str, Any]:
        payload = {
            "schema_version": self.schema_version,
            "program_id": self.program_id,
            "edition_id": self.edition_id,
            "run_id": self.run_id,
            "feature": self.feature,
            "execution_mode": self.execution_mode,
            "tier_measurement_failure_count": self.tier_measurement_failure_count,
            "health_status": self.health_status,
            "recorded_at": self.recorded_at,
            "failure_class": self.failure_class,
        }
        payload["record_checksum"] = compute_record_checksum(payload)
        return payload


_IN_PROCESS_TIER_MEASUREMENT_FAILURES: deque[
    tuple[str, TierMeasurementFailureRecord]
] = deque(maxlen=2048)
_IN_PROCESS_TIER_MEASUREMENT_FAILURE_LOCK = Lock()


def _record_in_process_tier_measurement_failure(
    failure: TierMeasurementFailureRecord, *, programs_root: Path,
) -> None:
    scope = str((programs_root / failure.program_id).resolve())
    with _IN_PROCESS_TIER_MEASUREMENT_FAILURE_LOCK:
        _IN_PROCESS_TIER_MEASUREMENT_FAILURES.append((scope, failure))


def read_in_process_tier_measurement_failures(
    program_id: str, *, programs_root: Path,
) -> tuple[TierMeasurementFailureRecord, ...]:
    scope = str((programs_root / program_id).resolve())
    with _IN_PROCESS_TIER_MEASUREMENT_FAILURE_LOCK:
        return tuple(
            failure
            for selected_scope, failure in _IN_PROCESS_TIER_MEASUREMENT_FAILURES
            if selected_scope == scope
        )


def tier_decision_store_path(program_id: str, *, programs_root: Path) -> Path:
    return programs_root / program_id / TIER_DECISIONS_REL


def tier_measurement_failure_store_path(program_id: str, *, programs_root: Path) -> Path:
    return programs_root / program_id / TIER_MEASUREMENT_FAILURES_REL


def append_measurement(
    path: Path,
    record: Any,
    *,
    max_bytes: int = DEFAULT_MEASUREMENT_MAX_BYTES,
) -> bool:
    """Append one measurement record to *path* as a JSONL line.

    ``record`` must expose ``to_payload()`` returning a dict with a
    ``record_checksum`` field (see :class:`TierDecisionRecord`). Returns
    ``True`` if a rotation was performed.
    """
    payload = record.to_payload()
    line = json.dumps(payload, default=str) + os.linesep
    return append_jsonl_line(path, line, max_bytes=max_bytes)


def append_measurements(
    path: Path,
    records: Iterable[Any],
    *,
    max_bytes: int = DEFAULT_MEASUREMENT_MAX_BYTES,
) -> int:
    """Append several measurement records; returns the count written."""
    count = 0
    for record in records:
        append_measurement(path, record, max_bytes=max_bytes)
        count += 1
    return count


def read_measurements(path: Path) -> tuple[dict[str, Any], ...]:
    """Read only intact measurement rows without repairing or changing the store.

    Refuse the entire read if any row is malformed or has an invalid checksum.
    This does not establish that the measurement window is complete.
    """
    try:
        rows = read_jsonl_records(path, repair_corruption=False)
    except (OSError, ValueError):
        raise MeasurementReadError("Measurement store is unreadable or corrupt.") from None
    if not all(verify_record_checksum(row) for row in rows):
        raise MeasurementReadError("Measurement store contains an invalid record checksum.")
    return rows


def read_tier_measurement_failures(
    program_id: str, *, programs_root: Path,
) -> tuple[dict[str, Any], ...]:
    rows = read_measurements(
        tier_measurement_failure_store_path(program_id, programs_root=programs_root)
    )
    for row in rows:
        count = row.get("tier_measurement_failure_count")
        if (
            row.get("schema_version") != MEASUREMENT_SCHEMA_VERSION
            or row.get("program_id") != program_id
            or not isinstance(row.get("run_id"), str)
            or not row.get("run_id")
            or not isinstance(row.get("feature"), str)
            or not row.get("feature")
            or row.get("health_status") != "degraded"
            or not isinstance(count, int)
            or isinstance(count, bool)
            or count <= 0
            or not isinstance(row.get("recorded_at"), str)
            or not isinstance(row.get("failure_class"), str)
        ):
            raise MeasurementReadError(
                "Measurement store contains an invalid tier measurement failure record."
            )
    return rows


# --------------------------------------------------------------------------------------
# Tier-decision sink (registered at CLI startup, ADF-W0.7 step 2)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TierDecisionSinkConfig:
    """Context the sink needs to materialize a durable ``TierDecisionRecord``.

    The sink is registered once per CLI run with the current program/edition/run
    identity and the execution mode resolved from :mod:`src.core.adf_config`.
    """

    program_id: str
    edition_id: str | None
    run_id: str
    execution_mode: str
    policy_version: str = "1"
    programs_root: Path = field(default_factory=Path)


def make_tier_decision_sink(config: TierDecisionSinkConfig):
    """Build a ``register_decision_sink``-compatible callable.

    The callable maps an in-memory ``TierDecision`` (``src.ai.tiered_router``,
    Zone B) into a durable :class:`TierDecisionRecord` and appends it to the
    program's tier-decision store. Write failures propagate to the caller;
    routing catches and counts them without changing its outcome.

    Zone A (this module) must not import Zone B (INV-ADF-17), so the sink
    reads ``decision.tier`` / ``decision.outcome`` by duck-typed ``.value``
    string access instead of importing the ``Tier`` / ``RouteOutcome`` enums.
    """

    store_path = tier_decision_store_path(config.program_id, programs_root=config.programs_root)

    def _sink(decision: Any) -> None:
        record = TierDecisionRecord(
            schema_version=MEASUREMENT_SCHEMA_VERSION,
            program_id=config.program_id,
            edition_id=config.edition_id,
            run_id=config.run_id,
            feature=decision.feature,
            chosen_tier=decision.tier.value,
            outcome=decision.outcome.value,
            confidence=decision.confidence,
            # TierDecision is the pre-W0.7 in-memory record; frontier_eligible
            # and cache metadata are not yet carried on it, so we derive the
            # durable facts we can and leave the rest None until Slice 5.
            frontier_eligible=False,
            frontier_called=decision.frontier_called,
            cache_hit=decision.outcome.value == "cache_hit",
            policy_version=config.policy_version,
            model_version=getattr(decision, "model_version", None),
            deployment_id=getattr(decision, "deployment_id", None),
            context_hash=None,
            latency_ms=None,
            input_tokens=None,
            output_tokens=None,
            cost_usd=None,
            execution_mode=config.execution_mode,
            recorded_at=decision.recorded_at,
            execution_class=getattr(decision, "execution_class", None),
            intended_model_id=getattr(decision, "intended_model_id", None),
        )
        try:
            append_measurement(store_path, record)
        except Exception as error:
            failure = TierMeasurementFailureRecord(
                schema_version=MEASUREMENT_SCHEMA_VERSION,
                program_id=config.program_id,
                edition_id=config.edition_id,
                run_id=config.run_id,
                feature=decision.feature,
                execution_mode=config.execution_mode,
                tier_measurement_failure_count=1,
                health_status="degraded",
                recorded_at=utc_now_iso(),
                failure_class=type(error).__name__,
            )
            failure_store_persisted = False
            try:
                payload = failure.to_payload()
                append_jsonl_line(
                    tier_measurement_failure_store_path(
                        config.program_id, programs_root=config.programs_root
                    ),
                    json.dumps(payload, default=str) + os.linesep,
                )
                failure_store_persisted = True
            except Exception:
                log.warning("measurement_store: unable to persist tier measurement failure health")
            alert_persisted = False
            try:
                from src.core.alerts import append_or_suppress_alert

                append_or_suppress_alert(
                    program_id=config.program_id,
                    category="tier_measurement_failure",
                    entity_type="run",
                    entity_id=config.run_id,
                    severity="warn",
                    message="Tier-decision telemetry persistence failed; run health is degraded.",
                    next_command=f"vertex cockpit show --program {config.program_id}",
                    programs_root=config.programs_root,
                    context={"feature": decision.feature},
                )
                alert_persisted = True
            except Exception:
                log.warning("measurement_store: unable to persist tier measurement failure alert")
            if not failure_store_persisted and not alert_persisted:
                try:
                    _record_in_process_tier_measurement_failure(
                        failure, programs_root=config.programs_root
                    )
                except Exception:
                    log.warning(
                        "measurement_store: unable to retain in-process tier measurement health"
                    )
            raise

    _sink.config = config  # type: ignore[attr-defined]
    _sink.store_path = store_path  # type: ignore[attr-defined]
    return _sink


def utc_now_iso() -> str:
    """UTC now as an ISO-8601 string (shared so records and tests agree)."""
    return datetime.now(timezone.utc).isoformat()


__all__ = [
    "MEASUREMENT_SCHEMA_VERSION",
    "DEFAULT_MEASUREMENT_MAX_BYTES",
    "TIER_DECISIONS_REL",
    "TIER_MEASUREMENT_FAILURES_REL",
    "RUN_TELEMETRY_REL",
    "AI_TELEMETRY_REL",
    "TierDecisionRecord",
    "TierMeasurementFailureRecord",
    "TierDecisionSinkConfig",
    "compute_record_checksum",
    "verify_record_checksum",
    "tier_decision_store_path",
    "tier_measurement_failure_store_path",
    "append_measurement",
    "append_measurements",
    "read_measurements",
    "read_in_process_tier_measurement_failures",
    "read_tier_measurement_failures",
    "make_tier_decision_sink",
    "utc_now_iso",
]
