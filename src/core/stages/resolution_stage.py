from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any

from src.core.archive_store import find_latest_confirmed_entry, load_previous_confirmed_snapshot, read_archive_index
from src.core.config_loader import REPORTS_ROOT, load_bundle
from src.core.draft_artifact_store import load_draft_state
from src.core.edition_resolver import get_program_output_dir
from src.core.edition_resolver import find_edition_yaml, resolve_edition
from src.core.exceptions import ConfigError
from src.core.gather_run_manifest import get_verified_committed_run_state
from src.core.models import ArchiveIndex, EditionType
from src.core.narrative_store import _directory_is_seedable, delete_narratives_dir, get_narratives_dir
from src.core.overrides_store import (
    load_archived_overrides,
    load_overrides,
    operator_checks_for_prior,
    preview_overrides_from_prior,
    same_prose_checks,
    seed_overrides_from_prior,
)
from src.core.overrides_store import delete_seedable_overrides
from src.core.pipeline import StageContext
from src.core.program_fact_store import ProgramFactStore, _fact_visible_under_committed_gather, _resolve_fact_db_root
from src.core.snapshot_store import ARCHIVE_ROOT
from src.core.snapshot_store import read_snapshot
from src.core.trusted_baseline_store import load_trusted_baseline_issue
from src.core.workspace_paths import PROGRAMS_ROOT, validate_report_workspace


_NATIVE_DATETIME = datetime


class ResolutionStage:
    def __init__(self, *, validate_report_fact_capture: bool = False) -> None:
        self._validate_report_fact_capture = validate_report_fact_capture

    def name(self) -> str:
        return "resolution"

    def execute(self, ctx: StageContext) -> StageContext:
        started_at = ctx.started_at or datetime.now(timezone.utc)
        resolved_reports_root = ctx.reports_root or REPORTS_ROOT
        resolved_archive_root = ctx.archive_root or ARCHIVE_ROOT
        repo_root = resolved_reports_root.parent
        programs_root = ctx.programs_root if ctx.programs_root is not None else PROGRAMS_ROOT
        validate_report_workspace(
            programs_root=programs_root, reports_root=resolved_reports_root, archive_root=resolved_archive_root,
        )
        editions_root = repo_root / "editions"
        data_as_of = ctx.data_as_of
        if data_as_of is None:
            data_as_of = _parse_datetime(ctx.as_of) if ctx.as_of is not None else started_at
        if data_as_of is None:
            data_as_of = started_at

        bundle = load_bundle(
            ctx.edition_name,
            reports_root=resolved_reports_root,
            programs_root=programs_root,
        )
        resolved_v2 = resolve_edition(
            ctx.edition_name,
            programs_root=programs_root,
        ) if find_edition_yaml(ctx.edition_name, programs_root=programs_root) is not None else None
        carry_forward_prose = resolved_v2.edition.carry_forward_prose if resolved_v2 is not None else bundle.config.edition.carry_forward_prose
        artifact_root_kwargs = {"programs_root": programs_root} if resolved_v2 is not None else {}
        archive_index = read_archive_index(
            ctx.edition_name, archive_root=resolved_archive_root, **artifact_root_kwargs,
        )
        latest_confirmed_entry = find_latest_confirmed_entry(archive_index)
        resolved_issue_number = ctx.issue_number if ctx.issue_number is not None else _next_issue_number(archive_index)
        previous_dry_run_state = _load_previous_dry_run_state(
            edition_name=ctx.edition_name,
            issue_number=resolved_issue_number,
            programs_root=programs_root,
        )
        trusted_baseline_issue_number = load_trusted_baseline_issue(
            ctx.edition_name,
            before_issue_number=resolved_issue_number,
            programs_root=programs_root,
        )
        trusted_baseline_from_archive = False
        # For non-weekly editions (quarterly, daily, deck) the program-level
        # trusted_baseline.yaml stores the weekly issue number, which is always
        # >= the edition-specific issue number — so load_trusted_baseline_issue
        # returns None.  Fall back to the edition's own archive.
        if trusted_baseline_issue_number is None:
            _prior = find_latest_confirmed_entry(
                archive_index, before_issue_number=resolved_issue_number
            )
            if _prior is not None:
                trusted_baseline_issue_number = _prior.issue_number
                trusted_baseline_from_archive = True
        resolved_edition_type = EditionType.from_string(ctx.edition_type_override or bundle.config.edition.type)
        if ctx.reseed and resolved_edition_type in {EditionType.DECK, EditionType.LOOKBACK}:
            raise ConfigError(f"--reseed is not supported for {resolved_edition_type.value.title()}.")
        fact_snapshot_pin = None
        fact_snapshot = None
        if (
            self._validate_report_fact_capture
            and resolved_v2 is not None
            and resolved_v2.program.gather.requires_committed_gather_run
            and resolved_edition_type != EditionType.LOOKBACK
        ):
            fact_store = ProgramFactStore(
                resolved_v2.program.id, db_root=_resolve_fact_db_root(programs_root),
            )
            if ctx.dry_run:
                fact_snapshot_pin, fact_snapshot = fact_store.preview_snapshot_pin(
                    metadata={
                        "edition_name": ctx.edition_name,
                        "issue_number": resolved_issue_number,
                    },
                    created_at=started_at,
                )
            else:
                fact_snapshot_pin = fact_store.pin_snapshot(
                    metadata={"edition_name": ctx.edition_name, "issue_number": resolved_issue_number},
                    created_at=started_at,
                )
                fact_snapshot = fact_store.load_pinned_snapshot(fact_snapshot_pin.snapshot_id)
            committed_run_ids, legacy_cutoff_at = get_verified_committed_run_state(
                resolved_v2.program.id, programs_root=programs_root,
            )
            if any(
                not _fact_visible_under_committed_gather(fact, committed_run_ids, legacy_cutoff_at)
                for fact in fact_snapshot.facts
            ):
                raise ConfigError(
                    "Report blocked: retained snapshot contains ineligible facts. "
                    "Inspect fact provenance, gather evidence and the legacy cutoff before retrying."
                )
        if ctx.reseed and not ctx.dry_run and carry_forward_prose:
            target_narratives = get_narratives_dir(
                ctx.edition_name, resolved_issue_number, resolved_reports_root,
                programs_root=programs_root if resolved_v2 is not None else None,
            )
            if _directory_is_seedable(target_narratives, carry_forward_prose=carry_forward_prose):
                delete_narratives_dir(
                    ctx.edition_name,
                    resolved_issue_number,
                    reports_root=resolved_reports_root,
                    programs_root=programs_root if resolved_v2 is not None else None,
                )
            delete_seedable_overrides(
                ctx.edition_name,
                resolved_issue_number,
                reports_root=resolved_reports_root,
                programs_root=programs_root if resolved_v2 is not None else None,
            )
        previous_snapshot, previous_issue_number = _resolve_previous_snapshot(
            edition_name=ctx.edition_name,
            issue_number=resolved_issue_number,
            archive_index=archive_index,
            archive_root=resolved_archive_root,
            editions_root=editions_root,
            **artifact_root_kwargs,
            trusted_issue_number=trusted_baseline_issue_number,
            allow_missing_trusted_snapshot=trusted_baseline_from_archive,
        )
        overrides_seeding = None
        if trusted_baseline_issue_number is not None:
            if ctx.dry_run:
                if previous_dry_run_state is None:
                    overrides_seeding = preview_overrides_from_prior(
                        ctx.edition_name,
                        target_issue_number=resolved_issue_number,
                        source_issue_number=trusted_baseline_issue_number,
                        reports_root=resolved_reports_root,
                        archive_root=resolved_archive_root,
                        programs_root=programs_root if resolved_v2 is not None else None,
                        carry_forward_prose=carry_forward_prose,
                    )
            else:
                overrides_seeding = seed_overrides_from_prior(
                    ctx.edition_name,
                    target_issue_number=resolved_issue_number,
                    source_issue_number=trusted_baseline_issue_number,
                    reports_root=resolved_reports_root,
                    archive_root=resolved_archive_root,
                    programs_root=programs_root if resolved_v2 is not None else None,
                    carry_forward_prose=carry_forward_prose,
                )
        if not carry_forward_prose and trusted_baseline_issue_number is not None:
            prior_document = load_overrides(
                ctx.edition_name, reports_root=resolved_reports_root, issue_number=trusted_baseline_issue_number,
                programs_root=programs_root if resolved_v2 is not None else None,
            ) or load_archived_overrides(ctx.edition_name, trusted_baseline_issue_number, archive_root=resolved_archive_root)
            checks = (
                overrides_seeding.operator_checks if overrides_seeding is not None and overrides_seeding.operator_checks
                else operator_checks_for_prior(trusted_baseline_issue_number, prior_document) if prior_document is not None
                else (f"Check before publishing (source issue {trusted_baseline_issue_number:03d}):",)
            )
        else:
            checks = ()
        if trusted_baseline_issue_number is not None:
            same = same_prose_checks(
                ctx.edition_name, resolved_issue_number, trusted_baseline_issue_number, resolved_reports_root,
                resolved_archive_root, programs_root=programs_root if resolved_v2 is not None else None,
            )
            if same and not checks:
                checks = (f"Check before publishing (source issue {trusted_baseline_issue_number:03d}):",)
            checks += same
        if checks:
            output_root = (
                get_program_output_dir(ctx.edition_name, programs_root=programs_root)
                if resolved_v2 is not None else resolved_reports_root / ctx.edition_name
            )
            output_dir = output_root / f"issue_{resolved_issue_number:03d}"
            output_dir.mkdir(parents=True, exist_ok=True)
            (output_dir / "check_before_publishing.txt").write_text(
                "\n".join(checks) + "\n", encoding="utf-8",
            )
            for check in checks:
                print(check, file=sys.stderr)
        if resolved_v2 is not None and resolved_edition_type != EditionType.LOOKBACK and fact_snapshot_pin is None:
            fact_store = ProgramFactStore(
                resolved_v2.program.id, db_root=_resolve_fact_db_root(programs_root),
            )
            if ctx.dry_run:
                fact_snapshot_pin, fact_snapshot = fact_store.preview_snapshot_pin(
                    metadata={
                        "edition_name": ctx.edition_name,
                        "issue_number": resolved_issue_number,
                    },
                    created_at=started_at,
                )
            else:
                fact_snapshot_pin = fact_store.pin_snapshot(
                    metadata={"edition_name": ctx.edition_name, "issue_number": resolved_issue_number},
                    created_at=started_at,
                )
                fact_snapshot = fact_store.load_pinned_snapshot(fact_snapshot_pin.snapshot_id)

        return replace(
            ctx,
            started_at=started_at,
            data_as_of=data_as_of,
            reports_root=resolved_reports_root,
            archive_root=resolved_archive_root,
            repo_root=repo_root,
            editions_root=editions_root,
            programs_root=programs_root,
            bundle=bundle,
            resolved_v2=resolved_v2,
            archive_index=archive_index,
            latest_confirmed_entry=latest_confirmed_entry,
            resolved_issue_number=resolved_issue_number,
            previous_dry_run_state=previous_dry_run_state,
            previous_snapshot=previous_snapshot,
            previous_issue_number=previous_issue_number,
            trusted_baseline_issue_number=trusted_baseline_issue_number,
            resolved_edition_type=resolved_edition_type,
            overrides_seeding=overrides_seeding,
            fact_snapshot_pin=fact_snapshot_pin,
            fact_snapshot=fact_snapshot,
        )


def _next_issue_number(index: ArchiveIndex) -> int:
    if not index.issues:
        return 1
    return max(entry.issue_number for entry in index.issues) + 1


def _load_previous_dry_run_state(
    *,
    edition_name: str,
    issue_number: int,
    programs_root: Path | None = None,
) -> dict[str, Any] | None:
    resolved_root = PROGRAMS_ROOT if programs_root is None else programs_root
    return load_draft_state(edition_name, issue_number, programs_root=resolved_root)


def _resolve_previous_snapshot(
    *,
    edition_name: str,
    issue_number: int,
    archive_index: ArchiveIndex,
    archive_root: Path,
    editions_root: Path,
    programs_root: Path | None = None,
    trusted_issue_number: int | None = None,
    allow_missing_trusted_snapshot: bool = False,
) -> tuple[Any, int | None]:
    if trusted_issue_number is not None:
        trusted_snapshot = _load_confirmed_snapshot_for_issue(archive_index, trusted_issue_number)
        if trusted_snapshot is not None:
            return trusted_snapshot, trusted_issue_number
        if allow_missing_trusted_snapshot:
            return None, trusted_issue_number
    return load_previous_confirmed_snapshot(
        edition_name,
        issue_number,
        archive_root=archive_root,
        **({"programs_root": programs_root} if programs_root is not None else {}),
    )


def _load_confirmed_snapshot_for_issue(index: ArchiveIndex, issue_number: int):
    for entry in index.issues:
        if entry.kind != "confirmed" or entry.issue_number != issue_number or entry.snapshot_path is None:
            continue
        snapshot_path = Path(entry.snapshot_path)
        if not snapshot_path.exists():
            return None
        return read_snapshot(snapshot_path)
    return None


def _parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, _NATIVE_DATETIME):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        parsed = _NATIVE_DATETIME.fromisoformat(value)
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
    raise ValueError(f"Unsupported datetime value: {value!r}")
