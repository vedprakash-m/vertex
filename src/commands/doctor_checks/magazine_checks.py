from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import re
from typing import Any

from src.commands.doctor_checks.models import DoctorCheck, DoctorReport
from src.core.magazine.approvals import load_owner_approvals
from src.core.magazine.archive import ArchiveRevision, load_release, verify_release
from src.core.magazine.digest import packet_digest
from src.core.magazine.models import ResolvedIssue
from src.core.magazine.packets import latest_packet
from src.core.magazine.paths import resolve_program_root
from src.core.magazine.receipts import (
    ObservationMode,
    load_metric_observations,
    latest_observation,
    load_receipts,
    readiness,
)
from src.core.magazine.replies import current_replies, load_replies
from src.core.magazine.store import load_edition, load_plan, resolve_issue


_ISSUE_DIR = re.compile(r"issue_(\d{3,})")
_REVISION_DIR = re.compile(r"arev_(\d+)")
_CHECK_LABELS = (
    "Magazine Setup",
    "Magazine References",
    "Magazine Owner Approvals",
    "Magazine Archives",
    "Magazine Intents",
    "Magazine Publish Receipts",
    "Magazine Send State",
    "Magazine Metrics",
    "Magazine Retention",
    "Magazine Edition IDs",
)


@dataclass(frozen=True, slots=True)
class _ResolvedMagazineIssue:
    issue: ResolvedIssue
    root: Path


@dataclass(frozen=True, slots=True)
class _VerifiedRelease:
    revision: ArchiveRevision
    edition_id: str
    issue: int
    confirmed_at: datetime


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
    approval_check = _approval_check(issues)
    archive_check, releases = _archive_check(program_root)
    publish_check, send_check, metrics_check = _delivery_checks(
        issues,
        releases,
        resolved_now,
    )
    collision_check = _edition_collision_check(
        program_root,
        editions_root or programs_root.parent / "editions",
    )
    setup_check = _setup_check(program_root, issues, reference_errors)
    intent_check = _intent_check(issues, resolved_now)
    retention_check = _retention_check(issues, resolved_now)
    return DoctorReport(
        edition=program_id,
        checks=(
            setup_check,
            reference_check,
            approval_check,
            archive_check,
            intent_check,
            publish_check,
            send_check,
            metrics_check,
            retention_check,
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
    for resolved in issues:
        edition = resolved.issue.edition
        if not edition.sharepoint.list_id.strip():
            missing.append(f"{edition.edition_id}: SharePoint list ID is missing")
        if not edition.audiences:
            missing.append(f"{edition.edition_id}: audiences are missing")
        email = edition.packet_email
        required = {
            "subject": "subject",
            "introduction": "intro or introduction",
            "closing": "closing",
        }
        for key, label in required.items():
            present = (
                bool(email.get(key))
                or (
                    key == "introduction"
                    and bool(email.get("intro"))
                )
            )
            if not present:
                missing.append(f"{edition.edition_id}: packet_email.{label} is missing")
        if any(not audience.distribution_list.strip() for audience in edition.audiences):
            missing.append(f"{edition.edition_id}: distribution list is missing")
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


def _approval_check(
    issues: tuple[_ResolvedMagazineIssue, ...],
) -> DoctorCheck:
    stale: list[str] = []
    for resolved_issue in issues:
        packets_path = resolved_issue.root / "packets.jsonl"
        replies = {
            reply.code: reply
            for reply in current_replies(
                load_replies(resolved_issue.root / "replies.jsonl")
            )
        }
        approvals = load_owner_approvals(
            resolved_issue.root / "approvals.jsonl"
        )
        for resolved in resolved_issue.issue.items:
            if str(resolved.item.sensitivity).casefold() == "restricted":
                continue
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
                        evidence_labels=resolved_issue.issue.edition.evidence_labels,
                    )
                ):
                    stale.append(f"{identity}: packet is stale")
                    continue
                reply = replies.get(packet.reply_code)
                if reply is None:
                    stale.append(f"{identity}: owner reply is missing or stale")
                elif reply.verdict != "yes":
                    stale.append(
                        f"{identity}: latest verdict is {reply.verdict!r}"
                    )
                    continue
                approval = next(
                    (
                        row
                        for row in approvals
                        if row.item_id == resolved.item.id
                        and row.item_revision == resolved.item.revision
                        and row.digest == packet.digest
                        and row.reply_id == reply.reply_id
                    ),
                    None,
                )
                if approval is None:
                    stale.append(f"{identity}: owner reply is not approved")
            except (OSError, ValueError, TypeError) as error:
                stale.append(f"{identity}: {error}")
    if stale:
        return DoctorCheck(
            "Magazine Owner Approvals",
            "warn",
            "Stale owner approval state: " + "; ".join(stale),
            metadata={"stale_count": len(stale)},
        )
    return DoctorCheck(
        "Magazine Owner Approvals",
        "ok",
        "Every placed item has a current approved yes reply.",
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
                revision = load_release(
                    program_root,
                    edition_path.name,
                    issue_number,
                    arev,
                )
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
                        revision,
                        edition_path.name,
                        issue_number,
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
            receipts = load_receipts(issue_root / "receipts.jsonl")
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
            receipt_errors.append(
                f"{release.edition_id}/issue_{release.issue:03d} receipts: {error}"
            )
            continue
        publish = _latest_release_receipt(
            receipts,
            mode="publish",
            archive_digest=release.revision.archive_digest,
        )
        publish_matches = publish is not None and publish.result == "match"
        if not publish_matches and now - release.confirmed_at >= timedelta(days=7):
            delayed_publish.append(
                f"{release.edition_id}/issue_{release.issue:03d}/arev_{release.revision.arev}"
            )
        send = _latest_release_receipt(
            receipts,
            mode="send",
            archive_digest=release.revision.archive_digest,
        )
        if send is not None and send.result == "unknown":
            unknown_sends.append(
                f"{release.edition_id}/issue_{release.issue:03d}/arev_{release.revision.arev}"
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
            "warn" if unknown_sends else "ok",
            (
                "Unknown send state for: " + ", ".join(unknown_sends)
                if unknown_sends
                else "No latest release send is unknown."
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
    issues: tuple[_ResolvedMagazineIssue, ...],
    now: datetime,
) -> DoctorCheck:
    open_intents: list[str] = []
    expired: list[str] = []
    malformed: list[str] = []
    for resolved in issues:
        path = resolved.root / "receipts.jsonl"
        try:
            state = readiness(
                load_receipts(path, include_intents=True),
                now=now,
            )
        except (OSError, ValueError, json.JSONDecodeError) as error:
            malformed.append(f"{resolved.issue.edition.edition_id}: {error}")
            continue
        for intent in state.open_intents:
            label = (
                f"{resolved.issue.edition.edition_id}/"
                f"issue_{resolved.issue.plan.issue:03d}/{intent.intent_id}"
            )
            open_intents.append(label)
            if intent.expires_at <= now:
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
    issues: tuple[_ResolvedMagazineIssue, ...],
    now: datetime,
) -> DoctorCheck:
    expired_excerpts: list[str] = []
    expired_artifacts: list[str] = []
    for resolved in issues:
        for name in ("reply_excerpts.jsonl", "reply_excerpts.yaml"):
            excerpts = resolved.root / name
            if excerpts.is_file() and _age_days(excerpts, now) > 14:
                expired_excerpts.append(str(excerpts.relative_to(resolved.root)))
        for folder in ("packets", "browser", "screens"):
            root = resolved.root / folder
            if not root.exists():
                continue
            for path in root.rglob("*"):
                if path.is_file() and _age_days(path, now) > 90:
                    expired_artifacts.append(str(path.relative_to(resolved.root)))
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
