from __future__ import annotations

import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner
import yaml

from cli import app
from src.ai.ai_mode import AIMode, set_ai_mode
from src.ai.onboard_assistant import StyleSuggestions, StructureSuggestions, SuggestedDimension, SuggestedScorecard
from src.commands import onboard as onboard_module
from src.commands.onboard import OnboardResult, OnboardValidationResult, _build_default_onboard_assistant, _build_onboard_trace_context
from src.commands.onboard import _draft_from_existing_edition, _prompt_supported_archetype, _write_yaml
from src.commands.onboard import _run_onboard_validation, run_onboard_create, run_onboard_migrate_v3, run_onboard_update
from src.core.assumption_tracker import load_assumptions
from src.core.config_loader import load_bundle_with_mode
from src.core.exceptions import AuthError, ConfigError
from src.core.models_v2 import Workstream


runner = CliRunner()


@pytest.fixture(autouse=True)
def _declared_creation_workspace(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(onboard_module, "PROGRAMS_ROOT", tmp_path / "programs", raising=False)
    monkeypatch.setattr("cli._maybe_register_tier_decision_sink", lambda *_args, **_kwargs: None)
    monkeypatch.setattr("cli._maybe_run_scheduled_db_maintenance", lambda *_args, **_kwargs: None)
    monkeypatch.setattr("cli._maybe_run_session_catchup", lambda *_args, **_kwargs: None)


def test_new_onboard_paths_use_canonical_workspace_not_installation(monkeypatch, tmp_path: Path) -> None:
    canonical = tmp_path / "private" / "programs"
    monkeypatch.setattr(onboard_module, "PROGRAMS_ROOT", canonical)
    paths = onboard_module._resolve_onboard_paths(
        edition_name="synthetic_weekly", program_id="synthetic", reports_root=canonical.parent / "reports",
    )
    assert paths.programs_root == canonical
    with pytest.raises(ConfigError, match="workspace"):
        onboard_module._resolve_onboard_paths(
            edition_name="synthetic_weekly", program_id="synthetic", reports_root=tmp_path / "other" / "reports",
        )
    assert not canonical.exists()


@pytest.mark.parametrize("program_id", ["..", "../escape", r"..\escape", "C:\\escape"])
def test_new_onboard_path_escape_refused(monkeypatch, tmp_path: Path, program_id: str) -> None:
    with pytest.raises(ConfigError, match="identifier|workspace"):
        onboard_module._resolve_onboard_paths(
            edition_name="synthetic_weekly", program_id=program_id, reports_root=tmp_path / "reports",
        )
    assert not list(tmp_path.iterdir())


def test_new_onboard_create_rejects_missing_context_before_evidence(monkeypatch, tmp_path: Path) -> None:
    from src.core.workspace_paths import REPO_ROOT

    monkeypatch.setattr(onboard_module, "PROGRAMS_ROOT", REPO_ROOT / "programs")
    def forbidden(*_args, **_kwargs):
        raise AssertionError("Creation admission must precede evidence or providers.")
    for name in ("find_edition_yaml", "_collect_onboard_draft", "_resolve_onboard_assistant", "shared_registry_is_active"):
        monkeypatch.setattr(onboard_module, name, forbidden)
    with pytest.raises(ConfigError, match="workspace"):
        run_onboard_create("synthetic_weekly")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("exit_code", [0, 2, 3])
def test_new_onboard_validation_forwards_one_workspace(monkeypatch, tmp_path: Path, exit_code: int) -> None:
    import inspect
    from types import SimpleNamespace
    from unittest.mock import Mock

    from src.commands.report import generate_report_draft

    signature = inspect.signature(generate_report_draft)
    html = tmp_path / "synthetic.html"
    markdown = tmp_path / "synthetic.md"
    manifest = tmp_path / "synthetic.manifest.json"
    generate = Mock(return_value=SimpleNamespace(
        issue_number=1, exit_code=exit_code, html_path=html, md_path=markdown, manifest_path=manifest,
    ))
    monkeypatch.setattr("src.commands.report.generate_report_draft", generate)
    validation = _run_onboard_validation("synthetic_weekly", reports_root=tmp_path / "reports")
    arguments = signature.bind(**generate.call_args.kwargs)
    arguments.apply_defaults()
    assert arguments.arguments["dry_run"] is True
    assert arguments.arguments["offline"] is False
    assert arguments.arguments["open_browser"] is True
    assert arguments.arguments["reports_root"] == tmp_path / "reports"
    assert arguments.arguments["programs_root"] == tmp_path / "programs"
    assert arguments.arguments["archive_root"] == tmp_path / "archive"
    assert validation == OnboardValidationResult(
        issue_number=1, exit_code=exit_code, html_path=html, md_path=markdown, manifest_path=manifest,
    )


def test_new_onboard_unsupported_report_mapping_stops_before_evidence(monkeypatch, tmp_path: Path) -> None:
    from unittest.mock import Mock

    monkeypatch.setattr(onboard_module, "PROGRAMS_ROOT", tmp_path / "private" / "custom-programs")
    finder = Mock(side_effect=AssertionError("Unsupported layout must not read program state."))
    monkeypatch.setattr(onboard_module, "find_edition_yaml", finder)
    with pytest.raises(ConfigError, match="Conflicting report workspace roots"):
        run_onboard_create("synthetic_weekly")
    finder.assert_not_called()
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("linked", ["program", "reports", "archive"])
def test_new_onboard_rejects_escaping_linked_storage(monkeypatch, tmp_path: Path, linked: str) -> None:
    import subprocess
    import sys

    programs = tmp_path / "private" / "programs"
    programs.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    link = programs / "synthetic" if linked == "program" else programs.parent / linked
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)], check=True, capture_output=True)
    else:
        link.symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(onboard_module, "PROGRAMS_ROOT", programs)
    before = list(tmp_path.rglob("*"))
    with pytest.raises(ConfigError, match="escapes"):
        onboard_module._resolve_onboard_paths(
            edition_name="synthetic_weekly", program_id="synthetic", reports_root=programs.parent / "reports",
        )
    assert list(tmp_path.rglob("*")) == before


class _FakeOnboardAssistant:
    def suggest_area_paths(self, *, program_name: str, organization: str, project: str, api_timeout_seconds: int) -> tuple[str, ...]:
        assert program_name == "Storage Demo"
        assert organization == "your-org"
        assert project == "One"
        assert api_timeout_seconds == 30
        return (r"Contoso\Platform\AI",)

    def suggest_scorecards(
        self,
        *,
        program_name: str,
        objective: str,
        edition_type: str,
        organization: str,
        project: str,
        area_paths: tuple[str, ...],
        work_item_types: tuple[str, ...],
        excluded_states: tuple[str, ...],
        date_window_days: int,
        api_timeout_seconds: int,
    ) -> StructureSuggestions:
        assert program_name == "Storage Demo"
        assert objective == "Provide a concise weekly readiness view."
        assert edition_type == "detailed"
        assert organization == "your-org"
        assert project == "One"
        assert area_paths == (r"Contoso\Platform\AI",)
        assert work_item_types == ("Feature", "Risk", "Scenario", "Key Result")
        assert excluded_states == ("Removed", "Cut")
        assert date_window_days == 14
        assert api_timeout_seconds == 30
        return StructureSuggestions(
            scorecards=(
                SuggestedScorecard(
                    name="Delivery Scorecard",
                    dimensions=(
                        SuggestedDimension(
                            name="Deployment Velocity",
                            description="Release health.",
                            ado_filter="area_path contains 'AI' AND type eq 'Feature'",
                        ),
                        SuggestedDimension(
                            name="Reliability",
                            description="Operational safety.",
                            ado_filter="tag contains 'Safety'",
                        ),
                    ),
                ),
            ),
            prompt_version="onboard_structure_assistant.v1",
        )

    def analyze_style_sample(self, sample_paragraph: str) -> StyleSuggestions:
        assert "EXAMPLETEAM" in sample_paragraph
        return StyleSuggestions(
            voice="Confident but honest.",
            structure="Wins first, then risks.",
            risk_framing_improving="Quantify the before and after.",
            risk_framing_stuck="State blocker, action, and ETA.",
            risk_framing_escalation="Name the ask, owner, and deadline.",
            risk_framing_new_risk="Introduce context before severity.",
            preferred_patterns=(
                "Metric moved from {before} -> {after}.",
                "Blocked on {team}; mitigation: {action} by {date}",
            ),
            prompt_version="onboard_style_assistant.v1",
        )


def _stub_onboard_validation(
    monkeypatch,
    tmp_path: Path,
    issue_number: int = 1,
    exit_code: int = 0,
) -> None:
    def _fake_validation(edition_name: str, reports_root: Path, *, programs_root: Path | None = None) -> OnboardValidationResult:
        del reports_root
        output_dir = tmp_path / "output" / edition_name
        return OnboardValidationResult(
            issue_number=issue_number,
            exit_code=exit_code,
            html_path=output_dir / f"issue_{issue_number:03d}.html",
            md_path=output_dir / f"issue_{issue_number:03d}.md",
            manifest_path=output_dir / f"issue_{issue_number:03d}.manifest.json",
        )

    monkeypatch.setattr("src.commands.onboard._run_onboard_validation", _fake_validation)


def _prepare_v2_roots(tmp_path: Path) -> tuple[Path, Path, Path]:
    reports_root = tmp_path / "reports"
    # The bootstrap wizard collects program_id "storage_demo" (the 2nd CLI input), so
    # onboard writes editions under programs/storage_demo/editions/.
    editions_root = tmp_path / "programs" / "storage_demo" / "editions"
    programs_root = tmp_path / "programs"
    reports_root.mkdir(parents=True, exist_ok=True)
    return reports_root, editions_root, programs_root


def _load_v2_bundle(tmp_path: Path, edition_name: str):
    reports_root = tmp_path / "reports"
    editions_root = tmp_path / "programs" / "storage_demo" / "editions"
    programs_root = tmp_path / "programs"
    return load_bundle_with_mode(
        edition_name,
        reports_root=reports_root,
        editions_root=editions_root,
        programs_root=programs_root,
    )


def _read_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _expected_charter_scaffold() -> dict:
    return {
        "scope_statement": None,
        "success_criteria": [],
        "assumptions": [],
        "constraints": [],
        "stakeholder_register": [],
    }


def _expected_raci_scaffold() -> dict:
    return {
        "responsible": [],
        "accountable": None,
        "consulted": [],
        "informed": [],
    }


def _rich_cli_inputs() -> list[str]:
    return [
        "Storage Demo",
        "storage_demo",
        "Provide a concise weekly readiness view.",
        "Helps leadership spot delivery gaps early.",
        "Ramp readiness gating",
        "1",
        "EXAMPLETEAM commitments",
        "Acme Ramp",
        "Ramp cannot proceed until gaps close.",
        "Storage Demo Weekly",
        "weekly",
        "Alice Writer",
        "alice@example.com",
        "monday",
        "09:00",
        "America/Los_Angeles",
        "c",
        "",
        "",
        r"Contoso\Platform\Demo",
        "",
        "",
        "",
        "",
        "c",
        "A",
        "1",
        "Delivery Scorecard",
        "2",
        "Delivery",
        "Release health",
        "area_path contains 'Demo' AND type eq 'Feature'",
        "Reliability",
        "Operational safety",
        "tag contains 'Safety'",
        "c",
        "1",
        "Platform",
        "platform, core",
        r"Contoso\Platform\Demo",
        "owner@example.com",
        "backup@example.com",
        "Platform execution lane.",
        "Core execution lane for the program.",
        "Carried risk since the prior issue.",
        "high",
        "Awaiting EXAMPLETEAM dependency closure.",
        "1",
        "Lead PM",
        "exec_summary, scorecard",
        "1",
        "Jordan Lee",
        "Director",
        "ramp timeline, commitment risk",
        "Decision-oriented.",
        "verbosity",
        "1",
        "Jordan Rivera",
        "Platform, OS",
        "Needs editing for exec audience",
        "America/Los_Angeles",
        "Sebastian Rios",
        "c",
        "1",
        "SLA",
        "Service Level Agreement",
        "avoid blame, no surprises",
        "Confident but honest.",
        "Wins first, then risks.",
        "Quantify the before and after.",
        "State blocker, action, and ETA.",
        "Name the ask, owner, and deadline.",
        "Introduce context before severity.",
        "1",
        "Blocked on {team}; mitigation: {action} by {date}",
        "concern",
        "2",
        "EXAMPLETEAM Gaps",
        "",
        "Deployment Velocity",
        "strong",
        "c",
        "y",
        "",
    ]


def _base_cli_inputs(*, archetype_choice: str) -> list[str]:
    return [
        "Storage Demo",
        "storage_demo",
        "Provide a concise weekly readiness view.",
        "Helps leadership spot delivery gaps early.",
        "",
        "0",
        "Storage Demo Weekly",
        "weekly",
        "Alice Writer",
        "alice@example.com",
        "monday",
        "09:00",
        "America/Los_Angeles",
        "c",
        "",
        "",
        r"Contoso\Platform\Demo",
        "",
        "",
        "",
        "",
        "c",
        archetype_choice,
        "1",
        "Delivery Scorecard",
        "2",
        "Delivery",
        "Release health",
        "area_path contains 'Demo' AND type eq 'Feature'",
        "Reliability",
        "Operational safety",
        "tag contains 'Safety'",
        "c",
        "1",
        "Platform",
        "platform, core",
        r"Contoso\Platform\Demo",
        "owner@example.com",
        "backup@example.com",
        "Platform execution lane.",
        "",
        "",
        "",
        "",
        "1",
        "Lead PM",
        "exec_summary, scorecard",
        "0",
        "0",
        "c",
        "1",
        "SLA",
        "Service Level Agreement",
        "avoid blame, no surprises",
        "",
        "",
        "",
        "",
        "",
        "",
        "0",
        "",
        "0",
        "c",
        "y",
        "",
    ]


def _seed_existing_v2_edition(
    tmp_path: Path,
    *,
    edition_name: str,
    program_id: str,
    edition_type: str,
) -> tuple[Path, Path, Path]:
    reports_root, _editions_root, programs_root = _prepare_v2_roots(tmp_path)
    program_dir = programs_root / program_id
    knowledge_dir = program_dir / "knowledge"
    knowledge_dir.mkdir(parents=True, exist_ok=True)

    # Editions live under their program's editions/ directory (programs/<id>/editions/),
    # matching the edition's program_id field so the resolver and onboard can find them.
    editions_root = program_dir / "editions"
    (editions_root / f"{edition_name}.yaml").parent.mkdir(parents=True, exist_ok=True)
    (editions_root / f"{edition_name}.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "2.0",
                "id": edition_name,
                "program_id": program_id,
                "name": "Existing Weekly | Issue {issue_number} | {date}",
                "type": edition_type,
                "altitude": "escalation" if edition_type == "narrative" else "helicopter",
                "cadence": "weekly",
                "send_day": "monday",
                "send_time_local": "08:30",
                "timezone": "America/Los_Angeles",
                "brand_name": "Existing Brand",
            },
            sort_keys=False,
            allow_unicode=False,
        ),
        encoding="utf-8",
    )
    (program_dir / "program.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "2.0",
                "id": program_id,
                "name": "Existing Program",
                "objective": "Old objective.",
                "mission": "Existing mission.",
                "current_phase": "Ramp stabilization",
                "pillars": ["Existing Scorecard"],
                "glossary": {"SKU": "Stock Keeping Unit"},
                "people": [
                    {
                        "email": "author@example.com",
                        "display_name": "Existing Author",
                        "role": "PM",
                        "workstreams": ["Platform"],
                    },
                    {
                        "email": "owner@example.com",
                        "display_name": "Owner Name",
                        "role": "Lead",
                        "workstreams": ["Platform"],
                    },
                ],
                "leadership_readers": [
                    {
                        "name": "Executive Reader",
                        "role": "PM Lead",
                        "cares_about": ["accuracy"],
                        "prefers": "Lead with wins + deltas.",
                        "pet_peeves": ["verbosity"],
                    }
                ],
                "recurring_themes": ["Existing Scorecard"],
                "writing_style": {
                    "voice": "Confident but honest.",
                    "structure": "Wins first, then risks.",
                    "risk_framing": {"stuck": "Preserve this stuck pattern."},
                    "preferred_patterns": ["Preserve this pattern"],
                },
                "tone_calibration": {
                    "overall": "concern",
                    "per_theme_override": {"Existing Scorecard": "strong"},
                },
                "key_dependencies": [
                    {
                        "from_item": "EXAMPLETEAM commitments",
                        "to_item": "Ramp",
                        "impact": "Ramp waits for EXAMPLETEAM closure",
                    }
                ],
                "author_defaults": {
                    "display_name": "Existing Author",
                    "email": "author@example.com",
                },
                "distribution_defaults": {
                    "to": ["team@example.com"],
                    "cc": ["lead@example.com"],
                    "channels": ["email"],
                },
                "ado": {
                    "organization": "your-org",
                    "project": "One",
                    "area_paths": [r"Contoso\Platform\Existing"],
                    "work_item_types": ["Feature", "Risk"],
                    "excluded_states": ["Removed"],
                    "date_window_days": 21,
                    "api_timeout_seconds": 45,
                },
                "ai": {
                    "enabled": True,
                    "budget_usd_per_run": 0.75,
                    "blurb_deployment": "existing-blurb",
                    "exec_summary_deployment": "existing-exec",
                    "temperature": 0.4,
                },
                "kusto": {
                    "enabled": True,
                },
                "m365": {
                    "enabled": True,
                    "prefer_agency": False,
                },
                "logging": {
                    "level": "DEBUG",
                    "json": True,
                },
            },
            sort_keys=False,
            allow_unicode=False,
        ),
        encoding="utf-8",
    )
    (program_dir / "workstreams.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "2.0",
                "workstreams": [
                    {
                        "id": "platform",
                        "name": "Platform",
                        "aliases": ["platform"],
                        "area_paths": [r"Contoso\Platform\Existing"],
                        "dri_email": "owner@example.com",
                        "alternate_owner": "backup@example.com",
                        "description": "Existing workstream.",
                        "why_it_matters": "Existing why-it-matters.",
                        "history_summary": "Existing history summary.",
                        "leadership_sensitivity": "critical",
                        "current_blocker": "Awaiting platform sign-off.",
                        "extra_workstream_field": "keep-workstream",
                    }
                ],
                "workstream_owners": [
                    {
                        "name": "Jordan Rivera",
                        "areas": ["Platform"],
                        "style_note": "Preserve this style note",
                        "timezone": "America/Los_Angeles",
                        "alternate": "Sebastian Rios",
                    }
                ],
            },
            sort_keys=False,
            allow_unicode=False,
        ),
        encoding="utf-8",
    )
    (program_dir / "scorecards.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "2.0",
                "scorecards": [
                    {
                        "name": "Existing Scorecard",
                        "extra_field": "preserve-me",
                        "dimensions": [
                            {
                                "name": "Existing Dimension",
                                "description": "Existing description",
                                "ado_filter": "area_path contains 'Existing'",
                                "workstream_id": "platform",
                                "extra_dimension_field": "keep-me",
                            }
                        ],
                    }
                ],
            },
            sort_keys=False,
            allow_unicode=False,
        ),
        encoding="utf-8",
    )
    (program_dir / "editorial_rules.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "1.0",
                "stale_warn_days": 21,
                "stale_block_days": 42,
                "banned_phrases": [
                    "due to",
                    "caused by",
                    "led to",
                    "resulted in",
                    "because of",
                    "delve",
                    "tapestry",
                    "furthermore",
                    "crucial",
                    "testament",
                    "in conclusion",
                    "leverage",
                    "existing extra",
                ],
                "banned_openings": ["Avoid this opening"],
                "verbosity": {
                    "workstream_blurb_max_sentences": 4,
                    "workstream_blurb_max_words": 75,
                    "exec_bullet_max_words": 30,
                    "exec_max_bullets": 4,
                    "scorecard_summary_max_sentences": 4,
                },
            },
            sort_keys=False,
            allow_unicode=False,
        ),
        encoding="utf-8",
    )
    (program_dir / "review.yaml").write_text(
        yaml.safe_dump(
            {
                "reviewers": [{"name": "Lead PM", "sections": ["exec_summary"]}],
                "required": True,
            },
            sort_keys=False,
            allow_unicode=False,
        ),
        encoding="utf-8",
    )
    (knowledge_dir / "people_directory.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "1.0",
                "sensitivity": "internal",
                "people": [
                    {
                        "alias": "author",
                        "email": "author@example.com",
                        "display_name": "Existing Author",
                        "team_ids": ["platform"],
                    },
                    {
                        "alias": "owner",
                        "email": "owner@example.com",
                        "display_name": "Owner Name",
                        "title": "Lead",
                        "team_ids": ["platform"],
                    },
                ],
            },
            sort_keys=False,
            allow_unicode=False,
        ),
        encoding="utf-8",
    )
    (knowledge_dir / "teams.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "1.0",
                "teams": [
                    {
                        "id": "platform",
                        "name": "Platform",
                        "area_paths": [r"Contoso\Platform\Existing"],
                        "programs": [program_id],
                    }
                ],
            },
            sort_keys=False,
            allow_unicode=False,
        ),
        encoding="utf-8",
    )
    (knowledge_dir / "products.yaml").write_text(
        yaml.safe_dump({"schema_version": "1.0", "products": []}, sort_keys=False, allow_unicode=False),
        encoding="utf-8",
    )
    (knowledge_dir / "golden_queries.yaml").write_text(
        yaml.safe_dump({"schema_version": "1.0", "queries": []}, sort_keys=False, allow_unicode=False),
        encoding="utf-8",
    )
    return reports_root, editions_root, programs_root


def test_onboard_cli_bootstraps_new_edition(monkeypatch, tmp_path: Path) -> None:
    reports_root, editions_root, programs_root = _prepare_v2_roots(tmp_path)
    monkeypatch.setattr("src.commands.onboard.REPORTS_ROOT", reports_root)
    _stub_onboard_validation(monkeypatch, tmp_path)

    result = runner.invoke(
        app,
        ["onboard", "--edition", "demo_newsletter"],
        input="\n".join(_rich_cli_inputs()),
    )

    assert result.exit_code == 0, result.stdout
    assert "Onboarding complete for demo_newsletter." in result.stdout
    assert "Validation dry-run issue 1 passed (exit code 0)." in result.stdout

    edition_path = editions_root / "demo_newsletter.yaml"
    program_dir = programs_root / "storage_demo"
    readme_path = program_dir / "README-demo_newsletter.md"
    assert edition_path.exists()
    assert (program_dir / "program.yaml").exists()
    assert (program_dir / "workstreams.yaml").exists()
    assert (program_dir / "scorecards.yaml").exists()
    assert readme_path.exists()

    load_result = load_bundle_with_mode(
        "demo_newsletter",
        reports_root=reports_root,
        editions_root=editions_root,
        programs_root=programs_root,
    )
    assert load_result.mode == "v2"
    bundle = load_result.bundle

    edition_doc = _read_yaml(edition_path)
    program_doc = _read_yaml(program_dir / "program.yaml")
    workstreams_doc = _read_yaml(program_dir / "workstreams.yaml")
    scorecards_doc = _read_yaml(program_dir / "scorecards.yaml")
    milestones_doc = _read_yaml(program_dir / "milestones.yaml")
    risk_doc = _read_yaml(program_dir / "risk_register.yaml")
    escalation_doc = _read_yaml(program_dir / "escalation_rules.yaml")
    decisions_doc = _read_yaml(program_dir / "decisions.yaml")
    people_directory_doc = _read_yaml(program_dir / "knowledge" / "people_directory.yaml")
    readme_text = readme_path.read_text(encoding="utf-8")

    assert edition_doc["program_id"] == "storage_demo"
    assert edition_doc["type"] == "detailed"
    assert edition_doc["altitude"] == "helicopter"
    assert program_doc["charter"] == _expected_charter_scaffold()
    assert program_doc["communication_plan"] == [
        {
            "edition": "demo_newsletter",
            "audience": "Storage Demo",
            "channel": "email",
            "cadence": "weekly",
            "owner": "alice",
        }
    ]
    assert workstreams_doc["workstreams"][0]["id"] == "platform"
    assert workstreams_doc["workstreams"][0]["raci"] == _expected_raci_scaffold()
    assert scorecards_doc["scorecards"][0]["dimensions"][0]["workstream_id"] == "platform"
    assert milestones_doc == {"schema_version": "1.0", "milestones": []}
    assert risk_doc == {"schema_version": "1.0", "risks": []}
    assert escalation_doc["schema_version"] == "1.0"
    assert decisions_doc == {"schema_version": "1.0", "decisions": []}
    assert tuple(rule["name"] for rule in escalation_doc["rules"]) == (
        "consecutive_high",
        "milestone_at_risk",
        "unresolved_ask",
    )
    assert people_directory_doc["people"][0]["alias"] == "alice"
    assert "editions/demo_newsletter.yaml" in readme_text
    assert "vertex draft --edition demo_newsletter --dry-run" in readme_text

    assert bundle.config.edition.name == "demo_newsletter"
    assert bundle.config.edition.type == "detailed"
    assert bundle.config.edition.cadence == "weekly"
    assert bundle.config.ado.area_paths == (r"Contoso\Platform\Demo",)
    assert bundle.config.scorecards[0].dimensions[0].ado_filter == "area_path contains 'Demo' AND type eq 'Feature'"
    assert bundle.program_context is not None
    assert bundle.program_context.program_name == "Storage Demo"
    assert bundle.program_context.current_phase == "Ramp readiness gating"
    assert bundle.program_context.key_dependency_chain[0].source == "EXAMPLETEAM commitments"
    assert bundle.program_context.workstreams[0].alternate_owner == "backup@example.com"
    assert bundle.program_context.workstreams[0].why_it_matters == "Core execution lane for the program."
    assert bundle.program_context.workstreams[0].history_summary == "Carried risk since the prior issue."
    assert bundle.program_context.workstreams[0].leadership_sensitivity == "high"
    assert bundle.program_context.workstreams[0].current_blocker == "Awaiting EXAMPLETEAM dependency closure."
    assert bundle.program_context.glossary["SLA"] == "Service Level Agreement"
    assert bundle.program_context.leadership_readers[0].name == "Jordan Lee"
    assert bundle.program_context.leadership_readers[0].cares_about == ("ramp timeline", "commitment risk")
    assert bundle.program_context.workstream_owners[0].name == "Jordan Rivera"
    assert bundle.program_context.workstream_owners[0].areas == ("Platform", "OS")
    assert bundle.program_context.writing_style is not None
    assert bundle.program_context.writing_style.voice == "Confident but honest."
    assert bundle.program_context.writing_style.risk_framing["stuck"] == "State blocker, action, and ETA."
    assert bundle.program_context.writing_style.preferred_patterns == ("Blocked on {team}; mitigation: {action} by {date}",)
    assert bundle.program_context.recurring_themes == ("EXAMPLETEAM Gaps", "Deployment Velocity")
    assert bundle.program_context.tone_calibration is not None
    assert bundle.program_context.tone_calibration.overall == "concern"
    assert bundle.program_context.tone_calibration.per_theme_override["Deployment Velocity"] == "strong"
    assert "avoid blame" in bundle.editorial_rules.banned_phrases
    assert bundle.review.required is True
    assert bundle.review.reviewers[0].name == "Lead PM"


def test_synthetic_onboard_context_solicitation_and_stale_reply(monkeypatch, tmp_path: Path) -> None:
    from email.message import EmailMessage
    import json

    from src.commands import doctor
    from src.core.context_gap_store import load_context_gaps
    from src.core.ncfl_proposal_store import load_proposals

    reports_root, editions_root, programs_root = _prepare_v2_roots(tmp_path)
    monkeypatch.setattr(onboard_module, "REPORTS_ROOT", reports_root)
    monkeypatch.setenv("VERTEX_DB_PATH", str(tmp_path / "db"))
    _stub_onboard_validation(monkeypatch, tmp_path)
    for name, path in {
        "PROGRAMS_ROOT": programs_root, "EDITIONS_ROOT": editions_root,
        "REPORTS_ROOT": reports_root, "ARCHIVE_ROOT": tmp_path / "archive",
        "REPO_ROOT": tmp_path,
    }.items():
        monkeypatch.setattr(doctor, name, path)

    created = runner.invoke(
        app, ["onboard", "--edition", "synthetic_weekly"], input="\n".join(_rich_cli_inputs()),
    )
    assert created.exit_code == 0, created.output + repr(created.exception)
    program = programs_root / "storage_demo"
    workstreams = (program / "workstreams.yaml").read_bytes()
    registry = program / "workstream_registry.yaml"
    assert not registry.exists()
    doctor_args = ["--no-catchup", "doctor", "--context", "--edition", "synthetic_weekly", "--format", "json"]
    initial = runner.invoke(app, doctor_args)
    initial_payload = json.loads(initial.output)
    assert initial.exit_code == (
        3 if initial_payload["failures"] else 2 if initial_payload["warnings"] else 0
    )
    coverage, = [check for check in initial_payload["checks"] if check["label"] == "Registry coverage"]
    assert coverage["status"] == "info" and "not evaluated" in coverage["detail"]
    assert not registry.exists()
    assert not any(
        gap.field.startswith("deep_context.")
        for gap in load_context_gaps("storage_demo", programs_root=programs_root)
    )

    registry.write_text(
        'schema_version: "1.0"\nworkstreams:\n- id: platform\n  name: Platform\n  deep_context: {}\n',
        encoding="utf-8",
    )
    original_registry = registry.read_bytes()
    detected = runner.invoke(app, doctor_args + ["--record"])
    detected_payload = json.loads(detected.output)
    assert detected.exit_code == (
        3 if detected_payload["failures"] else 2 if detected_payload["warnings"] else 0
    )
    assert not any(check["label"] == "Registry coverage" for check in detected_payload["checks"])
    gaps = load_context_gaps("storage_demo", programs_root=programs_root)
    assert any(
        gap.feature == "doctor --context" and gap.lane == "platform" and gap.field == "deep_context.why"
        for gap in gaps
    )
    fingerprint = "storage_demo:doctor --context:platform:deep_context.why"
    solicit_args = [
        "context", "solicit", "--edition", "synthetic_weekly", "--gap-fingerprint", fingerprint,
        "--to", "reviewer@example.com", "--programs-root", str(programs_root),
    ]

    def files() -> dict[Path, bytes]:
        return {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}

    before = files()
    preview = runner.invoke(app, solicit_args + ["--dry-run"])
    assert preview.exit_code == 0, preview.output + repr(preview.exception)
    assert files() == before
    request = runner.invoke(app, solicit_args)
    assert request.exit_code == 0, request.output + repr(request.exception)
    assert "pending" in request.output and "unverified" in request.output
    record = json.loads((program / "_feedback" / "context_gap_solicitations.jsonl").read_text(encoding="utf-8"))
    reply = EmailMessage()
    reply["From"] = "unverified@example.com"
    reply.set_content(f"Proposed purpose.\n\n> Reference: {record['solicitation_id']}\n")
    source = program / "synthetic-reply.eml"
    source.write_bytes(reply.as_bytes())
    intake_args = [
        "context", "import-reply", "--edition", "synthetic_weekly", "--issue", "1",
        "--source", str(source), "--gap-fingerprint", fingerprint,
        "--solicitation-id", record["solicitation_id"], "--programs-root", str(programs_root),
    ]
    before = files()
    preview = runner.invoke(app, intake_args + ["--dry-run"])
    assert preview.exit_code == 0, preview.output + repr(preview.exception)
    assert files() == before
    intake = runner.invoke(app, intake_args)
    assert intake.exit_code == 0, intake.output + repr(intake.exception)
    assert "pending" in intake.output and "unverified" in intake.output
    proposal, = load_proposals("storage_demo", programs_root=programs_root)
    assert proposal.status == "pending" and not proposal.decision_history and not proposal.batch_eligible
    assert proposal.current_value_hash == record["current_value_hash"]
    diff_args = [
        "context", "manual-diff", "--edition", "synthetic_weekly", "--issue", "1",
        "--proposal-id", proposal.proposal_id, "--programs-root", str(programs_root),
    ]
    before = files()
    diff = runner.invoke(app, diff_args)
    assert diff.exit_code == 0, diff.output + repr(diff.exception)
    assert "unverified" in diff.output and "+    why:" in diff.output
    assert files() == before
    assert registry.read_bytes() == original_registry
    assert (program / "workstreams.yaml").read_bytes() == workstreams

    registry.write_text(
        'schema_version: "1.0"\nworkstreams:\n- id: platform\n  name: Platform\n  deep_context: {why: Changed}\n',
        encoding="utf-8",
    )
    before = files()
    stale = runner.invoke(app, diff_args)
    assert stale.exit_code == 2, stale.output + repr(stale.exception)
    assert "stale" in stale.output
    assert files() == before
    assert load_proposals("storage_demo", programs_root=programs_root) == (proposal,)


def test_onboard_cli_passes_ai_flag_to_create(monkeypatch, tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    def _fake_run_onboard_create(
        edition_name: str,
        reports_root: Path | None = None,
        ai_enabled: bool = False,
        assistant=None,
        register_shared: bool = False,
    ) -> OnboardResult:
        del assistant, register_shared
        captured["edition_name"] = edition_name
        captured["reports_root"] = reports_root
        captured["ai_enabled"] = ai_enabled
        edition_path = tmp_path / "programs" / "acme" / "editions" / f"{edition_name}.yaml"
        program_dir = tmp_path / "programs" / "demo"
        return OnboardResult(
            edition_name=edition_name,
            program_id="demo",
            edition_path=edition_path,
            program_dir=program_dir,
            program_path=program_dir / "program.yaml",
            workstreams_path=program_dir / "workstreams.yaml",
            scorecards_path=program_dir / "scorecards.yaml",
            editorial_rules_path=program_dir / "editorial_rules.yaml",
            review_path=program_dir / "review.yaml",
        )

    monkeypatch.setattr("src.commands.onboard.run_onboard_create", _fake_run_onboard_create)

    result = runner.invoke(app, ["onboard", "--edition", "ai_newsletter", "--ai"])

    assert result.exit_code == 0
    assert captured["edition_name"] == "ai_newsletter"
    assert captured["ai_enabled"] is True


def test_build_onboard_assistant_passes_trace_context_to_runtime_builder(monkeypatch, tmp_path: Path) -> None:
    seen_trace_contexts: list[object] = []

    def _fake_from_environment(*, trace_context=None):
        seen_trace_contexts.append(trace_context)
        return _FakeOnboardAssistant()

    monkeypatch.setattr("src.commands.onboard.OnboardAssistant.from_environment", _fake_from_environment)

    trace_context = _build_onboard_trace_context(
        edition_name="ai_newsletter",
        reports_root=tmp_path / "reports",
    )
    assistant = _build_default_onboard_assistant(trace_context=trace_context)

    assert isinstance(assistant, _FakeOnboardAssistant)
    assert seen_trace_contexts == [trace_context]
    assert trace_context.edition == "ai_newsletter"
    assert trace_context.caller == "src.commands.onboard._resolve_onboard_assistant"
    assert trace_context.metadata["task_type"] == "onboarding_ai_assistance"


def test_resolve_onboard_assistant_returns_none_when_invocation_ai_disabled(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        onboard_module,
        "_build_default_onboard_assistant",
        lambda **_kwargs: (_ for _ in ()).throw(AssertionError("_build_default_onboard_assistant should not be called")),
    )

    set_ai_mode(AIMode.DISABLED)
    try:
        assistant = onboard_module._resolve_onboard_assistant(
            ai_enabled=True,
            edition_name="ai_newsletter",
            reports_root=tmp_path / "reports",
        )
    finally:
        set_ai_mode(AIMode.ACTIVE)

    assert assistant is None


def test_onboard_cli_routes_migrate_v3_to_migration_path(monkeypatch, tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    def _fake_run_onboard_migrate_v3(
        edition_name: str,
        reports_root: Path | None = None,
    ) -> OnboardResult:
        captured["edition_name"] = edition_name
        captured["reports_root"] = reports_root
        edition_path = tmp_path / "programs" / "acme" / "editions" / f"{edition_name}.yaml"
        program_dir = tmp_path / "programs" / "demo"
        return OnboardResult(
            edition_name=edition_name,
            program_id="demo",
            edition_path=edition_path,
            program_dir=program_dir,
            program_path=program_dir / "program.yaml",
            workstreams_path=program_dir / "workstreams.yaml",
            scorecards_path=program_dir / "scorecards.yaml",
            editorial_rules_path=program_dir / "editorial_rules.yaml",
            review_path=program_dir / "review.yaml",
        )

    monkeypatch.setattr("src.commands.onboard.run_onboard_migrate_v3", _fake_run_onboard_migrate_v3)

    result = runner.invoke(app, ["onboard", "--update", "existing_newsletter", "--migrate-v3"])

    assert result.exit_code == 0
    assert captured["edition_name"] == "existing_newsletter"


def test_onboard_cli_routes_migrate_deps_alias_to_migration_path(monkeypatch, tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    def _fake_run_onboard_migrate_v3(
        edition_name: str,
        reports_root: Path | None = None,
    ) -> OnboardResult:
        captured["edition_name"] = edition_name
        captured["reports_root"] = reports_root
        edition_path = tmp_path / "programs" / "acme" / "editions" / f"{edition_name}.yaml"
        program_dir = tmp_path / "programs" / "demo"
        return OnboardResult(
            edition_name=edition_name,
            program_id="demo",
            edition_path=edition_path,
            program_dir=program_dir,
            program_path=program_dir / "program.yaml",
            workstreams_path=program_dir / "workstreams.yaml",
            scorecards_path=program_dir / "scorecards.yaml",
            editorial_rules_path=program_dir / "editorial_rules.yaml",
            review_path=program_dir / "review.yaml",
        )

    monkeypatch.setattr("src.commands.onboard.run_onboard_migrate_v3", _fake_run_onboard_migrate_v3)

    result = runner.invoke(app, ["onboard", "--update", "existing_newsletter", "--migrate-deps"])

    assert result.exit_code == 0
    assert captured["edition_name"] == "existing_newsletter"


def test_run_onboard_create_ai_prefills_ado_structure_and_style_suggestions(monkeypatch, tmp_path: Path) -> None:
    reports_root, editions_root, programs_root = _prepare_v2_roots(tmp_path)

    monkeypatch.setattr("src.commands.onboard._review_stage", lambda edition_name, draft: "continue")
    monkeypatch.setattr("src.commands.onboard.typer.confirm", lambda message, default=True: True)
    _stub_onboard_validation(monkeypatch, tmp_path, issue_number=7, exit_code=2)

    required_values = {
        "Program name": "Storage Demo",
        "One-sentence program objective (real-world outcome, not the update)": "Provide a concise weekly readiness view.",
        "Program mission (why it matters to leadership and execution)": "Helps leadership spot delivery gaps early.",
        "Primary edition title": "Storage Demo Weekly",
        "Author display name": "Alice Writer",
        "Author email": "alice@example.com",
        "Workstream name": "Platform",
        "DRI email": "owner@example.com",
        "ADO project": "One",
    }
    optional_values = {
        "Sample paragraph for AI style analysis (optional)": "Velocity improved from 62% to 81%, but EXAMPLETEAM remains the gating risk for ramp readiness.",
        "Tone calibration (overall)": "concern",
    }
    csv_values = {
        "Aliases (comma separated)": ("platform",),
    }
    int_values = {
        "How many key dependencies should be recorded?": 0,
        "How many scorecards?": 1,
        "How many dimensions?": 2,
        "How many workstreams?": 1,
        "How many reviewers should be seeded?": 0,
        "How many leadership readers should be seeded?": 0,
        "How many workstream owner profiles should be seeded?": 0,
        "How many glossary entries?": 0,
        "How many preferred patterns?": 2,
        "How many recurring themes?": 0,
    }

    def _fake_prompt_required(prompt_text: str, default: str | None = None) -> str:
        if prompt_text in required_values:
            return required_values[prompt_text]
        if default is not None:
            return default
        raise AssertionError(f"Unexpected required prompt without default: {prompt_text}")

    def _fake_prompt_optional(prompt_text: str, default: str | None = None) -> str | None:
        if prompt_text in optional_values:
            return optional_values[prompt_text]
        return default

    def _fake_prompt_csv(prompt_text: str, default: tuple[str, ...] = (), minimum: int = 0) -> tuple[str, ...]:
        del minimum
        return csv_values.get(prompt_text, default)

    def _fake_prompt_int(prompt_text: str, default: int, minimum: int, maximum: int) -> int:
        del minimum, maximum
        return int_values.get(prompt_text, default)

    monkeypatch.setattr("src.commands.onboard._prompt_required", _fake_prompt_required)
    monkeypatch.setattr("src.commands.onboard._prompt_optional", _fake_prompt_optional)
    monkeypatch.setattr("src.commands.onboard._prompt_csv", _fake_prompt_csv)
    monkeypatch.setattr("src.commands.onboard._prompt_int", _fake_prompt_int)
    monkeypatch.setattr("src.commands.onboard._prompt_choice", lambda prompt_text, choices, default: default)
    monkeypatch.setattr("src.commands.onboard._prompt_supported_archetype", lambda default_edition_type=None: "detailed")

    result = run_onboard_create(
        edition_name="ai_newsletter",
        reports_root=reports_root,
        ai_enabled=True,
        assistant=_FakeOnboardAssistant(),
    )

    assert result.edition_name == "ai_newsletter"
    assert result.edition_path == editions_root / "ai_newsletter.yaml"
    assert result.readme_path == programs_root / "storage_demo" / "README-ai_newsletter.md"
    assert result.validation is not None
    assert result.validation.issue_number == 7
    assert result.validation.exit_code == 2
    assert result.validation.html_path == tmp_path / "output" / "ai_newsletter" / "issue_007.html"

    load_result = _load_v2_bundle(tmp_path, "ai_newsletter")
    assert load_result.mode == "v2"
    bundle = load_result.bundle
    readme_text = result.readme_path.read_text(encoding="utf-8")

    assert "program.yaml" in readme_text
    assert "issue 7 completed with warnings (exit code 2)." in readme_text
    assert bundle.config.ado.area_paths == (r"Contoso\Platform\AI",)
    assert bundle.config.scorecards[0].name == "Delivery Scorecard"
    assert bundle.config.scorecards[0].dimensions[0].name == "Deployment Velocity"
    assert bundle.config.scorecards[0].dimensions[0].ado_filter == "area_path contains 'AI' AND type eq 'Feature'"
    assert bundle.program_context is not None
    assert bundle.program_context.writing_style is not None
    assert bundle.program_context.writing_style.voice == "Confident but honest."
    assert bundle.program_context.writing_style.structure == "Wins first, then risks."
    assert bundle.program_context.writing_style.risk_framing["stuck"] == "State blocker, action, and ETA."
    assert bundle.program_context.writing_style.preferred_patterns == (
        "Metric moved from {before} -> {after}.",
        "Blocked on {team}; mitigation: {action} by {date}",
    )
    assert bundle.program_context.tone_calibration is not None
    assert bundle.program_context.tone_calibration.overall == "concern"


def test_onboard_cli_bootstraps_new_narrative_edition(monkeypatch, tmp_path: Path) -> None:
    reports_root, editions_root, programs_root = _prepare_v2_roots(tmp_path)
    monkeypatch.setattr("src.commands.onboard.REPORTS_ROOT", reports_root)
    _stub_onboard_validation(monkeypatch, tmp_path)

    result = runner.invoke(
        app,
        ["onboard", "--edition", "narrative_newsletter"],
        input="\n".join(_base_cli_inputs(archetype_choice="B")),
    )

    assert result.exit_code == 0, result.stdout
    load_result = load_bundle_with_mode(
        "narrative_newsletter",
        reports_root=reports_root,
        editions_root=editions_root,
        programs_root=programs_root,
    )
    assert load_result.mode == "v2"
    assert load_result.bundle.config.edition.type == "narrative"
    assert _read_yaml(editions_root / "narrative_newsletter.yaml")["altitude"] == "escalation"


def test_onboard_cli_bootstraps_new_condensed_edition(monkeypatch, tmp_path: Path) -> None:
    reports_root, editions_root, programs_root = _prepare_v2_roots(tmp_path)
    monkeypatch.setattr("src.commands.onboard.REPORTS_ROOT", reports_root)
    _stub_onboard_validation(monkeypatch, tmp_path)

    result = runner.invoke(
        app,
        ["onboard", "--edition", "condensed_newsletter"],
        input="\n".join(_base_cli_inputs(archetype_choice="C")),
    )

    assert result.exit_code == 0, result.stdout
    load_result = load_bundle_with_mode(
        "condensed_newsletter",
        reports_root=reports_root,
        editions_root=editions_root,
        programs_root=programs_root,
    )
    assert load_result.mode == "v2"
    assert load_result.bundle.config.edition.type == "condensed"
    assert _read_yaml(editions_root / "condensed_newsletter.yaml")["altitude"] == "street"


def test_prompt_supported_archetype_accepts_narrative_choice(monkeypatch) -> None:
    monkeypatch.setattr("src.commands.onboard.typer.prompt", lambda *args, **kwargs: "B")

    assert _prompt_supported_archetype() == "narrative"


def test_prompt_supported_archetype_accepts_condensed_choice(monkeypatch) -> None:
    monkeypatch.setattr("src.commands.onboard.typer.prompt", lambda *args, **kwargs: "C")

    assert _prompt_supported_archetype() == "condensed"


def test_prompt_supported_archetype_accepts_deck_choice(monkeypatch) -> None:
    monkeypatch.setattr("src.commands.onboard.typer.prompt", lambda *args, **kwargs: "D")

    assert _prompt_supported_archetype() == "deck"


def test_draft_from_existing_edition_allows_narrative(tmp_path: Path) -> None:
    reports_root, _editions_root, _programs_root = _seed_existing_v2_edition(
        tmp_path,
        edition_name="narrative_newsletter",
        program_id="narrative_program",
        edition_type="narrative",
    )

    draft = _draft_from_existing_edition("narrative_newsletter", reports_root)

    assert draft.identity is not None
    assert draft.identity.program_id == "narrative_program"
    assert draft.structure is not None
    assert draft.structure.edition_type == "narrative"


def test_draft_from_existing_edition_loads_workstreams_from_program_facts(monkeypatch, tmp_path: Path) -> None:
    reports_root, _editions_root, _programs_root = _seed_existing_v2_edition(
        tmp_path,
        edition_name="fact_backed_newsletter",
        program_id="fact_backed_program",
        edition_type="narrative",
    )
    monkeypatch.setattr(
        "src.commands.onboard.load_current_workstreams",
        lambda program_id, programs_root: (
            Workstream(
                id="fact-workstream",
                name="Fact-backed workstream",
                aliases=("Fact Alias",),
                area_paths=(r"Area\Fact",),
                dri_email="fact@example.com",
                alternate_owner="Fact Alternate",
                description="Fact description",
                why_it_matters="Fact why it matters",
                history_summary="Fact history",
                leadership_sensitivity="high",
                current_blocker="Fact blocker",
            ),
        ),
    )

    draft = _draft_from_existing_edition("fact_backed_newsletter", reports_root)

    assert draft.people is not None
    assert len(draft.people.workstreams) == 1
    workstream = draft.people.workstreams[0]
    assert workstream.name == "Fact-backed workstream"
    assert workstream.aliases == ("Fact Alias",)
    assert workstream.area_paths == (r"Area\Fact",)
    assert workstream.dri_email == "fact@example.com"
    assert workstream.alternate_owner == "Fact Alternate"
    assert workstream.description == "Fact description"
    assert workstream.why_it_matters == "Fact why it matters"
    assert workstream.history_summary == "Fact history"
    assert workstream.leadership_sensitivity == "high"
    assert workstream.current_blocker == "Fact blocker"


def test_onboard_update_preserves_unmodeled_v2_fields(monkeypatch, tmp_path: Path) -> None:
    from src.core.workspace_paths import REPO_ROOT

    monkeypatch.setattr(onboard_module, "PROGRAMS_ROOT", REPO_ROOT / "programs")
    reports_root, editions_root, programs_root = _seed_existing_v2_edition(
        tmp_path,
        edition_name="existing_newsletter",
        program_id="existing_program",
        edition_type="detailed",
    )
    monkeypatch.setattr("src.commands.onboard._review_stage", lambda edition_name, draft: "continue")
    monkeypatch.setattr("src.commands.onboard.typer.confirm", lambda message, default=True: True)
    _stub_onboard_validation(monkeypatch, tmp_path, issue_number=4)

    def _fake_prompt_required(prompt_text: str, default: str | None = None) -> str:
        if prompt_text == "One-sentence program objective (real-world outcome, not the update)":
            return "Updated objective."
        if default is not None:
            return default
        raise AssertionError(f"Unexpected required prompt without default: {prompt_text}")

    monkeypatch.setattr("src.commands.onboard._prompt_required", _fake_prompt_required)
    monkeypatch.setattr("src.commands.onboard._prompt_optional", lambda prompt_text, default=None: default)
    monkeypatch.setattr("src.commands.onboard._prompt_csv", lambda prompt_text, default=(), minimum=0: default)
    monkeypatch.setattr("src.commands.onboard._prompt_int", lambda prompt_text, default, minimum, maximum: default)
    monkeypatch.setattr("src.commands.onboard._prompt_choice", lambda prompt_text, choices, default: default)
    monkeypatch.setattr("src.commands.onboard._prompt_supported_archetype", lambda default_edition_type=None: default_edition_type or "detailed")

    result = run_onboard_update(
        edition_name="existing_newsletter",
        reports_root=reports_root,
    )

    assert result.edition_name == "existing_newsletter"
    assert result.program_id == "existing_program"
    assert (programs_root / "existing_program" / "README-existing_newsletter.md").exists()

    load_result = load_bundle_with_mode(
        "existing_newsletter",
        reports_root=reports_root,
        editions_root=editions_root,
        programs_root=programs_root,
    )
    assert load_result.mode == "v2"
    bundle = load_result.bundle
    edition_doc = _read_yaml(editions_root / "existing_newsletter.yaml")
    program_doc = _read_yaml(programs_root / "existing_program" / "program.yaml")
    workstreams_doc = _read_yaml(programs_root / "existing_program" / "workstreams.yaml")
    scorecards_doc = _read_yaml(programs_root / "existing_program" / "scorecards.yaml")
    editorial_doc = _read_yaml(programs_root / "existing_program" / "editorial_rules.yaml")
    people_directory_doc = _read_yaml(programs_root / "existing_program" / "knowledge" / "people_directory.yaml")

    assert bundle.program_context is not None
    assert bundle.program_context.objective == "Updated objective."
    assert edition_doc["brand_name"] == "Existing Brand"
    assert program_doc["distribution_defaults"]["to"] == ["team@example.com"]
    assert program_doc["ai"]["blurb_deployment"] == "existing-blurb"
    assert program_doc["logging"]["level"] == "DEBUG"
    assert scorecards_doc["scorecards"][0]["extra_field"] == "preserve-me"
    assert scorecards_doc["scorecards"][0]["dimensions"][0]["extra_dimension_field"] == "keep-me"
    assert program_doc["current_phase"] == "Ramp stabilization"
    assert program_doc["key_dependencies"][0]["from_item"] == "EXAMPLETEAM commitments"
    assert program_doc["recurring_themes"] == ["Existing Scorecard"]
    assert workstreams_doc["workstreams"][0]["extra_workstream_field"] == "keep-workstream"
    assert workstreams_doc["workstreams"][0]["why_it_matters"] == "Existing why-it-matters."
    assert workstreams_doc["workstreams"][0]["history_summary"] == "Existing history summary."
    assert workstreams_doc["workstreams"][0]["leadership_sensitivity"] == "critical"
    assert workstreams_doc["workstreams"][0]["current_blocker"] == "Awaiting platform sign-off."
    assert program_doc["people"][1]["display_name"] == "Owner Name"
    assert program_doc["leadership_readers"][0]["name"] == "Executive Reader"
    assert workstreams_doc["workstream_owners"][0]["style_note"] == "Preserve this style note"
    assert program_doc["writing_style"]["preferred_patterns"] == ["Preserve this pattern"]
    assert program_doc["writing_style"]["risk_framing"]["stuck"] == "Preserve this stuck pattern."
    assert bundle.program_context.recurring_themes == ("Existing Scorecard",)
    assert program_doc["tone_calibration"]["per_theme_override"]["Existing Scorecard"] == "strong"
    assert program_doc["charter"] == _expected_charter_scaffold()
    assert program_doc["communication_plan"] == [
        {
            "edition": "existing_newsletter",
            "audience": "Existing Program",
            "channel": "email",
            "cadence": "weekly",
            "owner": "author",
        }
    ]
    assert workstreams_doc["workstreams"][0]["raci"] == _expected_raci_scaffold()
    assert editorial_doc["stale_warn_days"] == 21
    assert people_directory_doc["people"][1]["title"] == "Lead"


def test_onboard_update_preserves_existing_charter_and_raci_fields(monkeypatch, tmp_path: Path) -> None:
    reports_root, _editions_root, programs_root = _seed_existing_v2_edition(
        tmp_path,
        edition_name="existing_newsletter",
        program_id="existing_program",
        edition_type="detailed",
    )
    monkeypatch.setattr("src.commands.onboard._review_stage", lambda edition_name, draft: "continue")
    monkeypatch.setattr("src.commands.onboard.typer.confirm", lambda message, default=True: True)
    _stub_onboard_validation(monkeypatch, tmp_path, issue_number=4)

    program_path = programs_root / "existing_program" / "program.yaml"
    workstreams_path = programs_root / "existing_program" / "workstreams.yaml"

    program_doc = _read_yaml(program_path)
    program_doc["charter"] = {
        "scope_statement": "Deliver ramp readiness without slipping LT review.",
        "assumptions": ["Partner approvals remain on the current track."],
    }
    program_path.write_text(yaml.safe_dump(program_doc, sort_keys=False, allow_unicode=False), encoding="utf-8")

    workstreams_doc = _read_yaml(workstreams_path)
    workstreams_doc["workstreams"][0]["raci"] = {
        "responsible": ["owner_alias"],
        "accountable": "ved_alias",
    }
    workstreams_path.write_text(yaml.safe_dump(workstreams_doc, sort_keys=False, allow_unicode=False), encoding="utf-8")

    monkeypatch.setattr("src.commands.onboard._prompt_required", lambda prompt_text, default=None: default or "Updated objective.")
    monkeypatch.setattr("src.commands.onboard._prompt_optional", lambda prompt_text, default=None: default)
    monkeypatch.setattr("src.commands.onboard._prompt_csv", lambda prompt_text, default=(), minimum=0: default)
    monkeypatch.setattr("src.commands.onboard._prompt_int", lambda prompt_text, default, minimum, maximum: default)
    monkeypatch.setattr("src.commands.onboard._prompt_choice", lambda prompt_text, choices, default: default)
    monkeypatch.setattr("src.commands.onboard._prompt_supported_archetype", lambda default_edition_type=None: default_edition_type or "detailed")

    run_onboard_update(
        edition_name="existing_newsletter",
        reports_root=reports_root,
    )

    updated_program_doc = _read_yaml(program_path)
    updated_workstreams_doc = _read_yaml(workstreams_path)

    assert updated_program_doc["charter"] == {
        "scope_statement": "Deliver ramp readiness without slipping LT review.",
        "assumptions": ["Partner approvals remain on the current track."],
        "success_criteria": [],
        "constraints": [],
        "stakeholder_register": [],
    }
    assert updated_workstreams_doc["workstreams"][0]["raci"] == {
        "responsible": ["owner_alias"],
        "accountable": "ved_alias",
        "consulted": [],
        "informed": [],
    }


def test_onboard_update_preserves_existing_communication_plan(monkeypatch, tmp_path: Path) -> None:
    reports_root, _editions_root, programs_root = _seed_existing_v2_edition(
        tmp_path,
        edition_name="existing_newsletter",
        program_id="existing_program",
        edition_type="detailed",
    )
    monkeypatch.setattr("src.commands.onboard._review_stage", lambda edition_name, draft: "continue")
    monkeypatch.setattr("src.commands.onboard.typer.confirm", lambda message, default=True: True)
    _stub_onboard_validation(monkeypatch, tmp_path, issue_number=4)

    program_path = programs_root / "existing_program" / "program.yaml"
    program_doc = _read_yaml(program_path)
    program_doc["communication_plan"] = [
        {
            "edition": "existing_daily",
            "audience": "Existing Daily Audience",
            "channel": "email",
            "cadence": "daily",
            "owner": "custom_owner",
        }
    ]
    program_path.write_text(yaml.safe_dump(program_doc, sort_keys=False, allow_unicode=False), encoding="utf-8")

    extra_edition_path = programs_root / "existing_program" / "editions" / "existing_daily.yaml"
    extra_edition_path.write_text(
        yaml.safe_dump(
            {
                "schema_version": "2.0",
                "id": "existing_daily",
                "program_id": "existing_program",
                "name": "Existing Daily",
                "type": "condensed",
                "altitude": "street",
                "cadence": "daily",
            },
            sort_keys=False,
            allow_unicode=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr("src.commands.onboard._prompt_required", lambda prompt_text, default=None: default or "Updated objective.")
    monkeypatch.setattr("src.commands.onboard._prompt_optional", lambda prompt_text, default=None: default)
    monkeypatch.setattr("src.commands.onboard._prompt_csv", lambda prompt_text, default=(), minimum=0: default)
    monkeypatch.setattr("src.commands.onboard._prompt_int", lambda prompt_text, default, minimum, maximum: default)
    monkeypatch.setattr("src.commands.onboard._prompt_choice", lambda prompt_text, choices, default: default)
    monkeypatch.setattr("src.commands.onboard._prompt_supported_archetype", lambda default_edition_type=None: default_edition_type or "detailed")

    run_onboard_update(
        edition_name="existing_newsletter",
        reports_root=reports_root,
    )

    updated_program_doc = _read_yaml(program_path)

    assert updated_program_doc["communication_plan"] == [
        {
            "edition": "existing_daily",
            "audience": "Existing Daily Audience",
            "channel": "email",
            "cadence": "daily",
            "owner": "custom_owner",
        }
    ]


def test_write_yaml_creates_backup_when_overwriting_existing_file(tmp_path: Path) -> None:
    target = tmp_path / "program.yaml"
    target.write_text(
        yaml.safe_dump({"name": "before", "schema_version": "1.0"}, sort_keys=False, allow_unicode=False),
        encoding="utf-8",
    )

    _write_yaml(target, {"name": "after", "schema_version": "1.0"})

    backup_path = tmp_path / "runtime" / "backups" / "program.yaml.bak"

    assert _read_yaml(target) == {"name": "after", "schema_version": "1.0"}
    assert _read_yaml(backup_path) == {"name": "before", "schema_version": "1.0"}


def test_run_onboard_migrate_v3_scaffolds_files_and_seeds_charter_assumptions(monkeypatch, tmp_path: Path) -> None:
    from src.core.workspace_paths import REPO_ROOT

    monkeypatch.setattr(onboard_module, "PROGRAMS_ROOT", REPO_ROOT / "programs")
    reports_root, _editions_root, programs_root = _seed_existing_v2_edition(
        tmp_path,
        edition_name="existing_newsletter",
        program_id="existing_program",
        edition_type="detailed",
    )
    _stub_onboard_validation(monkeypatch, tmp_path, issue_number=5)

    program_path = programs_root / "existing_program" / "program.yaml"
    program_document = _read_yaml(program_path)
    program_document["charter"] = {
        "assumptions": [
            "Partner freeze date will stay stable through Q4.",
            "Schema sign-off will not require a new LT review.",
        ]
    }
    program_path.write_text(yaml.safe_dump(program_document, sort_keys=False), encoding="utf-8")

    first_result = run_onboard_migrate_v3(
        edition_name="existing_newsletter",
        reports_root=reports_root,
    )
    second_result = run_onboard_migrate_v3(
        edition_name="existing_newsletter",
        reports_root=reports_root,
    )

    program_dir = programs_root / "existing_program"
    assert first_result.program_dir == program_dir
    assert second_result.program_dir == program_dir

    milestones_doc = _read_yaml(program_dir / "milestones.yaml")
    risk_doc = _read_yaml(program_dir / "risk_register.yaml")
    escalation_doc = _read_yaml(program_dir / "escalation_rules.yaml")
    decisions_doc = _read_yaml(program_dir / "decisions.yaml")
    dependencies_doc = _read_yaml(program_dir / "dependencies.yaml")
    migrated_program_doc = _read_yaml(program_dir / "program.yaml")
    migrated_workstreams_doc = _read_yaml(program_dir / "workstreams.yaml")

    assert milestones_doc == {"schema_version": "1.0", "milestones": []}
    assert risk_doc == {"schema_version": "1.0", "risks": []}
    assert decisions_doc == {"schema_version": "1.0", "decisions": []}
    assert tuple(rule["name"] for rule in escalation_doc["rules"]) == (
        "consecutive_high",
        "milestone_at_risk",
        "unresolved_ask",
    )
    assert dependencies_doc["schema_version"] == "1.0"
    assert dependencies_doc["dependencies"][0]["from_workstream_id"] == "EXAMPLETEAM commitments"
    assert dependencies_doc["dependencies"][0]["to_workstream_id"] == "Ramp"
    assert dependencies_doc["dependencies"][0]["risk_if_broken"] == "Ramp waits for EXAMPLETEAM closure"
    assert migrated_program_doc["key_dependencies"][0]["from_item"] == "EXAMPLETEAM commitments"
    assert migrated_program_doc["charter"] == {
        "scope_statement": None,
        "success_criteria": [],
        "assumptions": [
            "Partner freeze date will stay stable through Q4.",
            "Schema sign-off will not require a new LT review.",
        ],
        "constraints": [],
        "stakeholder_register": [],
    }
    assert migrated_program_doc["communication_plan"] == [
        {
            "edition": "existing_newsletter",
            "audience": "Existing Program",
            "channel": "email",
            "cadence": "weekly",
            "owner": "author",
        }
    ]
    assert migrated_workstreams_doc["workstreams"][0]["raci"] == _expected_raci_scaffold()

    assumptions = load_assumptions("existing_program", programs_root=programs_root)

    assert tuple(entry.text for entry in assumptions) == (
        "Partner freeze date will stay stable through Q4.",
        "Schema sign-off will not require a new LT review.",
    )
    assert all(entry.status.value == "unvalidated" for entry in assumptions)


def test_run_onboard_validation_returns_message_for_expected_report_failures(monkeypatch, tmp_path: Path) -> None:
    def _raise_auth_error(**kwargs):
        del kwargs
        raise AuthError("ADO auth failed")

    monkeypatch.setattr("src.commands.report.generate_report_draft", _raise_auth_error)

    validation = _run_onboard_validation("demo_newsletter", reports_root=tmp_path)

    assert validation.message == "Automatic validation dry-run could not complete: ADO auth failed"


@pytest.mark.parametrize(("installed", "explicit_reports"), [(False, False), (False, True), (True, False)])
def test_onboard_update_retains_selected_workspace(
    monkeypatch, tmp_path: Path, installed: bool, explicit_reports: bool,
) -> None:
    from dataclasses import replace

    edition = "synthetic_weekly"
    selected = tmp_path / "selected"
    decoy = tmp_path / "installation"
    reports, _, programs = _seed_existing_v2_edition(
        selected, edition_name=edition, program_id="selected", edition_type="detailed",
    )
    decoy_reports, _, _ = _seed_existing_v2_edition(
        decoy, edition_name=edition, program_id="decoy", edition_type="detailed",
    )
    before = {path.relative_to(decoy): path.read_bytes() for path in decoy.rglob("*") if path.is_file()}
    monkeypatch.setattr(onboard_module, "PROGRAMS_ROOT", programs)
    monkeypatch.setattr(onboard_module, "REPORTS_ROOT", decoy_reports)
    observed = []

    def collect(_edition, draft, assistant=None):
        assert draft.identity is not None
        assert draft.identity.program_id == "selected"
        observed.append(draft.identity.objective)
        return replace(draft, identity=replace(draft.identity, objective="Updated synthetic objective."))

    monkeypatch.setattr(onboard_module, "_collect_onboard_draft", collect)
    monkeypatch.setattr(onboard_module.typer, "confirm", lambda *_args, **_kwargs: True)
    _stub_onboard_validation(monkeypatch, selected)
    if installed:
        result = runner.invoke(app, ["onboard", "--update", edition])
        assert result.exit_code == 0, result.output + repr(result.exception)
        assert str(programs / "selected") in result.output
    else:
        result = run_onboard_update(edition, reports_root=reports if explicit_reports else None)
        assert result.program_dir == programs / "selected"
    assert observed == ["Old objective."]
    assert _read_yaml(programs / "selected" / "program.yaml")["objective"] == "Updated synthetic objective."
    assert {path.relative_to(decoy): path.read_bytes() for path in decoy.rglob("*") if path.is_file()} == before


@pytest.mark.parametrize(
    ("case", "installed"),
    [(case, installed) for case in ("conflict", "relative", "checkout", "unsupported")
     for installed in (False, True) if not (case == "conflict" and installed)],
)
def test_onboard_update_rejects_context_before_reads(monkeypatch, tmp_path: Path, case: str, installed: bool) -> None:
    from unittest.mock import Mock

    selected = tmp_path / "selected" / "programs"
    reports = None
    if case == "conflict":
        reports = tmp_path / "other" / "reports"
    elif case == "relative":
        selected = Path("relative") / "programs"
    elif case == "checkout":
        selected.parent.mkdir()
        (selected.parent / ".git").mkdir()
    else:
        selected = selected.with_name("custom-programs")
    monkeypatch.setattr(onboard_module, "PROGRAMS_ROOT", selected)
    forbidden = Mock(side_effect=AssertionError("Update context must be admitted before state access."))
    for name in ("_validate_edition_name", "_resolve_existing_onboard_paths", "_draft_from_existing_edition",
                 "_collect_onboard_draft", "shared_registry_is_active", "_finalize_onboarding"):
        monkeypatch.setattr(onboard_module, name, forbidden)
    before = sorted(str(path) for path in tmp_path.rglob("*"))
    if installed:
        result = runner.invoke(app, ["onboard", "--update", "synthetic_weekly"])
        assert result.exit_code != 0
        assert isinstance(result.exception, ConfigError), repr(result.exception)
    else:
        with pytest.raises(ConfigError):
            run_onboard_update("synthetic_weekly", reports_root=reports)
    forbidden.assert_not_called()
    assert sorted(str(path) for path in tmp_path.rglob("*")) == before


@pytest.mark.parametrize("explicit_reports", [False, True])
def test_onboard_update_unset_selection_preserves_legacy_context(monkeypatch, tmp_path: Path, explicit_reports: bool) -> None:
    from src.core import workspace_paths

    reports, _, programs = _seed_existing_v2_edition(
        tmp_path, edition_name="legacy_weekly", program_id="legacy", edition_type="detailed",
    )
    monkeypatch.setattr(onboard_module, "PROGRAMS_ROOT", workspace_paths.REPO_ROOT / "programs")
    monkeypatch.setattr(onboard_module, "REPORTS_ROOT", reports)
    monkeypatch.setattr(workspace_paths, "_PROGRAMS_ROOT_CONFIGURED", False)
    if not explicit_reports:
        monkeypatch.setattr(workspace_paths, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(workspace_paths, "PROGRAMS_ROOT", programs)
        monkeypatch.setattr(onboard_module, "PROGRAMS_ROOT", programs)
    monkeypatch.setattr(onboard_module, "_collect_onboard_draft", lambda _edition, draft, assistant=None: draft)
    monkeypatch.setattr(onboard_module.typer, "confirm", lambda *_args, **_kwargs: True)
    _stub_onboard_validation(monkeypatch, tmp_path)
    result = run_onboard_update("legacy_weekly", reports_root=reports if explicit_reports else None)
    assert result.program_dir == programs / "legacy"


def test_onboard_update_continues_real_created_draft_without_rewriting_history(monkeypatch, tmp_path: Path) -> None:
    from dataclasses import replace
    import json
    from unittest.mock import Mock

    from src.commands import report as report_module
    from src.core.config_loader import load_bundle
    from src.core.models import RiskLevel, WorkItem

    tokenizer = Mock()
    monkeypatch.setitem(sys.modules, "tiktoken", tokenizer)
    programs = tmp_path / "selected" / "programs"
    monkeypatch.setattr(onboard_module, "PROGRAMS_ROOT", programs)
    monkeypatch.setattr(onboard_module, "REPORTS_ROOT", tmp_path / "installation" / "reports")
    acquisitions = []

    def acquire(bundle, timestamp):
        assert bundle.program_context is not None
        assert bundle.program_context.program_name == "Storage Demo"
        acquisitions.append(bundle.program_context.objective)
        return (WorkItem(
            id=900001, type="Feature", title="Synthetic delivery check", state="Active",
            assigned_to="Synthetic Owner", assigned_to_email="owner@example.com",
            area_path=r"Contoso\Platform\Demo", iteration_path=r"One\Synthetic", target_date=None,
            risk_level=RiskLevel.UNKNOWN, tags=["Safety"], custom_fields={}, fetched_at=timestamp,
        ),), 0

    monkeypatch.setattr(report_module, "_load_live_work_items", acquire)
    browser_calls = []
    monkeypatch.setattr(report_module.webbrowser, "open", lambda uri: browser_calls.append(uri))
    pipeline_contexts = []
    execute_pipeline = report_module._execute_report_pipeline

    def observe_pipeline(ctx, **kwargs):
        pipeline_contexts.append(ctx)
        return execute_pipeline(ctx, **kwargs)

    monkeypatch.setattr(report_module, "_execute_report_pipeline", observe_pipeline)
    monkeypatch.setattr("src.ai.ai_mode._CURRENT_MODE", AIMode.DISABLED)
    created = runner.invoke(app, ["onboard", "--edition", "synthetic_weekly"], input="\n".join(_rich_cli_inputs()))
    assert created.exit_code == 0, created.output + repr(created.exception)
    program = programs / "storage_demo"
    initial_html = tuple((program / "publications" / "synthetic_weekly" / "issue_001").glob("*.html"))
    assert initial_html, created.output
    assert initial_html[0].read_text(encoding="utf-8")
    assert pipeline_contexts[0].dry_run is True
    assert pipeline_contexts[0].offline is False
    assert pipeline_contexts[0].open_browser is True
    assert pipeline_contexts[0].programs_root == programs
    assert pipeline_contexts[0].reports_root == programs.parent / "reports"
    assert pipeline_contexts[0].archive_root == programs.parent / "archive"
    assert browser_calls
    first_draft = report_module.generate_report_draft(
        "synthetic_weekly", issue_number=2, dry_run=True, programs_root=programs,
        reports_root=programs.parent / "reports", archive_root=programs.parent / "archive",
    )
    assert first_draft.html_path is not None and first_draft.md_path is not None
    assert first_draft.manifest_path is not None
    first_html = first_draft.html_path
    first_manifest = first_draft.manifest_path
    first = {path.relative_to(program): path.read_bytes()
             for path in first_html.parent.rglob("*") if path.is_file()}
    assert first_html.read_text(encoding="utf-8")
    assert first_draft.md_path.read_text(encoding="utf-8")
    gate_results = json.loads(first_manifest.read_text(encoding="utf-8"))["qg_results"]
    assert gate_results and all(isinstance(value, bool) for value in gate_results.values())
    assert any(value is False for value in gate_results.values())
    assert first_draft.exit_code != 0
    archive_before = {path.relative_to(program): path.read_bytes()
                      for path in (program / "archive").rglob("*") if path.is_file()}

    def repair(_edition, draft, assistant=None):
        assert draft.identity is not None
        return replace(draft, identity=replace(draft.identity, objective="Updated synthetic context."))

    monkeypatch.setattr(onboard_module, "_collect_onboard_draft", repair)
    monkeypatch.setattr(onboard_module.typer, "confirm", lambda *_args, **_kwargs: True)
    updated = run_onboard_update("synthetic_weekly")
    assert updated.program_dir == program
    assert pipeline_contexts[-1].dry_run is True
    assert pipeline_contexts[-1].offline is False
    assert pipeline_contexts[-1].open_browser is True
    bundle = load_bundle("synthetic_weekly", programs_root=programs, reports_root=programs.parent / "reports")
    assert bundle.program_context is not None
    assert bundle.program_context.objective == "Updated synthetic context."
    regenerated = report_module.generate_report_draft(
        "synthetic_weekly", issue_number=3, dry_run=True, programs_root=programs,
        reports_root=programs.parent / "reports", archive_root=programs.parent / "archive",
    )
    assert regenerated.html_path is not None and regenerated.html_path.is_file()
    assert regenerated.md_path is not None and regenerated.md_path.is_file()
    assert regenerated.manifest_path is not None and regenerated.manifest_path.is_file()
    assert regenerated.exit_code != 0
    assert any(value is False for value in json.loads(
        regenerated.manifest_path.read_text(encoding="utf-8"),
    )["qg_results"].values())
    assert acquisitions[0] == "Provide a concise weekly readiness view."
    assert acquisitions[-1] == "Updated synthetic context."
    assert {path.relative_to(program): path.read_bytes()
            for path in (program / "archive").rglob("*") if path.is_file()} == archive_before
    assert {path.relative_to(program): path.read_bytes()
            for path in first_html.parent.rglob("*") if path.is_file()} == first
    tokenizer.encoding_for_model.assert_not_called()
    tokenizer.encoding_name_for_model.assert_not_called()
    tokenizer.get_encoding.assert_not_called()


@pytest.mark.parametrize("prepared_next", ["absent", "authored", "malformed"])
def test_synthetic_onboard_repair_review_and_confirm_with_stale_fact(
    monkeypatch, tmp_path: Path, prepared_next: str, capsys,
) -> None:
    from dataclasses import replace
    from datetime import UTC, datetime, timezone
    import json
    from types import SimpleNamespace
    from unittest.mock import Mock

    import typer

    from src.commands import gather, report as report_module, review_sections
    from src.commands.confirm import confirm_issue
    from src.commands.confirm_stages.post_confirm_support import render_confirm_result
    from src.commands.diff import build_publish_diff_summary
    from src.commands.doctor_checks.confirm_readiness_checks import run_confirm_readiness_doctor
    from src.commands.gather_pipeline import channel_runtime
    from src.core.ado_discovery import ADODiscoveryConfig, ADODiscoveryProvider
    from src.core.gather_run_manifest import RequiredScopeStatus, resolve_latest_full_committed_manifest
    from src.core.integration_types import ADOHydrationOutput, ChannelConfig, HydrationResult, PaginationOutcome
    from src.core.models import ReviewState, RiskLevel, WorkItem
    from src.core.narrative_store import get_narratives_dir
    from src.core.overrides_store import get_overrides_path
    from src.core.program_fact_store import ProgramFactInput, ProgramFactStore
    from src.core.review_status_store import load_review_status
    from src.core.slice_contract_loader import load_slice_contract
    from tests.unit.test_commands_confirm import confirm_issue as confirm_with_fixture

    def approve(section: str) -> None:
        candidate = confirm_issue(edition, 1, dry_run=True, candidate=True, programs_root=programs,
                                  reports_root=reports, archive_root=archive)
        assert candidate.candidate is not None
        version = candidate.candidate["version"]
        choice = json.dumps({
            "who": "Synthetic operator", "when": datetime.now(UTC).isoformat(),
            "question": "Approve section?", "option": "Approve section", "edition": edition,
            "issue": 1, "version": version,
        })
        review_sections.set_review_section_command(
            edition=edition, issue=1, section=section, state="approved", note="Synthetic review.",
            reviewer="Synthetic reviewer", version=version, choice=choice,
        )

    tokenizer = Mock()
    monkeypatch.setitem(sys.modules, "tiktoken", tokenizer)
    workspace = tmp_path / "workspace"
    programs = workspace / "programs"
    reports = workspace / "reports"
    archive = workspace / "archive"
    edition = "synthetic_weekly"
    monkeypatch.setenv("VERTEX_DB_PATH", str(workspace / "vertex-db"))
    monkeypatch.setenv("VERTEX_AUTHOR", "Synthetic operator")
    monkeypatch.setenv("VERTEX_OPERATOR_PRINCIPAL", "synthetic-principal")
    monkeypatch.setenv("VERTEX_OPERATOR_MACHINE", "synthetic-host")
    monkeypatch.setenv("VERTEX_OPERATOR_SESSION_ID", "synthetic-session")
    monkeypatch.setattr(onboard_module, "PROGRAMS_ROOT", programs)
    monkeypatch.setattr(onboard_module, "REPORTS_ROOT", reports)
    monkeypatch.setattr(review_sections, "PROGRAMS_ROOT", programs)
    monkeypatch.setattr(review_sections, "REPORTS_ROOT", reports)
    monkeypatch.setattr(review_sections, "ARCHIVE_ROOT", archive)
    monkeypatch.setattr("src.ai.ai_mode._CURRENT_MODE", AIMode.DISABLED)
    monkeypatch.setattr(report_module.webbrowser, "open", lambda *_args, **_kwargs: False)
    objectives = []

    def item_at(timestamp):
        return WorkItem(
            id=900001, type="Feature", title="Synthetic delivery check", state="Active",
            assigned_to="Synthetic Owner", assigned_to_email="owner@example.com",
            area_path=r"Contoso\Platform\Demo", iteration_path=r"One\Synthetic", target_date=None,
            risk_level=RiskLevel.LOW, tags=["Safety"], custom_fields={}, fetched_at=timestamp,
        )

    def acquire(bundle, timestamp):
        assert bundle.program_context is not None
        objectives.append(bundle.program_context.objective)
        return (item_at(timestamp),), 0

    monkeypatch.setattr(report_module, "_load_live_work_items", acquire)
    created = runner.invoke(app, ["onboard", "--edition", edition], input="\n".join(_rich_cli_inputs()))
    assert created.exit_code == 0, created.output + repr(created.exception)
    assert (programs / "storage_demo" / "program.yaml").is_file()

    def repair(_edition, draft, assistant=None):
        assert draft.identity is not None
        return replace(draft, identity=replace(draft.identity, objective="Updated synthetic context."))

    monkeypatch.setattr(onboard_module, "_collect_onboard_draft", repair)
    monkeypatch.setattr(onboard_module.typer, "confirm", lambda *_args, **_kwargs: True)
    run_onboard_update(edition)
    as_of = datetime.now(timezone.utc)
    contract_path = programs / "storage_demo" / "slice_contracts.yaml"
    contract_path.write_text(yaml.safe_dump({
        "schema_version": "1.0",
        "slices": [
            {
                "id": name.lower(), "scorecard_name": "Delivery Scorecard", "section": name.lower(),
                "workstream": "Platform", "slice_kind": "scorecard_dimension", "title": name,
                "source_of_truth": "ado_primary", "owners": {"primary": "Synthetic Owner"},
                "source_contract": {"ado": {
                    "saved_queries": ["synthetic"], "tag_expression": {"all_of": ["Safety"]},
                    "required_fields": ["state"], "explicit_work_item_ids": [900001],
                }},
                "freshness": {"warn_days": 5, "block_days": 10},
                "degradation": {"blank_filter_is_error": True},
            }
            for name in ("Delivery", "Reliability")
        ],
    }), encoding="utf-8")

    class SyntheticClient:
        def get_saved_query(self, query_id):
            return {"id": query_id, "wiql": "Select [System.Id] From WorkItems"}

        def execute_wiql(self, wiql, top=None, **kwargs):
            kwargs["on_pagination"](PaginationOutcome(1, 1, False))
            return [900001]

    item = item_at(as_of)
    binding = SimpleNamespace(
        config=ChannelConfig(channel="ado", enabled=True, discovery_threshold_hours=24, ttl_days=30),
        discovery_provider=ADODiscoveryProvider(SyntheticClient()),
        discovery_config=ADODiscoveryConfig(load_slice_contract(contract_path)),
        hydration_provider=SimpleNamespace(
            hydrate=lambda *args, **kwargs: HydrationResult(
                channel="ado", resources=ADOHydrationOutput(work_items=(item,), freshness_items=(item,)),
                api_call_count=1, errors=(), hydrated_ref_ids=(("900001", "work_item"),), failed_ref_ids=(),
            ),
        ),
        hydration_config=object(),
    )
    monkeypatch.setattr(
        gather, "_resolve_uil_channel_binding_for_gather",
        lambda program, workstreams, channel, **kwargs: binding if channel == "ado" else None,
    )
    monkeypatch.setattr(gather, "_gather_v2_enabled", lambda: False)
    monkeypatch.setattr(channel_runtime, "load_arch_data_fix", lambda *args, **kwargs: None)
    gathered = gather.gather_program("storage_demo", as_of=as_of, programs_root=programs, force_discovery=True)
    committed = resolve_latest_full_committed_manifest("storage_demo", programs_root=programs)
    assert committed is not None and committed.required_scope_status == RequiredScopeStatus.FULL
    assert gathered.hydrated_work_item_ids == ("900001",)

    store = ProgramFactStore("storage_demo", db_root=workspace / "vertex-db")
    fact = ProgramFactInput(
        fact_type="synthetic.marker", entity_refs=("PROGRAM:storage_demo",),
        payload={"state": "initial"}, created_by="synthetic-operator",
    )
    initial = store.append_fact(fact).revision
    report_module.generate_report_draft(
        edition, issue_number=1, dry_run=False, as_of=as_of, programs_root=programs,
        reports_root=reports, archive_root=archive, work_item_loader=acquire,
    )
    overrides_path = get_overrides_path(edition, reports, issue_number=1, programs_root=programs)
    overrides = yaml.safe_load(overrides_path.read_text(encoding="utf-8"))
    for scorecard in overrides["scorecards"].values():
        for dimension in scorecard.values():
            dimension["risk"] = "low"
    overrides["decision_strip_ack"] = {"no_leadership_ask": True, "reason": "Synthetic review found no new ask."}
    overrides_path.write_text(yaml.safe_dump(overrides, sort_keys=False), encoding="utf-8")
    narratives = get_narratives_dir(edition, 1, reports, programs_root=programs)
    (narratives / "exec_summary.md").write_text("Synthetic delivery remains on track.\n", encoding="utf-8")
    for path in narratives.glob("ws_*.md"):
        path.write_text("Synthetic delivery remains on track.\n", encoding="utf-8")
    draft = report_module.generate_report_draft(
        edition, issue_number=1, dry_run=True, as_of=as_of, programs_root=programs,
        reports_root=reports, archive_root=archive, work_item_loader=acquire,
    )
    assert draft.html_path is not None and draft.html_path.is_file()
    assert draft.manifest.gather_run_id == committed.run_id
    assert draft.manifest.gather_run_hash == committed.manifest_hash
    status = load_review_status(edition, reports, programs_root=programs)
    assert status is not None
    for section in status.sections:
        if section.state != ReviewState.SKIPPED_NO_DELTA:
            approve(section.section_id)
    status = load_review_status(edition, reports, programs_root=programs)
    assert status is not None and status.all_approved
    assert all(
        section.manifest_id == draft.manifest.manifest_id
        for section in status.sections if section.state == ReviewState.APPROVED
    )

    changed = store.append_fact(replace(fact, payload={"state": "changed"})).revision
    assert changed.fact_id == initial.fact_id and changed.revision_id != initial.revision_id
    stale = confirm_with_fixture(
        edition, 1, programs_root=programs, reports_root=reports, archive_root=archive,
    )
    assert stale.exit_code == 3, repr(stale.failures)
    assert any("State Drift Warning" in failure for failure in stale.failures), repr(stale.failures)
    assert stale.manifest.qg_results["QG-SG-20"] is False
    assert stale.archive_paths is None
    assert not (programs / "storage_demo" / "archive" / edition / "snapshots" / "issue_001.snapshot.json").exists()

    refreshed = report_module.generate_report_draft(
        edition, issue_number=1, dry_run=True, as_of=as_of, programs_root=programs,
        reports_root=reports, archive_root=archive, work_item_loader=acquire,
    )
    assert refreshed.html_path is not None and refreshed.html_path.is_file()
    assert refreshed.manifest.manifest_id != draft.manifest.manifest_id
    status = load_review_status(edition, reports, programs_root=programs)
    assert status is not None
    for section in status.sections:
        if section.state != ReviewState.SKIPPED_NO_DELTA:
            assert section.manifest_id == draft.manifest.manifest_id
            approve(section.section_id)
    future_path = get_overrides_path(edition, reports, issue_number=2, programs_root=programs)
    future_bytes = b""
    if prepared_next != "absent":
        if prepared_next == "malformed":
            future_bytes = b"issue_number: 2\nscorecards: [\n"
        else:
            future_overrides = dict(overrides)
            future_overrides["issue_number"] = 2
            future_overrides["edition_intro"] = "Synthetic future issue was prepared in advance."
            future_bytes = yaml.safe_dump(future_overrides, sort_keys=False).encode("utf-8")
        future_path.parent.mkdir(parents=True, exist_ok=True)
        future_path.write_bytes(future_bytes)
    program_yaml = programs / "storage_demo" / "program.yaml"
    reviewed_context = program_yaml.read_bytes()
    edited_context = yaml.safe_load(reviewed_context)
    holder = edited_context if edited_context.get("objective") else edited_context["program"]
    holder["objective"] = "Context edited after section approval."
    program_yaml.write_text(yaml.safe_dump(edited_context, sort_keys=False), encoding="utf-8")
    with pytest.raises(ConfigError, match="Program context changed"):
        confirm_issue(edition, 1, dry_run=True, programs_root=programs, reports_root=reports, archive_root=archive)
    program_yaml.write_bytes(reviewed_context)
    preview = confirm_issue(
        edition, 1, dry_run=True, programs_root=programs, reports_root=reports, archive_root=archive,
    )
    assert preview.exit_code == 0, repr(preview.failures)
    assert preview.archive_paths is None
    capsys.readouterr()
    with pytest.raises(typer.Exit) as rendered_preview:
        render_confirm_result(preview, edition=edition, dry_run=True)
    assert rendered_preview.value.exit_code == 0
    preview_output = capsys.readouterr().out
    assert "prepare next-issue author state" in preview_output
    assert "reset active author state" not in preview_output
    result = confirm_with_fixture(
        edition, 1, programs_root=programs, reports_root=reports, archive_root=archive,
    )
    assert result.exit_code == 0, repr(result.failures)
    assert result.next_issue_overrides_preserved is (prepared_next != "absent")
    if prepared_next != "absent":
        assert future_path.read_bytes() == future_bytes
        assert any("Next-issue overrides already exist" in warning for warning in result.warnings)
    else:
        assert not any("Next-issue overrides already exist" in warning for warning in result.warnings)
    capsys.readouterr()
    with pytest.raises(typer.Exit) as rendered:
        render_confirm_result(result, edition=edition, dry_run=False)
    assert rendered.value.exit_code == 0
    confirmation_output = capsys.readouterr().out
    if prepared_next == "absent":
        assert "Some next-issue information needs your review." not in confirmation_output
    else:
        assert "Some next-issue information needs your review." in confirmation_output
    assert result.archive_paths is not None
    paths = result.archive_paths
    assert all(path.is_file() for path in (paths.snapshot_path, paths.html_path, paths.md_path, paths.manifest_path))
    archived_manifest = json.loads(paths.manifest_path.read_text(encoding="utf-8"))
    assert archived_manifest["gather_run_id"] == committed.run_id
    assert archived_manifest["gather_run_hash"] == committed.manifest_hash
    assert archived_manifest["qg_results"]["QG-SG-20"] is True
    snapshot = json.loads(paths.snapshot_path.read_text(encoding="utf-8"))
    assert [item["id"] for item in snapshot["items"]] == [900001]
    html = paths.html_path.read_text(encoding="utf-8")
    assert "ADO#900001" in html and "/_workitems/edit/900001" in html
    next_review = load_review_status(edition, reports, programs_root=programs)
    assert next_review is not None and next_review.issue_number == 2
    assert all(section.state == ReviewState.PENDING for section in next_review.sections)

    archive_roots = (archive, programs / "storage_demo" / "archive")
    archived_files = {
        path: path.read_bytes()
        for root in archive_roots for path in root.rglob("*") if path.is_file()
    }
    readiness = run_confirm_readiness_doctor(
        edition_name=edition, program_id="storage_demo", programs_root=programs,
        editions_root=workspace / "editions", archive_root=archive, now=as_of,
    )
    archive_check = next(check for check in readiness.checks if check.label == "Archive")
    assert archive_check.status == "ok"
    assert archive_check.metadata is not None
    assert archive_check.metadata["confirmed_count"] == 1
    assert {
        path: path.read_bytes()
        for root in archive_roots for path in root.rglob("*") if path.is_file()
    } == archived_files
    if prepared_next == "malformed":
        with pytest.raises(yaml.YAMLError):
            report_module.generate_report_draft(
                edition, dry_run=True, as_of=as_of, programs_root=programs,
                reports_root=reports, archive_root=archive, work_item_loader=acquire,
            )
        assert future_path.read_bytes() == future_bytes
        assert {
            path: path.read_bytes()
            for root in archive_roots for path in root.rglob("*") if path.is_file()
        } == archived_files
        return

    def acquire_next(bundle, timestamp):
        items, calls = acquire(bundle, timestamp)
        return (replace(
            items[0], assigned_to="Synthetic next owner",
            assigned_to_email="next-owner@example.com", risk_level=RiskLevel.UNKNOWN,
        ),), calls

    next_draft = report_module.generate_report_draft(
        edition, dry_run=True, as_of=as_of, programs_root=programs,
        reports_root=reports, archive_root=archive, work_item_loader=acquire_next,
    )
    assert next_draft.issue_number == 2
    assert next_draft.html_path is not None and next_draft.html_path.is_file()
    assert next_draft.manifest.gather_run_id == committed.run_id
    assert next_draft.manifest.gather_run_hash == committed.manifest_hash
    assert next_draft.report.deltas.previous_issue_number == 1
    assert next_draft.report.deltas.new_items == ()
    assert len(next_draft.report.deltas.owner_changes) == 1
    owner_change = next_draft.report.deltas.owner_changes[0]
    assert owner_change.work_item_id == 900001
    assert owner_change.field_changes["assigned_to"] == ("Synthetic Owner", "next-owner@example.com")
    diff_summary = build_publish_diff_summary(
        edition_name=edition, issue_number=2, since="last-confirmed",
        programs_root=programs, reports_root=reports, archive_root=archive,
    )
    assert (
        'OWNER CHANGED: WI:900001 "Synthetic delivery check" '
        "(Synthetic Owner -> next-owner@example.com)"
    ) in diff_summary
    assert next_draft.report.items[0].risk_level == RiskLevel.UNKNOWN
    assert all(dimension.risk == RiskLevel.LOW for dimension in next_draft.report.scorecard)
    assert next_draft.manifest.qg_results["QG-8"] is True
    next_overrides_path = get_overrides_path(edition, reports, issue_number=2, programs_root=programs)
    next_overrides = yaml.safe_load(next_overrides_path.read_text(encoding="utf-8"))
    next_overrides["scorecards"]["Delivery Scorecard"]["Delivery"]["risk"] = None
    next_overrides_path.write_text(yaml.safe_dump(next_overrides, sort_keys=False), encoding="utf-8")
    blocked_draft = report_module.generate_report_draft(
        edition, dry_run=True, as_of=as_of, programs_root=programs,
        reports_root=reports, archive_root=archive, work_item_loader=acquire_next,
    )
    assert blocked_draft.manifest.qg_results["QG-8"] is False
    assert any(dimension.risk == RiskLevel.UNKNOWN for dimension in blocked_draft.report.scorecard)
    next_review = load_review_status(edition, reports, programs_root=programs)
    assert next_review is not None and next_review.issue_number == 2
    assert all(section.state != ReviewState.APPROVED for section in next_review.sections)
    blocked = confirm_with_fixture(
        edition, 2, programs_root=programs, reports_root=reports, archive_root=archive,
    )
    assert blocked.exit_code == 3, repr(blocked.failures)
    assert blocked.manifest.qg_results["QG-8"] is False
    assert blocked.archive_paths is None
    assert {
        path: path.read_bytes()
        for root in archive_roots for path in root.rglob("*") if path.is_file()
    } == archived_files
    assert "Provide a concise weekly readiness view." in objectives
    assert objectives[-1] == "Updated synthetic context."
    tokenizer.encoding_for_model.assert_not_called()
    tokenizer.encoding_name_for_model.assert_not_called()
    tokenizer.get_encoding.assert_not_called()
