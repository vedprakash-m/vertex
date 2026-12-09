from __future__ import annotations

import logging
import os
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, TypedDict

from src.core.context_gap_store import append_context_gap
from src.core.exceptions import ConfigError
from src.core.fact_sor_state import resolve_family_sor_mode
from src.core.milestone_engine import assess_milestone_health, build_critical_path
from src.core.models_v2 import Dependency, LegacyDependency, Milestone
from src.core.pipeline import StageContext, capture_milestone_trajectory_snapshot
from src.core.program_fact_store import (
    ProgramFactSnapshot, build_legacy_program_fact_snapshot, load_program_facts,
    project_dependencies, project_milestones,
)
from src.core.stages.sor_gated_load import (
    record_report_family_selector, report_reality_scope, retained_report_fact_snapshot,
)
from src.core.store_factory import build_trajectory_store_for_program_id

_ALLOW_LEGACY_MILESTONE_ROLLBACK_ENV = "VERTEX_REPORT_ALLOW_LEGACY_MILESTONE_ROLLBACK"
log = logging.getLogger(__name__)


class _ArchiveOptions(TypedDict, total=False):
    archive_root: Path


class MilestoneStage:
    def name(self) -> str:
        return "milestone"

    def execute(self, ctx: StageContext) -> StageContext:
        if ctx.milestone_assessments is not None:
            return ctx
        ctx = replace(ctx, milestone_legacy_rollback=False)
        if ctx.resolved_edition_type is not None and ctx.resolved_edition_type.value == "lookback":
            return replace(ctx, milestones=(), milestone_assessments=(), milestone_trajectory_snapshot=None, milestone_warnings=())
        if ctx.resolved_v2 is None or ctx.programs_root is None or ctx.data_as_of is None:
            return replace(ctx, milestones=(), milestone_assessments=(), milestone_trajectory_snapshot=None, milestone_warnings=())

        programs_root = ctx.programs_root
        data_as_of = ctx.data_as_of
        program_id = ctx.resolved_v2.paths.program_id
        fact_snapshot = retained_report_fact_snapshot(ctx, program_id)
        scope = report_reality_scope(ctx, program_id, fact_snapshot)
        ctx = replace(ctx, report_reality=None)
        retained_reality: list[Any] = []

        # S-8a: read through ProgramReality when the milestone authority family is non-legacy.
        # This must honor per-family flips even when the program default remains legacy.
        sor_mode = resolve_family_sor_mode(program_id, "workitem.state", programs_root=programs_root)
        ctx = record_report_family_selector(ctx, scope, "workitem.state", sor_mode)
        if sor_mode != "legacy":
            milestones, dependencies, warnings, lineage, legacy_rollback = _load_milestones_via_reality(
                program_id,
                programs_root=ctx.programs_root,
                load_program_reality=(
                    getattr(ctx.stage_support, "load_program_reality", None)
                    if ctx.stage_support is not None
                    else None
                ),
                as_of=ctx.data_as_of,
                edition_name=ctx.edition_name,
                archive_root=ctx.archive_root,
                fact_snapshot=fact_snapshot,
                on_loaded=retained_reality.append if scope is not None else None,
            )
            ctx = replace(ctx, milestone_legacy_rollback=legacy_rollback)
            if retained_reality:
                ctx = replace(ctx, report_reality=retained_reality[0])
        else:
            archive_options = {"archive_root": ctx.archive_root} if ctx.archive_root is not None else {}
            try:
                milestones = _load_current_milestones(program_id, programs_root=ctx.programs_root, **archive_options)
                dependencies = _load_current_dependencies(program_id, programs_root=ctx.programs_root, **archive_options)
            except ConfigError as exc:
                return replace(
                    ctx,
                    milestones=(),
                    milestone_assessments=(),
                    milestone_trajectory_snapshot=None,
                    milestone_lineage={},
                    milestone_warnings=(f"Milestones skipped: {exc}",),
                )
            warnings = ()
            lineage = {}

        if not milestones:
            return replace(
                ctx,
                milestones=(),
                milestone_assessments=(),
                milestone_trajectory_snapshot=None,
                milestone_lineage=lineage,
                milestone_warnings=warnings,
            )

        trajectory_store = build_trajectory_store_for_program_id(
            program_id,
            programs_root=programs_root,
        )
        trajectories = {
            item_id: trajectory_store.read(program_id, item_id)
            for milestone in milestones
            for item_id in milestone.linked_work_item_ids
        }
        critical_path_ids = {milestone.id for milestone in build_critical_path(milestones, dependencies)}
        assessments = tuple(
            replace(
                assess_milestone_health(
                    milestone,
                    ctx.items,
                    trajectories,
                    data_as_of,
                ),
                critical_path=milestone.id in critical_path_ids,
            )
            for milestone in milestones
        )
        trajectory_snapshot = capture_milestone_trajectory_snapshot(
            program_id,
            trajectory_store,
            trajectories,
        )
        if not ctx.dry_run: _emit_coverage_gap_findings(program_id, assessments, programs_root=ctx.programs_root)
        return replace(
            ctx,
            milestones=milestones,
            milestone_assessments=assessments,
            milestone_trajectory_snapshot=trajectory_snapshot,
            milestone_lineage=lineage,
            milestone_warnings=warnings,
        )


def _load_milestones_via_reality(
    program_id: str,
    *,
    programs_root,
    load_program_reality=None,
    as_of=None,
    edition_name: str | None = None,
    archive_root=None,
    fact_snapshot: ProgramFactSnapshot | None = None,
    on_loaded: Callable[[Any], None] | None = None,
) -> tuple[
    tuple[Milestone, ...], tuple[Dependency | LegacyDependency, ...],
    tuple[str, ...], dict[str, dict[str, str | None]], bool,
]:
    """S-8a: load milestones from ProgramReality (shadow/primary SoR paths).

    The final return value records whether the audited legacy rollback was
    used. The report facade injects ``ProgramReality.load`` so the pipeline
    has one explicit read facade.
    """
    try:
        if load_program_reality is None:
            from src.core.program_reality import ProgramReality  # noqa: PLC0415

            kwargs = {
                "programs_root": programs_root,
                "as_of": as_of,
                "edition_name": edition_name,
            }
            if archive_root is not None:
                kwargs["archive_root"] = archive_root
            if fact_snapshot is not None:
                kwargs["fact_snapshot"] = fact_snapshot
            reality = ProgramReality.load(program_id, **kwargs)
        else:
            reality = load_program_reality(
                program_id,
                programs_root=programs_root,
                as_of=as_of,
                edition_name=edition_name,
                archive_root=archive_root,
                **({"fact_snapshot": fact_snapshot} if fact_snapshot is not None else {}),
            )
        milestone_assessments = tuple(reality.milestones())
        milestones = tuple(fa.record for fa in milestone_assessments)
        lineage = _milestone_lineage_map(milestone_assessments)
        dependency_assessments = tuple(reality.dependencies())
        dependencies = tuple(assessment.record for assessment in dependency_assessments)
        if on_loaded is not None:
            on_loaded(reality)
        return milestones, dependencies, (), lineage, False
    except ConfigError as exc:
        return (), (), (f"Milestones skipped (reality): {exc}",), {}, False
    except Exception as exc:  # noqa: BLE001
        if not _legacy_milestone_rollback_enabled():
            raise ConfigError(
                "ProgramReality milestone read failed while workitem.state SoR is non-legacy. "
                f"Set {_ALLOW_LEGACY_MILESTONE_ROLLBACK_ENV}=1 to use the audited legacy rollback path."
            ) from exc
        archive_options = {"archive_root": archive_root} if archive_root is not None else {}
        fallback_milestones = project_milestones(build_legacy_program_fact_snapshot(
            program_id, programs_root=programs_root, fact_types=("milestone.entry",), **archive_options,
        ))
        fallback_deps = project_dependencies(build_legacy_program_fact_snapshot(
            program_id, programs_root=programs_root, fact_types=("dependency.link",), **archive_options,
        ))
        return (
            fallback_milestones,
            fallback_deps,
            (
                "[S-8a] degraded to legacy milestone source via audited rollback flag; "
                f"{_ALLOW_LEGACY_MILESTONE_ROLLBACK_ENV}=1; ProgramReality error: {exc}",
            ),
            {},
            True,
        )


def _milestone_lineage_map(milestone_assessments: tuple[Any, ...]) -> dict[str, dict[str, str | None]]:
    lineage_by_id: dict[str, dict[str, str | None]] = {}
    for assessment in milestone_assessments:
        record = getattr(assessment, "record", None)
        milestone_id = getattr(record, "id", None)
        if not milestone_id:
            continue
        lineage = getattr(assessment, "lineage", None)
        if lineage is None:
            continue
        lineage_by_id[str(milestone_id)] = {
            "source_document_key": getattr(lineage, "source_document_key", None),
            "approval_event_id": getattr(lineage, "approval_event_id", None),
            "truth_level": getattr(getattr(assessment, "truth_level", None), "value", None),
            "disputed": "true" if getattr(assessment, "disputed", False) else "false",
            "stale": "true" if getattr(assessment, "stale", False) else "false",
        }
    return lineage_by_id


def _emit_coverage_gap_findings(program_id: str, assessments: tuple[Any, ...], *, programs_root) -> None:
    """ADF-W1.7: surface each no-evidence milestone assessment as a context gap.

    Best-effort: a gap-store write failure must never break report assembly.
    """
    for assessment in assessments:
        if not getattr(assessment, "coverage_gap", False):
            continue
        try:
            append_context_gap(
                feature="milestone_engine",
                program=program_id,
                field="linked_work_item_ids",
                severity="quality_degraded",
                message=(
                    f"Milestone {assessment.milestone_id} has incomplete linked-item evidence; "
                    f"computed_health={assessment.computed_health.value}. {assessment.reasoning}"
                ),
                impact_estimate="high",
                programs_root=programs_root,
            )
        except Exception:
            log.warning("Unable to record a context gap for a milestone with incomplete evidence.")


def _legacy_milestone_rollback_enabled() -> bool:
    return os.environ.get(_ALLOW_LEGACY_MILESTONE_ROLLBACK_ENV, "").strip().lower() in {"1", "true", "yes", "on"}


def _load_current_milestones(program_id: str, *, programs_root, archive_root: Path | None = None) -> tuple[Milestone, ...]:
    archive_options: _ArchiveOptions = {"archive_root": archive_root} if archive_root is not None else {}
    return project_milestones(
        load_program_facts(
            program_id,
            programs_root=programs_root,
            fact_types=("milestone.entry",),
            **archive_options,
        )
    )


def _load_current_dependencies(program_id: str, *, programs_root, archive_root: Path | None = None) -> tuple[Dependency | LegacyDependency, ...]:
    archive_options: _ArchiveOptions = {"archive_root": archive_root} if archive_root is not None else {}
    return project_dependencies(
        load_program_facts(
            program_id,
            programs_root=programs_root,
            fact_types=("dependency.link",),
            **archive_options,
        )
    )
