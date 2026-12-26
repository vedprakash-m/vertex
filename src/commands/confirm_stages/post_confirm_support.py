"""Post-confirm support helpers for confirm.

Extracted from ``src/commands/confirm.py`` (D-25 / Phase 3). These helpers are
support code around the main confirm transaction: issue numbering, output-path
resolution, EML assembly, next-issue narrative seeding, and best-effort context
snapshot writes.

WS-13 PB-29 (Tier-1 silent-swallow audit): the previous revision of
``write_context_snapshot_for_issue`` wrapped 5 critical reads + 1 write in
bare ``except Exception: pass``. A failing Plane-1 read OR a failed context
snapshot write now logs the exception via ``log.error`` and re-raises, so a
degraded confirm surfaces in gather_state.json + doctor instead of silently
producing an incomplete snapshot.
"""

from __future__ import annotations

from dataclasses import replace
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, TYPE_CHECKING

import typer

from src.commands.report_email import _distribution_to, _resolve_email_subject
from src.core.archive_store import ArchiveEntry
from src.core.chart_cache_store import ChartCacheEntry
from src.core.context_snapshot_store import load_context_snapshot, write_context_snapshot
from src.core.eml_writer import build_eml_bytes
from src.core.models import ReportData, RunManifest
from src.core.view_models import KustoSectionData
from src.core.plane1_changelog import load_plane1_changes
from src.core.program_context import load_program_context as _load_program_context
from src.core.edition_resolver import get_program_output_dir, PROGRAMS_ROOT
from src.core.program_fact_store import (
    load_current_decision_entries,
    load_current_milestones,
    load_current_risk_entries,
    load_current_workstreams,
)


log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from src.commands.confirm import ConfirmResult


def render_confirm_json(result: ConfirmResult) -> None:
    import json
    from dataclasses import asdict
    typer.echo(json.dumps({"issue": result.issue_number, "exit_code": result.exit_code, "failures": result.failures,
                           "warnings": result.warnings, "paths": asdict(result.archive_paths) if result.archive_paths else None,
                           "candidate": result.candidate, "manifest": result.manifest.metadata}, default=str))


def render_confirm_result(result: ConfirmResult, *, edition: str, dry_run: bool) -> None:
    from src.core.effective_completeness import source_completeness_notice

    if result.failures:
        typer.echo(f"Confirm blocked for issue {result.issue_number:03d}.")
        from src.commands.confirm_stages.confirmation_candidate import plain_message
        for failure in result.failures:
            typer.echo(f"- {plain_message(failure)}")
        raise typer.Exit(code=result.exit_code)

    if dry_run:
        typer.echo(f"Confirm dry-run passed for issue {result.issue_number:03d}.")
        typer.echo("Would write confirmed snapshot, archive HTML/Markdown/manifest, and prepare next-issue author state.")
        if result.risk_delta_preview:
            typer.echo(f"Risk-register delta preview ({len(result.risk_delta_preview)} approved risk signal(s)):")
            for entry in result.risk_delta_preview:
                typer.echo(f"- {entry.action}: {entry.risk_id} ({entry.title})")
            typer.echo(f"Preview hash: {result.risk_delta_preview_hash}")
        if result.warnings:
            typer.echo(f"Warnings: {len(result.warnings)}")
            for warning in result.warnings:
                typer.echo(f"- {warning}")
        raise typer.Exit(code=result.exit_code)

    typer.echo(f"Issue {result.issue_number} is final and saved. Nothing was sent. The email is ready to open in Outlook.")
    if result.warnings:
        for warning in result.warnings:
            if "next-issue overrides" in warning.lower() or "review tracking" in warning.lower():
                typer.echo("Some next-issue information needs your review.")
            elif warning == source_completeness_notice(result.snapshot.source_completeness):
                typer.echo(warning)
            elif warning.startswith("Risk register presentation"):
                typer.echo(warning)
    raise typer.Exit(code=result.exit_code)


def add_chart_index(
    manifest: RunManifest,
    chart_cache_entries: dict[str, dict[str, Any]],
    kusto_sections: tuple[KustoSectionData, ...],
) -> RunManifest:
    chart_index_entries = [
        {
            "query_id": query_id,
            "chart_config_hash": entry["chart_config_hash"],
            "captured_at": entry["captured_at"],
            "row_count": entry["row_count"],
            "png_size_bytes": next(
                (ks.chart_png_size_bytes for ks in kusto_sections if ks.query_id == query_id and ks.render_mode == "chart_image"),
                0,
            ),
        }
        for query_id, entry in chart_cache_entries.items()
    ]
    return replace(manifest, metadata={**manifest.metadata, "chart_index": chart_index_entries})


def collect_chart_cache_entries(
    program_id: str | None,
    kusto_sections: tuple[KustoSectionData, ...],
    *,
    programs_root: Path,
    load_chart_cache_fn: Callable[..., ChartCacheEntry | None],
) -> dict[str, dict[str, Any]] | None:
    if program_id is None or not kusto_sections:
        return None
    entries: dict[str, dict[str, Any]] = {}
    for section in kusto_sections:
        if getattr(section, "render_mode", None) == "chart_image" and section.query_id:
            entry = load_chart_cache_fn(program_id, section.query_id, programs_root=programs_root)
            if entry is not None:
                entries[section.query_id] = {
                    "program_id": entry.program_id,
                    "query_id": entry.query_id,
                    "captured_at": entry.captured_at.isoformat(),
                    "chart_config_hash": entry.chart_config_hash,
                    "row_count": entry.row_count,
                    "schema_version": entry.schema_version,
                }
    return entries


def write_context_snapshot_for_issue(
    *,
    program_id: str,
    edition_id: str,
    issue_number: int,
    confirmed_at: datetime,
    archive_root: Path,
    programs_root: Path,
    prior_issue_entry: ArchiveEntry | None,
) -> None:
    """
    §22 E2: Write a context snapshot capturing the Plane 1 program model at confirm time.
    §13.2: Recompute maturity level and emit WARN if it regressed vs prior snapshot.
    """
    try:
        existing = load_context_snapshot(program_id, edition_id, issue_number, programs_root=programs_root)
        if existing is not None and existing.confirmed_at == confirmed_at:
            return
        milestones = list(load_current_milestones(program_id, programs_root=programs_root))
        risks = list(load_current_risk_entries(program_id, programs_root=programs_root))
        decisions = list(load_current_decision_entries(program_id, programs_root=programs_root))
        workstreams_list = list(load_current_workstreams(program_id, programs_root=programs_root))
    except Exception as exc:
        # WS-13 PB-29 (Tier-1): the Plane-1 reads are the substrate for the
        # context snapshot. A failure here must NOT silently produce an
        # empty snapshot; log + re-raise so the caller (confirm stage) can
        # record a degraded-cycle entry in gather_state.json.
        log.error(
            "WS-13 PB-29: Plane-1 read for context snapshot failed "
            "(program=%s, issue=%s): %s",
            program_id, issue_number, exc,
        )
        raise

    plane1_change_count = 0
    if prior_issue_entry is not None:
        prior_confirmed_at = prior_issue_entry.generated_at
        try:
            prior_changes = load_plane1_changes(
                program_id,
                programs_root=programs_root,
                since=prior_confirmed_at,
            )
            plane1_change_count = len(prior_changes)
        except Exception as exc:
            log.error(
                "WS-13 PB-29: load_plane1_changes(since=%s) failed: %s",
                prior_confirmed_at, exc,
            )
            raise

    context_maturity_level = 0
    try:
        context_maturity_level = _load_program_context(
            program_id, programs_root=programs_root, raise_on_error=False
        ).maturity_level.value
    except Exception as exc:
        log.error(
            "WS-13 PB-29: load_program_context for issue %s failed: %s",
            issue_number, exc,
        )
        raise
    if prior_issue_entry is not None:
        try:
            prior_snapshot = load_context_snapshot(
                program_id, edition_id, prior_issue_entry.issue_number, programs_root=programs_root
            )
            if prior_snapshot is not None and prior_snapshot.context_maturity_level > context_maturity_level:
                typer.echo(
                    f"⚠  Context maturity regression: L{prior_snapshot.context_maturity_level}"
                    f" → L{context_maturity_level} (issue {prior_issue_entry.issue_number}"
                    f" → {issue_number}). Run `vertex doctor --context` for details.",
                    err=True,
                )
        except Exception as exc:
            log.error(
                "WS-13 PB-29: load_context_snapshot(prior=%s) failed: %s",
                prior_issue_entry.issue_number, exc,
            )
            raise

    try:
        write_context_snapshot(
            program_id=program_id,
            edition_id=edition_id,
            issue_number=issue_number,
            milestones=milestones,
            risks=risks,
            workstreams=workstreams_list,
            decisions=decisions,
            confirmed_at=confirmed_at,
            plane1_change_count_since_prior=plane1_change_count,
            programs_root=programs_root,
            context_maturity_level=context_maturity_level,
        )
    except Exception as exc:
        # WS-13 PB-29 (Tier-1): the context snapshot is a governance write;
        # silently skipping it would leave the archive inconsistent. Log
        # + re-raise so the confirm stage records a degraded entry.
        log.error(
            "WS-13 PB-29: write_context_snapshot(issue=%s) failed: %s",
            issue_number, exc,
        )
        raise


def build_confirmed_eml_bytes(
    bundle,
    *,
    issue_number: int,
    as_of: datetime,
    html_body: str,
    markdown_body: str,
    suggested_subject: str,
    generated_at: datetime,
    format_edition_title_fn,
) -> bytes:
    from src.core.manifest_writer import hash_jsonable

    default_subject = format_edition_title_fn(bundle, issue_number, as_of)
    return build_eml_bytes(
        to=_distribution_to(bundle),
        cc=bundle.config.distribution.cc,
        subject=_resolve_email_subject(
            suggested_subject=suggested_subject,
            default_subject=default_subject,
        ),
        html_body=html_body,
        text_body=markdown_body,
        from_display_name=bundle.config.author.display_name,
        from_email=bundle.config.author.email,
        generated_at=generated_at,
        mark_as_draft=True,
        boundary="vertex-" + hash_jsonable({"html": html_body, "markdown": markdown_body}).removeprefix("sha256:"),
    )


def load_draft_continuation_contract_path(
    edition_name: str,
    issue_number: int,
    *,
    programs_root: Path = PROGRAMS_ROOT,
) -> Path | None:
    path = get_program_output_dir(edition_name, programs_root=programs_root) / f"issue_{issue_number:03d}" / f"issue_{issue_number:03d}.continuation_contract.json"
    return path if path.exists() else None


def next_issue_number(index: Any) -> int:
    if not index.issues:
        return 1
    return max(entry.issue_number for entry in index.issues) + 1


def next_issue_narrative_templates(
    report: ReportData,
    bundle,
    *,
    is_continuity_layout_fn,
    carry_forward_prose: bool = False,
) -> dict[str, str]:
    if not carry_forward_prose:
        prefix = "chapter_" if is_continuity_layout_fn(bundle) else "ws_"
        return {"exec_summary.md": "", **{f"{prefix}{section_id}.md": "" for section_id in report.workstream_blurbs}}
    templates = {"exec_summary.md": report.exec_summary_text}
    prefix = "chapter_" if is_continuity_layout_fn(bundle) else "ws_"
    templates.update({f"{prefix}{section_id}.md": blurb for section_id, blurb in report.workstream_blurbs.items()})
    return templates
