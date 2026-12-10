from __future__ import annotations

from datetime import datetime, timezone
import importlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import yaml

from src.commands import config as config_command
from src.core import config_loader
from src.core.ado_proposal import load_ado_field_mapping_config
from src.core.communication_budget import CommunicationBudgetPolicy
from src.core.config_loader_v2 import _queries_from_knowledge
from src.core.context_snapshot_store import write_context_snapshot
from src.core.exceptions import ConfigError
from src.core.models import Confidence
from src.core.models_v2 import AttachmentConfig, KustoQuery
from src.core.models_v2 import ReviewPolicy
from src.core.template_contract_loader import load_template_contract
from src.core.uil_channel_flags import UIL_CHANNEL_ENV_FLAGS, uil_ado_enabled
from tests.unit.test_config_loader import _write_demo_v2_layout
from tests.unit.test_nudge_config import _make_edition, _make_mock_program, _make_templates_root


def test_gather_backend_is_not_an_operator_config_key() -> None:
    assert "gather.backend" not in config_command._CONFIG_KEY_SPECS


def test_uil_ado_is_not_an_orphan_environment_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VERTEX_UIL_ADO", "0")

    assert "ado" not in UIL_CHANNEL_ENV_FLAGS
    assert uil_ado_enabled() is True


def test_context_snapshot_accepts_programs_root_explicitly(tmp_path: Path) -> None:
    path = write_context_snapshot(
        program_id="demo",
        edition_id="demo_weekly",
        issue_number=1,
        milestones=[],
        risks=[],
        workstreams=[],
        decisions=[],
        confirmed_at=datetime.now(timezone.utc),
        plane1_change_count_since_prior=0,
        programs_root=tmp_path / "programs",
    )

    assert path == (
        tmp_path
        / "programs"
        / "demo"
        / "archive"
        / "demo_weekly"
        / "context_snapshots"
        / "issue_001.context.json"
    )


def test_ado_field_mapping_uses_program_ttl_when_map_omits_override(tmp_path: Path) -> None:
    program_dir = tmp_path / "programs" / "demo"
    program_dir.mkdir(parents=True)
    (program_dir / "ado_field_map.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "1.0",
                "mappings": [
                    {
                        "vertex_field": "risk_level",
                        "ado_field": "Custom.RiskLevel",
                        "direction": "vertex_to_ado",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    config = load_ado_field_mapping_config(
        "demo",
        programs_root=tmp_path / "programs",
        default_proposal_ttl_hours=36,
    )

    assert config.proposal_ttl_hours == 36


def test_kusto_knowledge_queries_preserve_renderer_fields() -> None:
    query = KustoQuery(
        id="synthetic",
        cluster="cluster",
        database="database",
        kql="Table | take 1",
        section="synthetic",
        render_as="table",
        confidence="high",
        chart_renderer_id="synthetic::renderer",
        chart_config={"series": "count"},
        attachment=AttachmentConfig(
            target="exec_summary",
            position="after",
            fallback="standalone",
        ),
    )
    knowledge = SimpleNamespace(golden_queries=(query,))

    rendered = _queries_from_knowledge(knowledge, program_id="demo")

    assert rendered[0]["chart_renderer_id"] == "synthetic::renderer"
    assert rendered[0]["chart_config"] == {"series": "count"}
    assert rendered[0]["attachment"] == {
        "target": "exec_summary",
        "position": "after",
        "fallback": "standalone",
    }


def test_template_contract_rejects_unknown_family(tmp_path: Path) -> None:
    path = tmp_path / "template_contract.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "schema_version": "1.0",
                "edition_family": {"default": "daily", "allowed": ["daily"]},
                "families": {
                    "daily": {"order": [], "mandatory": [], "optional": []},
                },
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="unsupported family"):
        load_template_contract(path)


def test_template_contract_rejects_family_outside_supported_set_before_allowed_check(tmp_path: Path) -> None:
    path = tmp_path / "template_contract.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "schema_version": "1.0",
                "edition_family": {"default": "detailed", "allowed": ["detailed"]},
                "families": {
                    "rogue": {"order": [], "mandatory": [], "optional": []},
                    "detailed": {"order": [], "mandatory": [], "optional": []},
                },
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="'rogue' is an unsupported family"):
        load_template_contract(path)


def test_config_loader_reports_invalid_communication_budget_as_config_error(tmp_path: Path) -> None:
    editions_root, programs_root = _write_demo_v2_layout(
        tmp_path,
        edition_extra="communication_budget:\n  max_asks: -1",
    )

    with pytest.raises(ConfigError, match="max_asks must be a non-negative integer"):
        config_loader.load_bundle_with_mode(
            "demo_weekly",
            reports_root=tmp_path / "reports",
            editions_root=editions_root,
            programs_root=programs_root,
        )


def test_config_loader_uses_shared_communication_budget_parser(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    editions_root, programs_root = _write_demo_v2_layout(
        tmp_path,
        edition_extra="communication_budget:\n  max_asks: 2\n  cooldown_days: 3",
    )
    parser = Mock(return_value=CommunicationBudgetPolicy(max_asks=9, cooldown_days=4))
    monkeypatch.setattr(config_loader, "communication_budget_policy_from_edition", parser, raising=False)

    bundle = config_loader.load_bundle_with_mode(
        "demo_weekly",
        reports_root=tmp_path / "reports",
        editions_root=editions_root,
        programs_root=programs_root,
    ).bundle

    assert bundle.config.communication_max_asks == 9
    assert bundle.config.communication_cooldown_days == 4
    parser.assert_called_once()


def test_verify_activation_defaults_to_tracked_synthetic_program(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from scripts import verify_activation

    captured: dict[str, object] = {}
    report = SimpleNamespace(
        failed=False,
        to_dict=lambda: {"program": captured["program"]},
    )
    monkeypatch.setattr("sys.argv", ["verify_activation.py", "--programs-root", str(tmp_path)])
    monkeypatch.setattr(
        verify_activation,
        "build_activation_report",
        lambda **kwargs: captured.update(kwargs) or report,
    )

    assert verify_activation.main() == 0
    assert captured["program"] == "samplealpha"


def test_nudge_full_hygiene_defaults_match_canonical_config() -> None:
    from src.core.nudge_config import load_nudge_config

    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as directory:
        root = Path(directory)
        programs_root = _make_edition(root, "demo")
        edition_path = programs_root / "demo" / "editions" / "demo_nudge.yaml"
        document = yaml.safe_load(edition_path.read_text(encoding="utf-8"))
        document["hygiene"].pop("comment_window_days", None)
        document["full_hygiene"].pop("comment_window_days", None)
        document["full_hygiene"].pop("risk_on_track_values", None)
        edition_path.write_text(yaml.safe_dump(document), encoding="utf-8")

        config = load_nudge_config(
            program_id="demo",
            program=_make_mock_program(),
            programs_root=programs_root,
            templates_root=_make_templates_root(root),
        )

        assert config.evaluation.comment_window_days == 7
        assert config.evaluation.risk_on_track_values == ("On Track", "on track")


def test_nudge_legacy_hygiene_keys_warn_without_being_silently_ignored() -> None:
    from src.core.nudge_config import load_nudge_config
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as directory:
        root = Path(directory)
        programs_root = _make_edition(root, "demo")
        edition_path = programs_root / "demo" / "editions" / "demo_nudge.yaml"
        document = yaml.safe_load(edition_path.read_text(encoding="utf-8"))
        document["hygiene"]["deadline_offset_days"] = 5
        edition_path.write_text(yaml.safe_dump(document), encoding="utf-8")

        with pytest.warns(DeprecationWarning, match="unsupported hygiene key"):
            load_nudge_config(
                program_id="demo",
                program=_make_mock_program(),
                programs_root=programs_root,
                templates_root=_make_templates_root(root),
            )


def test_kusto_empty_row_fallback_preserves_longstanding_disabled_default() -> None:
    query = KustoQuery(
        id="synthetic",
        cluster="cluster",
        database="database",
        kql="Table | take 1",
        section="synthetic",
        render_as="table",
        confidence=Confidence.HIGH,
    )

    assert query.fallback_on_empty_rows is False


@pytest.mark.parametrize(
    ("value", "expected"),
    (
        ("1", True),
        ("0", False),
        ("true", False),
        ("", False),
    ),
)
def test_vertex_charts_environment_flag_semantics_are_stable(
    monkeypatch: pytest.MonkeyPatch,
    value: str,
    expected: bool,
) -> None:
    from src.commands import chart_gather

    monkeypatch.setenv("VERTEX_CHARTS", value)
    module = importlib.reload(chart_gather)

    assert module._VERTEX_CHARTS_ENABLED is expected


def test_signal_auto_approval_floor_includes_exact_boundary() -> None:
    from src.core.models_v2 import Signal, SignalReviewDecision
    from src.core.signal_review import compute_auto_approval_policies

    signals = tuple(
        Signal(
            id=f"signal-{index}",
            timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
            source="ado/revision",
            program_id="demo",
            workstream_id="demo",
            entity_refs=(f"WI:{index}",),
            text="Synthetic",
            raw_ref=f"ado:{index}",
            confidence="high",
            review_policy=ReviewPolicy.AUTO_APPROVED,
        )
        for index in range(10)
    )
    reviews = {
        signal.id: SignalReviewDecision(
            signal_id=signal.id,
            decision="approved" if index < 2 else "deferred",
            reviewed_by="operator",
            reviewed_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
        )
        for index, signal in enumerate(signals)
    }

    recommendations = compute_auto_approval_policies(
        signals,
        reviews,
        floor_rate=0.2,
        min_sample=10,
    )

    assert recommendations
    assert all(policy == ReviewPolicy.PENDING for policy in recommendations.values())
