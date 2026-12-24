from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from src.commands.gather_pipeline.workiq_planning_stage import _M365_DISCOVERY_RESULT_LIMIT
from src.commands.gather_workiq_helpers import workiq_reason_category
from src.core.gather_run_manifest import WorkIQPlanReceipt
from src.core.m365_registry_store import M365RegistryArtifact
from src.core.m365_router_interface import IM365TopicRouter
from src.core.models_v2 import Signal, Workstream
from src.m365.agency_bridge import AgencyBridge
from src.m365.autonomous_registry_discovery import run_m365_discovery_pass
from src.m365.workiq_retriever import WorkIQRunBudget


def _append_workiq_step_receipt(sink: list[WorkIQPlanReceipt] | None,
                                callback: Callable[[WorkIQPlanReceipt], None] | None,
                                receipt: WorkIQPlanReceipt) -> None:
    if sink is not None:
        sink.append(receipt)
    if callback is not None:
        callback(receipt)


def _emit_workiq_step_receipt(sink: list[WorkIQPlanReceipt] | None,
                              callback: Callable[[WorkIQPlanReceipt], None] | None,
                              name: str, status: str, elapsed: float, started: datetime,
                              reason: str | None = None) -> None:
    index = max((row.plan_index for row in sink or ()), default=-1) + 1
    _append_workiq_step_receipt(sink, callback, WorkIQPlanReceipt(
        plan_index=index, query_name=name, transport="workiq", status=status, elapsed_seconds=elapsed,
        started_at=started, finished_at=datetime.now(timezone.utc), reason_category=reason))


def run_workiq_steps(
    *,
    signals: tuple[Signal, ...],
    registry_artifacts: tuple[M365RegistryArtifact, ...],
    budget: WorkIQRunBudget,
    clock: Callable[[], float],
    sink: list[WorkIQPlanReceipt] | None,
    callback: Callable[[WorkIQPlanReceipt], None] | None,
    seeded: Callable[[tuple[M365RegistryArtifact, ...]], tuple[str, ...]],
    reroute: Callable[[tuple[Signal, ...], float | None], tuple[Signal, ...]],
    discover: Callable[[list[WorkIQPlanReceipt]], tuple[tuple[M365RegistryArtifact, ...], tuple[str, ...]]],
    load_registry: Callable[[], tuple[M365RegistryArtifact, ...]],
    observed_threads: Callable[[tuple[Signal, ...]], set[str]],
    observed_series: Callable[[tuple[Signal, ...]], set[str]],
    refresh: Callable[[tuple[str, ...], tuple[str, ...]], Any],
    append_error: Callable[[str], Any],
    emit: Callable[..., None] = _emit_workiq_step_receipt,
    append_receipt: Callable[..., None] = _append_workiq_step_receipt,
) -> tuple[Signal, ...]:
    discovery_failed = False

    def step(name: str, action: Callable[[], Any], *, half: bool = False) -> Any:
        nonlocal discovery_failed
        start = clock()
        started = datetime.now(timezone.utc)
        if budget.step_exhausted():
            if name != "discovery":
                emit(sink, callback, name, "not_started", 0.0, started, "not_started")
            return None
        try:
            with budget.step_scope(name, half=half):
                value = action()
                deadline = budget.step_deadline(name)
                if budget.retrieval_remaining() <= 0 or (deadline is not None and clock() > deadline):
                    if name == "discovery":
                        discovery_failed = True
                    else:
                        emit(sink, callback, name, "failed", clock() - start, started, "timeout")
                    return None
        except Exception as error:
            if name == "discovery":
                discovery_failed = True
            else:
                emit(sink, callback, name, "failed", clock() - start, started, workiq_reason_category(str(error)))
            append_error(f"WorkIQ {name} failed.")
            return None
        if name != "discovery":
            emit(sink, callback, name, "finished", clock() - start, started)
        return value

    for error in step("seeded_resolution:1", lambda: seeded(registry_artifacts), half=True) or ():
        append_error(error)
    rerouted = step("registry_reroute", lambda: reroute(signals, budget.step_deadline("registry_reroute")))
    if rerouted is not None:
        signals = rerouted
    discovery_receipts: list[WorkIQPlanReceipt] = []
    discovered = step("discovery", lambda: discover(discovery_receipts))
    discovered_artifacts, discovery_errors = discovered if discovered is not None else ((), ())
    for receipt in discovery_receipts:
        if sink is not None:
            receipt = replace(receipt, plan_index=max((row.plan_index for row in sink), default=-1) + 1)
        append_receipt(sink, callback, receipt)
    for source in ("calendar", "email", "teams"):
        name = f"discovery:{source}"
        if any(receipt.query_name == name for receipt in discovery_receipts):
            continue
        status = "finished" if discovered is not None else "failed" if discovery_failed and source == "calendar" else "not_started"
        if discovered is not None and any(error.startswith(name) for error in discovery_errors):
            status = "failed"
        emit(sink, callback, name, status, 0.0, datetime.now(timezone.utc),
             "not_started" if status == "not_started" else "provider_error" if status == "failed" else None)
    for error in discovery_errors:
        append_error(error)
    if discovered_artifacts:
        for error in step("seeded_resolution:2", lambda: seeded(load_registry()), half=True) or ():
            append_error(error)
    else:
        emit(sink, callback, "seeded_resolution:2", "not_started", 0.0, datetime.now(timezone.utc), "not_started")
    thread_ids = set(observed_threads(signals))
    thread_ids.update(artifact.thread_id for artifact in discovered_artifacts if artifact.thread_id is not None)
    series_ids = observed_series(signals)
    series_ids.update(artifact.series_id for artifact in discovered_artifacts if artifact.series_id is not None)
    step("registry_metric_refresh", lambda: refresh(tuple(sorted(thread_ids)), tuple(sorted(series_ids))))
    return signals


def _run_m365_discovery_pass(
    *,
    program_id: str,
    as_of: datetime,
    workstreams: tuple[Workstream, ...],
    bridge_client: AgencyBridge,
    topic_router: IM365TopicRouter,
    programs_root: Path,
    plan_receipt_sink: list[WorkIQPlanReceipt] | None = None,
) -> tuple[tuple[M365RegistryArtifact, ...], tuple[str, ...]]:
    kwargs: dict[str, Any] = dict(program_id=program_id, as_of=as_of, workstreams=workstreams,
        bridge_client=bridge_client, topic_router=topic_router, programs_root=programs_root,
        result_limit=_M365_DISCOVERY_RESULT_LIMIT)
    if plan_receipt_sink is not None:
        kwargs["plan_receipt_sink"] = plan_receipt_sink
    return run_m365_discovery_pass(**kwargs)
