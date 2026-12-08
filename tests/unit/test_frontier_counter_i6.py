"""Independent R1 cases for I-6 / RELO-W1.10 / TSD-G08.

Proves that CallCeilingLedger frontier counters are reserved and labeled
only on frontier routes, never on deterministic/local/cache routes or on
non-frontier remote routes (`frontier_route=False`).
"""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import sqlite3
from unittest.mock import Mock

import pytest

from src.ai.structured_feature_runner import (
    BatchProviderResult,
    CallCeilingLedger,
    ContextBuildResult,
    DeterministicResultCache,
    FeatureOutcome,
    FeatureOutcomeStatus,
    ReleasedResultCache,
    RunnerContext,
    StructuredFeatureRunner,
    StructuredFeatureSpec,
    ValidationResult,
)
from src.ai.tiered_router import RouteOutcome, Tier, TierDecision, TierResult
from src.core.context_compiler import CompiledContext, ContextManifest


def _manifest() -> ContextManifest:
    return ContextManifest(
        schema_version="1",
        program_id="acme",
        feature="test_feature",
        prompt_version="v1",
        policy_version="v1",
        tokenizer_id="test",
        model_deployment=None,
        included_evidence_ids=(),
        excluded=(),
        source_distribution={},
        token_estimate_total=10,
        reserved_tokens=10,
        truncated=False,
        classification="internal",
        compile_ms=0.1,
        cache_key="key",
        context_hash=hashlib.sha256(b"prompt").hexdigest(),
        compiled_at=datetime.now(timezone.utc),
        selection_identity="sha256:" + "a" * 64,
    )


def _compiled() -> CompiledContext:
    return CompiledContext(
        prompt_text="prompt",
        included=(),
        excluded=(),
        manifest=_manifest(),
        selection_identity="sha256:" + "a" * 64,
    )


def _fallback(value: str = "fallback-value") -> FeatureOutcome[str]:
    return FeatureOutcome(
        status=FeatureOutcomeStatus.DETERMINISTIC_FALLBACK,
        value=value,
        tier=Tier.DETERMINISTIC,
    )


def _runner(
    tmp_path: Path,
    *,
    frontier_eligible: bool = True,
    local_routers: dict[str, object] | None = None,
    decision_sink=None,
) -> StructuredFeatureRunner:
    return StructuredFeatureRunner(
        context=RunnerContext(
            program_id="acme",
            run_id="run-i6",
            policy_version="v1",
            snapshot_id="snap-i6",
            principal="operator",
        ),
        frontier_eligible=frontier_eligible,
        ceiling_ledger=CallCeilingLedger(tmp_path / "ceilings.sqlite3"),
        released_cache=ReleasedResultCache(
            tmp_path / "released_cache.sqlite3",
            record_release=lambda *_args: "origin-run",
            verify_release=lambda *_args: True,
        ),
        deterministic_cache=DeterministicResultCache(tmp_path / "deterministic_cache.sqlite3"),
        local_routers=local_routers,
        decision_sink=decision_sink,
    )


def _ceiling_counts(path: Path, scope_key: str = "acme:run-i6:test_feature:v1") -> dict[str, int]:
    if not path.exists():
        return {}
    with closing(sqlite3.connect(path)) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "call_ceiling_counters" not in tables:
            return {}
        return dict(
            connection.execute(
                "SELECT kind, call_count FROM call_ceiling_counters WHERE scope_key = ?",
                (scope_key,),
            )
        )


def _provider_spec(
    *,
    provider,
    batch: bool = False,
    max_remote: int | None = None,
    max_frontier: int | None = None,
    frontier_route: bool | None = None,
) -> StructuredFeatureSpec[str, str]:
    kwargs: dict[str, object] = dict(
        feature="test_feature",
        task_class="synthesis",
        prompt_version="v1",
        schema_version="1",
        response_type=str,
        deterministic_handler=None,
        local_router_name=None,
        fallback_handler=lambda _req: _fallback(),
        semantic_validator=lambda _req, _resp: ValidationResult(valid=True),
        max_remote_calls_per_run=max_remote,
        max_frontier_calls_per_run=max_frontier,
    )
    if frontier_route is not None:
        kwargs["frontier_route"] = frontier_route
    if batch:
        kwargs.update(
            item_id=lambda req: req,
            build_batch_context=lambda _reqs: ContextBuildResult(compiled=_compiled()),
            call_provider_batch=provider,
        )
    else:
        kwargs.update(
            build_context=lambda _req: ContextBuildResult(compiled=_compiled()),
            call_provider=provider,
        )
    return StructuredFeatureSpec(**kwargs)  # type: ignore[arg-type]


def test_lower_tier_routes_do_not_consume_frontier_or_remote_counters(tmp_path: Path) -> None:
    class _LocalRouter:
        def route(self, _request: str) -> TierResult[str] | None:
            return TierResult(value="local-hit", confidence=0.95)

    decisions: list[TierDecision] = []
    runner = _runner(
        tmp_path,
        local_routers={"local_stub": _LocalRouter()},
        decision_sink=decisions.append,
    )
    provider = Mock(side_effect=AssertionError("lower-tier routes must not call provider"))

    det_spec = StructuredFeatureSpec(
        feature="test_feature",
        task_class="routing",
        prompt_version="v1",
        schema_version="1",
        response_type=str,
        deterministic_handler=lambda _req: TierResult(value="det-hit", confidence=1.0),
        local_router_name=None,
        fallback_handler=lambda _req: _fallback(),
        semantic_validator=lambda _req, _resp: ValidationResult(valid=True),
        build_context=lambda _req: ContextBuildResult(compiled=_compiled()),
        call_provider=provider,
        max_remote_calls_per_run=0,
        max_frontier_calls_per_run=0,
    )
    local_spec = StructuredFeatureSpec(
        feature="test_feature",
        task_class="routing",
        prompt_version="v1",
        schema_version="1",
        response_type=str,
        deterministic_handler=None,
        local_router_name="local_stub",
        fallback_handler=lambda _req: _fallback(),
        semantic_validator=lambda _req, _resp: ValidationResult(valid=True),
        build_context=lambda _req: ContextBuildResult(compiled=_compiled()),
        call_provider=provider,
        max_remote_calls_per_run=0,
        max_frontier_calls_per_run=0,
    )
    cache_spec = StructuredFeatureSpec(
        feature="test_feature",
        task_class="routing",
        prompt_version="v1",
        schema_version="1",
        response_type=str,
        deterministic_handler=lambda req: TierResult(value=f"det-{req}", confidence=1.0),
        local_router_name=None,
        fallback_handler=lambda _req: _fallback(),
        semantic_validator=lambda _req, _resp: ValidationResult(valid=True),
        max_remote_calls_per_run=0,
        max_frontier_calls_per_run=0,
        request_hash=lambda req: f"req-{req}",
        deterministic_engine_version="det-v1",
        serialize_response=lambda value: value,
        deserialize_response=lambda value: value,
    )

    assert runner.run(det_spec, "r1").status == FeatureOutcomeStatus.RELEASED
    assert runner.run(local_spec, "r2").status == FeatureOutcomeStatus.RELEASED
    assert runner.run(cache_spec, "r3").status == FeatureOutcomeStatus.RELEASED
    assert runner.run(cache_spec, "r3").tier == Tier.CACHE
    assert _ceiling_counts(tmp_path / "ceilings.sqlite3") == {}
    assert all(not d.frontier_called for d in decisions)
    provider.assert_not_called()


@pytest.mark.parametrize("batch", [False, True])
def test_non_frontier_remote_route_reserves_only_remote_counter_not_frontier(
    tmp_path: Path, batch: bool,
) -> None:
    decisions: list[TierDecision] = []
    runner = _runner(tmp_path, decision_sink=decisions.append)
    economy_provider = Mock(
        side_effect=(
            (lambda reqs, _ctx: BatchProviderResult(responses={r: f"eco-{r}" for r in reqs}))
            if batch
            else (lambda req, _ctx: f"eco-{req}")
        )
    )
    economy_spec = _provider_spec(
        provider=economy_provider,
        batch=batch,
        max_remote=3,
        max_frontier=1,
        frontier_route=False,
    )

    for idx in ("one", "two"):
        if batch:
            out = runner.run_batch(economy_spec, [idx])
            assert out[idx].status == FeatureOutcomeStatus.RELEASED
        else:
            out_single = runner.run(economy_spec, idx)
            assert out_single.status == FeatureOutcomeStatus.RELEASED

    assert economy_provider.call_count == 2
    # Non-frontier remote route reserves only "remote", never "frontier".
    assert _ceiling_counts(tmp_path / "ceilings.sqlite3") == {"remote": 2}
    assert all(not d.frontier_called for d in decisions)
    assert all(d.tier is not Tier.FRONTIER and d.outcome is not RouteOutcome.FRONTIER_CALL for d in decisions)

    # A subsequent frontier route in the same scope still has its 1 frontier slot intact.
    frontier_provider = Mock(
        side_effect=(
            (lambda reqs, _ctx: BatchProviderResult(responses={r: f"fr-{r}" for r in reqs}))
            if batch
            else (lambda req, _ctx: f"fr-{req}")
        )
    )
    frontier_spec = _provider_spec(
        provider=frontier_provider,
        batch=batch,
        max_remote=3,
        max_frontier=1,
        frontier_route=True,
    )
    if batch:
        first_frontier = runner.run_batch(frontier_spec, ["three"])["three"]
        second_frontier = runner.run_batch(frontier_spec, ["four"])["four"]
    else:
        first_frontier = runner.run(frontier_spec, "three")
        second_frontier = runner.run(frontier_spec, "four")

    assert first_frontier.status == FeatureOutcomeStatus.RELEASED
    assert second_frontier.status == FeatureOutcomeStatus.DETERMINISTIC_FALLBACK
    assert "frontier_cap_exhausted" in second_frontier.limitations
    assert frontier_provider.call_count == 1
    assert _ceiling_counts(tmp_path / "ceilings.sqlite3") == {"remote": 3, "frontier": 1}


def test_non_frontier_remote_route_allows_zero_frontier_ceiling_and_ineligible_frontier(
    tmp_path: Path,
) -> None:
    decisions: list[TierDecision] = []
    runner = _runner(tmp_path, frontier_eligible=False, decision_sink=decisions.append)
    economy_provider = Mock(return_value="eco-ok")
    frontier_provider = Mock(return_value="frontier-blocked")

    economy_spec = _provider_spec(
        provider=economy_provider,
        max_remote=2,
        max_frontier=0,
        frontier_route=False,
    )
    frontier_spec = _provider_spec(
        provider=frontier_provider,
        max_remote=2,
        max_frontier=0,
        frontier_route=True,
    )

    eco_outcome = runner.run(economy_spec, "req-eco")
    fr_outcome = runner.run(frontier_spec, "req-fr")

    assert eco_outcome.status == FeatureOutcomeStatus.RELEASED
    assert eco_outcome.value == "eco-ok"
    assert fr_outcome.status == FeatureOutcomeStatus.DETERMINISTIC_FALLBACK
    assert "frontier_ineligible_or_unconfigured" in fr_outcome.limitations
    economy_provider.assert_called_once()
    frontier_provider.assert_not_called()
    assert _ceiling_counts(tmp_path / "ceilings.sqlite3") == {"remote": 1}
    assert all(not d.frontier_called for d in decisions)


def test_non_frontier_remote_route_enforces_remote_ceiling_without_touching_frontier(
    tmp_path: Path,
) -> None:
    runner = _runner(tmp_path)
    economy_provider = Mock(return_value="eco-ok")
    economy_spec = _provider_spec(
        provider=economy_provider,
        max_remote=1,
        max_frontier=5,
        frontier_route=False,
    )

    first = runner.run(economy_spec, "req-1")
    second = runner.run(economy_spec, "req-2")

    assert first.status == FeatureOutcomeStatus.RELEASED
    assert second.status == FeatureOutcomeStatus.DETERMINISTIC_FALLBACK
    assert "remote_cap_exhausted" in second.limitations
    economy_provider.assert_called_once()
    assert _ceiling_counts(tmp_path / "ceilings.sqlite3") == {"remote": 1}


@pytest.mark.parametrize("batch", [False, True])
def test_frontier_route_reserves_both_remote_and_frontier_counters(
    tmp_path: Path, batch: bool,
) -> None:
    decisions: list[TierDecision] = []
    runner = _runner(tmp_path, decision_sink=decisions.append)
    frontier_provider = Mock(
        side_effect=(
            (lambda reqs, _ctx: BatchProviderResult(responses={r: f"fr-{r}" for r in reqs}))
            if batch
            else (lambda req, _ctx: f"fr-{req}")
        )
    )
    frontier_spec = _provider_spec(
        provider=frontier_provider,
        batch=batch,
        max_remote=5,
        max_frontier=1,
    )

    first = runner.run_batch(frontier_spec, ["a"])["a"] if batch else runner.run(frontier_spec, "a")
    second = runner.run_batch(frontier_spec, ["b"])["b"] if batch else runner.run(frontier_spec, "b")

    assert first.status == FeatureOutcomeStatus.RELEASED
    assert first.tier == Tier.FRONTIER
    assert second.status == FeatureOutcomeStatus.DETERMINISTIC_FALLBACK
    assert "frontier_cap_exhausted" in second.limitations
    assert frontier_provider.call_count == 1
    assert _ceiling_counts(tmp_path / "ceilings.sqlite3") == {"remote": 1, "frontier": 1}
    assert any(
        d.tier == Tier.FRONTIER and d.outcome == RouteOutcome.FRONTIER_CALL and d.frontier_called
        for d in decisions
    )
