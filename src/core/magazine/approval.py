from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any, Callable, Mapping
from uuid import uuid4

from src.core.ado_client import ADOClient
from src.core.config_loader import load_program_editorial_rules
from src.core.knowledge_store import get_shared_knowledge_root
from src.core.ledger.source_refs import ADOWorkItemRef, OperatorAssertionRef
from src.core.magazine import records as lifecycle_records
from src.core.magazine.approvals import (
    OwnerApproval,
    append_owner_approval,
    load_owner_approvals,
)
from src.core.magazine.archive import (
    ConfirmReleaseRequest,
    ReleaseBinding,
    confirm_release,
    load_release,
    verify_release,
)
from src.core.magazine.bundle import (
    DRAFT_VISIBILITY_ANSWER,
    DraftVisibilityApproval,
    _sharepoint_payload,
    append_approval,
    current_approval,
    issue_save_script,
)
from src.core.magazine.cards import (
    VedCard,
    reader_visible_recovery_card,
    render_card,
)
from src.core.magazine.digest import packet_digest
from src.core.magazine.gates import (
    GateContext,
    evaluate_all,
    evaluate_mg1,
    evaluate_mg2,
    evaluate_mg3,
    evaluate_mg4,
    evaluate_mg5,
    evaluate_mg6,
)
from src.core.magazine.models import (
    PageIdentity,
    PagePin,
    RenderArtifacts,
    ResolvedIssue,
)
from src.core.magazine.packets import (
    Attestation,
    Packet,
    _owner_emails,
    current_attestation,
    latest_packet,
    packet_by_id,
)
from src.core.magazine.receipts import (
    IntentOperation,
    ObservationOutcome,
    Receipt,
    ReceiptRecordType,
    SaveIntent,
    close_intent,
    latest_receipt,
    load_receipts,
    readiness,
    record_intent,
    record_sent,
)
from src.core.magazine.renderer import render_issue
from src.core.magazine.replies import (
    ReplyRecord,
    current_replies,
    excerpt_by_reply_id,
    load_replies,
    load_reply_excerpts,
)
from src.core.magazine.send_draft import (
    resolve_send_draft_path,
    send_draft_relative_path,
    verify_send_draft,
    write_send_draft,
)
from src.core.magazine.store import load_edition, load_plan, resolve_issue
from src.core.operator_identity import capture_operator_identity
from src.core.people_directory_schema import load_people_directory
from src.core.people_namespace_bridge import normalize_email_for_lookup
from src.core.workspace_lease import acquire_lease, release_lease
from src.core.yaml_utils import load_yaml_mapping


def approve_save(
    program_root: Path,
    *,
    program_id: str,
    edition_id: str,
    issue: int,
    is_tty: Callable[[], bool],
    prompt: Callable[[str], str],
) -> Mapping[str, Any]:
    """Run the human-only save approval flow and issue the approved save bundle."""
    _require_tty(is_tty, "approve save")
    program_root = _program_root(program_root, program_id, edition_id, issue)
    edition = load_edition(program_root, edition_id)
    resolved = resolve_issue(
        program_root, edition, load_plan(program_root, edition_id, issue)
    )
    issue_root = _issue_root(program_root, edition_id, issue)
    paths = _approval_paths(issue_root)
    snapshots = _snapshot(
        _input_paths(program_root, edition_id, issue_root, resolved)
    )
    replies = current_replies(load_replies(paths["replies"]))
    admitted = _admit_replies(
        replies, program_root, program_id, edition_id, issue, resolved, paths["packets"]
    )
    for item_id, reason in _dropped_items(issue_root / "plan.yaml").items():
        print(f"Dropped: {item_id} | {reason}")
    excerpts = excerpt_by_reply_id(load_reply_excerpts(paths["excerpts"]))
    for index, (reply, packet) in enumerate(admitted, 1):
        text = excerpts.get(reply.reply_id)
        if text is None:
            raise ValueError(f"Reply excerpt is missing for {reply.code!r}.")
        flag = " [sender not owner]" if reply.sender_not_owner else ""
        print(
            f"{index}. {packet.item_id} | {reply.verdict} | "
            f"{packet.owner_entity_id} | {reply.sender}{flag} | "
            f"{reply.received_at.isoformat()} | {text}"
        )
    rejected = _parse_rejected_rows(
        str(
            prompt(
                "Reject reply row numbers (comma-separated, or type none), "
                "then confirm the remaining rows"
            )
        ),
        len(admitted),
    )
    if str(prompt("Is this you? Type yes")).strip() != "yes":
        raise ValueError("Pinned user confirmation did not match.")
    if str(prompt(f"Type issue number {issue} to approve save")).strip() != str(issue):
        raise ValueError("Typed issue number did not approve save.")
    answer = str(
        prompt(f"Type the exact draft visibility approval: {DRAFT_VISIBILITY_ANSWER}")
    ).strip()
    if answer != DRAFT_VISIBILITY_ANSWER:
        raise ValueError("Draft visibility answer did not match.")
    if edition.sharepoint.drafts_visible_to_readers:
        _confirm_reader_visible_audience(prompt, edition.audiences)

    lease = acquire_lease(
        program_id, f"magazine-save-{uuid4()}", programs_root=program_root.parent
    )
    try:
        _require_unchanged(snapshots)
        if edition.sharepoint.drafts_visible_to_readers:
            _verify_ado_revisions(program_root, resolved)
        recorded = _operator_assertion(
            "approve-save",
            f"Approved {edition_id} issue {issue} owner replies.",
        )
        rejected_reply_ids = tuple(
            admitted[index - 1][0].reply_id for index in sorted(rejected)
        )
        journal = load_receipts(paths["receipts"], include_intents=True)
        issued_at = _utcnow()
        state = readiness(journal, now=issued_at)
        retry_binding = _save_retry_binding(journal, now=issued_at)
        proposed = _owner_approvals(
            admitted,
            rejected_rows=rejected,
            rejected_reply_ids=rejected_reply_ids,
            recorded=recorded,
            approval_binding=retry_binding,
            existing=load_owner_approvals(paths["approvals"]),
        )
        gate_results, artifacts = _render(
            program_root,
            program_id,
            edition_id,
            issue,
            resolved,
            stage="approve",
            replies=replies,
            approvals=proposed,
        )
        observations = tuple(row for row in journal if isinstance(row, Receipt))
        expected = _expected_save_receipt(observations)
        if expected is None or expected.page_version is None:
            raise ValueError("A successful pin or draft receipt is required.")
        pin = PagePin(expected.page)
        approval = current_approval(
            paths["approvals"],
            page_pin=pin,
            expected_version=expected.page_version,
            render_digest=artifacts.manifest.render_digest,
        )
        approval_id = "save-" + _hash(
            recorded.principal or recorded.asserted_by,
            expected.page_version,
            artifacts.manifest.render_digest,
            pin.identity.site,
            pin.identity.list_id,
            pin.identity.item_id,
            pin.identity.file_name,
            *(() if retry_binding is None else (retry_binding,)),
        )
        if approval is None or approval.approval_id != approval_id:
            approval = DraftVisibilityApproval(
                approval_id=approval_id,
                page_pin=pin,
                expected_version=expected.page_version,
                render_digest=artifacts.manifest.render_digest,
                answer=answer,
                recorded_at=issued_at,
                recorded=recorded,
            )
        intent = _new_save_intent(
            approval=approval,
            artifacts=artifacts,
            operator=recorded,
            expected=expected,
            issued_at=issued_at,
        )
        _require_retryable_intents(
            state.open_intents,
            intent,
            now=issued_at,
        )
        if (
            len(state.open_intents) == 1
            and state.open_intents[0].intent_id == intent.intent_id
        ):
            intent = state.open_intents[0]
        script = _issue_save_bytes(
            artifacts=artifacts,
            pin=pin,
            expected_version=expected.page_version,
            render_digest=artifacts.manifest.render_digest,
            intent=intent,
            approval=approval,
        )
        append_approval(paths["approvals"], approval)
        for owner_approval in proposed:
            append_owner_approval(paths["approvals"], owner_approval)
        _record_save_intent(issue_root=issue_root, intent=intent)
        bundle_path = issue_root / "render" / "bundle" / "save.js"
        _write(bundle_path, script)
        if edition.sharepoint.drafts_visible_to_readers:
            _print_reader_visible_save_card(bundle_path, pin.identity)
        return {
            "bundle_path": str(bundle_path),
            "render_digest": artifacts.manifest.render_digest,
            "approval_id": approval.approval_id,
            "page_version": expected.page_version,
            "page_url": (
                f"{pin.identity.site.rstrip('/')}/SitePages/"
                f"{pin.identity.file_name}"
            ),
            "approval_ids": tuple(value.approval_id for value in proposed),
            "rejected_reply_ids": rejected_reply_ids,
            "artifacts": artifacts,
        }
    finally:
        release_lease(lease, programs_root=program_root.parent, require_unchanged=True)


def abandon_save(
    program_root: Path,
    *,
    program_id: str,
    edition_id: str,
    issue: int,
    reason: str,
    is_tty: Callable[[], bool],
    prompt: Callable[[str], str],
) -> Mapping[str, Any]:
    """Close one open save intent after Ved chooses to abandon it."""
    _require_tty(is_tty, "approve abandon-save")
    if not reason.strip():
        raise ValueError("ABANDON SAVE REJECTED: a reason is required.")
    program_root = _program_root(program_root, program_id, edition_id, issue)
    issue_root = _issue_root(program_root, edition_id, issue)
    receipts_path = issue_root / "receipts.jsonl"
    state = readiness(
        load_receipts(receipts_path, include_intents=True),
        now=datetime.now(timezone.utc),
    )
    if len(state.open_intents) != 1:
        raise ValueError("NO OPEN SAVE: approve --abandon-save requires one open intent.")
    intent = state.open_intents[0]
    _require_exact(
        prompt,
        f"Type issue number {issue} to abandon open save {intent.intent_id}",
        str(issue),
    )
    lease = acquire_lease(
        program_id,
        f"magazine-abandon-save-{uuid4()}",
        programs_root=program_root.parent,
    )
    try:
        current = readiness(
            load_receipts(receipts_path, include_intents=True),
            now=datetime.now(timezone.utc),
        )
        if len(current.open_intents) != 1 or current.open_intents[0] != intent:
            raise ValueError("Open save changed during the prompt; rerun approve.")
        recorded = _operator_assertion(
            "abandon-save",
            f"Abandoned {edition_id} issue {issue} intent {intent.intent_id}: "
            f"{reason.strip()}",
        )
        receipt = close_intent(
            receipts_path,
            intent_id=intent.intent_id,
            observation_id="abandon-" + uuid4().hex,
            outcome=ObservationOutcome.ABANDONED,
            observed_at=recorded.asserted_at,
            page=intent.page,
            page_version=intent.expected_version,
            payload_fingerprint=intent.payload_fingerprint,
            layout_fingerprint=intent.layout_fingerprint,
            render_digest=intent.render_digest,
            recorded=recorded,
        )
        script = issue_root / "render" / "bundle" / "save.js"
        script.unlink(missing_ok=True)
        return {
            "intent_id": intent.intent_id,
            "observation_id": receipt.observation_id,
            "result": receipt.result,
            "reason": reason.strip(),
            "script_removed": not script.exists(),
            "instruction": "re-pin before saving again",
        }
    finally:
        release_lease(
            lease,
            programs_root=program_root.parent,
            require_unchanged=True,
        )


def approve_release(
    program_root: Path,
    *,
    program_id: str,
    edition_id: str,
    issue: int,
    is_tty: Callable[[], bool],
    prompt: Callable[[str], str],
) -> Mapping[str, Any]:
    """Run the human-only release approval flow and create the bound archive revision."""
    _require_tty(is_tty, "approve release")
    program_root = _program_root(program_root, program_id, edition_id, issue)
    try:
        edition = load_edition(program_root, edition_id)
        resolved = resolve_issue(
            program_root, edition, load_plan(program_root, edition_id, issue)
        )
        issue_root = _issue_root(program_root, edition_id, issue)
        snapshots = _snapshot(_input_paths(program_root, edition_id, issue_root, resolved))
        audience_ids = ", ".join(item.id for item in edition.audiences)
        audience_id = str(prompt(f"Type audience ID to release ({audience_ids})")).strip()
        audience = next((item for item in edition.audiences if item.id == audience_id), None)
        if audience is None:
            raise ValueError("The selected audience is not configured.")
        _require_exact(prompt, f"Type issue number {issue} to approve release", str(issue))
        _require_exact(
            prompt,
            "Viewed the draft on desktop and at 390 px? Type yes",
            "yes",
        )
        if not edition.sharepoint.drafts_visible_to_readers:
            _confirm_audience(prompt, audience)
        qa = _latest_qa(program_root, edition_id, issue)
        if qa is not None:
            codes = qa.get("codes")
            rendered_codes = (
                ", ".join(str(code) for code in codes)
                if isinstance(codes, list) and codes
                else "none"
            )
            print(
                f"QA {qa.get('result', 'unknown')}: "
                f"{rendered_codes}; {qa.get('note', '')}"
            )
            if (
                qa.get("result") == "issues"
                and not edition.sharepoint.drafts_visible_to_readers
                and isinstance(codes, list)
            ):
                for code in codes:
                    value = str(code)
                    _require_exact(
                        prompt,
                        f"Acknowledge QA issue {value}. Type {value}",
                        value,
                    )
        lease = acquire_lease(
            program_id,
            f"magazine-release-{uuid4()}",
            programs_root=program_root.parent,
        )
        try:
            _require_unchanged(snapshots)
            if not edition.sharepoint.drafts_visible_to_readers:
                _verify_ado_revisions(program_root, resolved)
            gate_results, artifacts = _render(
                program_root, program_id, edition_id, issue, resolved
            )
            journal = load_receipts(
                issue_root / "receipts.jsonl", include_intents=True
            )
            state = readiness(journal, now=datetime.now(timezone.utc))
            draft = state.latest_draft
            if (
                draft is None
                or draft.mode != "draft"
                or draft.result != "match"
                or draft.render_digest != artifacts.manifest.render_digest
                or draft.page_version is None
                or state.latest_pin is None
                or state.open_intents
            ):
                raise ValueError(
                    "Release approval requires a current verified draft match."
                )
            packets, attestations = _packet_state(
                program_root, program_id, edition_id, issue, resolved
            )
            recorded = _operator_assertion(
                "approve-release",
                f"Approved {edition_id} issue {issue}, audience {audience.id}.",
            )
            approval_id = "release-" + _hash(
                recorded.principal or recorded.asserted_by,
                artifacts.manifest.render_digest,
                draft.observation_id,
                draft.page_version,
                audience.id,
                draft.page.site,
                draft.page.list_id,
                draft.page.item_id,
                draft.page.file_name,
            )
            previous = _latest_release(program_root, edition_id, issue)
            confirmation = confirm_release(
                ConfirmReleaseRequest(
                    program_id=program_id,
                    edition_id=edition_id,
                    issue=issue,
                    binding=ReleaseBinding(
                        artifacts.manifest.render_digest,
                        PagePin(draft.page),
                        draft.observation_id,
                        draft.pin_epoch,
                        draft.page_version,
                        audience.id,
                        approval_id,
                    ),
                    artifacts=artifacts,
                    packets=packets,
                    attestations=attestations,
                    publisher_approval=recorded,
                    correction_of=previous.arev if previous else None,
                ),
                workspace_root=program_root.parent.parent,
                programs_root=program_root.parent,
            )
            return {
                "arev": confirmation.revision.arev,
                "archive_digest": confirmation.archive_digest,
                "created": confirmation.created,
                "audience_id": audience.id,
                "approval_id": approval_id,
            }
        finally:
            release_lease(
                lease,
                programs_root=program_root.parent,
                require_unchanged=True,
            )
    except ValueError:
        if "edition" in locals() and edition.sharepoint.drafts_visible_to_readers:
            _print_reader_visible_recovery(
                program_root,
                edition_id,
                issue,
                page_url=(
                    edition.sharepoint.site.rstrip("/")
                    + "/SitePages/"
                    + edition.page.file_name.format(issue=issue)
                ),
            )
        raise


def send_flow(
    program_root: Path,
    *,
    program_id: str,
    edition_id: str,
    issue: int,
    is_tty: Callable[[], bool],
    prompt: Callable[[str], str],
) -> Mapping[str, Any]:
    """Run the human-only send check, then record the operator-reported outcome."""
    _require_tty(is_tty, "send")
    program_root = _program_root(program_root, program_id, edition_id, issue)
    edition = load_edition(program_root, edition_id)
    issue_root = _issue_root(program_root, edition_id, issue)
    release = _latest_release(program_root, edition_id, issue)
    if release is None:
        raise ValueError("A verified release is required before send.")
    manifest = _release_manifest(release)
    binding = manifest.get("binding")
    if not isinstance(binding, Mapping):
        raise ValueError("Release binding is missing.")
    audience = next(
        (item for item in edition.audiences if item.id == binding.get("audience_id")),
        None,
    )
    if audience is None:
        raise ValueError("Release audience is not configured.")
    receipts_path = issue_root / "receipts.jsonl"
    edition_path = (
        program_root / "magazine" / "editions" / edition_id / "edition.yaml"
    )
    snapshots = _snapshot(
        (edition_path, receipts_path, release.path / "manifest.json")
    )
    journal = load_receipts(receipts_path, include_intents=True)
    receipts = tuple(row for row in journal if isinstance(row, Receipt))
    state = readiness(
        journal, now=datetime.now(timezone.utc), release=release
    )
    if not state.ready_to_send:
        details = "; ".join(state.blocked_by)
        if not details:
            details = (
                "the latest observation does not complete the release "
                "for the active pin epoch"
            )
        raise ValueError("Send is not ready: " + details)
    publish = _require_fresh_publish(receipts, release, manifest)
    draft = write_send_draft(
        issue_root,
        release.path,
        edition_title=edition.page.title,
        issue=issue,
        recipient=audience.distribution_list,
        generated_at=datetime.now(timezone.utc),
    )
    resolved_draft = resolve_send_draft_path(
        issue_root,
        send_draft_relative_path(issue),
        issue=issue,
    )
    if draft.path.resolve() != resolved_draft:
        raise ValueError("Send draft resolved outside the issue root.")
    _require_exact(prompt, f"Type issue number {issue} to send", str(issue))
    _confirm_audience(prompt, audience, draft_path=draft.path)
    outcome = str(
        prompt("Send now. Then type outcome: sent, failed, or unknown")
    ).strip()
    if outcome not in {"sent", "failed", "unknown"}:
        raise ValueError("Send outcome must be sent, failed, or unknown.")
    active_raw = str(prompt("Active minutes, or blank if unknown")).strip()
    active_minutes = int(active_raw) if active_raw else None
    if active_minutes is not None and active_minutes < 0:
        raise ValueError("Active minutes cannot be negative.")
    lease = acquire_lease(
        program_id, f"magazine-send-{uuid4()}", programs_root=program_root.parent
    )
    try:
        _require_unchanged(snapshots)
        current_release = _latest_release(program_root, edition_id, issue)
        if (
            current_release is None
            or current_release.arev != release.arev
            or current_release.archive_digest != release.archive_digest
        ):
            raise ValueError("Release state changed during the send flow.")
        current_publish = latest_receipt(load_receipts(receipts_path), "publish")
        if current_publish != publish:
            raise ValueError("Publish check changed during the send flow.")
        if outcome == "sent":
            verify_send_draft(draft)
        receipt = record_sent(
            receipts_path,
            outcome,
            archive_digest=release.archive_digest,
            publish_observation_id=publish.observation_id,
            audience_id=audience.id,
            active_minutes=active_minutes,
            recorded=_operator_assertion(
                "send",
                f"Recorded {edition_id} issue {issue} send outcome {outcome}; "
                "page access and recipients were confirmed before send.",
            ),
        )
        return {
            "result": receipt.result,
            "archive_digest": release.archive_digest,
            "publish_observation_id": publish.observation_id,
            "audience_id": audience.id,
            "draft_path": send_draft_relative_path(issue),
            "instruction": "send now",
        }
    finally:
        release_lease(lease, programs_root=program_root.parent, require_unchanged=True)


def _require_tty(is_tty: Callable[[], bool], action: str) -> None:
    if not is_tty():
        raise ValueError(f"{action} requires an interactive terminal.")


def _require_exact(prompt: Callable[[str], str], question: str, expected: str) -> None:
    if str(prompt(question)).strip() != expected:
        raise ValueError(f"Confirmation did not match: {expected}.")


def _program_root(root: Path, program: str, edition: str, issue: int) -> Path:
    root = root.resolve()
    if root.name != program or issue <= 0:
        raise ValueError("Invalid newsletter program or issue.")
    if not (root / "magazine" / "editions" / edition / "edition.yaml").is_file():
        raise ValueError("Newsletter edition does not exist.")
    return root


def _issue_root(root: Path, edition: str, issue: int) -> Path:
    return root / "magazine" / "editions" / edition / "issues" / f"issue_{issue:03d}"


def _approval_paths(root: Path) -> dict[str, Path]:
    return {
        "packets": root / "packets.jsonl",
        "replies": root / "replies.jsonl",
        "excerpts": root / "reply_excerpts.jsonl",
        "receipts": root / "receipts.jsonl",
        "approvals": root / "approvals.jsonl",
    }


def _input_paths(
    program_root: Path,
    edition: str,
    issue_root: Path,
    resolved: ResolvedIssue,
) -> tuple[Path, ...]:
    paths: list[Path] = [
        program_root / "magazine" / "editions" / edition / "edition.yaml",
        issue_root / "plan.yaml",
        program_root / "people_directory.yaml",
        issue_root / "packets.jsonl",
        issue_root / "replies.jsonl",
        issue_root / "reply_excerpts.jsonl",
        issue_root / "receipts.jsonl",
        issue_root / "approvals.jsonl",
    ]
    paths.extend(
        program_root / "magazine" / "items" / f"{item.item.id}.yaml"
        for item in resolved.items
    )
    paths.extend(
        path
        for path in (program_root / "magazine" / "intake").rglob("*")
        if path.is_file()
    )
    return tuple(paths)


def _snapshot(paths: tuple[Path, ...]) -> tuple[tuple[Path, str | None], ...]:
    return tuple(
        (
            path,
            sha256(path.read_bytes()).hexdigest() if path.exists() else None,
        )
        for path in paths
    )


def _require_unchanged(snapshot: tuple[tuple[Path, str | None], ...]) -> None:
    for path, before in snapshot:
        after = sha256(path.read_bytes()).hexdigest() if path.exists() else None
        if after != before:
            raise ValueError("INPUTS CHANGED: rerun approve.")


def _operator_assertion(action: str, context: str) -> OperatorAssertionRef:
    identity = capture_operator_identity(
        f"magazine-{action}", require_os_principal=True
    )
    return OperatorAssertionRef(
        asserted_by=identity.actor,
        asserted_at=datetime.now(timezone.utc),
        context=context,
        principal=identity.principal,
        machine=identity.machine,
        session=identity.session,
    )


def _admit_replies(
    replies: tuple[ReplyRecord, ...],
    program_root: Path,
    program_id: str,
    edition_id: str,
    issue: int,
    resolved: ResolvedIssue,
    packet_path: Path,
) -> tuple[tuple[ReplyRecord, Packet], ...]:
    items = {item.item.id: item for item in resolved.items}
    emails = _owner_emails(program_root)
    admitted = []
    for reply in replies:
        packet = packet_by_id(packet_path, reply.packet_id)
        if packet is None:
            raise ValueError(f"Reply packet {reply.packet_id!r} does not exist.")
        item = items.get(packet.item_id)
        if item is None:
            continue
        current = latest_packet(
            packet_path,
            program_id=program_id,
            edition_id=edition_id,
            issue=issue,
            item_id=packet.item_id,
        )
        if current != packet:
            continue
        if (
            packet.reply_code != reply.code
            or packet.digest
            != packet_digest(
                item,
                item.placement,
                evidence_labels=resolved.edition.evidence_labels,
                tiles=resolved.plan.tiles,
            )
            or reply.item_id != packet.item_id
            or reply.item_revision != packet.item_revision
            or reply.digest != packet.digest
            or packet.owner_entity_id != item.owner.entity_id
            or reply.owner_entity_id != packet.owner_entity_id
        ):
            raise ValueError(f"Reply {reply.code!r} is stale, mismatched, or conflicting.")
        expected = emails.get(packet.owner_entity_id)
        sender_matches = (
            expected is not None
            and normalize_email_for_lookup(reply.sender)
            == normalize_email_for_lookup(expected)
        )
        if sender_matches is reply.sender_not_owner:
            raise ValueError(
                f"Reply {reply.code!r} sender flag does not match the registered owner."
            )
        admitted.append((reply, packet))
    return tuple(admitted)


def _parse_rejected_rows(value: str, count: int) -> frozenset[int]:
    text = value.strip()
    if text.casefold() == "none":
        return frozenset()
    values: set[int] = set()
    for token in text.split(","):
        try:
            row = int(token.strip())
        except ValueError as error:
            raise ValueError("Rejected reply rows must be comma-separated numbers or none.") from error
        if row < 1 or row > count:
            raise ValueError(f"Rejected reply row {row} is out of range.")
        values.add(row)
    return frozenset(values)


def _dropped_items(path: Path) -> dict[str, str]:
    raw = load_yaml_mapping(path).get("dropped_items") or {}
    if not isinstance(raw, dict):
        raise ValueError("plan dropped_items must be a mapping.")
    return {
        str(item_id): str(reason)
        for item_id, reason in raw.items()
        if str(item_id).strip() and str(reason).strip()
    }


def _owner_approvals(
    admitted: tuple[tuple[ReplyRecord, Packet], ...],
    *,
    rejected_rows: frozenset[int],
    rejected_reply_ids: tuple[str, ...],
    recorded: OperatorAssertionRef,
    approval_binding: str | None = None,
    existing: tuple[OwnerApproval, ...] = (),
) -> tuple[OwnerApproval, ...]:
    principal = recorded.principal
    if not principal:
        raise ValueError("Owner approval requires an OS principal.")
    approvals: list[OwnerApproval] = []
    existing_by_id = {row.approval_id: row for row in existing}
    for row, (reply, packet) in enumerate(admitted, 1):
        if row in rejected_rows or reply.verdict != "yes":
            continue
        approval_id = "apv-" + _hash(
            reply.reply_id,
            packet.item_id,
            packet.item_revision,
            packet.digest,
            principal,
            *(() if approval_binding is None else (approval_binding,)),
        )
        approval = existing_by_id.get(approval_id)
        if approval is None:
            approval = OwnerApproval(
                approval_id=approval_id,
                item_id=packet.item_id,
                item_revision=packet.item_revision,
                digest=packet.digest,
                reply_id=reply.reply_id,
                approved_by_os_principal=principal,
                approved_at=recorded.asserted_at,
                rejected_reply_ids=rejected_reply_ids,
            )
        approvals.append(approval)
    return tuple(approvals)


def _save_retry_binding(
    journal: tuple[Receipt | SaveIntent, ...],
    *,
    now: datetime,
) -> str | None:
    observations = tuple(row for row in journal if isinstance(row, Receipt))
    intents = tuple(row for row in journal if isinstance(row, SaveIntent))
    for index, intent in reversed(tuple(enumerate(intents, start=1))):
        closed = tuple(
            row
            for row in observations
            if row.intent_id == intent.intent_id
        )
        if (
            not closed
            and intent.expires_at <= now
        ) or any(
            row.result in {"fail", "no_change", "failed"} for row in closed
        ):
            return f"{index}:{intent.intent_id}"
    return None


def _render(
    program_root: Path,
    program_id: str,
    edition_id: str,
    issue: int,
    resolved: ResolvedIssue,
    *,
    stage: str = "render",
    replies: tuple[ReplyRecord, ...] | None = None,
    approvals: tuple[OwnerApproval, ...] | None = None,
) -> tuple[tuple[Any, ...], RenderArtifacts]:
    packets = _packets(
        program_root, program_id, edition_id, issue, resolved
    )
    issue_root = _issue_root(program_root, edition_id, issue)
    replies = (
        current_replies(load_replies(issue_root / "replies.jsonl"))
        if replies is None
        else replies
    )
    approvals = (
        load_owner_approvals(issue_root / "approvals.jsonl")
        if approvals is None
        else approvals
    )
    context = GateContext(
        issue=resolved,
        packets=packets,
        attestations=(),
        replies=replies,
        approvals=approvals,
        editorial_rules=load_program_editorial_rules(
            program_id, programs_root=program_root.parent
        ),
        stage=stage,  # type: ignore[arg-type]
        registry_names=_registry_names(program_root),
        ado_binding=_ado_binding(program_root),
    )
    hard = tuple(
        evaluator(context)
        for evaluator in (
            evaluate_mg1,
            evaluate_mg2,
            evaluate_mg3,
            evaluate_mg4,
            evaluate_mg5,
            evaluate_mg6,
        )
    )
    failed = tuple(result for result in hard if not result.passed)
    if failed:
        raise ValueError("Newsletter gates failed: " + ", ".join(r.gate_id for r in failed))
    artifacts = render_issue(resolved, hard, "1.0.0")
    final = evaluate_all(
        GateContext(
            issue=resolved,
            packets=packets,
            attestations=(),
            replies=replies,
            approvals=approvals,
            editorial_rules=context.editorial_rules,
            stage=stage,  # type: ignore[arg-type]
            rendered_text=artifacts.preview_html,
            registry_names=_registry_names(program_root),
            ado_binding=_ado_binding(program_root),
        )
    )
    failed = tuple(result for result in final if not result.passed)
    if failed:
        raise ValueError("Newsletter gates failed: " + ", ".join(r.gate_id for r in failed))
    return final, artifacts


def _packets(
    root: Path,
    program: str,
    edition: str,
    issue: int,
    resolved: ResolvedIssue,
) -> tuple[Packet, ...]:
    packets_path = _issue_root(root, edition, issue) / "packets.jsonl"
    return tuple(
        packet
        for item in resolved.items
        if (
            packet := latest_packet(
                packets_path,
                program_id=program,
                edition_id=edition,
                issue=issue,
                item_id=item.item.id,
            )
        )
        is not None
    )


def _registry_names(program_root: Path) -> tuple[str, ...]:
    path = program_root / "people_directory.yaml"
    if not path.is_file():
        path = (
            get_shared_knowledge_root(program_root.parent)
            / "people_directory.yaml"
        )
    directory = load_people_directory(path)
    if directory is None:
        return ()
    return tuple(
        person.display_name
        for person in directory.people
        if person.display_name
    )


def _ado_binding(program_root: Path) -> tuple[str, str] | None:
    path = program_root / "program.yaml"
    if not path.is_file():
        return None
    raw = load_yaml_mapping(path)
    ado = raw.get("ado")
    if not isinstance(ado, Mapping):
        return None
    organization = ado.get("organization") or ado.get("org")
    project = ado.get("project")
    if (
        isinstance(organization, str)
        and organization.strip()
        and isinstance(project, str)
        and project.strip()
    ):
        return organization, project
    return None


def _verify_ado_revisions(
    program_root: Path,
    resolved: ResolvedIssue,
) -> None:
    references = tuple(
        source
        for item in resolved.items
        for fact in getattr(item.item, "facts", ())
        for source in fact.sources
        if isinstance(source, ADOWorkItemRef)
    )
    if not references:
        return
    binding = _ado_binding(program_root)
    if binding is None:
        raise ValueError(
            "ADO RELEASE BLOCKED: the program has no ADO binding."
        )
    expected: dict[int, int] = {}
    for reference in references:
        if (
            reference.org.casefold(),
            reference.project.casefold(),
        ) != tuple(value.casefold() for value in binding):
            raise ValueError(
                "ADO RELEASE BLOCKED: source "
                f"{reference.work_item_id} is outside the program binding."
            )
        if reference.revision is None or reference.revision <= 0:
            raise ValueError(
                "ADO RELEASE BLOCKED: source "
                f"{reference.work_item_id} has no revision."
            )
        previous = expected.get(reference.work_item_id)
        if previous is not None and previous != reference.revision:
            raise ValueError(
                "ADO RELEASE BLOCKED: source "
                f"{reference.work_item_id} has conflicting revisions."
            )
        expected[reference.work_item_id] = reference.revision
    client = ADOClient(binding[0], binding[1], show_progress=False)
    rows = client.get_work_items(sorted(expected), fields=("System.Rev",))
    actual: dict[int, int] = {}
    for row in rows:
        item_id = row.get("id")
        fields = row.get("fields")
        revision = row.get("rev")
        if isinstance(fields, Mapping) and revision is None:
            revision = fields.get("System.Rev")
        if isinstance(item_id, int) and isinstance(revision, int):
            actual[item_id] = revision
    missing = sorted(set(expected) - set(actual))
    changed = sorted(
        item_id
        for item_id, revision in expected.items()
        if item_id in actual and actual[item_id] != revision
    )
    if missing:
        raise ValueError(
            "ADO RELEASE BLOCKED: source work item(s) not found: "
            + ", ".join(str(item_id) for item_id in missing)
        )
    if changed:
        raise ValueError(
            "ADO RELEASE BLOCKED: source revision changed for: "
            + ", ".join(str(item_id) for item_id in changed)
        )


def _packet_state(
    root: Path,
    program: str,
    edition: str,
    issue: int,
    resolved: ResolvedIssue,
) -> tuple[tuple[Packet, ...], tuple[Attestation, ...]]:
    packets = _packets(root, program, edition, issue, resolved)
    attestations_path = _issue_root(root, edition, issue) / "attestations.jsonl"
    attestations = tuple(
        attestation
        for packet in packets
        if (
            attestation := current_attestation(attestations_path, packet)
        )
        is not None
    )
    return packets, attestations


def _expected_save_receipt(receipts: tuple[Receipt, ...]) -> Receipt | None:
    page_rows = tuple(
        (index, row)
        for index, row in enumerate(receipts)
        if row.mode in {"pin", "draft"}
    )
    if not page_rows:
        return None
    epoch = max(getattr(row, "pin_epoch", 0) for _, row in page_rows)
    current_epoch = tuple(
        (index, row)
        for index, row in page_rows
        if getattr(row, "pin_epoch", 0) == epoch
    )
    if not current_epoch:
        return None
    latest = max(
        current_epoch, key=lambda item: (item[1].observed_at, item[0])
    )[1]
    if latest.result == "match":
        return latest
    if latest.mode == "draft" and latest.result in {"fail", "failed"}:
        if latest.draft_committed is None:
            raise ValueError("Save sent, result not confirmed; stop and re-pin before another save.")
        if latest.draft_committed:
            raise ValueError("Draft committed but save failed; stop and re-pin before another save.")
    if (
        latest.mode != "draft"
        or latest.result not in {"fail", "no_change", "failed"}
        or getattr(latest, "intent_id", None) is None
    ):
        return None
    matching = tuple(
        item
        for item in current_epoch
        if item[1].result == "match"
    )
    return (
        max(matching, key=lambda item: (item[1].observed_at, item[0]))[1]
        if matching
        else None
    )


def _require_retryable_intents(
    open_intents: tuple[SaveIntent, ...],
    requested: SaveIntent,
    *,
    now: datetime,
) -> None:
    if not open_intents:
        return
    if (
        len(open_intents) == 1
        and open_intents[0].intent_id == requested.intent_id
        and requested.expires_at > now
    ):
        return
    raise ValueError(
        "A different or expired save intent remains open for this pin."
    )


def _latest_release(root: Path, edition: str, issue: int) -> Any | None:
    base = root / "magazine" / "archive" / edition / f"issue_{issue:03d}"
    paths = tuple(
        path
        for path in (base.glob("arev_*") if base.exists() else ())
        if path.is_dir() and path.name.removeprefix("arev_").isdigit()
    )
    if not paths:
        return None
    latest_path = max(
        paths, key=lambda path: int(path.name.removeprefix("arev_"))
    )
    if (latest_path / "tombstone.json").is_file():
        return None
    revision = load_release(
        root,
        edition,
        issue,
        int(latest_path.name.removeprefix("arev_")),
    )
    return revision if revision is not None and verify_release(revision) else None


def _release_manifest(release: Any) -> dict[str, Any]:
    value = json.loads((release.path / "manifest.json").read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Release manifest must be an object.")
    return value


def _require_fresh_publish(
    receipts: tuple[Receipt, ...],
    release: Any,
    manifest: Mapping[str, Any],
) -> Receipt:
    page = tuple(
        (index, row)
        for index, row in enumerate(receipts)
        if row.mode in {"pin", "draft", "publish"}
    )
    latest_page = max(page, key=lambda item: (item[1].observed_at, item[0]))[1] if page else None
    publish = latest_receipt(receipts, "publish")
    if (
        publish is None
        or publish.result != "match"
        or latest_page != publish
        or publish.archive_digest != release.archive_digest
    ):
        raise ValueError("Send requires the latest observation to be a matching publish check.")
    now = _utcnow()
    age = now - publish.observed_at
    if age < timedelta(0) or age > timedelta(minutes=120):
        raise ValueError(
            "SEND BLOCKED: publish observation must be 0 to 120 minutes old; "
            "run the check read again: vertex magazine read --purpose publish."
        )
    approval = manifest.get("publisher_approval")
    binding = manifest.get("binding")
    if not isinstance(approval, Mapping) or not isinstance(binding, Mapping):
        raise ValueError("Release approval or binding is missing.")
    if publish.render_digest != binding.get("render_digest"):
        raise ValueError("Publish check belongs to another render digest.")
    if binding.get("draft_observation_id") and publish.draft_observation_id != binding["draft_observation_id"]:
        raise ValueError("Publish check belongs to another draft observation.")
    approved = datetime.fromisoformat(str(approval.get("asserted_at")).replace("Z", "+00:00"))
    if approved.tzinfo is None or publish.observed_at < approved.astimezone(timezone.utc):
        raise ValueError("Publish check predates the release approval.")
    pin = binding.get("page_pin")
    identity = pin.get("identity") if isinstance(pin, Mapping) else None
    if not isinstance(identity, Mapping) or any(
        getattr(publish.page, name) != identity.get(name)
        for name in ("site", "list_id", "item_id", "file_name")
    ):
        raise ValueError("Publish check belongs to another page.")
    return publish


def _confirm_audience(
    prompt: Callable[[str], str],
    audience: Any,
    *,
    draft_path: Path | None = None,
) -> None:
    _require_exact(
        prompt,
        f"Page access matches audience {audience.id} "
        f"({audience.description})? Type yes",
        "yes",
    )
    recipient_question = (
        f"Open draft {draft_path}. To is exactly "
        f"{audience.distribution_list}, and Cc and Bcc are empty? Type yes"
        if draft_path is not None
        else f"Recipient list matches {audience.distribution_list}? Type yes"
    )
    _require_exact(prompt, recipient_question, "yes")


def _confirm_reader_visible_audience(
    prompt: Callable[[str], str],
    audiences: tuple[Any, ...],
) -> None:
    for audience in audiences:
        _confirm_audience(prompt, audience)


def _print_reader_visible_recovery(
    program_root: Path,
    edition: str,
    issue: int,
    *,
    page_url: str,
) -> None:
    previous = _latest_release(program_root, edition, issue)
    print(
        render_card(
            reader_visible_recovery_card(
                correction=previous is not None,
                page_url=page_url,
            )
        )
    )


def _print_reader_visible_save_card(
    bundle_path: Path,
    page: PageIdentity,
) -> None:
    print(
        render_card(
            VedCard(
                "Run save script",
                (
                    f"Open {page.site.rstrip('/')}/SitePages/{page.file_name}.",
                    "Open DevTools Console.",
                    f"Paste the contents of {bundle_path}; press Enter.",
                ),
                "The console prints VERTEX RESULT: OK. "
                "This session ends with publish.",
                "save result",
                (
                    (
                        "Paste blocked",
                        "type allow pasting, press Enter, then paste again",
                    ),
                    (
                        "Wrong page",
                        (
                            f"open {page.site.rstrip('/')}/SitePages/"
                            f"{page.file_name} and rerun"
                        ),
                    ),
                    (
                        "VERTEX RESULT: FAILED",
                        "tell the agent the complete line",
                    ),
                ),
            )
        )
    )


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _latest_qa(
    program_root: Path,
    edition_id: str,
    issue: int,
) -> Mapping[str, object] | None:
    rows = tuple(
        row
        for row in lifecycle_records.load_issue(
            program_root,
            edition_id,
            issue,
        ).receipts
        if row.get("record_type") == "qa"
    )
    return rows[-1] if rows else None


def _new_save_intent(
    *,
    approval: DraftVisibilityApproval,
    artifacts: RenderArtifacts,
    operator: OperatorAssertionRef,
    expected: Receipt,
    issued_at: datetime,
) -> SaveIntent:
    pin_epoch = getattr(expected, "pin_epoch", None)
    layout_fingerprint = getattr(expected, "layout_fingerprint", None)
    if (
        not isinstance(pin_epoch, int)
        or pin_epoch <= 0
        or not isinstance(layout_fingerprint, str)
        or not layout_fingerprint
    ):
        raise ValueError("The current pin lacks ADR-0025 epoch and layout binding.")
    os_principal = operator.principal
    if not os_principal:
        raise ValueError("Save intent requires an OS principal.")
    if approval.recorded.principal != os_principal:
        raise ValueError(
            "Save intent principal differs from the approved principal."
        )
    signed_in = getattr(expected, "signed_in", {})
    if not isinstance(signed_in, Mapping):
        signed_in = {}
    login = signed_in.get("login")
    pinned_user_id = signed_in.get("id")
    schema_version = (
        "3.0"
        if isinstance(login, str)
        and login
        and isinstance(pinned_user_id, (str, int))
        else "2.0"
    )
    payload_fingerprint = _save_payload_fingerprint(artifacts)
    intent_id = "intent-" + _hash(
        approval.approval_id,
        str(login) if schema_version == "3.0" else os_principal,
        os_principal,
        pin_epoch,
        approval.expected_version,
        layout_fingerprint,
        payload_fingerprint,
        artifacts.manifest.render_digest,
    )
    return SaveIntent(
        schema_version=schema_version,
        record_type=ReceiptRecordType.INTENT.value,
        intent_id=intent_id,
        operation=IntentOperation.SAVE,
        principal=os_principal,
        created_at=issued_at,
        expires_at=issued_at + timedelta(hours=4),
        page=approval.page_pin.identity,
        pin_epoch=pin_epoch,
        expected_version=approval.expected_version,
        layout_fingerprint=layout_fingerprint,
        payload_fingerprint=payload_fingerprint,
        render_digest=artifacts.manifest.render_digest,
        recorded=operator,
        login=str(login) if schema_version == "3.0" else None,
        os_principal=os_principal,
        pinned_user_id=(
            str(pinned_user_id) if schema_version == "3.0" else None
        ),
        field_hashes=(
            getattr(expected, "field_hashes", {})
            if schema_version == "3.0"
            else {}
        ),
    )


def _record_save_intent(
    *, issue_root: Path, intent: SaveIntent
) -> SaveIntent:
    return record_intent(issue_root / "receipts.jsonl", intent)


def _issue_save_bytes(
    *,
    artifacts: RenderArtifacts,
    pin: PagePin,
    expected_version: str,
    render_digest: str,
    intent: SaveIntent,
    approval: DraftVisibilityApproval,
) -> bytes:
    return issue_save_script(
        artifacts,
        pin,
        expected_version,
        render_digest,
        intent,
        approval,
    )


def _save_payload_fingerprint(artifacts: RenderArtifacts) -> str:
    try:
        payload = json.loads(artifacts.payload_json)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Render payload must be valid JSON.") from error
    if not isinstance(payload, Mapping):
        raise ValueError("Render payload must be a JSON object.")
    sharepoint_payload = _sharepoint_payload(payload)
    body = json.dumps(
        sharepoint_payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return sha256(body).hexdigest()


def _hash(*values: object) -> str:
    return sha256("|".join(str(value) for value in values).encode("utf-8")).hexdigest()


def _write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        with temporary.open("wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


__all__ = ["approve_release", "approve_save", "send_flow"]
