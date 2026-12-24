"""WS-24 contract tests: model_registry behavior.

The registry is the runtime guard against silent model-version drift
(governance/threat-model.md T-7). The tests below pin:

- default_pin produces a 90-day deprecation-review window;
- a no-op match (deployment unchanged) returns ``matched=True`` and
  does not raise;
- a bumped deployment raises ``ModelBumpDetectedError`` when
  ``policy_block_on_bump=True`` and records a bump row;
- a bumped deployment is allowed (returns ``matched=False,
  blocked=False``) when ``policy_block_on_bump=False``;
- ``read_model_pin`` returns the most-recent pin (append-only history);
- the sidecar lives at the registered D-18 path and is
  portalocker-routed.
"""
from __future__ import annotations

import ast
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from src.core.model_registry import (
    DEFAULT_POLICY_BLOCK_ON_BUMP,
    ModelBumpDetectedError,
    ModelPin,
    assess_model_pin_lifecycle,
    default_pin,
    model_registry_path,
    read_model_pin,
    read_model_registry,
    record_model_deployment_used,
    register_model_pin,
)
from src.core.exceptions import StateError
from src.core.state_reader_registry import STATE_READER_REGISTRY


REPO_ROOT = Path(__file__).resolve().parents[2]
REGISTRY_PY = REPO_ROOT / "src" / "core" / "model_registry.py"


# ---------------------------------------------------------------------------
# Library tests
# ---------------------------------------------------------------------------


def test_default_pin_has_90d_deprecation_window() -> None:
    now = datetime(2026, 6, 9, 12, 0, 0, tzinfo=timezone.utc)
    pin = default_pin("claim_extractor", now=now)
    assert pin.feature_name == "claim_extractor"
    assert pin.pinned_at == now
    assert pin.deprecation_review_at == now + timedelta(days=90)
    assert pin.recert_at is None


def test_default_pin_default_blocks_on_bump() -> None:
    pin = default_pin("blurb_generator")
    assert pin.policy_block_on_bump is True
    # Module constant is also True (consistency check).
    assert DEFAULT_POLICY_BLOCK_ON_BUMP is True


def test_match_path_returns_matched_true_no_raise(tmp_path: Path) -> None:
    register_model_pin(default_pin("blurb_generator", deployment_id="gpt-4o", model_id="gpt-4o"), programs_root=tmp_path)
    result = record_model_deployment_used(
        "blurb_generator",
        deployment_id="gpt-4o",
        model_id="gpt-4o",
        programs_root=tmp_path,
    )
    assert result.matched is True
    assert result.blocked is False
    assert result.previous_deployment_id == "gpt-4o"
    assert result.current_deployment_id == "gpt-4o"


def test_bumped_deployment_raises_when_blocked(tmp_path: Path) -> None:
    register_model_pin(default_pin("blurb_generator", deployment_id="gpt-4o", model_id="gpt-4o"), programs_root=tmp_path)
    with pytest.raises(ModelBumpDetectedError):
        record_model_deployment_used(
            "blurb_generator",
            deployment_id="gpt-4o-2024-08-06",  # bump
            model_id="gpt-4o-2024-08-06",
            programs_root=tmp_path,
        )
    # The bump row is still recorded even though the raise happened —
    # audit trail is the priority.
    bumps = _read_bumps(tmp_path)
    assert len(bumps) == 1
    assert bumps[0]["matched"] is False
    assert bumps[0]["blocked"] is True


def test_bumped_deployment_allowed_when_policy_disabled(tmp_path: Path) -> None:
    register_model_pin(
        default_pin("blurb_generator", deployment_id="gpt-4o", model_id="gpt-4o"),
        programs_root=tmp_path,
    )
    result = record_model_deployment_used(
        "blurb_generator",
        deployment_id="gpt-4o-2024-08-06",
        model_id="gpt-4o-2024-08-06",
        programs_root=tmp_path,
        policy_block_on_bump=False,
    )
    assert result.matched is False
    assert result.blocked is False
    assert result.previous_deployment_id == "gpt-4o"
    assert result.current_deployment_id == "gpt-4o-2024-08-06"


def test_read_model_pin_returns_most_recent(tmp_path: Path) -> None:
    # Append two pins for the same feature; read returns the second.
    register_model_pin(
        default_pin("blurb_generator", deployment_id="gpt-4o", model_id="gpt-4o"),
        programs_root=tmp_path,
    )
    register_model_pin(
        default_pin("blurb_generator", deployment_id="gpt-4o-2024-08-06", model_id="gpt-4o-2024-08-06"),
        programs_root=tmp_path,
    )
    pin = read_model_pin("blurb_generator", programs_root=tmp_path)
    assert pin is not None
    assert pin.deployment_id == "gpt-4o-2024-08-06"


def test_read_model_pin_returns_none_when_absent(tmp_path: Path) -> None:
    assert read_model_pin("missing", programs_root=tmp_path) is None


def test_no_pin_means_first_call_writes_a_bump_row(tmp_path: Path) -> None:
    """A feature with no pin is treated as a bump (the operator
    must register a pin before serving traffic)."""
    with pytest.raises(ModelBumpDetectedError):
        record_model_deployment_used(
            "no_pin_feature",
            deployment_id="gpt-4o",
            model_id="gpt-4o",
            programs_root=tmp_path,
        )
    bumps = _read_bumps(tmp_path)
    assert len(bumps) == 1
    assert bumps[0]["previous_deployment_id"] == ""  # no pin yet


def test_register_model_pin_is_portalocker_routed(tmp_path: Path) -> None:
    """PB-37: the sidecar must be append-only via ``append_jsonl_line``
    (portalocker + fsync). Direct .open("a", ...) writes are forbidden."""
    text = REGISTRY_PY.read_text(encoding="utf-8")
    assert "append_jsonl_line" in text
    tree = ast.parse(text, filename=str(REGISTRY_PY))
    direct_appends: list[tuple[int, int]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == "open":
            for arg in node.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and "a" in arg.value:
                    direct_appends.append((node.lineno, node.col_offset))
    assert not direct_appends, (
        f"model_registry.py has direct .open('a',...) calls at {direct_appends} — "
        "must route through append_jsonl_line (PB-37)"
    )


def test_sidecar_lives_at_d18_path(tmp_path: Path) -> None:
    assert model_registry_path(tmp_path) == tmp_path / "_state" / "model_registry.jsonl"


def test_model_registry_state_registered() -> None:
    reg = STATE_READER_REGISTRY["model_registry"]
    assert reg.owner_module == "src.core.model_registry"
    for sym in ("read_model_registry", "read_model_pin", "register_model_pin", "record_model_deployment_used"):
        assert sym in reg.reader_symbols


def test_pin_and_bump_round_trip(tmp_path: Path) -> None:
    """Register a pin, then bump it; the sidecar should have one pin
    row + one bump row that are independently parseable."""
    register_model_pin(
        default_pin("claim_extractor", deployment_id="gpt-4o", model_id="gpt-4o"),
        programs_root=tmp_path,
    )
    with pytest.raises(ModelBumpDetectedError):
        record_model_deployment_used(
            "claim_extractor",
            deployment_id="gpt-4o-mini",
            model_id="gpt-4o-mini",
            programs_root=tmp_path,
        )
    raw = (tmp_path / "_state" / "model_registry.jsonl").read_text(encoding="utf-8").splitlines()
    kinds = [json.loads(line)["kind"] for line in raw if line.strip()]
    assert kinds == ["pin", "bump"]


def test_recert_at_is_optional(tmp_path: Path) -> None:
    now = datetime(2026, 6, 9, tzinfo=timezone.utc)
    pin = ModelPin(
        feature_name="x",
        model_id="m",
        deployment_id="d",
        pinned_at=now,
        deprecation_review_at=now + timedelta(days=30),
        recert_at=None,
    )
    register_model_pin(pin, programs_root=tmp_path)
    loaded = read_model_pin("x", programs_root=tmp_path)
    assert loaded is not None
    assert loaded.recert_at is None


@pytest.mark.parametrize(
    (
        "recert_age_days",
        "review_offset_days",
        "needs_recert",
        "past_review",
        "synthetic_harness_eligible",
    ),
    [
        (0, 30, False, False, True),
        (89, 30, False, False, True),
        (90, 30, True, False, False),
        (120, 30, True, False, False),
        (0, 0, False, True, False),
        (0, -1, False, True, False),
    ],
)
def test_model_pin_lifecycle_frozen_recert_matrix(
    recert_age_days: int,
    review_offset_days: int,
    needs_recert: bool,
    past_review: bool,
    synthetic_harness_eligible: bool,
) -> None:
    now = datetime(2026, 11, 18, tzinfo=timezone.utc)
    pin = ModelPin(
        feature_name="synthetic-outage-feature",
        model_id="frozen-model",
        deployment_id="frozen-deployment",
        pinned_at=now - timedelta(days=180),
        deprecation_review_at=now + timedelta(days=review_offset_days),
        recert_at=now - timedelta(days=recert_age_days),
    )

    lifecycle = assess_model_pin_lifecycle(pin, now=now)

    assert lifecycle.needs_recert is needs_recert
    assert lifecycle.past_review is past_review
    assert lifecycle.synthetic_harness_eligible is synthetic_harness_eligible
    assert lifecycle.owner_action == (
        "synthetic harness only; owner recertification and live qualification required"
        if synthetic_harness_eligible
        else "model-owner recertification and deprecation review required"
    )


def test_model_pin_lifecycle_refuses_missing_or_future_recert() -> None:
    now = datetime(2026, 11, 18, tzinfo=timezone.utc)
    base = default_pin("synthetic-outage-feature", now=now)

    missing = assess_model_pin_lifecycle(base, now=now)
    future = assess_model_pin_lifecycle(
        ModelPin(
            feature_name=base.feature_name,
            model_id=base.model_id,
            deployment_id=base.deployment_id,
            pinned_at=base.pinned_at,
            deprecation_review_at=base.deprecation_review_at,
            recert_at=now + timedelta(seconds=1),
        ),
        now=now,
    )

    assert missing.needs_recert is True and not missing.synthetic_harness_eligible
    assert future.needs_recert is True and not future.synthetic_harness_eligible


@pytest.mark.parametrize("window_days", [0, -1, True, 1.5, "90"])
def test_model_pin_lifecycle_rejects_invalid_recert_window(window_days: object) -> None:
    now = datetime(2026, 11, 18, tzinfo=timezone.utc)
    pin = default_pin("synthetic-outage-feature", now=now)

    with pytest.raises(StateError, match="positive integer"):
        assess_model_pin_lifecycle(pin, now=now, recert_window_days=window_days)  # type: ignore[arg-type]


def test_model_pin_lifecycle_rejects_naive_dates() -> None:
    now = datetime(2026, 11, 18)
    pin = ModelPin(
        feature_name="synthetic-outage-feature",
        model_id="frozen-model",
        deployment_id="frozen-deployment",
        pinned_at=now,
        deprecation_review_at=now + timedelta(days=1),
        recert_at=None,
    )

    with pytest.raises(StateError, match="timezone-aware"):
        assess_model_pin_lifecycle(pin, now=now.replace(tzinfo=timezone.utc))


@pytest.mark.parametrize("payload", ([], {"kind": "pin", "feature_name": "x"}))
def test_model_registry_refuses_malformed_pin_rows(tmp_path: Path, payload: object) -> None:
    path = model_registry_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    with pytest.raises(StateError):
        read_model_registry(tmp_path)


@pytest.mark.parametrize("recert_at", ("bad", "2026-11-18T00:00:00", None))
def test_old_and_invalid_recert_rows_load_with_plain_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, recert_at: str | None,
) -> None:
    path = model_registry_path(tmp_path)
    path.parent.mkdir(parents=True)
    payload = {
        "kind": "pin", "feature_name": "x", "model_id": "m", "deployment_id": "d",
        "pinned_at": "2026-11-18T00:00:00Z", "deprecation_review_at": "2026-12-18T00:00:00Z",
    }
    if recert_at is not None:
        payload["recert_at"] = recert_at
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    rows = read_model_registry(tmp_path)
    assert len(rows) == 1 and rows[0].recert_at is None
    if recert_at is None:
        assert not caplog.records
    else:
        assert [r.message for r in caplog.records] == ["model recertification is unknown; owner review required"]


def test_naive_recert_is_unknown_without_blocking_dispatch() -> None:
    from dataclasses import replace

    from src.core.model_registry import observe_model_recertification

    now = datetime(2026, 11, 18, tzinfo=timezone.utc)
    pin = replace(default_pin("x", now=now), recert_at=now.replace(tzinfo=None))
    lifecycle = observe_model_recertification(pin, now=now)
    assert lifecycle.recert_known is False
    assert lifecycle.needs_recert and not lifecycle.synthetic_harness_eligible


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _read_bumps(tmp_path: Path) -> list[dict[str, object]]:
    path = model_registry_path(tmp_path)
    if not path.exists():
        return []
    rows: list[dict[str, object]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        if payload.get("kind") == "bump":
            rows.append(payload)
    return rows
