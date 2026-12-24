from __future__ import annotations

from pathlib import Path

import pytest

from src.core.edition_resolver import (
    _parse_ai,
    _parse_edition_config,
    _parse_gather_activation_config,
    _parse_m365,
    _parse_program,
    load_program,
)
from src.core.exceptions import ConfigError
from src.core.models import EditionType
from src.core.models_v2 import GatherActivationConfig, Program
from src.core.program_reality import _resolve_committed_gather_run_requirement


def test_parse_edition_config_reads_audience_scope_ids() -> None:
    config = _parse_edition_config(
        {
            "id": "full_hygiene", "program_id": "acme", "name": "Full Hygiene", "type": "full_hygiene",
            "altitude": "detailed", "cadence": "weekly", "audience_scope_ids": ["engineering_hygiene"],
        },
        Path("editions/acme.yaml"),
    )

    assert config.audience_scope_ids == ("engineering_hygiene",)


def test_parse_edition_config_defaults_audience_scope_ids_to_empty() -> None:
    config = _parse_edition_config(
        {"id": "full_hygiene", "program_id": "acme", "name": "Full Hygiene", "type": "full_hygiene", "altitude": "detailed", "cadence": "weekly"},
        Path("editions/acme.yaml"),
    )

    assert config.audience_scope_ids == ()


def test_digest_edition_type_names_replacement_for_config_and_cli() -> None:
    raw = {"id": "demo", "program_id": "demo", "name": "Demo", "type": "digest", "altitude": "detailed", "cadence": "weekly"}
    with pytest.raises(ConfigError, match="Edition type 'digest' was removed; use 'condensed' instead"):
        _parse_edition_config(raw, Path("editions/demo.yaml"))
    with pytest.raises(ValueError, match="Edition type 'digest' was removed; use 'condensed' instead"):
        EditionType.from_string("digest")


def test_parse_ai_reads_requests_per_minute() -> None:
    ai = _parse_ai(
        {
            "enabled": True,
            "budget_usd_per_run": 0.5,
            "blurb_deployment": "primary-blurb",
            "requests_per_minute": 12,
        }
    )

    assert ai is not None
    assert ai.requests_per_minute == 12


def test_parse_ai_preserves_separate_feature_ceiling_and_defaults_to_run() -> None:
    explicit = _parse_ai(
        {"enabled": True, "budget_usd_per_run": 0.5, "budget_usd_per_feature": 0.25}
    )
    inherited = _parse_ai({"enabled": True, "budget_usd_per_run": 0.5})

    assert explicit is not None
    assert inherited is not None
    assert explicit.effective_budget_usd_per_feature == 0.25
    assert inherited.effective_budget_usd_per_feature == 0.5


def test_parse_gather_activation_config_requires_explicit_enforce() -> None:
    shadow = _parse_gather_activation_config({}, Path("programs/acme/program.yaml"))
    enforce = _parse_gather_activation_config(
        {
            "run_manifest_mode": "enforce",
            "committed_scope_source": "gather_run",
            "full_discovery_cadence_hours": 24,
            "freshness_warn_hours": 30,
            "freshness_block_hours": 48,
        },
        Path("programs/acme/program.yaml"),
    )

    assert shadow.requires_committed_gather_run is False
    assert enforce.requires_committed_gather_run is True


def test_parse_program_preserves_legacy_nested_knowledge_scopes() -> None:
    program = _parse_program(
        {"id": "acme", "name": "Acme", "program": {"knowledge_scopes": [" org ", "domain:shared"]}},
        Path("programs/acme/program.yaml"),
    )

    assert program.knowledge_scopes == ("org", "domain:shared")


def test_committed_gather_run_reader_activation_uses_loaded_config() -> None:
    program = Program(
        schema_version="3.0",
        id="acme",
        name="Acme",
        gather=GatherActivationConfig(run_manifest_mode="enforce"),
    )
    assert _resolve_committed_gather_run_requirement(
        program, override=None
    ) is True
    assert _resolve_committed_gather_run_requirement(
        program, override=False
    ) is False


@pytest.mark.skipif(
    not (Path(__file__).resolve().parents[2] / "programs" / "samplefleet" / "program.yaml").exists(),
    reason="programs/samplefleet/ is real, gitignored program data -- not present on a fresh clone/CI",
)
def test_samplefleet_declares_the_d24_timing_policy() -> None:
    programs_root = Path(__file__).resolve().parents[2] / "programs"
    program = load_program("samplefleet", programs_root=programs_root)

    assert program is not None
    # D-24/§4.17 migration steps 6+8: SampleFleet started at 'shadow' and flips to
    # 'enforce' only after the operator bootstraps a legacy-cutoff manifest
    # and the DRI confirms activation. Both
    # states are legitimate depending on where this operator's live program
    # currently sits in that migration.
    assert program.gather.run_manifest_mode in ("shadow", "enforce")
    assert program.gather.full_discovery_cadence_hours == 24
    assert program.gather.freshness_warn_hours == 30
    assert program.gather.freshness_block_hours == 48


@pytest.mark.parametrize(
    "config",
    (
        {"run_manifest_mode": "enabled"},
        {"committed_scope_source": "legacy"},
        {"full_discovery_cadence_hours": 0},
        {"freshness_warn_hours": 49, "freshness_block_hours": 48},
    ),
)
def test_parse_gather_activation_config_rejects_invalid_values(config: dict[str, object]) -> None:
    with pytest.raises(ConfigError):
        _parse_gather_activation_config(config, Path("programs/acme/program.yaml"))


def test_parse_m365_reads_workiq_enrich_schedule() -> None:
    m365 = _parse_m365(
        {
            "enabled": True,
            "prefer_agency": True,
            "workiq_enrich_schedule": "pre_report",
            "workiq": {
                "newsletter_search": "find rollout updates",
            },
        }
    )

    assert m365 is not None
    assert m365.workiq_enrich_schedule == "pre_report"


def test_parse_m365_reads_typed_workiq_retrieval_without_polluting_queries() -> None:
    m365 = _parse_m365(
        {
            "enabled": True,
            "workiq": {"newsletter_search": "find rollout updates"},
            "retrieval": {
                "discovery_mode": "structured_json",
                "discovery_union_runs": 3,
                "discovery_lookback_days": 21,
                "per_thread_extraction": True,
                "per_thread_top_k": 4,
                "per_thread_one_hop": False,
                "max_calls_per_cycle": 20,
                "max_wall_clock_seconds": 900,
            },
        }
    )

    assert m365 is not None and m365.retrieval is not None
    assert m365.retrieval.discovery_mode == "structured_json"
    assert m365.retrieval.discovery_union_runs == 3
    assert m365.retrieval.discovery_lookback_days == 21
    assert m365.retrieval.per_thread_extraction is True
    assert m365.retrieval.per_thread_top_k == 4
    assert m365.retrieval.max_calls_per_cycle == 20
    assert m365.retrieval.max_wall_clock_seconds == 900
    assert m365.workiq_queries == {"newsletter_search": "find rollout updates"}


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("discovery_mode", "magic"),
        ("discovery_union_runs", 0),
        ("discovery_lookback_days", True),
        ("per_thread_extraction", "yes"),
        ("per_thread_top_k", 0),
        ("max_calls_per_cycle", 201),
        ("max_wall_clock_seconds", 10),
    ),
)
def test_parse_m365_rejects_invalid_workiq_retrieval(field: str, value: object) -> None:
    with pytest.raises(ConfigError):
        _parse_m365({"enabled": True, "retrieval": {field: value}})
