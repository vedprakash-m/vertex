"""Historical doctor adapters for channel-health diagnostics."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from src.commands.doctor_checks.capability_checks import run_capability_review_check as _run_capability_review_check_impl
from src.commands.doctor_checks.channel_delta_checks import channel_delta_check as _channel_delta_check_impl
from src.commands.doctor_checks.channel_delta_checks import channel_health_snapshot as _channel_health_snapshot_impl
from src.commands.doctor_checks.channel_runtime_support_checks import channel_auth_failure_detail as _channel_auth_failure_detail
from src.commands.doctor_checks.channel_surface_checks import ado_pr_coverage_check as _ado_pr_coverage_check_impl
from src.commands.doctor_checks.channel_surface_checks import channel_detail_check as _channel_detail_check_impl
from src.commands.doctor_checks.channel_surface_checks import extract_kusto_failed_target as _extract_kusto_failed_target_impl
from src.commands.doctor_checks.channel_surface_checks import channel_last_error as _channel_last_error_impl
from src.commands.doctor_checks.hygiene_checks import run_hygiene_nudge_check as _run_hygiene_nudge_check_impl
from src.commands.doctor_checks.m365_review_checks import artifact_is_missing_m365_id as _artifact_is_missing_m365_id_impl
from src.commands.doctor_checks.m365_review_checks import m365_discovery_check as _m365_discovery_check_impl
from src.commands.doctor_checks.m365_review_checks import m365_registry_promotion_check as _m365_registry_promotion_check_impl
from src.commands.doctor_checks.m365_review_checks import m365_registry_review_check as _m365_registry_review_check_impl
from src.commands.doctor_checks.m365_review_checks import summarize_m365_discovery as _summarize_m365_discovery_impl
from src.commands.doctor_checks.m365_review_checks import summarize_m365_discovery_comparison as _summarize_m365_discovery_comparison_impl
from src.commands.doctor_checks.m365_review_checks import summarize_m365_registry_review as _summarize_m365_registry_review_impl
from src.commands.doctor_checks.models import DoctorCheck
from src.core.m365_registry_store import M365RegistryArtifact


def _ado_pr_coverage_check(workstreams: tuple[Any, ...]) -> DoctorCheck:
    return _ado_pr_coverage_check_impl(workstreams)


def _channel_detail_check(
    channel_name: str,
    entry: dict[str, Any],
    *,
    current_kusto_targets: tuple[str, ...] = (),
) -> DoctorCheck:
    return _channel_detail_check_impl(
        channel_name,
        entry,
        current_kusto_targets=current_kusto_targets,
        channel_auth_failure_detail_fn=_channel_auth_failure_detail,
    )


def _channel_last_error(
    channel_name: str,
    entry: dict[str, Any],
    *,
    current_kusto_targets: tuple[str, ...] = (),
) -> str | None:
    return _channel_last_error_impl(
        channel_name,
        entry,
        current_kusto_targets=current_kusto_targets,
    )


def _extract_kusto_failed_target(last_error: str) -> str | None:
    return _extract_kusto_failed_target_impl(last_error)


def _m365_discovery_check(entry: dict[str, Any], *, previous_entry: dict[str, Any] | None = None) -> DoctorCheck:
    return _m365_discovery_check_impl(entry, previous_entry=previous_entry)


def _summarize_m365_discovery(entry: dict[str, Any]) -> str:
    return _summarize_m365_discovery_impl(entry)


def _artifact_is_missing_m365_id(artifact: M365RegistryArtifact) -> bool:
    return _artifact_is_missing_m365_id_impl(artifact)


def _summarize_m365_registry_review(metadata: dict[str, Any]) -> str:
    return _summarize_m365_registry_review_impl(metadata)


def _m365_registry_review_check(metadata: dict[str, Any]) -> DoctorCheck:
    return _m365_registry_review_check_impl(metadata)


def _m365_registry_promotion_check(metadata: dict[str, Any]) -> DoctorCheck:
    return _m365_registry_promotion_check_impl(metadata)


def _channel_delta_check(
    *,
    previous_gathered_at: datetime,
    current_channels: dict[str, dict[str, Any]],
    previous_channels: dict[str, dict[str, Any]],
    current_failed_queries: list[str],
    previous_query_states: dict[str, dict[str, Any]],
    current_stale_queries: list[str],
    current_frozen_queries: list[str],
    current_m365_discovery: dict[str, Any],
    previous_m365_discovery: dict[str, Any],
) -> DoctorCheck:
    return _channel_delta_check_impl(
        previous_gathered_at=previous_gathered_at,
        current_channels=current_channels,
        previous_channels=previous_channels,
        current_failed_queries=current_failed_queries,
        previous_query_states=previous_query_states,
        current_stale_queries=current_stale_queries,
        current_frozen_queries=current_frozen_queries,
        current_m365_discovery=current_m365_discovery,
        previous_m365_discovery=previous_m365_discovery,
    )


def _channel_health_snapshot(channel_entries: dict[str, dict[str, Any]]) -> tuple[list[str], list[str], int | None]:
    return _channel_health_snapshot_impl(channel_entries)


def _summarize_m365_discovery_comparison(entry: dict[str, Any], previous_entry: dict[str, Any] | None) -> str:
    return _summarize_m365_discovery_comparison_impl(entry, previous_entry)


def _capability_review_check(
    program_id: str | None,
    programs_root: Path,
    *,
    warn_on_incomplete: bool = False,
) -> DoctorCheck | None:
    return _run_capability_review_check_impl(
        program_id,
        programs_root,
        warn_on_incomplete=warn_on_incomplete,
    )


def _hygiene_nudge_check(*, resolved, programs_root: Path) -> DoctorCheck | None:
    return _run_hygiene_nudge_check_impl(resolved=resolved, programs_root=programs_root)
