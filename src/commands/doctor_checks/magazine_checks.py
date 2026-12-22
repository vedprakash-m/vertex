from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import re
from typing import Any, cast
from uuid import UUID

import yaml

from src.commands.doctor_checks.models import DoctorCheck, DoctorReport
from src.core.knowledge_store import get_shared_knowledge_root
from src.core.magazine.archive import ArchiveRevision, load_release, verify_release
from src.core.magazine.digest import packet_digest
from src.core.magazine.intent_state import open_save_intents
from src.core.magazine.models import ResolvedIssue
from src.core.magazine.packets import current_attestation, latest_packet
from src.core.magazine import records as lifecycle_records
from src.core.magazine.paths import resolve_program_root
from src.core.magazine.receipts import (
    ObservationMode,
    SaveIntent,
    load_metric_observations,
    latest_observation,
    load_receipts,
)
from src.core.magazine.store import load_edition, load_plan, resolve_issue


_ISSUE_DIR = re.compile(r"issue_(\d{3,})")
_REVISION_DIR = re.compile(r"arev_(\d+)")
_CHECK_LABELS = (
    "Magazine Setup",
    "Magazine References",
    "Magazine Attestations",
    "Magazine Archives",
    "Magazine Intents",
    "Magazine Publish Receipts",
    "Magazine Send State",
    "Magazine Metrics",
    "Magazine Retention",
    "Magazine Records",
    "Magazine Edition IDs",
)
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_IDENTIFIER_FORMATS = frozenset(
    {"ado_id", "sev_range", "time_range", "sku_tier"}
)
_PACKET_EMAIL_FIELDS = ("subject", "intro", "instructions", "closing")
_RECORD_FILES = (
    "receipts.jsonl",
    "replies.jsonl",
    "reply_excerpts.jsonl",
    "reply_excerpts.yaml",
    "approvals.jsonl",
    "metrics.jsonl",
    "packets.jsonl",
)


@dataclass(frozen=True, slots=True)
class _ResolvedMagazineIssue:
    issue: ResolvedIssue
    root: Path


@dataclass(frozen=True, slots=True)
class _VerifiedRelease:
    edition_id: str
    issue: int
    arev: int
    archive_digest: str
    binding: dict[str, Any]
    confirmed_at: datetime | None


def run_magazine_doctor(
    *,
    program_id: str,
    programs_root: Path,
    editions_root: Path | None = None,
    now: datetime | None = None,
) -> DoctorReport:
    resolved_now = _ensure_utc(now or datetime.now(timezone.utc))
    program_root = resolve_program_root(programs_root, program_id)
    magazine_root = program_root / "magazine"
    if not magazine_root.exists():
        return DoctorReport(
            edition=program_id,
            checks=tuple(
                DoctorCheck(label, "info", f"No magazine content configured for {program_id}.")
                for label in _CHECK_LABELS
            ),
        )

    issues, reference_errors = _resolve_issues(program_root)
    reference_check = DoctorCheck(
        "Magazine References",
        "fail" if reference_errors else "ok",
        (
            "Magazine references resolve for all editions and issues."
            if not reference_errors
            else "Reference errors: " + "; ".join(reference_errors)
        ),
        metadata={"resolved_issue_count": len(issues)},
    )
    attestation_check = _attestation_check(issues)
    archive_check, releases = _archive_check(program_root)
    publish_check, send_check, metrics_check = _delivery_checks(
        program_root,
        issues,
        releases,
        resolved_now,
    )
    collision_check = _edition_collision_check(
        program_root,
        editions_root or programs_root.parent / "editions",
    )
    setup_check = _setup_check(program_root, issues, reference_errors)
    intent_check = _intent_check(program_root, issues, resolved_now)
    retention_check = _retention_check(program_root, issues, resolved_now)
    records_check = _records_check(program_root)
    return DoctorReport(
        edition=program_id,
        checks=(
            setup_check,
            reference_check,
            attestation_check,
            archive_check,
            intent_check,
            publish_check,
            send_check,
            metrics_check,
            retention_check,
            records_check,
            collision_check,
        ),
    )


def _setup_check(
    program_root: Path,
    issues: tuple[_ResolvedMagazineIssue, ...],
    reference_errors: tuple[str, ...],
) -> DoctorCheck:
    if reference_errors:
        return DoctorCheck(
            "Magazine Setup",
            "fail",
            "Magazine configuration is incomplete: " + "; ".join(reference_errors),
        )
    if not issues:
        return DoctorCheck(
            "Magazine Setup",
            "warn",
            "Magazine edition or issue records are not configured.",
        )
    missing: list[str] = []
    registry_paths = (
        program_root / "people_directory.yaml",
        program_root.parent.parent / "knowledge" / "people_directory.yaml",
    )
    if not any(path.is_file() for path in registry_paths):
        missing.append("people directory is missing")
    people_addresses = _people_addresses(program_root)
    for resolved in issues:
        edition = resolved.issue.edition
        try:
            UUID(edition.sharepoint.list_id.strip())
        except (ValueError, AttributeError):
            missing.append(
                f"{edition.edition_id}: SharePoint list ID is not a GUID"
            )
        if not edition.audiences:
            missing.append(f"{edition.edition_id}: audiences are missing")
        for audience in edition.audiences:
            address = audience.distribution_list.strip()
            if not address or _EMAIL.fullmatch(address) is None:
                missing.append(
                    f"{edition.edition_id}: distribution list {address!r} "
                    "is not an SMTP address"
                )
            elif address.casefold() in people_addresses:
                missing.append(
                    f"{edition.edition_id}: distribution list {address!r} "
                    "equals a registered person address"
                )
        packet_missing = [
            field
            for field in _PACKET_EMAIL_FIELDS
            if not isinstance(edition.packet_email.get(field), str)
            or not str(edition.packet_email.get(field)).strip()
        ]
        if packet_missing:
            missing.append(
                f"{edition.edition_id}: packet_email is missing "
                + ", ".join(packet_missing)
            )
        unknown_formats = sorted(
            set(edition.identifier_formats) - _IDENTIFIER_FORMATS
        )
        if unknown_formats:
            missing.append(
                f"{edition.edition_id}: unknown identifier format "
                + ", ".join(unknown_formats)
            )
        if resolved.issue.plan.target_send_date.weekday() >= 5:
            missing.append(
                f"{edition.edition_id}/issue_{resolved.issue.plan.issue:03d}: "
                "target send date is not a weekday"
            )
        raw_edition = _load_yaml_mapping(
            program_root
            / "magazine"
            / "editions"
            / edition.edition_id
            / "edition.yaml"
        )
        raw_plan = _load_yaml_mapping(resolved.root / "plan.yaml")
        intake = raw_plan.get("intake")
        if intake in {"list", True}:
            configured = raw_edition.get("intake")
            if not isinstance(configured, dict) or not {
                "list_id",
                "columns",
            }.issubset(configured):
                missing.append(
                    f"{edition.edition_id}/issue_{resolved.issue.plan.issue:03d}: "
                    "intake is enabled with incomplete configuration"
                )
    if missing:
        return DoctorCheck(
            "Magazine Setup",
            "fail",
            "Magazine setup errors: " + "; ".join(missing),
        )
    return DoctorCheck(
        "Magazine Setup",
        "ok",
        "Magazine edition, target, distribution and registry setup is complete.",
    )


def _resolve_issues(
    program_root: Path,
) -> tuple[tuple[_ResolvedMagazineIssue, ...], tuple[str, ...]]:
    resolved: list[_ResolvedMagazineIssue] = []
    errors: list[str] = []
    editions_root = program_root / "magazine" / "editions"
    for edition_path in sorted(editions_root.iterdir()) if editions_root.exists() else ():
        if not edition_path.is_dir():
            continue
        try:
            edition = load_edition(program_root, edition_path.name)
            issue_root = edition_path / "issues"
            issue_paths = (
                sorted(issue_root.iterdir())
                if issue_root.exists()
                else ()
            )
            for issue_path in issue_paths:
                match = _ISSUE_DIR.fullmatch(issue_path.name)
                if not issue_path.is_dir() or match is None:
                    continue
                number = int(match.group(1))
                try:
                    plan = load_plan(program_root, edition.edition_id, number)
                    resolved.append(
                        _ResolvedMagazineIssue(
                            resolve_issue(program_root, edition, plan),
                            issue_path,
                        )
                    )
                except (OSError, ValueError, KeyError, TypeError) as error:
                    errors.append(
                        f"{edition.edition_id}/issue_{number:03d}: {error}"
                    )
        except (OSError, ValueError, KeyError, TypeError) as error:
            errors.append(f"{edition_path.name}: {error}")
    return tuple(resolved), tuple(errors)


def _attestation_check(
    issues: tuple[_ResolvedMagazineIssue, ...],
) -> DoctorCheck:
    stale: list[str] = []
    for resolved_issue in issues:
        packets_path = resolved_issue.root / "packets.jsonl"
        attestations_path = resolved_issue.root / "attestations.jsonl"
        packet_rows = _jsonl_rows(packets_path)
        if any(row.get("schema_version") == "3.0" for row in packet_rows):
            replies = _jsonl_rows(resolved_issue.root / "replies.jsonl")
            excerpts = _jsonl_rows(
                resolved_issue.root / "reply_excerpts.jsonl"
            )
            approvals = _jsonl_rows(
                resolved_issue.root / "approvals.jsonl"
            )
            for resolved in resolved_issue.issue.items:
                identity = (
                    f"{resolved_issue.issue.edition.edition_id}/"
                    f"issue_{resolved_issue.issue.plan.issue:03d}/"
                    f"{resolved.item.id}"
                )
                packet = next(
                    (
                        row
                        for row in reversed(packet_rows)
                        if row.get("item_id") == resolved.item.id
                        and row.get("item_revision") == resolved.item.revision
                    ),
                    None,
                )
                if packet is None:
                    stale.append(f"{identity}: packet is missing")
                    continue
                digest = packet_digest(
                    resolved,
                    resolved.placement,
                    evidence_labels=(
                        resolved_issue.issue.edition.evidence_labels
                    ),
                    tiles=getattr(resolved_issue.issue.plan, "tiles", ()),
                )
                if packet.get("digest") != digest:
                    stale.append(f"{identity}: packet is stale")
                    continue
                reply = next(
                    (
                        row
                        for row in reversed(replies)
                        if row.get("packet_id") == packet.get("packet_id")
                        and row.get("item_revision") == resolved.item.revision
                        and row.get("digest") == digest
                    ),
                    None,
                )
                if reply is None or reply.get("verdict") != "yes":
                    stale.append(f"{identity}: current yes reply is missing")
                    continue
                if not any(
                    row.get("reply_id") == reply.get("reply_id")
                    and row.get("text")
                    for row in excerpts
                ):
                    stale.append(f"{identity}: reply excerpt is missing")
                    continue
                if not any(
                    row.get("reply_id") == reply.get("reply_id")
                    and row.get("item_id") == resolved.item.id
                    and row.get("item_revision") == resolved.item.revision
                    and row.get("digest") == digest
                    for row in approvals
                ):
                    stale.append(f"{identity}: approval is missing")
            continue
        for resolved in resolved_issue.issue.items:
            identity = (
                f"{resolved_issue.issue.edition.edition_id}/"
                f"issue_{resolved_issue.issue.plan.issue:03d}/{resolved.item.id}"
            )
            try:
                packet = latest_packet(
                    packets_path,
                    program_id=resolved_issue.issue.edition.program_id,
                    edition_id=resolved_issue.issue.edition.edition_id,
                    issue=resolved_issue.issue.plan.issue,
                    item_id=resolved.item.id,
                )
                if packet is None:
                    stale.append(f"{identity}: packet is missing")
                    continue
                if (
                    packet.item_revision != resolved.item.revision
                    or packet.owner_entity_id != resolved.owner.entity_id
                    or packet.digest
                    != packet_digest(
                        resolved,
                        resolved.placement,
                        tiles=getattr(resolved_issue.issue.plan, "tiles", ()),
                    )
                ):
                    stale.append(f"{identity}: packet is stale")
                    continue
                attestation = current_attestation(attestations_path, packet)
                if attestation is None:
                    stale.append(f"{identity}: attestation is missing or stale")
                elif attestation.verdict != "yes":
                    stale.append(
                        f"{identity}: latest verdict is {attestation.verdict!r}"
                    )
            except (OSError, ValueError, TypeError) as error:
                stale.append(f"{identity}: {error}")
    if stale:
        return DoctorCheck(
            "Magazine Attestations",
            "warn",
            "Stale attestation state: " + "; ".join(stale),
            metadata={"stale_count": len(stale)},
        )
    return DoctorCheck(
        "Magazine Attestations",
        "ok",
        "Every placed item has a current yes attestation.",
    )


def _archive_check(
    program_root: Path,
) -> tuple[DoctorCheck, tuple[_VerifiedRelease, ...]]:
    archive_root = program_root / "magazine" / "archive"
    corrupt: list[str] = []
    releases: list[_VerifiedRelease] = []
    for edition_path in sorted(archive_root.iterdir()) if archive_root.exists() else ():
        if not edition_path.is_dir():
            continue
        for issue_path in sorted(edition_path.iterdir()):
            issue_match = _ISSUE_DIR.fullmatch(issue_path.name)
            if not issue_path.is_dir() or issue_match is None:
                continue
            issue_number = int(issue_match.group(1))
            for revision_path in sorted(issue_path.iterdir()):
                revision_match = _REVISION_DIR.fullmatch(revision_path.name)
                if not revision_path.is_dir() or revision_match is None:
                    continue
                if (revision_path / "tombstone.json").exists():
                    continue
                arev = int(revision_match.group(1))
                manifest_path = revision_path / "manifest.json"
                try:
                    raw_manifest = json.loads(
                        manifest_path.read_text(encoding="utf-8")
                    )
                except (OSError, json.JSONDecodeError):
                    raw_manifest = None
                if (
                    isinstance(raw_manifest, dict)
                    and raw_manifest.get("schema_version") == "3.0"
                ):
                    try:
                        digest = raw_manifest["archive_digest"]
                        binding = raw_manifest["binding"]
                        if (
                            not isinstance(digest, str)
                            or re.fullmatch(r"[0-9a-f]{64}", digest) is None
                            or not isinstance(binding, dict)
                            or not isinstance(binding.get("pin_epoch"), int)
                            or isinstance(binding.get("pin_epoch"), bool)
                            or binding["pin_epoch"] < 1
                        ):
                            raise ValueError("v3 archive manifest is invalid")
                        confirmed_at = None
                        approval = raw_manifest.get("publisher_approval")
                        if isinstance(approval, dict):
                            recorded = approval.get("recorded", approval)
                            if isinstance(recorded, dict):
                                asserted_at = recorded.get("asserted_at")
                                if isinstance(asserted_at, str):
                                    confirmed_at = _parse_time(
                                        asserted_at,
                                        "publisher approval asserted_at",
                                    )
                    except (KeyError, TypeError, ValueError) as error:
                        corrupt.append(
                            f"{edition_path.name}/issue_{issue_number:03d}/"
                            f"arev_{arev}: {error}"
                        )
                        continue
                    releases.append(
                        _VerifiedRelease(
                            edition_path.name,
                            issue_number,
                            arev,
                            digest,
                            dict(binding),
                            confirmed_at,
                        )
                    )
                    continue
                try:
                    revision = load_release(
                        program_root,
                        edition_path.name,
                        issue_number,
                        arev,
                    )
                except (KeyError, OSError, TypeError, ValueError, json.JSONDecodeError):
                    revision = None
                if revision is None or not verify_release(revision):
                    corrupt.append(
                        f"{edition_path.name}/issue_{issue_number:03d}/arev_{arev}"
                    )
                    continue
                try:
                    manifest = json.loads(
                        (revision_path / "manifest.json").read_text(encoding="utf-8")
                    )
                    publisher_approval = manifest["publisher_approval"]
                    recorded = (
                        publisher_approval.get("recorded", publisher_approval)
                        if isinstance(publisher_approval, dict)
                        else publisher_approval
                    )
                    if not isinstance(recorded, dict):
                        raise ValueError("publisher approval is invalid")
                    confirmed_at = _parse_time(
                        recorded["asserted_at"],
                        "publisher approval asserted_at",
                    )
                except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
                    corrupt.append(
                        f"{edition_path.name}/issue_{issue_number:03d}/arev_{arev}: {error}"
                    )
                    continue
                releases.append(
                    _VerifiedRelease(
                        edition_path.name,
                        issue_number,
                        arev,
                        revision.archive_digest,
                        {},
                        confirmed_at,
                    )
                )
    if corrupt:
        return (
            DoctorCheck(
                "Magazine Archives",
                "fail",
                "Corrupt non-withdrawn archive revisions: " + "; ".join(corrupt),
                metadata={"corrupt_count": len(corrupt)},
            ),
            tuple(releases),
        )
    return (
        DoctorCheck(
            "Magazine Archives",
            "ok",
            f"{len(releases)} complete archive revision(s); withdrawn revisions excluded.",
        ),
        tuple(releases),
    )


def _delivery_checks(
    program_root: Path,
    issues: tuple[_ResolvedMagazineIssue, ...],
    releases: tuple[_VerifiedRelease, ...],
    now: datetime,
) -> tuple[DoctorCheck, DoctorCheck, DoctorCheck]:
    roots = {
        (resolved.issue.edition.edition_id, resolved.issue.plan.issue): resolved.root
        for resolved in issues
    }
    delayed_publish: list[str] = []
    unknown_sends: list[str] = []
    pending_sends: list[str] = []
    delayed_metrics: list[str] = []
    receipt_errors: list[str] = []
    metric_errors: list[str] = []
    for release in releases:
        issue_root = roots.get((release.edition_id, release.issue))
        if issue_root is None:
            receipt_errors.append(
                f"{release.edition_id}/issue_{release.issue:03d}: issue inputs are missing"
            )
            continue
        try:
            raw_receipts = _jsonl_rows(issue_root / "receipts.jsonl")
            if any(
                row.get("schema_version") == "3.0"
                for row in raw_receipts
            ):
                records = lifecycle_records.load_issue(
                    program_root, release.edition_id, release.issue
                )
                publish = next(
                    (
                        row
                        for row in reversed(records.receipts)
                        if row.get("record_type") == "observation"
                        and row.get("kind") == "publish"
                        and row.get("result") == "match"
                        and row.get("pin_epoch")
                        == release.binding.get("pin_epoch")
                    ),
                    None,
                )
                observed_at = (
                    _parse_time(
                        publish.get("observed_at"),
                        "publish observed_at",
                    )
                    if publish is not None
                    else None
                )
                publish_matches = publish is not None and observed_at is not None
                if (
                    not publish_matches
                    and release.confirmed_at is not None
                    and now - release.confirmed_at >= timedelta(days=7)
                ):
                    delayed_publish.append(
                        f"{release.edition_id}/issue_{release.issue:03d}/"
                        f"arev_{release.arev}"
                    )
                send = next(
                    (
                        row
                        for row in reversed(records.receipts)
                        if row.get("record_type") == "send_attempt"
                        and row.get("arev") == release.arev
                    ),
                    None,
                )
                if send is not None and send.get("status") == "failed":
                    unknown_sends.append(
                        f"{release.edition_id}/issue_{release.issue:03d}/"
                        f"arev_{release.arev}"
                    )
                if (
                    not publish_matches
                    or observed_at is None
                    or now - observed_at < timedelta(days=35)
                ):
                    continue
                if not any(
                    row.get("read_id")
                    and row.get("observed_at")
                    and row.get("complete") is True
                    for row in records.metrics
                ):
                    delayed_metrics.append(
                        f"{release.edition_id}/issue_{release.issue:03d}"
                    )
                continue
            receipts = load_receipts(issue_root / "receipts.jsonl")
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
            receipt_errors.append(
                f"{release.edition_id}/issue_{release.issue:03d} receipts: {error}"
            )
            continue
        publish = _latest_release_receipt(
            receipts,
            mode="publish",
            archive_digest=release.archive_digest,
        )
        publish_matches = publish is not None and publish.result == "match"
        if (
            not publish_matches
            and release.confirmed_at is not None
            and now - release.confirmed_at >= timedelta(days=7)
        ):
            delayed_publish.append(
                f"{release.edition_id}/issue_{release.issue:03d}/"
                f"arev_{release.arev}"
            )
        send = _latest_release_receipt(
            receipts,
            mode="send",
            archive_digest=release.archive_digest,
        )
        if send is not None and send.result == "unknown":
            unknown_sends.append(
                f"{release.edition_id}/issue_{release.issue:03d}/"
                f"arev_{release.arev}"
            )
        if (
            not publish_matches
            or publish is None
            or now - publish.observed_at < timedelta(days=35)
        ):
            continue
        try:
            metrics = load_metric_observations(issue_root / "metrics.jsonl")
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
            metric_errors.append(
                f"{release.edition_id}/issue_{release.issue:03d} metrics: {error}"
            )
            continue
        if not any(metric.page == publish.page for metric in metrics):
            delayed_metrics.append(
                f"{release.edition_id}/issue_{release.issue:03d}"
            )
    for resolved in issues:
        for row in _jsonl_rows(resolved.root / "receipts.jsonl"):
            if (
                row.get("record_type") == "send_attempt"
                and row.get("status") == "pending"
            ) or (
                row.get("kind") == "send"
                and row.get("outcome") == "pending"
            ):
                pending_sends.append(
                    f"{resolved.issue.edition.edition_id}/"
                    f"issue_{resolved.issue.plan.issue:03d}"
                )
    publish_status = "fail" if receipt_errors else "warn" if delayed_publish else "ok"
    publish_detail = (
        "Magazine receipt journals are invalid: " + "; ".join(receipt_errors)
        if receipt_errors
        else "Releases missing a publish receipt after 7 days: " + ", ".join(delayed_publish)
        if delayed_publish
        else "Every release older than 7 days has a publish match."
    )
    return (
        DoctorCheck("Magazine Publish Receipts", publish_status, publish_detail),
        DoctorCheck(
            "Magazine Send State",
            "fail" if pending_sends else "warn" if unknown_sends else "ok",
            (
                "Pending send attempts require resolution: "
                + ", ".join(sorted(set(pending_sends)))
                if pending_sends
                else "Unknown send state for: " + ", ".join(unknown_sends)
                if unknown_sends
                else "No pending or unknown send state remains."
            ),
        ),
        DoctorCheck(
            "Magazine Metrics",
            "fail" if receipt_errors or metric_errors else "warn" if delayed_metrics else "ok",
            (
                "Cannot assess metrics because receipt journals are invalid: "
                + "; ".join(receipt_errors)
                if receipt_errors
                else "Magazine metric journals are invalid: "
                + "; ".join(metric_errors)
                if metric_errors
                else "Published issues without metrics after 35 days: "
                + ", ".join(delayed_metrics)
                if delayed_metrics
                else "Every published issue older than 35 days has metric observations."
            ),
        ),
    )


def _latest_release_receipt(
    receipts: tuple[Any, ...],
    *,
    mode: str,
    archive_digest: str,
):
    candidates = [
        receipt
        for receipt in receipts
        if receipt.mode == mode
        and receipt.archive_digest == archive_digest
    ]
    return latest_observation(candidates, ObservationMode(mode))


def _intent_check(
    program_root: Path,
    issues: tuple[_ResolvedMagazineIssue, ...],
    now: datetime,
) -> DoctorCheck:
    open_intents: list[str] = []
    expired: list[str] = []
    malformed: list[str] = []
    for resolved in issues:
        path = resolved.root / "receipts.jsonl"
        rows = _jsonl_rows(path)
        if any(row.get("schema_version") == "3.0" for row in rows):
            try:
                loaded = lifecycle_records.load_issue(
                    program_root,
                    resolved.issue.edition.edition_id,
                    resolved.issue.plan.issue,
                )
            except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
                malformed.append(
                    f"{resolved.issue.edition.edition_id}: {error}"
                )
                continue
            states: dict[str, dict[str, object]] = {}
            for row in loaded.receipts:
                if (
                    row.get("record_type") == "intent"
                    and isinstance(row.get("intent_id"), str)
                ):
                    states[str(row["intent_id"])] = dict(row)
            open_ids = {
                str(row.get("intent_id"))
                for row in open_save_intents(loaded.receipts)
            }
            for intent_id, row in states.items():
                if row.get("outcome") not in {
                    "open",
                    "closed",
                    "cancelled",
                    "abandoned",
                }:
                    malformed.append(
                        f"{resolved.issue.edition.edition_id}/{intent_id}: "
                        "invalid intent state"
                    )
                    continue
                if intent_id not in open_ids:
                    continue
                label = (
                    f"{resolved.issue.edition.edition_id}/"
                    f"issue_{resolved.issue.plan.issue:03d}/{intent_id}"
                )
                open_intents.append(label)
                try:
                    expires_at = _parse_time(
                        row.get("expires_at"), "intent expires_at"
                    )
                except ValueError as error:
                    malformed.append(
                        f"{resolved.issue.edition.edition_id}/{intent_id}: "
                        f"{error}"
                    )
                    continue
                if expires_at <= now:
                    expired.append(label)
            continue
        try:
            journal_rows = load_receipts(path, include_intents=True)
        except (OSError, ValueError, json.JSONDecodeError) as error:
            malformed.append(f"{resolved.issue.edition.edition_id}: {error}")
            continue
        for intent in open_save_intents(journal_rows):
            save_intent = cast(SaveIntent, intent)
            label = (
                f"{resolved.issue.edition.edition_id}/"
                f"issue_{resolved.issue.plan.issue:03d}/{save_intent.intent_id}"
            )
            open_intents.append(label)
            if save_intent.expires_at <= now:
                expired.append(label)
    if malformed:
        return DoctorCheck(
            "Magazine Intents",
            "fail",
            "Invalid magazine intent records: " + "; ".join(malformed),
        )
    if expired:
        return DoctorCheck(
            "Magazine Intents",
            "fail",
            "Expired open intents require reconciliation: " + ", ".join(expired),
            metadata={"open_count": len(open_intents), "expired_count": len(expired)},
        )
    if open_intents:
        return DoctorCheck(
            "Magazine Intents",
            "warn",
            "Open intents require receipt reconciliation: " + ", ".join(open_intents),
            metadata={"open_count": len(open_intents)},
        )
    return DoctorCheck(
        "Magazine Intents",
        "ok",
        "No open or expired magazine intents.",
    )


def _retention_check(
    program_root: Path,
    issues: tuple[_ResolvedMagazineIssue, ...],
    now: datetime,
) -> DoctorCheck:
    expired_excerpts: list[str] = []
    expired_artifacts: list[str] = []
    for resolved in issues:
        receipts_path = resolved.root / "receipts.jsonl"
        send_time = _latest_send_time(receipts_path)
        for excerpts in (
            resolved.root / "reply_excerpts.jsonl",
            resolved.root / "reply_excerpts.yaml",
        ):
            if excerpts.is_file() and (
                _current_draft_matched(receipts_path)
                or (now - _birth_time(excerpts)).total_seconds() > 14 * 86400
            ):
                expired_excerpts.append(str(excerpts.relative_to(resolved.root)))
        scripts = tuple((resolved.root / "scripts").glob("*.js"))
        closed_ids = _closed_intents(receipts_path)
        for path in scripts:
            if path.is_file() and any(
                intent_id in path.stem for intent_id in closed_ids
            ):
                expired_artifacts.append(str(path.relative_to(resolved.root)))
        artifacts = tuple(
            path
            for path in (
                tuple((resolved.root / "packets").glob("*.eml"))
                + tuple((resolved.root / "browser").rglob("*.json"))
                + tuple((resolved.root / "scripts").glob("*.js"))
            )
            if path.is_file()
        )
        for path in artifacts:
            anchor = send_time or _birth_time(path)
            if (now - anchor).total_seconds() > 90 * 86400:
                expired_artifacts.append(str(path.relative_to(resolved.root)))
    for list_root in (
        path
        for path in (program_root / "magazine" / "intake").glob("*")
        if path.is_dir()
    ):
        closed_ids = _closed_intents(list_root / "receipts.jsonl")
        for path in (list_root / "scripts").glob("*.js"):
            if path.is_file() and any(
                intent_id in path.stem for intent_id in closed_ids
            ):
                expired_artifacts.append(
                    str(path.relative_to(program_root / "magazine"))
                )
        for path in (list_root / "reads").glob("*/*.json"):
            if (
                path.is_file()
                and (now - _birth_time(path)).total_seconds() > 90 * 86400
            ):
                expired_artifacts.append(
                    str(path.relative_to(program_root / "magazine"))
                )
    if expired_excerpts or expired_artifacts:
        details = []
        if expired_excerpts:
            details.append(
                "Reply excerpts older than 14 days: "
                + ", ".join(sorted(expired_excerpts))
            )
        if expired_artifacts:
            details.append(
                "Artifacts older than 90 days: "
                + ", ".join(sorted(expired_artifacts))
            )
        return DoctorCheck(
            "Magazine Retention",
            "warn",
            "; ".join(details),
            metadata={
                "expired_excerpt_count": len(expired_excerpts),
                "expired_artifact_count": len(expired_artifacts),
            },
        )
    return DoctorCheck(
        "Magazine Retention",
        "ok",
        "No reply excerpt or delivery artifact exceeds retention.",
    )


def _age_days(path: Path, now: datetime) -> float:
    modified = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    return (now - modified).total_seconds() / 86400


def _birth_time(path: Path) -> datetime:
    stat = path.stat()
    value = getattr(stat, "st_birthtime", stat.st_mtime)
    return datetime.fromtimestamp(value, tz=timezone.utc)


def _records_check(program_root: Path) -> DoctorCheck:
    legacy: list[str] = []
    magazine_root = program_root / "magazine"
    roots = tuple(
        path
        for path in (magazine_root / "editions").glob("*/issues/issue_*")
        if path.is_dir()
    ) + tuple(
        path
        for path in (magazine_root / "intake").glob("*")
        if path.is_dir()
    )
    for root in roots:
        for name in _RECORD_FILES:
            path = root / name
            if not path.is_file():
                continue
            for index, raw in enumerate(
                path.read_text(encoding="utf-8").splitlines(),
                start=1,
            ):
                if not raw.strip():
                    continue
                try:
                    row = json.loads(raw)
                except json.JSONDecodeError:
                    legacy.append(
                        f"{path.relative_to(program_root)}:{index}: malformed record"
                    )
                    continue
                if not isinstance(row, dict) or row.get("schema_version") != "3.0":
                    legacy.append(
                        f"{path.relative_to(program_root)}:{index}: "
                        "pre-v3 record"
                    )
    nested_paths: set[Path] = set()
    for issue_root in (
        path
        for path in (magazine_root / "editions").glob("*/issues/issue_*")
        if path.is_dir()
    ):
        nested_paths.update((issue_root / "browser").glob("*/summary.json"))
    for list_root in (
        path
        for path in (magazine_root / "intake").glob("*")
        if path.is_dir()
    ):
        nested_paths.update((list_root / "reads").glob("*/summary.json"))
        nested_paths.update(list_root.rglob("decision.json"))
    for revision_root in (magazine_root / "archive").glob("*/issue_*/arev_*"):
        nested_paths.add(revision_root / "manifest.json")
        nested_paths.add(revision_root / "tombstone.json")
    for path in sorted(nested_paths):
        if not path.is_file():
            continue
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            legacy.append(
                f"{path.relative_to(program_root)}: malformed record"
            )
            continue
        if not isinstance(row, dict) or row.get("schema_version") != "3.0":
            legacy.append(
                f"{path.relative_to(program_root)}: pre-v3 record"
            )
    if legacy:
        return DoctorCheck(
            "Magazine Records",
            "fail",
            "Pre-v3 or malformed magazine records: " + "; ".join(legacy),
            metadata={"record_count": len(legacy)},
        )
    return DoctorCheck(
        "Magazine Records",
        "ok",
        "Magazine records use schema_version 3.0.",
    )


def _people_addresses(program_root: Path) -> set[str]:
    addresses: set[str] = set()

    def visit(value: object) -> None:
        if isinstance(value, str) and _EMAIL.fullmatch(value.strip()):
            addresses.add(value.strip().casefold())
        elif isinstance(value, dict):
            for child in value.values():
                visit(child)
        elif isinstance(value, (list, tuple)):
            for child in value:
                visit(child)

    for path in (
        program_root / "people_directory.yaml",
        get_shared_knowledge_root(program_root.parent) / "people_directory.yaml",
    ):
        visit(_load_yaml_mapping(path))
    return addresses


def _load_yaml_mapping(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


def _jsonl_rows(path: Path) -> tuple[dict[str, Any], ...]:
    if not path.is_file():
        return ()
    rows: list[dict[str, Any]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return tuple(rows)


def _closed_intents(path: Path) -> tuple[str, ...]:
    return tuple(
        str(row["intent_id"])
        for row in _jsonl_rows(path)
        if row.get("record_type") == "intent"
        and row.get("outcome") in {"closed", "cancelled", "abandoned"}
        and isinstance(row.get("intent_id"), str)
    )


def _latest_send_time(path: Path) -> datetime | None:
    times: list[datetime] = []
    for row in _jsonl_rows(path):
        sent = (
            row.get("mode") == "send"
            and row.get("result") == "sent"
        ) or (
            row.get("record_type") == "send_outcome"
            and row.get("outcome") == "sent"
        ) or (
            row.get("record_type") == "send_attempt"
            and row.get("status") == "sent"
        )
        if not sent:
            continue
        value = (
            row.get("resolved_at")
            or row.get("observed_at")
            or row.get("recorded_at")
            or row.get("sent_at")
        )
        try:
            times.append(_parse_time(value, "send time"))
        except (ValueError, TypeError):
            continue
    return max(times) if times else None


def _current_draft_matched(path: Path) -> bool:
    rows = _jsonl_rows(path)
    pin = next(
        (
            row
            for row in reversed(rows)
            if row.get("record_type") == "observation"
            and row.get("kind") == "pin"
        ),
        None,
    )
    if pin is None:
        return False
    epoch = pin.get("pin_epoch")
    return any(
        (
            row.get("pin_epoch") == epoch
            and row.get("mode") == "draft"
            and row.get("result") == "match"
        )
        or (
            row.get("pin_epoch") == epoch
            and row.get("kind") == "draft"
            and row.get("result") in {"match", "closed"}
        )
        or (
            row.get("pin_epoch") == epoch
            and row.get("kind") == "draft"
            and row.get("outcome") == "match"
        )
        for row in rows
    )


def _edition_collision_check(
    program_root: Path,
    editions_root: Path,
) -> DoctorCheck:
    magazine_root = program_root / "magazine" / "editions"
    magazine_ids = (
        {path.name for path in magazine_root.iterdir() if path.is_dir()}
        if magazine_root.exists()
        else set()
    )
    status_ids = (
        {
            path.stem
            for path in editions_root.iterdir()
            if path.is_file() and path.suffix.lower() in {".yaml", ".yml"}
        }
        if editions_root.exists()
        else set()
    )
    collisions = sorted(magazine_ids & status_ids)
    if collisions:
        return DoctorCheck(
            "Magazine Edition IDs",
            "fail",
            "Edition IDs used in both status and magazine roots: "
            + ", ".join(collisions),
        )
    return DoctorCheck(
        "Magazine Edition IDs",
        "ok",
        "Status and magazine edition-ID namespaces are disjoint.",
    )


def _parse_time(value: object, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO-8601 string")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a UTC offset")
    return parsed.astimezone(timezone.utc)


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("now must include a UTC offset.")
    return value.astimezone(timezone.utc)


MAGAZINE_DOCTOR_CHECKS = _CHECK_LABELS
MAGAZINE_DOCTOR_REGISTRY_ENTRY = ("magazine", run_magazine_doctor)


__all__ = [
    "MAGAZINE_DOCTOR_CHECKS",
    "MAGAZINE_DOCTOR_REGISTRY_ENTRY",
    "run_magazine_doctor",
]
