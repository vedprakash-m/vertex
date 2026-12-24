"""Facade-level result and support helpers for confirmation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import typer

from src.core.archive_store import ConfirmedIssueArchivePaths
from src.core.exceptions import ConfigError, ConfirmError
from src.core.models import RunManifest, Snapshot
from src.core.overrides_store import OverridesDocument
from src.core.quality_gates import QualityGateReport
from src.core.risk_register_engine import RiskDeltaPreviewEntry
from src.core.snapshot_store import ArchiveLock, get_archive_root, recover_staging


@dataclass(frozen=True, slots=True)
class ConfirmResult:
    issue_number: int
    next_issue_number: int
    exit_code: int
    snapshot: Snapshot
    manifest: RunManifest
    archive_paths: ConfirmedIssueArchivePaths | None
    failures: tuple[str, ...]
    warnings: tuple[str, ...]
    review_tracking_path: Path | None = None
    review_tracking_summary: str | None = None
    learning_md_path: Path | None = None
    learning_json_path: Path | None = None
    learning_summary: str | None = None
    weekly_summary_card_path: Path | None = None
    posted_weekly_summary_card: bool = False
    workstream_association_log_path: Path | None = None
    # Populated only for a failure-free dry-run.
    risk_delta_preview: tuple[RiskDeltaPreviewEntry, ...] = ()
    risk_delta_preview_hash: str | None = None
    next_issue_overrides_preserved: bool = False
    candidate: dict[str, Any] | None = None


def validate_decision_strip_ack(
    overrides_document: OverridesDocument,
) -> tuple[str, ...]:
    from src.commands import confirm as confirm_module

    return confirm_module._validate_decision_strip_ack_impl(overrides_document)


def preflight_confirm_workspace() -> tuple[Path, Path, Path]:
    from src.commands import confirm as confirm_module

    try:
        return confirm_module.resolve_report_workspace_roots(
            (
                confirm_module._CONFIRM_PROGRAMS_ROOT
                if confirm_module._CONFIRM_PROGRAMS_ROOT != confirm_module.REPO_ROOT / "programs"
                else None
            ),
            (
                confirm_module.REPORTS_ROOT
                if confirm_module.REPORTS_ROOT != confirm_module.REPO_ROOT / "reports"
                else None
            ),
            (
                confirm_module.ARCHIVE_ROOT
                if confirm_module.ARCHIVE_ROOT != confirm_module.REPO_ROOT / "archive"
                else None
            ),
        )
    except ConfigError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=2) from error


def recover_confirm_staging(edition: str, issue: int, archive_root: Path, *, programs_root: Path) -> None:
    edition_root = get_archive_root(edition, archive_root, programs_root=programs_root)
    if (edition_root / "staging").exists() or (edition_root / ".staging-cleanup").exists():
        with ArchiveLock(edition_root):
            recover_staging(edition, issue, archive_root, programs_root=programs_root)


def assert_state_authority_for_confirm(program_id: str, *, programs_root: Path) -> None:
    from src.commands import confirm as confirm_module

    try:
        confirm_module.assert_state_authority_or_raise(program_id, programs_root=programs_root)
    except confirm_module.StateAuthorityAmbiguousError as exc:
        raise ConfirmError(str(exc)) from exc


def emit_source_health_alerts_best_effort(
    source_health_qg: QualityGateReport,
    *,
    program_id: str,
    edition_name: str,
    programs_root: Path,
) -> None:
    from src.commands import confirm as confirm_module

    for result in source_health_qg.results:
        if result.passed:
            continue
        try:
            confirm_module.append_or_suppress_alert(
                program_id=program_id,
                category="required_source_unhealthy",
                entity_type="edition",
                entity_id=f"{edition_name}:{result.gate_id}",
                severity="warn",
                message=result.message,
                next_command=f"vertex gather --edition {edition_name}",
                programs_root=programs_root,
            )
        except (OSError, confirm_module._AlertStateError):
            pass
