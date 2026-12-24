from __future__ import annotations

import os
from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated, Any, cast

import typer
import yaml
from src.core._db import database_read_snapshot
from src.commands.confirm_stages.deserialization import deserialize_items as _deserialize_items
from src.commands.confirm_stages.deserialization import deserialize_kusto_sections as _deserialize_kusto_sections, restore_chart_placements as _restore_chart_placements, restored_chart_gate_report as _restored_chart_gate_report
from src.commands.confirm_stages.deserialization import parse_datetime_required as _parse_datetime_required
from src.commands.confirm_stages.draft_loaders import ChartFreshnessExpired as _ChartFreshnessExpired
from src.commands.confirm_stages.draft_loaders import chart_gate_failure_report as _chart_gate_failure_report
from src.commands.confirm_stages.draft_loaders import require_retained_chart_freshness as _require_retained_chart_freshness
from src.commands.confirm_stages.draft_loaders import load_confirm_overrides as _load_confirm_overrides  # noqa: F401
from src.commands.confirm_stages.draft_loaders import load_confirm_review_status as _load_confirm_review_status
from src.commands.confirm_stages.draft_loaders import ConfirmDraftManifest, load_confirm_draft_manifest as _load_confirm_draft_manifest
from src.commands.confirm_stages.confirmation_candidate import confirm_ready_command as confirm_ready_command, decode_choice as _decode_choice, has_unresolved_override_risks as _has_unresolved_override_risks, load_confirm_preflight as _load_confirm_preflight, prepare_confirmation_candidate as _prepare_confirmation_candidate, render_ready_result as render_ready_result, revalidate_confirmation_candidate  # noqa: PLC0414
from src.commands.confirm_stages.draft_loaders import load_draft_state as _load_draft_state  # noqa: F401
from src.commands.confirm_stages.draft_loaders import load_readiness_gate_settings as _load_readiness_gate_settings
from src.commands.confirm_stages.validation import build_stale_proposed_decision_warnings as _build_stale_proposed_decision_warnings
from src.commands.confirm_stages.validation import validate_decision_strip_ack as _validate_decision_strip_ack_impl
from src.commands.confirm_stages.validation import evaluate_stale_approvals as _evaluate_stale_approvals
from src.commands.confirm_stages.validation import read_confirming_author as _read_confirming_author  # noqa: F401
from src.commands.confirm_stages.claim_resolution import resolve_confirm_claim_extraction as _resolve_confirm_claim_extraction
from src.commands.confirm_stages.claim_resolution import prepare_confirm_claim_extraction_for_v2 as _prepare_confirm_claim_extraction_for_v2
from src.commands.confirm_stages.claim_resolution import evaluate_claim_extraction_calibration_gate as _evaluate_claim_extraction_calibration_gate
from src.commands.confirm_stages.claim_resolution import evaluate_claim_evidence_gate as _evaluate_claim_evidence_gate
from src.commands.confirm_stages.claim_resolution import record_confirmed_claims_for_v2 as _record_confirmed_claims_for_v2_impl
from src.commands.confirm_stages.baseline_followthrough import apply_baseline_followthrough as _apply_baseline_followthrough
from src.commands.confirm_stages.archive_transaction import evidence_fence_resources as _evidence_fence_resources
from src.commands.confirm_stages.archive_transaction import execute_archive_transaction as _execute_archive_transaction_impl  # noqa: F401
from src.commands.confirm_stages.archive_transaction import revalidate_evidence as _revalidate_evidence
from src.commands.confirm_stages.recovery import ConfirmFollowthrough, commit_confirmation as _commit_confirmation, resume_confirmation
from src.commands.confirm_stages.signal_metrics import compute_provenance_confidence as _compute_provenance_confidence
from src.commands.confirm_stages.signal_metrics import compute_source_health_pct as _compute_source_health_pct
from src.commands.confirm_stages.optimization_proposals import write_optimization_proposals as _write_optimization_proposals
from src.commands.confirm_stages.post_confirm_artifacts import confirm_additional_failures as _confirm_additional_failures_impl
from src.commands.confirm_stages.post_confirm_artifacts import record_governed_feedback_for_v2 as _record_governed_feedback_for_v2_impl
from src.commands.confirm_stages.post_confirm_artifacts import record_ncfl_proposals as _record_ncfl_proposals_impl
from src.commands.confirm_stages.post_confirm_artifacts import record_review_tracking as _record_review_tracking_impl
from src.commands.confirm_stages.post_confirm_artifacts import record_workstream_associations as _record_workstream_associations_impl
from src.commands.confirm_stages.post_confirm_support import build_confirmed_eml_bytes as _build_confirmed_eml_bytes_impl
from src.commands.confirm_stages.post_confirm_support import add_chart_index, render_confirm_json, render_confirm_result
from src.commands.confirm_stages.post_confirm_support import collect_chart_cache_entries as _collect_chart_cache_entries
from src.commands.confirm_stages.post_confirm_support import load_draft_continuation_contract_path as _load_draft_continuation_contract_path_impl
from src.commands.confirm_stages.post_confirm_support import next_issue_narrative_templates as _next_issue_narrative_templates_impl
from src.commands.confirm_stages.post_confirm_support import next_issue_number as _next_issue_number_impl
from src.commands.confirm_stages.post_confirm_support import write_context_snapshot_for_issue as _write_context_snapshot_for_issue
from src.commands.confirm_stages.facade_support import (
    ConfirmResult,
    assert_state_authority_for_confirm as _assert_state_authority_for_confirm,  # noqa: F401
    emit_source_health_alerts_best_effort as _emit_source_health_alerts_best_effort,
    preflight_confirm_workspace as _preflight_confirm_workspace, recover_confirm_staging,
    validate_decision_strip_ack as _validate_decision_strip_ack,
)
from src.commands.confirm_stages.weekly_summary_card import post_confirm_weekly_summary_card as _post_confirm_weekly_summary_card  # noqa: F401
from src.commands.confirm_stages.weekly_summary_card import validate_weekly_summary_card_request as _validate_weekly_summary_card_request  # noqa: F401
from src.commands.doctor_checks.semantic_index_checks import semantic_index_enabled as _semantic_index_enabled
from src.commands.report_email import _build_email_preheader, _build_email_subject
from src.commands.report_narratives import _active_workstream_blurbs, _workstream_narrative_warnings
from src.commands.report_prose_support import confirm_empty_workstreams, confirm_narrative_history, confirm_narrative_templates, confirm_workstream_citations, dashboard_chapter_notes, emit_confirm_prose_checks, forecast_workstreams
from src.core.analytics_store import load_contradiction_state
from src.core.archive_store import archive_integrity_waived, find_archive_index_inconsistencies, find_latest_confirmed_entry, read_archive_index, read_vitality_history
from src.core.archive_store import ConfirmedIssueArchivePaths
from src.core.archive_store import verify_archive_integrity
from src.core.archive_store import write_confirmed_issue
from src.core.chart_cache_store import load_chart_cache
from src.core.context_gap_store import append_context_gap
from src.core.attribution_engine import build_inline_citations
from src.core.authored_ado_citations import augment_workstream_ado_citations, build_authored_ado_citations, merge_citations
from src.core.analytics_store import record_gate_failures_from_report
from src.core.ban_list_validator import find_ban_list_violations
from src.core.claim_tracker import ClaimExtractionResult
from src.core.alerts import append_or_suppress_alert, surface_alert_banner as _surface_alert_banner
from src.core.config_loader import EDITIONS_ROOT as _CONFIRM_EDITIONS_ROOT, PROGRAMS_ROOT as _CONFIRM_PROGRAMS_ROOT, REPORTS_ROOT, load_bundle
from src.core.continuation_contract import build_bridge_section_roster_ids, build_continuation_contract, fill_empty_workstream_gaps
from src.core.delta_engine import build_deltas
from src.core.edition_resolver import get_program_output_dir, resolve_edition, resolve_edition_paths as _resolve_edition_paths
from src.core.effective_completeness import ado_population_known, parse_effective_completeness, source_completeness_notice
from src.core.evidence_engine import build_evidence
from src.core.exceptions import ConfigError, ConfirmError, StateError as _AlertStateError
from src.core.workspace_paths import REPO_ROOT, resolve_report_workspace_roots, validate_report_workspace
from src.core.forecast_engine import build_forecast_assessment
from src.core.freshness_engine import build_freshness_report
from src.core.hygiene_engine import evaluate_hygiene
from src.core.html_renderer import HTMLRenderer, RenderContext
from src.core.manifest_writer import build_run_manifest, hash_jsonable
from src.core.narrative_store import build_workstream_narrative_history
from src.core.notification_state_store import load_latest_notification_state
from src.core.models import Confidence, EditionType, ProgramContext, ReportData, ReviewState
from src.core.models import ReviewStatus, RiskLevel, RunManifest, Snapshot, WorkItem
from src.core.narrative_store import find_unresolved_scaffold_placeholders, get_narratives_dir, load_narratives, reset_narratives_for_next_issue, strip_scaffold_comments
from src.core.overrides_store import OverridesDocument, get_overrides_path, reset_overrides_for_next_issue
from src.core.quality_gates import QualityGateReport, combine_gate_reports, evaluate_bridge_gates, evaluate_continuity_gates, evaluate_context_integrity_gates, evaluate_phase_1a_gates
from src.core.quality_gates import evaluate_phase_1b_gates, evaluate_phase_1c_gates, evaluate_contradiction_gate, evaluate_program_fact_drift_from_draft, evaluate_readiness_gates, evaluate_source_health_gates
from src.core.quality_gates import evaluate_workiq_confirm_gates
from src.core.quality_gates.state_authority import StateAuthorityAmbiguousError, assert_state_authority_or_raise
from src.core.review_status_store import get_review_status_path, load_review_status, reset_review_status
from src.core.section_proposal_store import load_proposals
from src.core.section_proposal_store import load_stale_claim_ids
from src.core.signal_review import signal_is_approved_for_evidence
from src.core.signal_classification import signal_class as _get_signal_class
from src.core.risk_register_engine import upsert_risk_from_signal as _upsert_risk_from_signal
from src.core.risk_register_engine import preview_risk_upserts_from_signals as _preview_risk_upserts_from_signals
from src.core.risk_register_engine import compute_risk_delta_preview_hash as _compute_risk_delta_preview_hash
from src.core.risk_register_engine import RiskDeltaPreviewEntry
from src.core.gather_run_manifest import validate_pinned_gather_run as _validate_pinned_gather_run
from src.core.semantic_index import mark_semantic_index_dirty, update_archive_semantic_index_for_issue
from src.core.slice_contract_loader import load_slice_contract_for_edition
from src.core.source_health import source_health_function_name_for_edition
from src.core.source_waiver_store import load_source_waivers
from src.core.snapshot_store import ARCHIVE_ROOT, FOLLOWTHROUGH_RECORD, get_archive_root, read_snapshot, write_confirmed
from src.core.store_factory import build_signal_store_for_program_id
from src.core.teams_renderer import TeamsRenderer
from src.core.trusted_baseline_store import load_trusted_baseline
from src.core.trusted_baseline_store import load_trusted_baseline_issue
from src.core.verbosity_enforcer import enforce_verbosity
from src.core.confirmation_policy import blockers as _confirmation_blockers, force_record, force_results, parse_forces, require_version, timestamp, validate_choice, validate_forces
from src.core.view_models import EditionMeta, WorkstreamData
from src.core.workspace_lease import suppress_capture_fence_writes
from src.core.gather_state_store import load_gather_state
from src.core.models_v2 import SectionRevisionStatus, Signal, SignalClass
from src.commands.report import _ado_item_base_url, _build_auto_suggested_top_items, _build_continuity_deltas
from src.commands.report import _build_health_summary, _build_item_urls, _build_model_program_context, _build_exec_summary_text
from src.commands.report import _build_scorecard_data, _build_scorecard_packets, _build_snapshot, _build_top_items, _compute_read_time_minutes
from src.commands.report import _build_newsletter_narrative_covered_item_ids, _build_newsletter_scoped_items
from src.commands.report import _build_v2_vitality_snapshot, _compute_healthy_streak
from src.commands.report import _active_chapter_notes, _build_chapter_templates, _build_continuity_render_data
from src.commands.report import _runtime_db_root_for_reports
from src.commands.report import _build_workstream_data, _build_workstream_templates, _count_new_high_dimensions, _decision_strip_ack_required
from src.commands.report import _build_continuity_exec_summary_template, _build_exec_summary_template, _format_edition_title, _format_prior_date_label, _group_scorecard_deltas, _resolve_forwarding_context, _subject_signal
from src.commands.report import _has_usable_continuity_baseline, _load_previous_snapshot, _read_git_sha
from src.commands.report_lookback import build_lookback_ban_list_inputs
from src.commands.report import _is_continuity_layout, _visible_continuity_chapters, _visible_detail_section_ids
from src.commands.report import _write_output_json, _write_output_text
from src.core.vitality_reporting import build_vitality_archive_entry, build_vitality_section, vitality_settings_from_program


def _confirm_additional_failures(
    *,
    overrides_document: OverridesDocument,
    report: ReportData,
    workstream_data: tuple[WorkstreamData, ...],
    manifest: RunManifest,
    ack_forecast: bool,
    unresolved_scaffold_placeholders: dict[str, tuple[str, ...]],
) -> tuple[str, ...]:
    return _confirm_additional_failures_impl(
        overrides_document=overrides_document,
        report=report,
        workstream_data=workstream_data,
        manifest=manifest,
        ack_forecast=ack_forecast,
        unresolved_scaffold_placeholders=unresolved_scaffold_placeholders,
        build_top_items_fn=_build_top_items,
        count_new_high_dimensions_fn=_count_new_high_dimensions,
        decision_strip_ack_required_fn=_decision_strip_ack_required,
        validate_decision_strip_ack_fn=_validate_decision_strip_ack,
        risk_level_high=RiskLevel.HIGH,
        risk_level_blocked=RiskLevel.BLOCKED,
    )


def confirm_command(
    edition: str = typer.Option(..., "--edition", help="Edition name, e.g. myprogram_weekly."),
    issue: Annotated[int | None, typer.Option("--issue", help="Issue number to confirm. Defaults to next issue after archive index.")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Validate and show what would be confirmed without archive writes.")] = False,
    force: Annotated[bool, typer.Option("--force", help="Override forceable gates such as freshness while keeping hard blocks enforced.")] = False,
    ack_forecast: Annotated[bool, typer.Option("--ack-forecast", help="Acknowledge an enabled forecast before confirming.")] = False,
    ack_stale_approval: Annotated[bool, typer.Option("--ack-stale-approval", help="Acknowledge a stale approval after reviewing the updated ADO data.")] = False,
    untrusted: Annotated[bool, typer.Option("--untrusted", help="Archive the issue without advancing the trusted continuity baseline.")] = False,
    reason: Annotated[str | None, typer.Option("--reason", help="Reason for confirming with --untrusted.")] = None,
    legacy_regex_extractor: Annotated[bool, typer.Option("--legacy-regex-extractor", help="Force the legacy regex claim extractor instead of the AI claim extractor.")] = False,
    use_structured_runner: Annotated[bool, typer.Option("--structured-runner", help="Opt into the W1.6 structured claim extractor; legacy/default claim extraction remains unchanged.")] = False,
    post_weekly_summary_card: Annotated[bool, typer.Option("--post-weekly-summary-card", help="Compatibility flag; real confirmation never posts to Teams.")] = False,
    skip_ncfl: Annotated[bool, typer.Option("--skip-ncfl", help="Skip best-effort NCFL proposal extraction after confirm.")] = False,
    version: Annotated[str | None, typer.Option("--version", help="Exact version hash shown to the owner.")] = None,
    choice: Annotated[str | None, typer.Option("--choice", help="JSON record of the owner choice in chat.")] = None,
    force_gate: Annotated[list[str] | None, typer.Option("--force-gate", help="Named force: GATE:REASON (repeatable).")] = None,
    format: Annotated[str, typer.Option("--format", help="Output format: human or json.")] = "human",
) -> None:
    programs_root, _reports_root, archive_root = _preflight_confirm_workspace()
    if untrusted and (reason is None or not reason.strip()):
        raise typer.BadParameter("--reason is required when --untrusted is used.")
    if not untrusted and reason is not None:
        raise typer.BadParameter("--reason is only supported with --untrusted.")

    try:
        _ed_paths = _resolve_edition_paths(edition, editions_root=_CONFIRM_EDITIONS_ROOT, programs_root=_CONFIRM_PROGRAMS_ROOT)
        if _ed_paths is not None:
            _confirm_banner = _surface_alert_banner(_ed_paths.program_id, programs_root=_CONFIRM_PROGRAMS_ROOT)
            if _confirm_banner is not None:
                typer.echo(_confirm_banner, err=True)
    except (OSError, _AlertStateError, ValueError):
        pass

    def run_confirm(*, ack_forecast_flag: bool, ack_stale_approval_flag: bool) -> ConfirmResult:
        try:
            return confirm_issue(
                edition_name=edition,
                issue_number=resolved_issue,
                dry_run=dry_run,
                force=force,
                ack_forecast=ack_forecast_flag,
                ack_stale_approval=ack_stale_approval_flag,
                untrusted=untrusted,
                untrusted_reason=reason,
                legacy_regex_extractor=legacy_regex_extractor, post_weekly_summary_card=post_weekly_summary_card,
                skip_ncfl=skip_ncfl, use_structured_runner=use_structured_runner,
                version=version, choice=_decode_choice(choice), force_gate=tuple(force_gate or ()),
            )
        except _ChartFreshnessExpired as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(code=3) from exc
        except ConfigError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(code=2) from exc
        except ConfirmError as exc:
            typer.echo(str(exc))
            raise typer.Exit(code=2) from exc

    archive_index = read_archive_index(edition, archive_root=archive_root, programs_root=programs_root)
    resolved_issue = issue if issue is not None else _next_issue_number_impl(archive_index)
    already_confirmed = any(entry.issue_number == resolved_issue and entry.kind == "confirmed" for entry in archive_index.issues)
    can_resume = not dry_run and already_confirmed and (get_archive_root(edition, archive_root, programs_root=programs_root) / "staging" / FOLLOWTHROUGH_RECORD).is_file()
    if not dry_run and (not already_confirmed or can_resume):
        try:
            validate_choice(_decode_choice(choice), edition=edition, issue=resolved_issue, version=version)
            recover_confirm_staging(edition, resolved_issue, archive_root, programs_root=programs_root)
        except ConfirmError as exc:
            typer.echo(str(exc))
            raise typer.Exit(code=2) from exc
    # WS-1 §9a P1: archive integrity pre-flight — blocks dangling refs before writing a new confirmed entry.
    if not archive_integrity_waived():
        _ai_result = verify_archive_integrity(edition, archive_root=archive_root)
        if not _ai_result.ok:
            typer.echo(
                f"[ARCHIVE INTEGRITY FAILURE] {len(_ai_result.inconsistencies)} inconsistency/ies found "
                f"in the {edition!r} archive:\n"
                + "\n".join(f"  - {i}" for i in _ai_result.inconsistencies)
                + "\nFix with: python scripts/reconcile_archive_index.py --edition "
                + edition
                + " --strategy readd --dry-run\n"
                + "Bypass (not recommended): VERTEX_ARCHIVE_INTEGRITY_WAIVER=1 vertex confirm ...",
                err=True,
            )
            raise typer.Exit(code=3)
    if already_confirmed and not can_resume:
        typer.echo(
            f"Issue {resolved_issue:03d} is already confirmed in the archive index for {edition}; no new manifest was written."
        )
        raise typer.Exit(code=1)
    if issue is None and dry_run:
        latest_confirmed_entry = find_latest_confirmed_entry(archive_index)
        last_confirmed = latest_confirmed_entry.issue_number if latest_confirmed_entry is not None else 0
        if not typer.confirm(
            f"About to confirm Issue {resolved_issue:03d}. Archive shows last confirmed was Issue {last_confirmed:03d}. Continue?",
            default=True,
        ):
            raise typer.Exit(code=1)

    resolved_ack_forecast = ack_forecast
    resolved_ack_stale_approval = ack_stale_approval

    result = run_confirm(
        ack_forecast_flag=resolved_ack_forecast,
        ack_stale_approval_flag=resolved_ack_stale_approval,
    )

    if format == "json":
        render_confirm_json(result)
        raise typer.Exit(code=result.exit_code)
    render_confirm_result(result, edition=edition, dry_run=dry_run)


def confirm_issue(
    edition_name: str,
    issue_number: int,
    dry_run: bool = False,
    force: bool = False,
    ack_forecast: bool = False,
    ack_stale_approval: bool = False,
    untrusted: bool = False,
    untrusted_reason: str | None = None,
    legacy_regex_extractor: bool = False,
    post_weekly_summary_card: bool = False,
    skip_ncfl: bool = False,
    use_structured_runner: bool = False,
    reports_root: Path | None = None,
    archive_root: Path | None = None,
    output_root: Path | None = None,
    programs_root: Path | None = None,
    version: str | None = None,
    choice: dict[str, Any] | None = None,
    force_gate: tuple[str, ...] = (),
    candidate: bool = False,
    readiness: bool = False,
    emit_operator_checks: bool = True,
) -> ConfirmResult:
    arguments = dict(locals())
    if not dry_run:
        validate_choice(choice, edition=edition_name, issue=issue_number, version=version)
        parse_forces(force_gate)
        if force and not force_gate:
            raise ConfirmError("A real --force requires a named gate and reason; hard gates such as QG-8 cannot be forced.")
        if post_weekly_summary_card:
            raise ConfirmError("Weekly status confirmation never posts a Teams summary card.")
        if version is None:
            raise ConfirmError("A valid approved version hash is required.")
    if dry_run:
        return _confirm_issue_dry_run(arguments)
    roots = resolve_report_workspace_roots(
        programs_root or (_CONFIRM_PROGRAMS_ROOT if _CONFIRM_PROGRAMS_ROOT != REPO_ROOT / "programs" else None),
        reports_root, archive_root,
    )
    recovered = resume_confirmation(
        edition_name, issue_number, version, programs_root=roots[0], reports_root=roots[1], archive_root=roots[2],
    )
    if recovered is not None:
        return recovered
    with suppress_capture_fence_writes():
        preflight = _load_confirm_preflight(
            edition_name, issue_number, reports_root=reports_root, archive_root=archive_root,
            programs_root=programs_root, post_weekly_summary_card=post_weekly_summary_card, dry_run=False,
        )
        if any(entry.issue_number == issue_number and entry.kind == "confirmed" for entry in read_archive_index(edition_name, archive_root=preflight[2], programs_root=preflight[0]).issues):
            raise ConfirmError(f"Issue {issue_number} is already confirmed.")
    with database_read_snapshot():
        if _has_unresolved_override_risks(preflight[6]):
            arguments.update(dry_run=True, _preflight=preflight)
            return _confirm_issue_impl(**arguments)
    arguments["_preflight"] = preflight
    return _confirm_issue_impl(**arguments)

def _confirm_issue_dry_run(
    arguments: dict[str, Any],
) -> ConfirmResult:
    with database_read_snapshot():
        return _confirm_issue_impl(**arguments)

def _confirm_issue_impl(
    edition_name: str,
    issue_number: int,
    dry_run: bool = False,
    force: bool = False,
    ack_forecast: bool = False,
    ack_stale_approval: bool = False,
    untrusted: bool = False,
    untrusted_reason: str | None = None,
    legacy_regex_extractor: bool = False,
    post_weekly_summary_card: bool = False,
    skip_ncfl: bool = False,
    use_structured_runner: bool = False,
    reports_root: Path | None = None,
    archive_root: Path | None = None,
    output_root: Path | None = None,
    programs_root: Path | None = None,
    _preflight: tuple[Path, Path, Path, Any, dict[str, Any], ConfirmDraftManifest, OverridesDocument] | None = None,
    version: str | None = None,
    choice: dict[str, Any] | None = None,
    force_gate: tuple[str, ...] = (),
    candidate: bool = False,
    readiness: bool = False,
    emit_operator_checks: bool = True,
) -> ConfirmResult:
    preflight = _preflight or _load_confirm_preflight(
        edition_name, issue_number, reports_root=reports_root, archive_root=archive_root,
        programs_root=programs_root, post_weekly_summary_card=post_weekly_summary_card, dry_run=dry_run,
    )
    programs_root, resolved_reports_root, resolved_archive_root, bundle, draft_state, draft_manifest, overrides_document = preflight
    editions_root = programs_root.parent / "editions"
    artifact_root_kwargs = {"programs_root": programs_root} if getattr(bundle, "program_id", None) is not None else {}
    if dry_run and emit_operator_checks:
        emit_confirm_prose_checks(edition_name, issue_number, bundle, resolved_reports_root, resolved_archive_root, programs_root, artifact_root_kwargs, load_trusted_baseline_issue)
    review_bytes: list[bytes] = []
    artifacts = _build_confirm_artifacts(
        edition_name=edition_name,
        issue_number=issue_number,
        bundle=bundle,
        overrides_document=overrides_document,
        draft_state=draft_state,
        reports_root=resolved_reports_root,
        archive_root=resolved_archive_root,
        programs_root=programs_root,
        draft_manifest=draft_manifest,
        materialize_missing=not dry_run,
        **({"readiness": True} if readiness else {}), review_bytes=review_bytes,
    )

    try:
        # Claim extraction enriches the archive, but confirm must still proceed when the
        # optional AI path is unavailable or produces invalid output.
        extraction_result, extraction_mode, claim_extraction_warnings, calibration_record = (None, "regex", (), None) if readiness else _prepare_confirm_claim_extraction_for_v2(
            edition_name=edition_name,
            issue_number=issue_number,
            confirmed_at=artifacts[6].ado_data_as_of,
            reports_root=resolved_reports_root,
            items=artifacts[6].items,
            legacy_regex_extractor=legacy_regex_extractor or candidate,
            use_structured_runner=use_structured_runner and not candidate,
            **artifact_root_kwargs,
        )
    except Exception as exc:
        extraction_result = None
        extraction_mode = "regex"
        calibration_record = None
        claim_extraction_warnings = (f"Claim tracker skipped: {exc}",)

    unresolved_risks = sorted(dimension.name for scorecard in overrides_document.scorecards for dimension in scorecard.dimensions if dimension.risk is None and not dimension.hide_from_scorecard)
    primary_qg_report = artifacts[0]
    if unresolved_risks:
        primary_qg_report = QualityGateReport(results=tuple(replace(result, passed=False, message=f"Missing risk levels for: {', '.join(unresolved_risks)}") if result.gate_id == "QG-8" else result for result in primary_qg_report.results))
    claim_report = (
        QualityGateReport(()) if readiness
        else _evaluate_claim_evidence_gate(extraction_result, items=artifacts[6].items)
    )
    qg_report = combine_gate_reports(primary_qg_report, _evaluate_claim_extraction_calibration_gate(calibration_record), claim_report)
    manifest = replace(artifacts[3], qg_results=qg_report.qg_results)

    if not dry_run and qg_report.failing_results:
        _gate_resolved_v2 = resolve_edition(
            edition_name,
            editions_root=programs_root.parent / "editions",
            programs_root=programs_root,
        )
        if _gate_resolved_v2 is not None:
            record_gate_failures_from_report(
                _gate_resolved_v2.program.id,
                gate_report=qg_report,
                edition_id=edition_name,
                programs_root=programs_root,
            )

    forces = parse_forces(force_gate)
    if force and not dry_run and not forces:
        raise ConfirmError("A real --force requires a named gate and reason.")
    advisory_results = tuple(
        result
        for result in qg_report.failing_results
        if result.exit_code <= 1
    )
    if dry_run and force and not forces:
        forced_results = tuple(result for result in qg_report.failing_results if result.exit_code > 1 and result.forceable and result.gate_id != "QG-3")
        blocking_results = tuple(result for result in qg_report.failing_results if result.exit_code > 1 and (not result.forceable or result.gate_id == "QG-3"))
    else:
        forced_results, blocking_results = force_results(qg_report.failing_results, forces)
    if forces.get("QG-1") == "ADO_DATE_UNVERIFIED":
        from src.core.confirmation_policy import gate_details
        overdue = next((gate for gate in qg_report.failing_results if gate.gate_id == "QG-9"), None)
        freshness = next((gate for gate in qg_report.failing_results if gate.gate_id == "QG-1"), None)
        if overdue is None or freshness is None or not {item["id"] for item in gate_details(freshness, artifacts[6], programs_root)} <= {item["id"] for item in gate_details(overdue, artifacts[6], programs_root)}:
            raise ConfirmError("ADO_DATE_UNVERIFIED on QG-1 requires the same overdue IDs on QG-9.")
    if forces.get("QG-15"):
        from src.core.confirmation_policy import gate_details
        action_gate = next(gate for gate in qg_report.failing_results if gate.gate_id == "QG-15")
        if any(not row.get("owner") or row["owner"].lower() == "unknown" for row in gate_details(action_gate, artifacts[6], programs_root)):
            raise ConfirmError("ACTION_DATE_MISSING requires a named action owner.")
    current_draft_manifest_id = draft_manifest.manifest_id
    evidence_window_start = artifacts[6].ado_data_as_of - __import__("datetime", fromlist=["timedelta"]).timedelta(days=bundle.config.ado.date_window_days)
    evidence_by_item = {
        item.id: build_evidence(item, evidence_window_start, artifacts[6].ado_data_as_of)
        for item in artifacts[6].items
    }
    stale_warnings, stale_failures, stale_override_applied = _evaluate_stale_approvals(
        review_status=artifacts[6].review_status,
        report=artifacts[6],
        workstream_data=artifacts[7],
        evidence_by_item=evidence_by_item,
        current_manifest_id=current_draft_manifest_id,
        ack_stale_approval=ack_stale_approval,
    )
    if stale_override_applied:
        manifest = replace(
            manifest,
            metadata={
                **manifest.metadata,
                "overrode_stale_approval": True,
                "override_method": "interactive_confirm",
            },
        )
    extra_failures = _confirm_additional_failures(
        overrides_document=overrides_document,
        report=artifacts[6],
        workstream_data=artifacts[7],
        manifest=manifest,
        ack_forecast=ack_forecast,
        unresolved_scaffold_placeholders=find_unresolved_scaffold_placeholders(
            edition_name,
            issue_number,
            reports_root=resolved_reports_root, removed_sections=set(overrides_document.removed_sections),
            **artifact_root_kwargs,
        ),
    )
    decision_warnings = _build_stale_proposed_decision_warnings(
        edition_name=edition_name,
        as_of=artifacts[6].ado_data_as_of.date(),
        reports_root=resolved_reports_root,
        **artifact_root_kwargs,
    )
    # D-17/ARM-GATHER-11 (AG-6.2): reject a pinned gather run that is invalid,
    # stale, or PARTIAL scope -- before either a dry-run preview or a real
    # archive transaction proceeds. Applies to both paths identically so a
    # dry-run pass is a trustworthy predictor of the real confirm (AG-6.5).
    _lineage_resolved_v2 = resolve_edition(
        edition_name,
        editions_root=editions_root,
        programs_root=programs_root,
    )
    _lineage_program_id = _lineage_resolved_v2.program.id if _lineage_resolved_v2 is not None else None
    gather_run_failures = (
        _validate_pinned_gather_run(
            _lineage_program_id,
            gather_run_id=draft_state.get("gather_run_id"),
            gather_run_hash=draft_state.get("gather_run_hash"),
            programs_root=programs_root,
        )
        if _lineage_program_id is not None
        else ()
    )
    failures = tuple(result.message for result in blocking_results) + extra_failures + stale_failures + gather_run_failures
    warnings = (
        artifacts[1]
        + claim_extraction_warnings
        + tuple(result.message for result in advisory_results)
        + tuple(f"Forced past {result.gate_id}: {result.message}" for result in forced_results)
        + stale_warnings
        + decision_warnings
        + draft_manifest.verdict_warnings
    )
    warnings += (source_notice,) if (source_notice := source_completeness_notice(artifacts[6].source_completeness)) is not None else ()
    candidate_data = None
    confirmed_eml_bytes = confirmed_html_bytes = confirmed_md_bytes = None
    if candidate or readiness or not dry_run or version is not None:
        candidate_data = _prepare_confirmation_candidate(
            edition_name, issue_number, bundle, draft_state, draft_manifest, artifacts, forced_results, forces, failures, programs_root, review_bytes=review_bytes,
            write=candidate, reports_root=resolved_reports_root,
        )
        if not dry_run or version is not None:
            require_version(version, candidate_data["version"])
        if not dry_run:
            approved_bytes: dict[str, bytes] = {}
            for name in ("html", "md", "eml"):
                path = Path(candidate_data[f"{name}_path"])
                if not path.is_file():
                    raise ConfirmError("The confirmation version changed since the owner saw it; review the new version.")
                content = path.read_bytes()
                if content != candidate_data[f"{name}_bytes"]:
                    raise ConfirmError("The confirmation version changed since the owner saw it; review the new version.")
                approved_bytes[name] = content
            confirmed_html_bytes, confirmed_md_bytes, confirmed_eml_bytes = (approved_bytes[name] for name in ("html", "md", "eml"))
            recorded_choice = validate_choice(choice, edition=edition_name, issue=issue_number, version=candidate_data["version"])
            recorded_choice["preview_directory"] = Path(candidate_data["html_path"]).parent.name
            if forces:
                validate_forces(forces, qg_report.failing_results, now=datetime.now(timezone.utc), decided_at=timestamp(recorded_choice["when"]))  # noqa: UP017
                manifest = replace(manifest, metadata={**manifest.metadata, "operator_force": force_record(
                    forces, qg_report.failing_results, artifacts[6], actor=recorded_choice["who"],
                    decided_at=timestamp(recorded_choice["when"]), version=candidate_data["version"], programs_root=programs_root,
                )})
            from src.core.manifest_writer import hash_content
            manifest = replace(manifest, html_hash=hash_content(confirmed_html_bytes), md_hash=hash_content(confirmed_md_bytes),
                               metadata={**manifest.metadata, "owner_choice": recorded_choice, "confirmation_version": candidate_data["version"],
                                         "eml_hash": hash_content(confirmed_eml_bytes)})
            artifacts = (*artifacts[:4], candidate_data["html_bytes"].decode("utf-8"), candidate_data["md_bytes"].decode("utf-8"), *artifacts[6:])
        else:
            rows = _confirmation_blockers(qg_report.failing_results, artifacts[6], failures, forces, programs_root)
            for row in rows:
                if row.get("gate") == "QG-3":
                    titles = {"exec_summary": "Executive summary"}
                    if _lineage_resolved_v2 is not None:
                        titles.update({f"ws:{workstream.id}": workstream.name for workstream in _lineage_resolved_v2.workstreams})
                    row["sections"] = [titles.get(section, section.removeprefix("ws:").replace("_", " ").capitalize()) for section in row["sections"]]
            candidate_data["blockers"] = [row for row in rows if not row["selected"]]
            candidate_data["exceptions"] = [row for row in rows if row["selected"]]
            claim_check = "not checked yet" if readiness else "failed" if claim_report.failing_results else "passed"
            if not readiness and extraction_result is None and claim_extraction_warnings:
                claim_check = "unavailable"
            candidate_data["claim_check"] = claim_check
            candidate_data["passed"] = not failures and claim_check == "passed"
        for name in ("html", "md", "eml"):
            candidate_data.pop(f"{name}_bytes")
    if failures:
        return ConfirmResult(
            issue_number=issue_number,
            next_issue_number=issue_number + 1,
            exit_code=max((result.exit_code for result in blocking_results), default=3),
            snapshot=artifacts[2],
            manifest=manifest,
            archive_paths=None,
            failures=failures,
            warnings=warnings,
            candidate=candidate_data,
        )

    if dry_run:
        # D-17/ARM-GATHER-11 (AG-6.3): compute a hash-bound risk-register
        # delta preview -- what upsert_risk_from_signal would do for each
        # currently-approved RISK-class signal -- without mutating
        # risk_register.yaml. Reuses the exact matching decision
        # (_decide_risk_upsert) the real archive transaction's upsert loop
        # calls, so it can never drift from what a real confirm would do.
        risk_delta_preview: tuple[RiskDeltaPreviewEntry, ...] = ()
        risk_delta_preview_hash: str | None = None
        if _lineage_program_id is not None:
            _preview_data_as_of = _parse_datetime_required(draft_state["ado_data_as_of"])
            _preview_evidence_window_start = _preview_data_as_of - __import__("datetime", fromlist=["timedelta"]).timedelta(
                days=bundle.config.ado.date_window_days
            )
            _preview_signal_store = build_signal_store_for_program_id(_lineage_program_id, programs_root=programs_root)
            _preview_journal_signals = _preview_signal_store.read(_lineage_program_id, end=_preview_data_as_of)
            _preview_review_states = _preview_signal_store.read_reviews(_lineage_program_id)
            _preview_risk_signals = tuple(
                (signal.id, signal.text or "", tuple(signal.entity_refs or ()), getattr(signal, "workstream_id", None))
                for signal in _preview_journal_signals
                if signal.timestamp >= _preview_evidence_window_start
                and signal_is_approved_for_evidence(signal, _preview_review_states)
                and _get_signal_class(signal) == SignalClass.RISK
            )
            risk_delta_preview = _preview_risk_upserts_from_signals(
                _lineage_program_id,
                _preview_risk_signals,
                programs_root=programs_root,
            )
            risk_delta_preview_hash = _compute_risk_delta_preview_hash(risk_delta_preview)
        return ConfirmResult(
            issue_number=issue_number,
            next_issue_number=issue_number + 1,
            exit_code=0,
            snapshot=artifacts[2],
            manifest=manifest,
            archive_paths=None,
            failures=(),
            warnings=warnings,
            risk_delta_preview=risk_delta_preview,
            risk_delta_preview_hash=risk_delta_preview_hash,
            candidate=candidate_data,
        )

    review_status_path = get_review_status_path(
        edition_name, reports_root=resolved_reports_root, **artifact_root_kwargs,
    )
    narrative_dir = get_narratives_dir(
        edition_name, issue_number, reports_root=resolved_reports_root, **artifact_root_kwargs,
    )

    # Reuse the resolution already performed above for gather-run-lineage
    # validation instead of resolving the edition a second time.
    resolved_v2 = _lineage_resolved_v2
    program_id = _lineage_program_id
    kusto_sections = _deserialize_kusto_sections(tuple(draft_state.get("kusto_sections", [])))
    data_as_of = _parse_datetime_required(draft_state["ado_data_as_of"])
    evidence_window_start = data_as_of - __import__("datetime", fromlist=["timedelta"]).timedelta(days=bundle.config.ado.date_window_days)
    journal_signals: tuple[Signal, ...] = ()
    approved_signals: tuple[Signal, ...] = ()
    if program_id is not None:
        signal_store = build_signal_store_for_program_id(program_id, programs_root=programs_root)
        journal_signals = signal_store.read(
            program_id,
            end=data_as_of,
        )
        review_states = signal_store.read_reviews(program_id)
        approved_signals = tuple(
            signal
            for signal in journal_signals
            if signal.timestamp >= evidence_window_start
            and signal_is_approved_for_evidence(signal, review_states)
        )
    confirmed_at = datetime.now(timezone.utc)
    confirmed_by = recorded_choice["who"]
    manifest = replace(
        manifest,
        metadata={
            **manifest.metadata,
            "confirmed_at": confirmed_at.isoformat(),
            "confirmed_by": confirmed_by,
            "untrusted": untrusted,
            "untrusted_reason": (untrusted_reason.strip() if untrusted_reason is not None else None),
        },
        qg_results=qg_report.qg_results,
    )
    vitality_settings = None
    vitality_archive_entry = None
    if artifacts[8] is not None:
        if resolved_v2 is not None:
            vitality_settings = vitality_settings_from_program(resolved_v2.raw_program)
            vitality_archive_entry = build_vitality_archive_entry(
                artifacts[8],
                issue_number=issue_number,
                confirmed_at=confirmed_at,
                include_per_owner=bool(vitality_settings and vitality_settings.vitality_archive_per_person),
                leakage_signal_threshold=(vitality_settings.sparse_workiq_threshold if vitality_settings is not None else 5),
            )

    # P4-3: collect chart cache entries for all chart-image kusto sections
    chart_cache_entries = _collect_chart_cache_entries(
        program_id, kusto_sections, programs_root=programs_root, load_chart_cache_fn=load_chart_cache,
    )

    # P4-3: enrich manifest with chart index entries per spec R3-054
    if chart_cache_entries:
        manifest = add_chart_index(manifest, chart_cache_entries, kusto_sections)

    fact_db_root = _runtime_db_root_for_reports(resolved_reports_root)
    effective_family_modes = (
        draft_manifest.run_evidence_snapshot.effective_family_modes
        if draft_manifest.run_evidence_snapshot is not None else None
    )
    evidence_fence_resources = _evidence_fence_resources(
        program_id=program_id, programs_root=programs_root, draft_state=draft_state,
        db_root=fact_db_root, effective_family_modes=effective_family_modes,
    )

    def revalidate_evidence() -> None:
        _revalidate_evidence(
            edition_name=edition_name, issue_number=issue_number,
            reports_root=resolved_reports_root, programs_root=programs_root,
            program_id=program_id, draft_state=draft_state,
            draft_manifest=draft_manifest, db_root=fact_db_root,
            effective_family_modes=effective_family_modes,
            load_bundle_fn=load_bundle, hash_jsonable_fn=hash_jsonable,
            evaluate_fact_drift_fn=evaluate_program_fact_drift_from_draft,
            validate_pinned_gather_run_fn=_validate_pinned_gather_run,
        )
        _require_retained_chart_freshness(draft_manifest, draft_state, datetime.now(timezone.utc))

    followthrough = ConfirmFollowthrough(
        report=artifacts[6],
        draft_state={key: draft_state[key] for key in ("exec_summary_text", "workstream_blurbs", "kusto_sections", "gather_run_id") if key in draft_state},
        next_narratives=_next_issue_narrative_templates_impl(artifacts[6], bundle, is_continuity_layout_fn=_is_continuity_layout,
            carry_forward_prose=bundle.config.edition.carry_forward_prose),
        approved_signals=approved_signals,
        override_values=tuple(
            (dimension.name, dimension.risk.value)
            for scorecard in overrides_document.scorecards for dimension in scorecard.dimensions
            if dimension.risk is not None
        ),
        vitality=vitality_archive_entry, extraction_result=extraction_result, extraction_mode=extraction_mode,
        legacy_regex_extractor=legacy_regex_extractor, skip_ncfl=skip_ncfl, program_id=program_id,
    )
    return _commit_confirmation(
        followthrough, edition_name=edition_name, issue_number=issue_number, resolved_v2=resolved_v2,
        programs_root=programs_root, reports_root=resolved_reports_root, archive_root=resolved_archive_root,
        manifest=manifest, artifacts=artifacts,
        confirmed_at=confirmed_at,
        warnings=warnings,
        approved_signals=approved_signals,
        bundle=bundle,
        overrides_document=overrides_document,
        removed_sections=overrides_document.removed_sections,
        use_structured_runner=use_structured_runner and not candidate,
        vitality_archive_entry=vitality_archive_entry,
        chart_cache_entries=chart_cache_entries,
        review_status_path=review_status_path, review_status_bytes=review_bytes[0] if review_bytes else None, narrative_dir=narrative_dir, program_id=program_id,
        legacy_regex_extractor=legacy_regex_extractor,
        extraction_result=extraction_result,
        extraction_mode=extraction_mode,
        evidence_fence_resources=evidence_fence_resources,
        revalidate_evidence_fn=revalidate_evidence,
        revalidate_candidate_fn=(lambda: revalidate_confirmation_candidate(edition=edition_name, issue=issue_number, candidate=candidate_data, preflight=preflight, forces=forces, gates=qg_report.failing_results, choice=recorded_choice, archive_bytes=(confirmed_html_bytes, confirmed_md_bytes, confirmed_eml_bytes), snapshot_hash=hash_jsonable(artifacts[2]))) if not dry_run and candidate_data is not None and confirmed_html_bytes is not None and confirmed_md_bytes is not None and confirmed_eml_bytes is not None else None,
        build_confirmed_eml_bytes_fn=_build_confirmed_eml_bytes,
        confirmed_eml_bytes=confirmed_eml_bytes,
        confirmed_html_bytes=confirmed_html_bytes,
        confirmed_md_bytes=confirmed_md_bytes,
        write_confirmed_fn=write_confirmed,
        write_confirmed_issue_fn=write_confirmed_issue,
        get_overrides_path_fn=get_overrides_path,
        load_draft_continuation_contract_path_fn=_load_draft_continuation_contract_path,
        confirmed_by=confirmed_by or "",
    )


def _archive_followthrough_hooks() -> dict[str, Any]:
    return {
        "write_context_snapshot_for_issue_fn": _write_context_snapshot_for_issue,
        "record_confirmed_claims_for_v2_fn": _record_confirmed_claims_for_v2,
        "semantic_index_enabled_fn": _semantic_index_enabled,
        "update_archive_semantic_index_for_issue_fn": update_archive_semantic_index_for_issue,
        "mark_semantic_index_dirty_fn": mark_semantic_index_dirty,
        "write_optimization_proposals_fn": _write_optimization_proposals,
        "load_gather_state_fn": load_gather_state, "compute_source_health_pct_fn": _compute_source_health_pct,
        "compute_provenance_confidence_fn": _compute_provenance_confidence, "get_signal_class_fn": _get_signal_class,
        "upsert_risk_from_signal_fn": _upsert_risk_from_signal,
    }


def _complete_confirmation(
    *, edition_name: str, issue_number: int, resolved_v2: Any, programs_root: Path, reports_root: Path,
    archive_root: Path, state: ConfirmFollowthrough, manifest: RunManifest, snapshot: Snapshot,
    archive_paths: ConfirmedIssueArchivePaths, warnings: tuple[str, ...],
) -> ConfirmResult:
    confirmed_at = _parse_datetime_required(manifest.metadata["confirmed_at"])
    confirmed_by = manifest.metadata["confirmed_by"]
    artifact_root_kwargs = {"programs_root": programs_root} if resolved_v2 is not None else {}
    warnings = _apply_baseline_followthrough(
        edition_name=edition_name,
        issue_number=issue_number,
        confirmed_at=confirmed_at,
        confirmed_by=confirmed_by,
        warnings=warnings,
        archive_root=archive_root,
        editions_root=programs_root.parent / "editions",
        programs_root=programs_root,
        resolved_v2=resolved_v2,
        items=state.report.items,
        untrusted=manifest.metadata["untrusted"],
        untrusted_reason=manifest.metadata["untrusted_reason"],
    )
    next_issue_number = issue_number + 1
    next_overrides = reset_overrides_for_next_issue(
        edition=edition_name,
        next_issue_number=next_issue_number,
        confirmed_dimensions=snapshot.scorecards,
        reports_root=reports_root,
        **artifact_root_kwargs,
    )
    if next_overrides is None:
        warnings = warnings + ("Next-issue overrides already exist and were preserved without validation; review them before use.",)
    reset_narratives_for_next_issue(
        edition=edition_name,
        next_issue_number=next_issue_number,
        templates=state.next_narratives,
        reports_root=reports_root,
        **artifact_root_kwargs,
    )
    current_review = load_review_status(edition_name, reports_root, programs_root=artifact_root_kwargs.get("programs_root"))
    if current_review is None or current_review.issue_number < next_issue_number:
        reset_review_status(
            edition=edition_name, issue_number=next_issue_number,
            section_ids=tuple(section.section_id for section in state.report.review_status.sections),
            reports_root=reports_root, **artifact_root_kwargs,
        )

    review_tracking_path, review_tracking_summary, review_tracking_warning = _record_review_tracking_impl(
        edition_name=edition_name,
        issue_number=issue_number,
        draft_state=state.draft_state,
        report=state.report,
        programs_root=programs_root,
    )
    if review_tracking_warning is not None:
        warnings = warnings + (review_tracking_warning,)
    governed_feedback_path, governed_feedback_warning = _record_governed_feedback_for_v2_impl(
        edition_name=edition_name,
        issue_number=issue_number,
        draft_state=state.draft_state,
        report=state.report,
        confirmed_at=confirmed_at,
        confirmed_by=confirmed_by or "",
        reports_root=reports_root,
        **artifact_root_kwargs,
    )
    if governed_feedback_warning is not None:
        warnings = warnings + (governed_feedback_warning,)
    learning_md_path = None
    learning_json_path = None
    learning_summary = (
        f"Governed feedback: typed corrections recorded at {governed_feedback_path}."
        if governed_feedback_path is not None
        else None
    )

    workstream_association_log_path, workstream_association_warning = _record_workstream_associations_impl(
        edition_name=edition_name,
        issue_number=issue_number,
        program_id=(resolved_v2.program.id if resolved_v2 is not None else None),
        programs_root=programs_root,
        gather_run_id=state.draft_state.get("gather_run_id"),
    )
    if workstream_association_warning is not None:
        warnings = warnings + (workstream_association_warning,)

    if not state.skip_ncfl and resolved_v2 is not None:
        try:
            ncfl_path, ncfl_count = _record_ncfl_proposals_impl(
                edition_name=edition_name,
                issue_number=issue_number,
                program_id=resolved_v2.program.id,
                reports_root=reports_root,
                programs_root=programs_root,
            )
            if ncfl_path is not None:
                warnings = warnings + (
                    f"NCFL proposals staged: {ncfl_count} at {ncfl_path}",
                )
        except Exception as error:
            append_context_gap(
                feature="ncfl",
                program=resolved_v2.program.id,
                lane=None,
                field="ncfl_extraction_failed",
                severity="quality_degraded",
                message=(
                    f"NCFL proposals not generated for confirmed issue {issue_number:03d}: {error}. "
                    f"Re-run `vertex context extract --edition {edition_name} --issue {issue_number}`."
                ),
                impact_estimate="medium",
                programs_root=programs_root,
            )
            warnings = warnings + (
                f"NCFL proposal extraction skipped: {error}",
            )
    elif state.skip_ncfl and resolved_v2 is not None:
        append_context_gap(
            feature="ncfl",
            program=resolved_v2.program.id,
            lane=None,
            field="ncfl_skipped",
            severity="quality_degraded",
            message=(
                f"NCFL proposal extraction was explicitly skipped for confirmed issue {issue_number:03d}. "
                f"Re-run `vertex context extract --edition {edition_name} --issue {issue_number}` when ready."
            ),
            impact_estimate="low",
            programs_root=programs_root,
        )

    return ConfirmResult(
        issue_number=issue_number,
        next_issue_number=next_issue_number,
        exit_code=0,
        snapshot=snapshot,
        manifest=manifest,
        archive_paths=archive_paths,
        failures=(),
        warnings=warnings,
        review_tracking_path=review_tracking_path,
        review_tracking_summary=review_tracking_summary,
        learning_md_path=learning_md_path,
        learning_json_path=learning_json_path,
        learning_summary=learning_summary,
        workstream_association_log_path=workstream_association_log_path,
        next_issue_overrides_preserved=next_overrides is None,
    )


def _build_confirmed_eml_bytes(
    bundle,
    *,
    issue_number: int,
    as_of: datetime,
    html_body: str,
    markdown_body: str,
    suggested_subject: str,
    generated_at: datetime,
) -> bytes:
    return _build_confirmed_eml_bytes_impl(
        bundle,
        issue_number=issue_number,
        as_of=as_of,
        html_body=html_body,
        markdown_body=markdown_body,
        suggested_subject=suggested_subject,
        generated_at=generated_at,
        format_edition_title_fn=_format_edition_title,
    )


def _load_draft_continuation_contract_path(
    edition_name: str,
    issue_number: int,
    *,
    programs_root: Path | None = None,
) -> Path | None:
    return _load_draft_continuation_contract_path_impl(
        edition_name,
        issue_number,
        programs_root=programs_root,  # type: ignore[arg-type]
    )


def _record_confirmed_claims_for_v2(
    *,
    edition_name: str,
    issue_number: int,
    confirmed_at: datetime,
    reports_root: Path,
    items: tuple[WorkItem, ...],
    legacy_regex_extractor: bool = False,
    extraction_result: ClaimExtractionResult | None = None,
    extraction_mode: str = "regex",
    resolve_extraction_if_missing: bool = True,
    programs_root: Path | None = None,
    removed_sections: tuple[str, ...] = (),
    archive_root: Path | None = None,
    use_structured_runner: bool = False,
) -> tuple[str, ...]:
    return _record_confirmed_claims_for_v2_impl(
        edition_name=edition_name,
        issue_number=issue_number,
        confirmed_at=confirmed_at,
        reports_root=reports_root,
        items=items,
        legacy_regex_extractor=legacy_regex_extractor,
        extraction_result=extraction_result,
        extraction_mode=extraction_mode,
        resolve_extraction_if_missing=resolve_extraction_if_missing,
        removed_sections=removed_sections,
        archive_root=archive_root,
        use_structured_runner=use_structured_runner,
        **({"programs_root": programs_root} if programs_root is not None else {}),
    )


def _build_confirm_artifacts(
    edition_name: str,
    issue_number: int,
    bundle,
    overrides_document: OverridesDocument,
    draft_state: dict[str, Any],
    reports_root: Path,
    archive_root: Path,
    programs_root: Path | None = None,
    *,
    draft_manifest: ConfirmDraftManifest | None = None,
    materialize_missing: bool = True,
    readiness: bool = False, review_bytes: list[bytes] | None = None,
) -> tuple[QualityGateReport, tuple[str, ...], Snapshot, RunManifest, str, str, ReportData, tuple[WorkstreamData, ...], Any]:
    started_at = datetime.now(timezone.utc)
    programs_root = programs_root if programs_root is not None else _CONFIRM_PROGRAMS_ROOT
    validate_report_workspace(programs_root=programs_root, reports_root=reports_root, archive_root=archive_root)
    if draft_manifest is None:
        draft_manifest = _load_confirm_draft_manifest(edition_name, issue_number, draft_state=draft_state, programs_root=programs_root)
    draft_manifest.validate_scope(edition_name, issue_number, programs_root)
    editions_root = programs_root.parent / "editions"
    resolved_v2 = resolve_edition(
        edition_name,
        programs_root=programs_root,
    )
    program_id = resolved_v2.program.id if resolved_v2 is not None else None
    draft_manifest.require_bound_capture(program_id, draft_state)
    artifact_root_kwargs = {"programs_root": programs_root} if program_id is not None else {}
    resolved_workstreams = resolved_v2.workstreams if resolved_v2 is not None else ()
    resolved_scorecards = resolved_v2.scorecards if resolved_v2 is not None else ()
    items = _deserialize_items(tuple(draft_state.get("items", [])))
    kusto_sections = _deserialize_kusto_sections(tuple(draft_state.get("kusto_sections", [])))
    data_as_of = _parse_datetime_required(draft_state["ado_data_as_of"])
    trusted_baseline_issue_number = load_trusted_baseline_issue(
        edition_name,
        programs_root=programs_root,
    )
    previous_snapshot, previous_issue_number = _load_previous_snapshot(
        edition_name=edition_name,
        issue_number=issue_number,
        archive_root=archive_root,
        trusted_issue_number=trusted_baseline_issue_number,
    )
    evidence_window_start = data_as_of - __import__("datetime", fromlist=["timedelta"]).timedelta(days=bundle.config.ado.date_window_days)
    journal_signals: tuple[Signal, ...] = ()
    approved_signals: tuple[Signal, ...] = ()
    if program_id is not None:
        signal_store = build_signal_store_for_program_id(program_id, programs_root=programs_root)
        journal_signals = signal_store.read(
            program_id,
            end=data_as_of,
        )
        review_states = signal_store.read_reviews(program_id)
        approved_signals = tuple(
            signal
            for signal in journal_signals
            if signal.timestamp >= evidence_window_start
            and signal_is_approved_for_evidence(signal, review_states)
        )
    evidence_by_item = {
        item.id: build_evidence(item, evidence_window_start, data_as_of)
        for item in items
    }
    continuity_snapshot = previous_snapshot if _has_usable_continuity_baseline(previous_snapshot) else None
    continuity_previous_issue_number = previous_issue_number if continuity_snapshot is not None else None
    deltas = _build_continuity_deltas(
        current_items=items,
        previous_snapshot=continuity_snapshot,
        issue_number=issue_number,
        previous_issue_number=continuity_previous_issue_number,
        evidence_by_item=evidence_by_item,
    )
    scorecard_packets = _build_scorecard_packets(bundle, items, continuity_snapshot)
    scorecards, dimension_risks, scorecard_deltas = _build_scorecard_data(
        bundle=bundle,
        items=items,
        evidence_by_item=evidence_by_item,
        scorecard_packets=scorecard_packets,
        overrides_document=overrides_document,
        edition_name=edition_name,
        reports_root=reports_root,
        programs_root=programs_root if program_id is not None else None,
    )
    resolved_edition_type = EditionType.from_string(str(draft_state.get("edition_type", bundle.config.edition.type)))
    default_exec_summary = _build_exec_summary_text(
        bundle,
        items,
        dimension_risks,
        deltas,
        dependency_cascades=(),
        baseline_available=continuity_snapshot is not None,
    )
    trusted_baseline_issue_number = load_trusted_baseline_issue(
        edition_name,
        editions_root=editions_root,
        programs_root=programs_root,
    )
    archive_index = read_archive_index(edition_name, archive_root=archive_root)
    continuity_chapters = _visible_continuity_chapters(bundle, resolved_edition_type)
    auto_suggestions = _build_auto_suggested_top_items(scorecard_deltas, scorecard_packets)
    narrative_templates = confirm_narrative_templates(issue_number, bundle, continuity_chapters, items, scorecards,
        scorecard_packets, overrides_document, auto_suggestions, scorecard_deltas, dimension_risks,
        _is_continuity_layout(bundle), _build_exec_summary_template, _build_continuity_exec_summary_template,
        _build_chapter_templates, _build_workstream_templates)
    loaded_narratives = load_narratives(
        edition_name, issue_number, reports_root=reports_root, **artifact_root_kwargs,
    )
    exec_summary_text = loaded_narratives.get("exec_summary.md", "").strip() or default_exec_summary
    top_items = _build_top_items(overrides_document, scorecards)
    if _is_continuity_layout(bundle):
        visible_section_ids = {chapter.id for chapter in continuity_chapters}
        section_roster_current_ids = tuple(sorted(("exec_summary", *visible_section_ids)))
        workstream_blurbs = _active_chapter_notes(loaded_narratives, continuity_chapters)
        for chapter in continuity_chapters:
            workstream_blurbs.setdefault(chapter.id, "")
    else:
        raw_visible_section_ids = _visible_detail_section_ids(
            bundle,
            overrides_document,
            edition_type=resolved_edition_type,
            items=items,
            scorecards=scorecards,
            scorecard_packets=scorecard_packets,
            deltas=deltas,
            scorecard_deltas=scorecard_deltas,
            top_items=top_items,
        )
        visible_section_ids, diagnostic_section_ids = build_bridge_section_roster_ids(
            edition_name=edition_name,
            edition_type=resolved_edition_type,
            trusted_issue=trusted_baseline_issue_number,
            reports_root=reports_root,
            archive_root=archive_root,
            current_section_ids=raw_visible_section_ids,
            loaded_narratives=loaded_narratives,
            removed_section_ids=set(overrides_document.removed_sections),
            programs_root=programs_root if getattr(bundle, "program_id", None) is not None else None,
            carry_forward_prose=getattr(getattr(bundle.config, "edition", None), "carry_forward_prose", False),
        )
        section_roster_current_ids = tuple(sorted(("exec_summary", *diagnostic_section_ids)))
        workstream_blurbs = _active_workstream_blurbs(loaded_narratives, visible_section_ids)
        fill_empty_workstream_gaps(workstream_blurbs, visible_section_ids,
            carry_forward_prose=getattr(getattr(bundle.config, "edition", None), "carry_forward_prose", False))
        workstream_blurbs.update(dashboard_chapter_notes(bundle, resolved_edition_type, loaded_narratives))
    for filename, template in narrative_templates.items():
        if filename == "exec_summary.md":
            continue
        if filename.startswith("chapter_"):
            section_id = filename.removeprefix("chapter_").removesuffix(".md")
        else:
            section_id = filename.removeprefix("ws_").removesuffix(".md")
        workstream_blurbs.setdefault(section_id, strip_scaffold_comments(template))
    previous_notification_state = load_latest_notification_state(
        edition=edition_name,
        programs_root=programs_root,
    )
    workstream_narrative_history = confirm_narrative_history(bundle, edition_name, issue_number, workstream_blurbs,
        archive_root, reports_root, artifact_root_kwargs, _is_continuity_layout(bundle), build_workstream_narrative_history)
    freshness_report = build_freshness_report(
        current_items=items,
        issue_number=issue_number,
        as_of=data_as_of,
        stale_warn_days=bundle.editorial_rules.stale_warn_days,
        stale_block_days=bundle.editorial_rules.stale_block_days,
        previous_snapshot=previous_snapshot,
        previous_notification_state=previous_notification_state,
        program_context=bundle.program_context,
        workstream_narrative_history=workstream_narrative_history,
    )

    review_status = _load_confirm_review_status(
        edition_name,
        issue_number,
        tuple(chapter.id for chapter in continuity_chapters) if _is_continuity_layout(bundle) else tuple(workstream_blurbs),
        reports_root,
        programs_root=programs_root if program_id is not None else None, capture=review_bytes,
    )
    report = ReportData(
        issue_number=issue_number,
        edition=resolved_edition_type,
        generated_at=_parse_datetime_required(draft_state["generated_at"]) if draft_state.get("generated_at") else started_at,
        ado_data_as_of=data_as_of,
        program=_build_model_program_context(bundle),
        items=items,
        deltas=deltas,
        scorecard=dimension_risks,
        scorecard_deltas=scorecard_deltas,
        exec_summary_text=exec_summary_text,
        workstream_blurbs=workstream_blurbs,
        freshness=freshness_report,
        hygiene_warnings=(),
        review_status=review_status,
        manifest_id=draft_manifest.manifest_id,
        source_completeness=parse_effective_completeness(draft_state.get("source_completeness")),
    )
    item_urls = _build_item_urls(bundle, items)
    workstream_data = _build_workstream_data(
        issue_number=issue_number,
        bundle=bundle,
        edition_type=resolved_edition_type,
        items=items,
        scorecards=scorecards,
        scorecard_packets=scorecard_packets,
        overrides_document=overrides_document,
        workstream_blurbs=workstream_blurbs,
        dependency_cascades=(),
        review_status=review_status,
        evidence_by_item=evidence_by_item,
        item_urls=item_urls,
        programs_root=programs_root,
    )
    workstream_data = confirm_empty_workstreams(workstream_data, workstream_blurbs, bundle, dimension_risks, issue_number)
    pinned_items = {item.id: item for item in items}
    workstream_data = augment_workstream_ado_citations(workstream_data, workstream_blurbs, organization=bundle.config.ado.organization, project=bundle.config.ado.project, pinned_items=pinned_items)
    continuity_render = _build_continuity_render_data(
        bundle=bundle,
        issue_number=issue_number,
        edition_type=resolved_edition_type,
        overrides_document=overrides_document,
        scorecards=scorecards,
        scorecard_packets=scorecard_packets,
        workstream_data=workstream_data,
        items=items,
        item_urls=item_urls,
        eta_forecasts={},
    )
    forecast = build_forecast_assessment(
        enabled=bundle.config.forecast_enabled,
        edition_name=edition_name,
        as_of=data_as_of,
        workstreams=forecast_workstreams(bundle, workstream_data, scorecard_packets, items),
        deltas=deltas,
        archive_root=archive_root,
    )
    auto_suggestions = _build_auto_suggested_top_items(scorecard_deltas, scorecard_packets)
    new_high_count = _count_new_high_dimensions(scorecard_deltas)
    severe_ack_required = _decision_strip_ack_required(top_items, new_high_count, freshness_report)
    read_time_minutes = _compute_read_time_minutes(exec_summary_text, workstream_blurbs, report.edition)
    healthy_streak = _compute_healthy_streak(
        edition_name,
        issue_number,
        dimension_risks,
        archive_root,
        **({"programs_root": programs_root} if program_id is not None else {}),
    )
    health = _build_health_summary(
        dimension_risks,
        continuity_snapshot,
        overrides_document=overrides_document,
        top_items=top_items,
        forecast=forecast,
        severe_ack_required=severe_ack_required,
        is_dry_run=False,
        read_time_minutes=read_time_minutes,
        edition_type=report.edition,
        new_high_count=new_high_count,
        healthy_streak=healthy_streak, items=items, use_selected_empty_risks=True, program_id=program_id, programs_root=programs_root,
    )
    forwarding_context = _resolve_forwarding_context(overrides_document, top_items, auto_suggestions)
    exec_authored = build_authored_ado_citations(exec_summary_text, organization=bundle.config.ado.organization, project=bundle.config.ado.project, pinned_items=pinned_items, limit=5)
    exec_summary_citations = merge_citations(exec_authored, build_inline_citations(items, evidence_by_item, ado_base_url=_ado_item_base_url(bundle)), limit=5)
    title = _format_edition_title(bundle, issue_number, data_as_of)
    subject_signal = _subject_signal(dimension_risks, top_items, auto_suggestions, scorecard_deltas)
    email_subject = title if bundle.config.executive_style else _build_email_subject(title, health, subject_signal)
    email_preheader = _build_email_preheader(health, health.bluf, top_items or auto_suggestions)
    confirmed_depth = sum(1 for entry in archive_index.issues if entry.kind == "confirmed")
    resolved_v2 = resolve_edition(edition_name, editions_root=editions_root, programs_root=programs_root)
    ado_vitality = None
    vitality_snapshot = None
    if resolved_v2 is not None and resolved_edition_type in {EditionType.DETAILED, EditionType.FOCUSED}:
        vitality_snapshot, vitality_settings = _build_v2_vitality_snapshot(
            resolved_v2=resolved_v2,
            items=items,
            as_of=data_as_of,
            programs_root=programs_root,
            population_known=report.source_completeness is None or ado_population_known(report.source_completeness),
        )
        if vitality_settings.newsletter_aggregate:
            ado_vitality = build_vitality_section(
                vitality_snapshot,
                as_of=data_as_of,
                current_issue_number=issue_number,
                history_entries=read_vitality_history(edition_name, archive_root=archive_root),
                items=items,
                workstreams=resolved_v2.workstreams,
                include_individual_praise=vitality_settings.newsletter_individual_praise,
            )
    from src.commands.report_deck import _build_confirm_milestone_rows, _load_confirm_milestone_context

    milestone_rows: tuple[Any, ...] = ()
    if program_id is not None and resolved_edition_type in {EditionType.DETAILED, EditionType.FOCUSED}:
        current_milestones, milestone_lineage = _load_confirm_milestone_context(
            program_id, programs_root=programs_root, as_of=data_as_of, edition_name=edition_name,
            archive_root=archive_root, draft_state=draft_state,
            effective_family_modes=(draft_manifest.run_evidence_snapshot.effective_family_modes
                                    if draft_manifest.run_evidence_snapshot is not None else None),
        )
        milestone_rows = _build_confirm_milestone_rows(
            draft_manifest.milestone_assessments, current_milestones,
            items=items, program_id=program_id, programs_root=programs_root, as_of=data_as_of,
            milestone_lineage=milestone_lineage,
        )
    render_context = RenderContext(
        title=title,
        subtitle=("" if _is_continuity_layout(bundle) else f"Issue {issue_number:03d} confirmed"),
        preheader=email_preheader,
        report=report,
        edition_meta=EditionMeta(
            edition=edition_name,
            issue_number=issue_number,
            generated_at=_parse_datetime_required(draft_state["generated_at"]) if draft_state.get("generated_at") else started_at,
            ado_data_as_of=data_as_of,
            manifest_id=report.manifest_id,
            qg_status="pass",
            email_subject=email_subject,
            email_preheader=email_preheader,
            subject_signal=subject_signal,
            show_orientation=overrides_document.show_orientation or confirmed_depth < 2,
        ),
        layout_mode=bundle.config.layout_mode,
        health=health,
        milestone_rows=milestone_rows,
        top_items=top_items,
        auto_suggestions=auto_suggestions,
        forwarding_context=forwarding_context,
        decision_strip_ack_required=severe_ack_required,
        scorecards=scorecards,
        kusto_sections=kusto_sections,
        ado_vitality=ado_vitality,
        workstreams=workstream_data,
        exec_summary_citations=exec_summary_citations,
        sections=(),
        prior_date_label=_format_prior_date_label(continuity_snapshot),
        changes_url=None,
        item_urls=item_urls,
        scorecard_packets=scorecard_packets,
        scorecard_deltas=_group_scorecard_deltas(scorecard_deltas),
        scorecard_urls={name: next(iter(packet_map.values())).ado_query_url for name, packet_map in scorecard_packets.items() if packet_map},
        workstream_urls={},
        is_dry_run=False,
        workspace_root=str(Path(__file__).resolve().parents[2]),
        mobile_safe_scorecards=bundle.config.mobile_safe_scorecards,
        type_scale_v2=bundle.config.type_scale_v2, executive_style=bundle.config.executive_style,
        continuity=continuity_render,
        show_footer=not _is_continuity_layout(bundle),
        hidden_render_sections=frozenset(overrides_document.removed_sections),
    )
    render_context = _restore_chart_placements(render_context, draft_state)
    if resolved_edition_type == EditionType.DECK:
        html_body = ""
        _deck_md = get_program_output_dir(edition_name, programs_root=programs_root) / f"issue_{issue_number:03d}" / f"issue_{issue_number:03d}.deck.md"
        markdown_body = _deck_md.read_text(encoding="utf-8") if _deck_md.exists() else ""
    else:
        html_body = HTMLRenderer(edition_name, reports_root=reports_root).render(render_context)
        markdown_body = TeamsRenderer(edition_name, reports_root=reports_root).render(render_context)
    snapshot = _build_snapshot(report, scorecard_packets)
    rendered_strings = {f"workstream:{section_id}": blurb for section_id, blurb in workstream_blurbs.items()}
    location_profiles: dict[str, Any] | None = None
    if resolved_edition_type == EditionType.LOOKBACK:
        lookback_strings, lookback_location_profiles = build_lookback_ban_list_inputs(
            html_body=html_body,
            markdown_body=markdown_body,
            exec_summary_text=exec_summary_text,
            incident_learning=render_context.incident_learning,
        )
        rendered_strings.update(lookback_strings)
        location_profiles = lookback_location_profiles
    else:
        rendered_strings.update(
            {
                "html": html_body,
                "markdown": markdown_body,
                "exec_summary": exec_summary_text,
            }
        )
    ban_violations = find_ban_list_violations(
        rendered_strings,
        bundle.editorial_rules,
        location_profiles=location_profiles,
    )
    verbosity_violations = enforce_verbosity(
        workstream_blurbs=workstream_blurbs,
        exec_summary_text=exec_summary_text,
        scorecard_summaries={dimension.name: dimension.summary for dimension in dimension_risks},
        subject_line=_format_edition_title(bundle, issue_number, data_as_of),
        verbosity=bundle.editorial_rules.verbosity,
        edition_type=resolved_edition_type,
    )
    workstream_citations = confirm_workstream_citations(workstream_data, workstream_blurbs, bundle, scorecard_packets)
    hygiene_warnings = evaluate_hygiene(
        workstream_blurbs=workstream_blurbs,
        workstream_citations=workstream_citations,
        exec_summary_text=exec_summary_text,
        exec_summary_citations=exec_summary_citations,
        scorecard=dimension_risks,
    )
    report = ReportData(
        issue_number=report.issue_number,
        edition=report.edition,
        generated_at=report.generated_at,
        ado_data_as_of=report.ado_data_as_of,
        program=report.program,
        items=report.items,
        deltas=report.deltas,
        scorecard=report.scorecard,
        scorecard_deltas=report.scorecard_deltas,
        exec_summary_text=report.exec_summary_text,
        workstream_blurbs=report.workstream_blurbs,
        freshness=report.freshness,
        hygiene_warnings=hygiene_warnings,
        review_status=report.review_status,
        manifest_id=report.manifest_id,
        source_completeness=report.source_completeness,
    )
    manifest_metadata = {
        "suggested_subject": email_subject,
        "suggested_preheader": email_preheader,
        "subject_signal": subject_signal,
        "forecast_summary": (forecast.summary if forecast is not None else None),
        "forecast_confidence": (forecast.confidence.value if forecast is not None else None),
        "forecast_sources": (list(forecast.source_item_ids) if forecast is not None else []),
        "ai_safety": draft_manifest.ai_safety,
        "milestone_assessments": draft_manifest.milestone_assessments,
        "milestone_trajectory_snapshot": draft_manifest.milestone_trajectory_snapshot,
        **(
            {
                "program_verdict_observation": deepcopy(draft_manifest.program_verdict_observation),
                "program_verdict_comparison": deepcopy(draft_manifest.program_verdict_comparison),
            }
            if draft_manifest.program_verdict_observation is not None
            and draft_manifest.program_verdict_comparison is not None
            else {}
        ),
    }
    provisional_manifest = build_run_manifest(
        manifest_id=report.manifest_id,
        issue_number=issue_number,
        edition=edition_name,
        started_at=started_at,
        ended_at=datetime.now(timezone.utc),
        config_payload=bundle.config,
        snapshot=snapshot,
        html_content=html_body,
        markdown_content=markdown_body,
        ado_calls=0,
        ai_calls=0,
        ai_cost_usd=0.0,
        freshness_summary={"blocks": freshness_report.blocks, "warns": freshness_report.warns, "infos": freshness_report.infos},
        qg_results={},
        git_sha=_read_git_sha(),
        metadata=deepcopy(manifest_metadata),
        # D-17: read back the gather-run lineage pinned in the draft at
        # generation time -- never re-resolved live, so confirm structurally
        # cannot silently rebind to a newer committed run than the draft used.
        gather_run_id=draft_state.get("gather_run_id"),
        gather_run_hash=draft_state.get("gather_run_hash"),
    )
    qg_phase_1a = evaluate_phase_1a_gates(
        ban_list_violations=ban_violations,
        verbosity_violations=verbosity_violations,
        manifest=provisional_manifest,
        expected_snapshot_hash=provisional_manifest.snapshot_hash,
        dimension_risks=dimension_risks,
        program_id=program_id,
        edition_name=edition_name,
        issue_number=issue_number,
        archive_root=archive_root,
        programs_root=programs_root,
    )
    newsletter_items = _build_newsletter_scoped_items(
        bundle=bundle,
        edition_type=resolved_edition_type,
        items=items,
        scorecards=scorecards,
        scorecard_packets=scorecard_packets,
        overrides_document=overrides_document,
        continuity_chapters=continuity_chapters,
        visible_section_ids=visible_section_ids,
    )
    narrative_covered_item_ids = _build_newsletter_narrative_covered_item_ids(
        bundle=bundle,
        edition_type=resolved_edition_type,
        items=items,
        scorecards=scorecards,
        scorecard_packets=scorecard_packets,
        overrides_document=overrides_document,
        continuity_chapters=continuity_chapters,
        visible_section_ids=visible_section_ids,
        loaded_narratives=loaded_narratives,
    )
    gather_state = load_gather_state(program_id, programs_root=programs_root) if program_id is not None else None
    slice_contracts = (
        load_slice_contract_for_edition(edition_name, reports_root=reports_root)
        if program_id is not None
        else None
    )
    source_waivers = load_source_waivers(program_id, programs_root=programs_root) if program_id is not None else ()
    stale_claim_ids = _load_persisted_stale_claim_ids(
        program_id=program_id,
        issue_number=issue_number,
        programs_root=programs_root,
    )
    qg_phase_1b = evaluate_phase_1b_gates(
        freshness_report=freshness_report,
        items=items,
        publishable_item_ids=tuple(item.id for item in newsletter_items),
        covered_item_ids=narrative_covered_item_ids,
        as_of=data_as_of,
        deltas=deltas,
        edition_name=edition_name,
        issue_number=issue_number,
        workstream_blurbs=workstream_blurbs,
        program_context=bundle.program_context,
        dimension_risks=dimension_risks,
        overrides_document=overrides_document,
        approved_signals=approved_signals,
        narratives=loaded_narratives,
        journal_signals=journal_signals,
        program_id=program_id,
        program_maturity_level=resolved_v2.program.maturity_level if resolved_v2 is not None else 0,
        workstreams=resolved_workstreams,
        scorecards=resolved_scorecards,
        channel_states=gather_state.channels if gather_state is not None else None,
        archive_root=archive_root,
        programs_root=programs_root,
        reports_root=reports_root,
        stale_claim_ids=stale_claim_ids,
    )
    qg_phase_1c = evaluate_phase_1c_gates(
        hygiene_warnings=hygiene_warnings,
        review_status=review_status,
        review_required=bundle.review.required,
        archive_inconsistencies=find_archive_index_inconsistencies(edition_name, archive_root=archive_root),
        html_content=html_body,
    )
    continuity_qg = (
        evaluate_continuity_gates(
            html_content=html_body,
            issue_number=issue_number,
            scorecard_band_block_ids=(
                tuple(f"scorecard-band-{band.band_id}" for band in continuity_render.scorecard_bands)
                if continuity_render is not None
                else ()
            ),
        )
        if _is_continuity_layout(bundle)
        else QualityGateReport(results=())
    )
    bridge_qg = evaluate_bridge_gates(
        continuation_contract=build_continuation_contract(
            edition_name=edition_name,
            issue_number=issue_number,
            started_at=started_at,
            reports_root=reports_root,
            archive_root=archive_root,
            editions_root=editions_root,
            programs_root=programs_root,
            overrides_document=overrides_document,
            workstream_data=workstream_data,
            output_dir=get_program_output_dir(edition_name, programs_root=programs_root),
            current_scorecard_dimensions=tuple(
                sorted(
                    (scorecard.name, dimension.name)
                    for scorecard in bundle.config.scorecards
                    for dimension in scorecard.dimensions
                )
            ),
            current_section_ids=section_roster_current_ids,
        ),
        narratives=loaded_narratives,
        review_status=review_status,
        bridge_graduated=(
            trusted_baseline.bridge_graduated
            if (
                trusted_baseline := load_trusted_baseline(
                    edition_name,
                    editions_root=editions_root,
                    programs_root=programs_root,
                )
            ) is not None
            else False
        ),
    )
    readiness_gate_enabled, readiness_snapshot_max_age_days = _load_readiness_gate_settings(
        edition_name=edition_name,
        program_id=program_id,
        editions_root=editions_root,
        programs_root=programs_root,
    )
    readiness_qg = (
        evaluate_readiness_gates(
            program_id=program_id,
            programs_root=programs_root,
            max_age_days=readiness_snapshot_max_age_days,
        )
        if readiness_gate_enabled
        else QualityGateReport(results=())
    )
    # Context Integrity Block — QG-CI-01 (DATE-01 stub WI IDs) and QG-CI-02 (FILTER-01 informal OData)
    # Spec: program-context-maturity.md §12 item 13
    context_integrity_qg = evaluate_context_integrity_gates(
        program_id=program_id or "",
        programs_root=programs_root,
    )
    chart_failures = _chart_gate_failure_report(draft_manifest, draft_state, started_at)
    qg_report = combine_gate_reports(
        qg_phase_1a, qg_phase_1b, qg_phase_1c, continuity_qg, bridge_qg, readiness_qg,
        context_integrity_qg, chart_failures, _restored_chart_gate_report(render_context, started_at),
    )
    source_health_qg = evaluate_source_health_gates(
        program_id=program_id,
        edition_name=edition_name,
        slice_contracts=slice_contracts,
        gather_state=gather_state,
        waivers=source_waivers,
        function_name=source_health_function_name_for_edition(str(draft_state.get("edition_type", bundle.config.edition.type))),
    )
    if program_id is not None and not readiness:
        _emit_source_health_alerts_best_effort(
            source_health_qg, program_id=program_id, edition_name=edition_name, programs_root=programs_root,
        )
    qg_report = combine_gate_reports(qg_report, source_health_qg)
    qg_program_fact_drift = evaluate_program_fact_drift_from_draft(
        draft_state=draft_state,
        program_id=program_id,
        db_root=_runtime_db_root_for_reports(reports_root),
        edition_name=edition_name,
        issue_number=issue_number,
        milestone_assessments=draft_manifest.milestone_assessments,
        milestone_trajectory_snapshot=draft_manifest.milestone_trajectory_snapshot,
        programs_root=programs_root,
        effective_family_modes=(
            draft_manifest.run_evidence_snapshot.effective_family_modes
            if draft_manifest.run_evidence_snapshot is not None else None
        ),
        materialize_missing=materialize_missing,
    )
    qg_report = combine_gate_reports(qg_report, qg_program_fact_drift)
    if program_id is not None:
        contradiction_packets = load_contradiction_state(program_id, programs_root=programs_root)
        qg_report = combine_gate_reports(qg_report, evaluate_contradiction_gate(contradiction_packets))
        # P4-4 (spec §14.1): WorkIQ/M365 enrichment gates QG-WIQ-1/2/3/7. Self-contained
        # reader loads signal/evidence/provenance stores internally.
        wiq_qg = evaluate_workiq_confirm_gates(
            program_id=program_id,
            programs_root=programs_root,
            channel_states=gather_state.channels if gather_state is not None else None,
            workstreams=resolved_workstreams,
            as_of=data_as_of,
        )
        qg_report = combine_gate_reports(qg_report, wiq_qg)
    final_manifest = build_run_manifest(
        manifest_id=report.manifest_id,
        issue_number=issue_number,
        edition=edition_name,
        started_at=started_at,
        ended_at=datetime.now(timezone.utc),
        config_payload=bundle.config,
        snapshot=snapshot,
        html_content=html_body,
        markdown_content=markdown_body,
        ado_calls=0,
        ai_calls=0,
        ai_cost_usd=0.0,
        freshness_summary={"blocks": freshness_report.blocks, "warns": freshness_report.warns, "infos": freshness_report.infos},
        qg_results=qg_report.qg_results,
        git_sha=_read_git_sha(),
        metadata=deepcopy(manifest_metadata) | {"draft_readiness": deepcopy(draft_manifest.draft_readiness)},
        gather_run_id=draft_state.get("gather_run_id"),
        gather_run_hash=draft_state.get("gather_run_hash"),
    )
    warnings = tuple(hygiene_warnings) + _workstream_narrative_warnings(
        issue_number=issue_number,
        workstream_data=workstream_data,
        stale_narratives=(),
        stage="confirm",
    )
    return qg_report, warnings, snapshot, final_manifest, html_body, markdown_body, report, workstream_data, vitality_snapshot


def _load_persisted_stale_claim_ids(
    *,
    program_id: str | None,
    issue_number: int,
    programs_root: Path,
) -> tuple[str, ...]:
    if program_id is None:
        return ()
    return load_stale_claim_ids(program_id, issue_number, programs_root=programs_root)

def _record_governed_feedback_for_v2(
    *,
    edition_name: str,
    issue_number: int,
    draft_state: dict[str, Any],
    report: ReportData,
    confirmed_at: datetime,
    confirmed_by: str,
    reports_root: Path,
) -> tuple[Path | None, str | None]:
    return _record_governed_feedback_for_v2_impl(
        edition_name=edition_name,
        issue_number=issue_number,
        draft_state=draft_state,
        report=report,
        confirmed_at=confirmed_at,
        confirmed_by=confirmed_by,
        reports_root=reports_root,
    )
