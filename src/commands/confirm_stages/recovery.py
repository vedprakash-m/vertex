"""Inputs retained until an indexed confirmation's local followthrough completes."""

from __future__ import annotations

import json
from dataclasses import dataclass, fields, is_dataclass
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from types import UnionType
from typing import TYPE_CHECKING, Any, get_args, get_origin, get_type_hints

from src.core.archive_store import ConfirmedIssueArchivePaths, read_archive_index
from src.core.claim_tracker import ClaimExtractionResult
from src.core.confirmation_policy import require_version
from src.core.edition_resolver import resolve_edition
from src.core.effective_completeness import source_completeness_notice
from src.core.exceptions import ConfirmError
from src.core.models import ReportData, RunManifest
from src.core.models_v2 import Signal, VitalityArchiveEntry
from src.core.snapshot_store import (
    FOLLOWTHROUGH_RECORD,
    ArchiveLock,
    finish_staging,
    get_archive_root,
    read_snapshot,
    recover_staging,
)

if TYPE_CHECKING:
    from src.commands.confirm_stages.facade_support import ConfirmResult


@dataclass(frozen=True, slots=True)
class ConfirmFollowthrough:
    report: ReportData
    draft_state: dict[str, Any]
    next_narratives: dict[str, str]
    approved_signals: tuple[Signal, ...]
    override_values: tuple[tuple[str, str], ...]
    vitality: VitalityArchiveEntry | None
    extraction_result: ClaimExtractionResult | None
    extraction_mode: str
    legacy_regex_extractor: bool
    skip_ncfl: bool
    program_id: str | None
    schema_version: int = 1


def _restore(value: Any, model: Any) -> Any:
    # Only annotations on known local models select constructors, never the record.
    origin, args = get_origin(model), get_args(model)
    if origin is UnionType:
        return None if value is None else _restore(value, next(arg for arg in args if arg is not type(None)))
    if origin is tuple:
        if args[-1] is Ellipsis:
            return tuple(_restore(item, args[0]) for item in value)
        return tuple(_restore(item, item_type) for item, item_type in zip(value, args, strict=True))
    if origin is list:
        return [_restore(item, args[0]) for item in value]
    if origin is dict:
        return {key: _restore(item, args[1]) for key, item in value.items()}
    if isinstance(model, type) and is_dataclass(model):
        hints = get_type_hints(model)
        return model(**{field.name: _restore(value[field.name], hints[field.name]) for field in fields(model)})
    if model is datetime or model is date:
        return model.fromisoformat(value)
    if isinstance(model, type) and issubclass(model, Enum):
        return model(value)
    return value


def commit_confirmation(
    state: ConfirmFollowthrough, *, edition_name: str, issue_number: int, resolved_v2: Any,
    programs_root: Path, reports_root: Path, archive_root: Path, manifest: RunManifest,
    artifacts: tuple[Any, ...], **archive_kwargs: Any,
) -> ConfirmResult:
    from src.commands import confirm
    from src.commands.confirm_stages import archive_transaction

    edition_root = get_archive_root(edition_name, archive_root, programs_root=programs_root if resolved_v2 is not None else None)
    with archive_transaction.ArchiveLock(edition_root):
        transaction = confirm._execute_archive_transaction_impl(
            edition_name=edition_name, issue_number=issue_number, resolved_v2=resolved_v2,
            programs_root=programs_root, reports_root=reports_root, archive_root=archive_root,
            manifest=manifest, artifacts=artifacts, followthrough_record=state, acquire_lock=False,
            **confirm._archive_followthrough_hooks(), **archive_kwargs,
        )
        result = confirm._complete_confirmation(
            edition_name=edition_name, issue_number=issue_number, resolved_v2=resolved_v2,
            programs_root=programs_root, reports_root=reports_root, archive_root=archive_root,
            state=state, manifest=manifest, snapshot=artifacts[2],
            archive_paths=transaction.archive_paths, warnings=transaction.warnings,
        )
        finish_staging(edition_root / "staging")
        return result


def resume_confirmation(
    edition: str, issue: int, version: str | None, *, programs_root: Path, reports_root: Path, archive_root: Path,
    gather_guard_mark: Any = None,
) -> ConfirmResult | None:
    from src.commands import confirm
    from src.commands.confirm_stages.archive_transaction import (
        run_archive_followthrough,
    )

    edition_root = get_archive_root(edition, archive_root, programs_root=programs_root)
    staging = edition_root / "staging"
    if not staging.exists() and not (edition_root / ".staging-cleanup").exists():
        return None
    from src.core.gather_unfinished import guard_edition
    guard_edition(edition, programs_root, since=gather_guard_mark)
    with ArchiveLock(edition_root):
        pending = recover_staging(edition, issue, archive_root, programs_root=programs_root)
        if pending is None:
            return None
        if pending != issue:
            raise ConfirmError(f"Finish the interrupted confirmation of issue {pending:03d} before confirming issue {issue:03d}.")
        entry = next(row for row in read_archive_index(edition, archive_root, programs_root=programs_root).issues
                     if row.issue_number == issue and row.kind == "confirmed")
        if entry.snapshot_path is None or entry.manifest_path is None or entry.html_path is None or entry.md_path is None:
            raise ConfirmError("The indexed confirmation is missing an archive path.")
        archive_manifest = Path(entry.manifest_path)
        try:
            manifest: RunManifest = _restore(json.loads(archive_manifest.read_text(encoding="utf-8")), RunManifest)
            require_version(version, manifest.metadata["confirmation_version"])
            snapshot = read_snapshot(Path(entry.snapshot_path))
            record: ConfirmFollowthrough = _restore(
                json.loads((staging / FOLLOWTHROUGH_RECORD).read_text(encoding="utf-8")), ConfirmFollowthrough,
            )
        except (OSError, KeyError, TypeError, ValueError) as error:
            raise ConfirmError(f"Cannot read the committed confirmation and its recovery record for issue {issue:03d}: {error}") from error
        if record.schema_version != 1 or record.report.issue_number != issue or manifest.issue_number != issue:
            raise ConfirmError("The committed confirmation does not match the retained recovery record.")
        resolved = resolve_edition(edition, programs_root=programs_root)
        if (resolved.program.id if resolved is not None else None) != record.program_id:
            raise ConfirmError("The interrupted confirmation no longer resolves to its original program.")
        confirmed_at = datetime.fromisoformat(manifest.metadata["confirmed_at"])
        confirmed_by = manifest.metadata["confirmed_by"]
        stem = f"issue_{issue:03d}"

        def present(relative: str) -> Path | None:
            path = edition_root / relative
            return path if path.exists() else None

        paths = ConfirmedIssueArchivePaths(
            snapshot_path=Path(entry.snapshot_path), eml_path=Path(entry.eml_path) if entry.eml_path else None,
            html_path=Path(entry.html_path), md_path=Path(entry.md_path), manifest_path=archive_manifest,
            index_path=edition_root / "index.json", scorecards_path=edition_root / "scorecards.json",
            overrides_path=present(f"overrides/{stem}.yaml"),
            review_path=present(f"review/{stem}.review.yaml"),
            narratives_path=present(f"narratives/{stem}"),
            continuation_contract_path=present(f"continuation_contracts/{stem}.continuation_contract.json"),
            vitality_path=present("vitality.json") if record.vitality is not None else None,
            chart_cache_dir=present("chart_cache") if manifest.metadata.get("chart_index") else None,
        )
        source_notice = source_completeness_notice(record.report.source_completeness)
        warnings = run_archive_followthrough(
            edition_name=edition, issue_number=issue, confirmed_at=confirmed_at, confirmed_by=confirmed_by,
            warnings=(source_notice,) if source_notice is not None else (), archive_root=archive_root, programs_root=programs_root, reports_root=reports_root,
            program_id=record.program_id, resolved_v2=resolved, archive_paths=paths, snapshot=snapshot,
            report_items=record.report.items, approved_signals=record.approved_signals,
            override_values=record.override_values, vitality_archive_entry=record.vitality,
            suggested_subject=manifest.metadata.get("suggested_subject"),
            legacy_regex_extractor=record.legacy_regex_extractor,
            extraction_result=record.extraction_result, extraction_mode=record.extraction_mode,
            **confirm._archive_followthrough_hooks(),
        )
        result = confirm._complete_confirmation(
            edition_name=edition, issue_number=issue, programs_root=programs_root, reports_root=reports_root,
            archive_root=archive_root, resolved_v2=resolved, state=record, manifest=manifest,
            snapshot=snapshot, archive_paths=paths, warnings=warnings,
        )
        finish_staging(staging)
        return result
