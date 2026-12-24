from __future__ import annotations

from pathlib import Path
from typing import Any

from src.core.jinja_filters import build_anchor
from src.core.forecast_engine import forecast_workstreams
from src.core.models import EditionType


def dashboard_chapter_notes(bundle: Any, edition_type: EditionType, loaded: dict[str, str]) -> dict[str, str]:
    from src.core.narrative_store import load_chapter_notes
    contract = getattr(bundle, "chapter_contract", None)
    if contract is None or edition_type not in {EditionType.DETAILED, EditionType.FOCUSED}:
        return {}
    chapters = tuple(chapter for chapter in contract.chapters_for(edition_type.value) if not chapter.chapter_exempt)
    return load_chapter_notes(loaded, chapters, include_empty=True)


def emit_confirm_prose_checks(edition: str, issue: int, bundle: Any, reports: Path, archive: Path,
                              programs: Path, artifact_kwargs: dict[str, Any], prior_loader: Any) -> None:
    from src.core.overrides_store import emit_prose_checks
    prior = prior_loader(edition, before_issue_number=issue, programs_root=programs)
    if prior is not None:
        emit_prose_checks(edition, issue, prior, reports, archive,
                          carry_forward_prose=getattr(getattr(bundle.config, "edition", None), "carry_forward_prose", False),
                          **artifact_kwargs)


def confirm_empty_workstreams(workstreams: tuple[Any, ...], blurbs: dict[str, str], bundle: Any,
                              dimensions: tuple[Any, ...], issue: int) -> tuple[Any, ...]:
    from src.core.continuation_contract import empty_workstream_data
    if getattr(getattr(bundle.config, "edition", None), "carry_forward_prose", False):
        return workstreams
    risks, titles = {}, {}
    for scorecard in bundle.config.scorecards:
        for dimension in scorecard.dimensions:
            section = build_anchor(f"{scorecard.name}-{dimension.name}")
            model = next((entry for entry in dimensions if entry.name == dimension.name), None)
            if model is not None:
                risks[section], titles[section] = model.risk, model.display_name or model.name
    return workstreams + empty_workstream_data({key for key, value in blurbs.items() if not value.strip()},
                                               workstreams, issue, risks, titles)


def confirm_workstream_citations(workstreams: tuple[Any, ...], blurbs: dict[str, str], bundle: Any,
                                 packets: dict[str, dict[str, Any]]) -> dict[str, tuple[Any, ...]]:
    from src.core.attribution_engine import build_query_citation
    citations = {workstream.section_id: workstream.citations for workstream in workstreams}
    for scorecard in bundle.config.scorecards:
        for dimension in scorecard.dimensions:
            section = build_anchor(f"{scorecard.name}-{dimension.name}")
            packet = packets.get(scorecard.name, {}).get(dimension.name)
            if section not in citations and blurbs.get(section, "").strip() and packet is not None and packet.ado_query_url:
                citations[section] = (build_query_citation(title=dimension.name, ado_url=packet.ado_query_url),)
    return citations


def confirm_narrative_templates(issue: int, bundle: Any, chapters: tuple[Any, ...], items: tuple[Any, ...],
                                scorecards: Any, packets: Any, overrides: Any, auto: Any, deltas: Any,
                                risks: Any, continuity: bool, exec_builder: Any, continuity_builder: Any,
                                chapter_builder: Any, workstream_builder: Any) -> dict[str, str]:
    return {
        "exec_summary.md": continuity_builder(issue_number=issue, program_objective=(
            bundle.program_context.objective if bundle.program_context is not None else None),
            auto_suggestions=auto, scorecard_deltas=deltas, dimension_risks=risks) if continuity
        else exec_builder(issue, layout_mode=bundle.config.layout_mode),
        **(chapter_builder(issue, chapters) if continuity else workstream_builder(
            issue_number=issue, bundle=bundle, items=items, scorecards=scorecards,
            scorecard_packets=packets, overrides_document=overrides)),
    }


def confirm_narrative_history(bundle: Any, edition: str, issue: int, blurbs: dict[str, str], archive: Path,
                              reports: Path, artifact_kwargs: dict[str, Any], continuity: bool, builder: Any) -> Any:
    if continuity:
        return {}
    return builder(edition=edition, issue_number=issue,
        workstream_names=tuple(workstream.name for workstream in bundle.program_context.workstreams) if bundle.program_context is not None else (),
        current_workstream_blurbs=blurbs, archive_root=archive, reports_root=reports, **artifact_kwargs)


def report_diff_summary(ctx: Any, ado_builder: Any, summary_builder: Any) -> str | None:
    if not ctx.diff_mode or ctx.previous_dry_run_state is None or ctx.evidence_by_item is None:
        return None
    lines = ado_builder(previous_dry_run_state=ctx.previous_dry_run_state, current_items=ctx.items,
        current_evidence_by_item=ctx.evidence_by_item, current_issue_number=ctx.resolved_issue_number,
        current_data_as_of=ctx.data_as_of, current_edition_type=ctx.resolved_edition_type)
    return summary_builder(previous_dry_run_state=ctx.previous_dry_run_state, current_issue_number=ctx.resolved_issue_number,
        current_override_snapshot=ctx.override_snapshot, current_top_3_now=ctx.top_3_now,
        current_exec_summary_text=ctx.render_exec_summary_text, ado_lines=lines)


def reseed_preview_artifacts(ctx: Any, diff_summary: str | None) -> Any:
    from dataclasses import replace
    from src.commands.report_pipeline.assemble_stage import DraftArtifacts
    from src.core.edition_resolver import get_program_output_dir
    from src.core.manifest_writer import get_manifest_path
    render, validation = ctx.render_state, ctx.validation_state
    issue = ctx.resolved_issue_number
    directory = get_program_output_dir(ctx.edition_name, programs_root=ctx.programs_root) / f"issue_{issue:03d}"
    def existing(name: str) -> Path | None:
        path = directory / name
        return path if path.exists() else None
    manifest = get_manifest_path(ctx.edition_name, issue, programs_root=ctx.programs_root)
    return replace(ctx, artifacts=DraftArtifacts(
        issue_number=issue, exit_code=validation.exit_code, report=validation.report, snapshot=render.snapshot,
        manifest=validation.manifest, quality_matrix=render.quality_matrix, remediation_report=render.remediation_report,
        html_body=render.html_body, markdown_body=render.markdown_body, eml_path=existing(f"issue_{issue:03d}.eml"),
        html_path=existing(f"issue_{issue:03d}.html"), md_path=existing(f"issue_{issue:03d}.md"),
        manifest_path=manifest if manifest.exists() else None, snapshot_path=existing(f"issue_{issue:03d}.snapshot.json"),
        quality_matrix_md_path=None, quality_matrix_json_path=None, remediation_md_path=None, remediation_json_path=None,
        overrides_path=ctx.overrides_path, narratives_dir=ctx.narratives_dir, review_status_path=render.review_status_path,
        kusto_sections=render.kusto_sections, warnings=validation.warnings, draft_readiness=validation.draft_readiness,
        email_subject=render.email_subject, email_preheader=render.email_preheader, subject_signal=render.subject_signal,
        diff_summary=diff_summary, title=render.title))
