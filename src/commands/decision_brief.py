from __future__ import annotations
from src.core.gather_unfinished import guard_edition, require_finished_gather

from dataclasses import dataclass
from datetime import datetime
import inspect
from pathlib import Path
from typing import Any, Callable
import webbrowser

from jinja2 import Environment, FileSystemLoader, StrictUndefined, TemplateNotFound, select_autoescape
import typer

from src.ai.ai_mode import AIMode, get_ai_mode
from src.ai.llm_trace import AITraceContext, use_trace_context
from src.ai._pipeline import AIPipelineError
from src.ai.client import AIClientError
from src.commands.report_output import _write_output_text
from src.core.ban_list_validator import assert_bundle_rendered_artifacts_clean
from src.core.config_loader import REPORTS_ROOT, load_bundle
from src.core.decision_brief_engine import DecisionBrief, build_decision_brief
from src.core.edition_resolver import PROGRAMS_ROOT, resolve_edition_paths, get_program_output_dir
from src.core.exceptions import ConfigError, RenderError, StateError
from src.core.jinja_filters import configure_jinja_environment
from src.core.models_v2 import SectionRevisionStatus
from src.core.section_proposal_store import load_proposals
from src.core.snapshot_store import ARCHIVE_ROOT
from src.core.store_factory import build_signal_store_for_program_id
from src.core.workspace_paths import REPO_ROOT, resolve_report_workspace_roots


TEMPLATES_ROOT = Path(__file__).resolve().parents[2] / "templates"


@dataclass(frozen=True, slots=True)
class DecisionBriefArtifacts:
    issue_number: int
    html_path: Path
    item_count: int
    ai_enriched: bool


def _resolve_decision_brief_workspace(
    programs_root: Path | None = None,
    reports_root: Path | None = None,
    archive_root: Path | None = None,
) -> tuple[Path, Path, Path]:
    if programs_root is None:
        if reports_root is not None:
            programs_root = reports_root.parent / "programs"
        elif PROGRAMS_ROOT != REPO_ROOT / "programs":
            programs_root = PROGRAMS_ROOT
    if reports_root is None and REPORTS_ROOT != REPO_ROOT / "reports":
        reports_root = REPORTS_ROOT
    if archive_root is None and ARCHIVE_ROOT != REPO_ROOT / "archive":
        archive_root = ARCHIVE_ROOT
    return resolve_report_workspace_roots(programs_root, reports_root, archive_root)


def _preflight_decision_brief_workspace() -> None:
    try:
        _resolve_decision_brief_workspace()
    except ConfigError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=2) from error


def decision_brief_command(
    edition: str = typer.Option(..., "--edition", help="Edition name, e.g. acme_weekly."),
    issue: int | None = typer.Option(None, "--issue", help="Issue number. Defaults to the active issue."),
    ai: bool = typer.Option(False, "--ai/--no-ai", help="Run LLM-as-judge to generate recommendations per item."),
    open_browser: bool = typer.Option(True, "--open/--no-open", help="Open the decision brief in the browser."),
    use_structured_runner: bool = typer.Option(False, "--structured-runner", help="Opt into the W1.6 structured advisor when --ai is enabled; legacy AI remains the default."),
) -> None:
    _preflight_decision_brief_workspace()
    try:
        artifacts = generate_decision_brief(
            edition_name=edition,
            issue_number=issue,
            ai=ai,
            open_browser=open_browser,
            use_structured_runner=use_structured_runner,
        )
    except (ConfigError, typer.BadParameter) as error:
        typer.echo(str(error))
        raise typer.Exit(code=2)
    typer.echo(f"Decision brief generated for Issue {artifacts.issue_number:03d}.")
    typer.echo(f"Items: {artifacts.item_count}  |  AI-enriched: {'yes' if artifacts.ai_enriched else 'no'}")
    typer.echo(f"Brief HTML: {artifacts.html_path}")
    raise typer.Exit(code=0)


def load_pending_decision_brief(
    *,
    edition_name: str,
    issue_number: int | None,
    reports_root: Path | None = None,
    archive_root: Path | None = None,
    programs_root: Path | None = None,
) -> tuple[DecisionBrief, str]:
    """Shared loading logic for a pending (non-AI-enriched) decision brief
    -- the half of ``generate_decision_brief`` before ``--ai``/rendering
    kicks in. Extracted for ADF-W2.9 P5's blind A/B comparison harness
    (``src/commands/decision_brief_pilot.py``), which needs the exact same
    brief/program_id but neither renders HTML nor writes any artifact.
    Returns ``(brief, program_id)``."""
    programs_root, reports_root, archive_root = _resolve_decision_brief_workspace(
        programs_root, reports_root, archive_root,
    )
    resolved_paths = resolve_edition_paths(
        edition_name,
        programs_root=programs_root,
    )
    if resolved_paths is None:
        raise typer.BadParameter(f"Unknown edition '{edition_name}'.")

    resolved_issue_number = (
        issue_number
        if issue_number is not None
        else _resolve_default_issue_number(
            edition_name=edition_name,
            program_id=resolved_paths.program_id,
            reports_root=reports_root,
            archive_root=archive_root,
        )
    )

    all_proposals = load_proposals(
        resolved_paths.program_id,
        resolved_issue_number,
        programs_root=programs_root,
    )
    pending = tuple(p for p in all_proposals if p.status == SectionRevisionStatus.PENDING)
    if not pending:
        raise typer.BadParameter(
            f"No pending proposals for Issue {resolved_issue_number:03d}. "
            f"Run `vertex propose --edition {edition_name}` first."
        )

    signal_store = build_signal_store_for_program_id(
        resolved_paths.program_id,
        programs_root=programs_root,
    )
    signal_map = {s.id: s for s in signal_store.read(resolved_paths.program_id)}

    brief = build_decision_brief(
        proposals=tuple(all_proposals),
        signal_map=signal_map,
        edition_name=edition_name,
        issue_number=resolved_issue_number,
        generated_at=datetime.now(),
    )
    return brief, resolved_paths.program_id


def generate_decision_brief(
    *,
    edition_name: str,
    issue_number: int | None = None,
    ai: bool = False,
    reports_root: Path | None = None,
    archive_root: Path | None = None,
    programs_root: Path | None = None,
    open_browser: bool = False,
    create_ai_client: Callable[..., Any] | None = None,
    use_structured_runner: bool = False,
) -> DecisionBriefArtifacts:
    resolved_programs_root, resolved_reports_root, _ = _resolve_decision_brief_workspace(
        programs_root, reports_root, archive_root,
    )
    guard_edition(edition_name, resolved_programs_root)

    bundle = load_bundle(
        edition_name,
        reports_root=resolved_reports_root,
        programs_root=resolved_programs_root,
    )
    brief, resolved_program_id = load_pending_decision_brief(
        edition_name=edition_name,
        issue_number=issue_number,
        reports_root=reports_root,
        archive_root=archive_root,
        programs_root=programs_root,
    )
    mark = require_finished_gather(resolved_program_id, resolved_programs_root)

    if ai:
        brief = _enrich_with_ai(
            brief=brief, bundle=bundle, program_id=resolved_program_id,
            create_ai_client=create_ai_client, programs_root=resolved_programs_root,
            use_structured_runner=use_structured_runner,
        )

    html = _render_decision_brief_html(brief=brief, edition_name=edition_name)
    assert_bundle_rendered_artifacts_clean({"decision_brief": html}, bundle)
    require_finished_gather(resolved_program_id, resolved_programs_root, since=mark)
    target_path = _write_output_text(
        get_program_output_dir(edition_name, programs_root=resolved_programs_root) / "review" / "decision_brief.html",
        html,
    )
    if open_browser:
        webbrowser.open(target_path.resolve().as_uri())
    return DecisionBriefArtifacts(
        issue_number=brief.issue_number,
        html_path=target_path,
        item_count=len(brief.items),
        ai_enriched=brief.ai_enriched,
    )


def _enrich_with_ai(
    *,
    brief: DecisionBrief,
    bundle: object,
    program_id: str,
    create_ai_client: Callable[..., Any] | None,
    programs_root: Path = PROGRAMS_ROOT,
    use_structured_runner: bool = False,
) -> DecisionBrief:
    if get_ai_mode() == AIMode.DISABLED:
        return brief
    from src.ai._runner_bridge import build_pinned_runner_context
    from src.commands.report import _create_ai_client as default_create_ai_client
    from src.ai.decision_brief_advisor import (
        POLICY_VERSION as DECISION_BRIEF_POLICY_VERSION,
        advise_on_decision_brief,
    )

    client_factory = create_ai_client or default_create_ai_client
    try:
        context = build_pinned_runner_context(
            program_id,
            programs_root=programs_root,
            caller="vertex-decision-brief-advise",
            feature="decision_brief_advisor",
            policy_version=DECISION_BRIEF_POLICY_VERSION,
        )
    except (ConfigError, StateError, OSError, RuntimeError, ValueError) as error:
        typer.echo(f"AI decision advice unavailable: {error}", err=True)
        return brief
    trace_context = AITraceContext(
        edition=f"{program_id}:decision-brief",
        run_id=context.run_id,
        caller="vertex-decision-brief-advise",
        metadata={"program_id": program_id, "task_type": "decision_brief"},
    )
    try:
        parameters = inspect.signature(client_factory).parameters.values()
        with use_trace_context(trace_context):
            if any(
                parameter.name == "deployment"
                for parameter in parameters
            ):
                ai_config = bundle.config.ai  # type: ignore[attr-defined]
                client_kwargs = dict(
                    deployment=ai_config.exec_summary_deployment,
                    temperature=ai_config.temperature,
                    budget_usd=ai_config.effective_budget_usd_per_feature,
                )
                if client_factory is default_create_ai_client:
                    client_kwargs["trace_context"] = trace_context
                client = client_factory(**client_kwargs)
            else:
                client = client_factory(bundle)  # type: ignore[call-arg,arg-type]
            if client is None:
                return brief
            return advise_on_decision_brief(
                context=context,
                client=client,
                brief=brief,
                program_id=program_id,
                programs_root=programs_root,
            )
    except (ConfigError, StateError, AIPipelineError, AIClientError, RuntimeError, ValueError):
        return brief


def _render_decision_brief_html(*, brief: DecisionBrief, edition_name: str) -> str:
    environment = Environment(
        loader=FileSystemLoader(str(TEMPLATES_ROOT)),
        autoescape=select_autoescape(["html", "xml"]),
        trim_blocks=True,
        lstrip_blocks=True,
        undefined=StrictUndefined,
    )
    configure_jinja_environment(environment)
    try:
        template = environment.get_template("decision_brief.j2")
    except TemplateNotFound as exc:
        raise RenderError("Missing template: decision_brief.j2") from exc
    return (
        template.render(
            title=f"{edition_name} decision brief",
            subtitle=(
                f"Issue {brief.issue_number:03d} — {brief.total_pending} pending decision(s). "
                + ("AI recommendations included." if brief.ai_enriched else "Run with --ai to add recommendations.")
            ),
            brief=brief,
            edition_name=edition_name,
            generated_at=brief.generated_at,
        ).strip()
        + "\n"
    )


def _resolve_default_issue_number(
    *,
    edition_name: str,
    program_id: str,
    reports_root: Path,
    archive_root: Path,
) -> int:
    from src.core.archive_store import find_latest_confirmed_entry, read_archive_index

    index = read_archive_index(edition_name, archive_root=archive_root)
    latest = find_latest_confirmed_entry(index)
    if latest is None:
        raise typer.BadParameter(
            f"No confirmed issues found for program '{program_id}'."
        )
    return latest.issue_number + 1
