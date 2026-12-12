from __future__ import annotations

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
from typing import Any, Callable, Mapping
from uuid import uuid4

from src.core.config_loader import load_program_editorial_rules
from src.core.ledger.source_refs import OperatorAssertionRef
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
    append_approval,
    current_approval,
    issue_save_script,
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
from src.core.magazine.models import PagePin, RenderArtifacts, ResolvedIssue
from src.core.magazine.packets import (
    Attestation,
    Packet,
    _owner_emails,
    append_attestation,
    current_attestation,
    latest_packet,
    packet_by_id,
)
from src.core.magazine.receipts import (
    IntentOperation,
    Receipt,
    ReceiptRecordType,
    SaveIntent,
    latest_receipt,
    load_receipts,
    readiness,
    record_intent,
    record_sent,
)
from src.core.magazine.replies import (
    ReplyRecord,
    delete_reply_excerpts,
    load_replies,
    load_reply_excerpts,
)
from src.core.magazine.renderer import render_issue
from src.core.magazine.store import load_edition, load_plan, resolve_issue
from src.core.operator_identity import capture_operator_identity
from src.core.people_namespace_bridge import normalize_email_for_lookup
from src.core.workspace_lease import acquire_lease, release_lease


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
    lease = acquire_lease(
        program_id, f"magazine-save-{uuid4()}", programs_root=program_root.parent
    )
    try:
        edition = load_edition(program_root, edition_id)
        resolved = resolve_issue(
            program_root, edition, load_plan(program_root, edition_id, issue)
        )
        issue_root = _issue_root(program_root, edition_id, issue)
        paths = _approval_paths(issue_root)
        snapshots = _snapshot(_input_paths(program_root, edition_id, issue_root, resolved))
        batch = _latest_batch(load_replies(paths["replies"]))
        admitted = _admit_batch(
            batch, program_root, program_id, edition_id, issue, resolved, paths["packets"]
        )
        excerpts = load_reply_excerpts(paths["excerpts"])
        for reply, packet in admitted:
            text = excerpts.get(reply.code)
            if text is None:
                raise ValueError(f"Reply excerpt is missing for {reply.code!r}.")
            if reply.path == "operator_confirmation" and str(
                prompt(
                    f"Confirm path-2 reply {reply.code} for "
                    f"{packet.item_id}: {text}. Type yes"
                )
            ).strip() != "yes":
                raise ValueError(f"Path-2 reply {reply.code!r} was not confirmed.")
        if str(
            prompt(
                f"Type issue number {issue} to approve save batch {batch[0].batch_id}"
            )
        ).strip() != str(issue):
            raise ValueError("Typed issue number did not approve the save batch.")
        answer = str(
            prompt(f"Type the exact draft visibility approval: {DRAFT_VISIBILITY_ANSWER}")
        ).strip()
        if answer != DRAFT_VISIBILITY_ANSWER:
            raise ValueError("Draft visibility answer did not match.")
        _require_unchanged(snapshots)

        recorded = _operator_assertion(
            "approve-save",
            f"Approved {edition_id} issue {issue} batch {batch[0].batch_id}.",
        )
        _record_attestations(paths["attestations"], admitted, recorded)
        gate_results, artifacts = _render(
            program_root, program_id, edition_id, issue, resolved
        )
        journal = load_receipts(paths["receipts"], include_intents=True)
        observations = tuple(row for row in journal if isinstance(row, Receipt))
        state = readiness(journal, now=datetime.now(timezone.utc))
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
        if approval is None:
            approval = DraftVisibilityApproval(
                approval_id="save-" + _hash(
                    batch[0].batch_id,
                    recorded.principal or recorded.asserted_by,
                    expected.page_version,
                    artifacts.manifest.render_digest,
                    pin.identity.site,
                    pin.identity.list_id,
                    pin.identity.item_id,
                    pin.identity.file_name,
                ),
                page_pin=pin,
                expected_version=expected.page_version,
                render_digest=artifacts.manifest.render_digest,
                answer=answer,
                recorded_at=datetime.now(timezone.utc),
                recorded=recorded,
            )
            append_approval(paths["approvals"], approval)
        intent = _new_save_intent(
            approval=approval,
            artifacts=artifacts,
            operator=recorded,
            expected=expected,
        )
        _require_retryable_intents(
            state.open_intents,
            intent,
            now=datetime.now(timezone.utc),
        )
        script = _issue_save_bytes(
            artifacts=artifacts,
            pin=pin,
            expected_version=expected.page_version,
            render_digest=artifacts.manifest.render_digest,
            intent=intent,
            approval=approval,
        )
        _record_save_intent(issue_root=issue_root, intent=intent)
        bundle_path = issue_root / "render" / "bundle" / "save.js"
        _write(bundle_path, script)
        delete_reply_excerpts(paths["excerpts"])
        return {
            "batch_id": batch[0].batch_id,
            "bundle_path": str(bundle_path),
            "render_digest": artifacts.manifest.render_digest,
            "approval_id": approval.approval_id,
            "page_version": expected.page_version,
            "packet_ids": tuple(packet.packet_id for _, packet in admitted),
            "artifacts": artifacts,
        }
    finally:
        release_lease(lease, programs_root=program_root.parent, require_unchanged=True)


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
    lease = acquire_lease(
        program_id, f"magazine-release-{uuid4()}", programs_root=program_root.parent
    )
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
            f"Page access matches audience {audience.id} ({audience.description})? Type yes",
            "yes",
        )
        _require_exact(
            prompt,
            f"Recipient list matches {audience.distribution_list}? Type yes",
            "yes",
        )
        _require_unchanged(snapshots)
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
            or not state.ready_to_publish
        ):
            raise ValueError("Release approval requires a current verified draft match.")
        _require_screenshots(issue_root, resolved, draft.page_version, artifacts.manifest.render_digest)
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
        release_lease(lease, programs_root=program_root.parent, require_unchanged=True)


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
    lease = acquire_lease(
        program_id, f"magazine-send-{uuid4()}", programs_root=program_root.parent
    )
    try:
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
        snapshots = _snapshot((receipts_path, release.path / "manifest.json"))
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
        _require_exact(prompt, f"Type issue number {issue} to send", str(issue))
        _require_exact(
            prompt,
            f"Page access matches audience {audience.id} ({audience.description})? Type yes",
            "yes",
        )
        _require_exact(
            prompt,
            f"Recipient list matches {audience.distribution_list}? Type yes",
            "yes",
        )
        outcome = str(
            prompt("Send now. Then type outcome: sent, failed, or unknown")
        ).strip()
        if outcome not in {"sent", "failed", "unknown"}:
            raise ValueError("Send outcome must be sent, failed, or unknown.")
        active_raw = str(prompt("Active minutes, or blank if unknown")).strip()
        active_minutes = int(active_raw) if active_raw else None
        if active_minutes is not None and active_minutes < 0:
            raise ValueError("Active minutes cannot be negative.")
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
        "attestations": root / "attestations.jsonl",
        "replies": root / "replies.yaml",
        "excerpts": root / "reply_excerpts.yaml",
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
        issue_root / "attestations.jsonl",
        issue_root / "replies.yaml",
        issue_root / "reply_excerpts.yaml",
        issue_root / "receipts.jsonl",
    ]
    paths.extend(
        program_root / "magazine" / "items" / f"{item.item.id}.yaml"
        for item in resolved.items
    )
    paths.extend((issue_root / "screens").glob("*.png"))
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
            raise ValueError(f"Approval inputs changed during the prompt: {path.name}.")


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


def _latest_batch(replies: tuple[ReplyRecord, ...]) -> tuple[ReplyRecord, ...]:
    if not replies:
        raise ValueError("No owner reply batch exists.")
    batch_id = replies[-1].batch_id
    batch = tuple(reply for reply in replies if reply.batch_id == batch_id)
    if any(reply.batch_id == batch_id for reply in replies[: -len(batch)]):
        raise ValueError(f"Reply batch {batch_id!r} is not append-contiguous.")
    return batch


def _admit_batch(
    batch: tuple[ReplyRecord, ...],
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
    for reply in batch:
        packet = packet_by_id(packet_path, reply.packet_id)
        if packet is None:
            raise ValueError(f"Reply packet {reply.packet_id!r} does not exist.")
        item = items.get(packet.item_id)
        current = latest_packet(
            packet_path,
            program_id=program_id,
            edition_id=edition_id,
            issue=issue,
            item_id=packet.item_id,
        )
        if (
            item is None
            or current != packet
            or packet.reply_code != reply.code
            or packet.digest != packet_digest(item, item.placement)
            or packet.owner_entity_id != item.owner.entity_id
            or reply.owner_entity_id != packet.owner_entity_id
        ):
            raise ValueError(f"Reply {reply.code!r} is stale, mismatched, or conflicting.")
        if reply.path == "original":
            expected = emails.get(packet.owner_entity_id)
            if expected is None or normalize_email_for_lookup(
                reply.sender
            ) != normalize_email_for_lookup(expected):
                raise ValueError(
                    f"Reply {reply.code!r} sender is not the registered owner."
                )
        admitted.append((reply, packet))
    return tuple(admitted)


def _record_attestations(
    path: Path,
    admitted: tuple[tuple[ReplyRecord, Packet], ...],
    operator: OperatorAssertionRef,
) -> None:
    for reply, packet in admitted:
        existing = current_attestation(path, packet)
        if existing is not None and existing.verdict == reply.verdict:
            continue
        append_attestation(
            path,
            Attestation(
                packet.packet_id,
                packet.item_id,
                packet.digest,
                packet.owner_entity_id,
                reply.verdict,
                OperatorAssertionRef(
                    asserted_by=operator.asserted_by,
                    asserted_at=operator.asserted_at,
                    context=(
                        f"Admitted {reply.path} reply {reply.code} from "
                        f"{packet.owner_entity_id} at {reply.message_reference}; "
                        "confirmed by "
                        f"{operator.principal or operator.asserted_by}."
                    ),
                    principal=operator.principal,
                    machine=operator.machine,
                    session=operator.session,
                ),
            ),
        )


def _render(
    program_root: Path,
    program_id: str,
    edition_id: str,
    issue: int,
    resolved: ResolvedIssue,
) -> tuple[tuple[Any, ...], RenderArtifacts]:
    packets, attestations = _packet_state(
        program_root, program_id, edition_id, issue, resolved
    )
    context = GateContext(
        issue=resolved,
        packets=packets,
        attestations=attestations,
        editorial_rules=load_program_editorial_rules(
            program_id, programs_root=program_root.parent
        ),
        stage="render",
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
            attestations=attestations,
            editorial_rules=context.editorial_rules,
            stage="render",
            rendered_text=artifacts.preview_html,
        )
    )
    failed = tuple(result for result in final if not result.passed)
    if failed:
        raise ValueError("Newsletter gates failed: " + ", ".join(r.gate_id for r in failed))
    return final, artifacts


def _packet_state(
    root: Path,
    program: str,
    edition: str,
    issue: int,
    resolved: ResolvedIssue,
) -> tuple[tuple[Packet, ...], tuple[Attestation, ...]]:
    packets_path = _issue_root(root, edition, issue) / "packets.jsonl"
    attestation_path = _issue_root(root, edition, issue) / "attestations.jsonl"
    packets = tuple(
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
    attestations = tuple(
        attestation
        for packet in packets
        if (attestation := current_attestation(attestation_path, packet)) is not None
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
    latest = max(
        current_epoch, key=lambda item: (item[1].observed_at, item[0])
    )[1]
    return latest if latest.result == "match" else None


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
        and open_intents[0] == requested
        and requested.expires_at > now
    ):
        return
    raise ValueError(
        "A different or expired save intent remains open for this pin."
    )


def _require_screenshots(
    root: Path,
    resolved: ResolvedIssue,
    version: str,
    digest: str,
) -> None:
    for item in resolved.items:
        for width in (1280, 390):
            name = f"{item.item.id}-{version}-{digest}-{width}.png"
            if not (root / "screens" / name).is_file():
                raise ValueError(f"Release approval is missing screenshot {name!r}.")


def _latest_release(root: Path, edition: str, issue: int) -> Any | None:
    base = root / "magazine" / "archive" / edition / f"issue_{issue:03d}"
    revisions = []
    for path in base.glob("arev_*") if base.exists() else ():
        if not path.is_dir() or not path.name.removeprefix("arev_").isdigit():
            continue
        revision = load_release(root, edition, issue, int(path.name.removeprefix("arev_")))
        if revision is not None and verify_release(revision):
            revisions.append(revision)
    return max(revisions, key=lambda row: row.arev, default=None)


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
    approval = manifest.get("publisher_approval")
    binding = manifest.get("binding")
    if not isinstance(approval, Mapping) or not isinstance(binding, Mapping):
        raise ValueError("Release approval or binding is missing.")
    if publish.render_digest != binding.get("render_digest"):
        raise ValueError("Publish check belongs to another render digest.")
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


def _new_save_intent(
    *,
    approval: DraftVisibilityApproval,
    artifacts: RenderArtifacts,
    operator: OperatorAssertionRef,
    expected: Receipt,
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
    created_at = approval.recorded_at
    principal = operator.principal
    if not principal:
        raise ValueError("Save intent requires an OS principal.")
    if approval.recorded.principal != principal:
        raise ValueError(
            "Save intent principal differs from the approved principal."
        )
    payload_fingerprint = _save_payload_fingerprint(artifacts)
    intent_id = "intent-" + _hash(
        approval.approval_id,
        principal,
        pin_epoch,
        approval.expected_version,
        layout_fingerprint,
        payload_fingerprint,
        artifacts.manifest.render_digest,
    )
    return SaveIntent(
        schema_version="2.0",
        record_type=ReceiptRecordType.INTENT.value,
        intent_id=intent_id,
        operation=IntentOperation.SAVE,
        principal=principal,
        created_at=created_at,
        expires_at=created_at + timedelta(hours=24),
        page=approval.page_pin.identity,
        pin_epoch=pin_epoch,
        expected_version=approval.expected_version,
        layout_fingerprint=layout_fingerprint,
        payload_fingerprint=payload_fingerprint,
        render_digest=artifacts.manifest.render_digest,
        recorded=approval.recorded,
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
    if all(
        key in payload
        for key in ("Title", "CanvasContent1", "LayoutWebpartsContent")
    ):
        sharepoint_payload = dict(payload)
    else:
        canvas = payload.get("canvas")
        if canvas is None:
            raise ValueError("Render payload does not contain a canvas.")
        canvas_value = (
            canvas
            if isinstance(canvas, str)
            else json.dumps(
                canvas, ensure_ascii=False, separators=(",", ":"), sort_keys=True
            )
        )
        banner = payload.get("banner")
        banner_url = banner.get("url") if isinstance(banner, Mapping) else None
        sharepoint_payload = {
            "Title": payload.get("title", ""),
            "TopicHeader": payload.get("topic", ""),
            "BannerImageUrl": banner_url or "",
            "CanvasContent1": canvas_value,
            "LayoutWebpartsContent": payload.get("layout", ""),
        }
        description = payload.get("description")
        if isinstance(description, str):
            sharepoint_payload["Description"] = description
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
