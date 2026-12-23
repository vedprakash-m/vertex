from __future__ import annotations

import json
import os
import re
import sys
from datetime import date, datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import cast
from uuid import UUID, uuid4

import typer
import yaml

from src.core.config_loader import load_program_editorial_rules
from src.core.journal import PROGRAMS_ROOT
from src.core.jsonl_utils import append_jsonl_line
from src.core.knowledge_store import get_shared_knowledge_root
from src.core.magazine.approval import (
    abandon_save as abandon_save_flow,
)
from src.core.magazine.approval import (
    approve_release,
    approve_save,
)
from src.core.magazine.approvals import load_owner_approvals
from src.core.magazine.digest import packet_digest
from src.core.magazine.gates import GateContext, evaluate_for_mode
from src.core.magazine.lint import run_lint
from src.core.magazine.models import ResolvedIssue
from src.core.magazine.packets import (
    _owner_emails,
    generate_packets,
    latest_packet,
)
from src.core.magazine.paths import (
    resolve_ingress_file,
    resolve_issue_root,
    resolve_program_root,
)
from src.core.magazine.receipts import load_receipts, readiness
from src.core.magazine.renderer import render_issue
from src.core.magazine.replies import (
    ReplyExcerpt,
    ReplyRecord,
    append_reply,
    append_reply_excerpt,
    current_replies,
    load_replies,
)
from src.core.magazine.store import (
    item_from_payload,
    item_to_payload,
    load_edition,
    load_item,
    load_plan,
    resolve_issue,
    write_item,
)
from src.core.people_directory_schema import load_people_directory
from src.core.people_namespace_bridge import normalize_email_for_lookup
from src.core.workspace_lease import acquire_lease, release_lease
from src.core.yaml_utils import load_yaml_mapping

_INTAKE_ITEM_ID = re.compile(r"^[A-Za-z0-9_.-]+$")


def plan_new_command(
    program: str,
    edition: str,
    issue: int,
    issue_date: date,
    publication: str = "vertex",
    intake: str = "none",
) -> None:
    """Create a magazine issue plan from the configured edition sections."""
    if publication not in {"vertex", "manual"}:
        raise ValueError("publication must be vertex or manual.")
    if intake not in {"list", "email", "none"}:
        raise ValueError("intake must be list, email, or none.")
    program_root = resolve_program_root(PROGRAMS_ROOT, program)
    edition_config = load_edition(program_root, edition)
    plan_path = _plan_path(program_root, edition, issue)
    if plan_path.exists():
        raise ValueError(f"Issue plan {plan_path} already exists.")
    payload = {
        "schema_version": "1.0",
        "edition_id": edition,
        "issue": issue,
        "target_send_date": issue_date.isoformat(),
        "publication": publication,
        "intake": intake,
        "slots": {section.id: [] for section in edition_config.sections},
        "about_latest": {},
        "scope_labels": {},
        "dropped_items": {},
    }
    lease = acquire_lease(
        program, f"magazine-plan-{uuid4()}", programs_root=PROGRAMS_ROOT
    )
    try:
        _write_yaml(plan_path, payload)
        load_plan(program_root, edition, issue)
    finally:
        release_lease(lease, programs_root=PROGRAMS_ROOT)
    print(plan_path)


def plan_content_command(program: str, edition: str, issue: int, file: Path) -> None:
    """Set issue-only page content from a YAML mapping."""
    program_root = resolve_program_root(PROGRAMS_ROOT, program)
    plan_path = _plan_path(program_root, edition, issue)
    lease = acquire_lease(program, f"magazine-plan-{uuid4()}", programs_root=PROGRAMS_ROOT)
    try:
        payload = _read_plan_payload(plan_path)
        content = load_yaml_mapping(file)
        allowed = {"tiles", "article_plugs", "closing"}
        if not content or set(content) - allowed:
            raise ValueError("plan content accepts only tiles, article_plugs and closing.")
        payload.update(content)
        from src.core.magazine.renderer import _validate_links, validate_plan_content
        from src.core.magazine.store import plan_from_payload
        plan = plan_from_payload(payload)
        edition_config = load_edition(program_root, edition)
        resolved = resolve_issue(program_root, edition_config, plan)
        validate_plan_content(resolved)
        _validate_links(resolved)
        _write_yaml(plan_path, payload)
        load_plan(program_root, edition, issue)
    finally:
        release_lease(lease, programs_root=PROGRAMS_ROOT, require_unchanged=True)
    print(plan_path)


def plan_place_command(
    program: str,
    edition: str,
    issue: int,
    item: str,
    section: str,
    position: int | None = None,
) -> None:
    """Place or move an editorial item in an issue plan."""
    program_root = resolve_program_root(PROGRAMS_ROOT, program)
    edition_config = load_edition(program_root, edition)
    item_value = load_item(program_root, item)
    section_config = next(
        (value for value in edition_config.sections if value.id == section),
        None,
    )
    if section_config is None:
        raise ValueError(f"Section {section!r} does not exist.")
    item_kind = str(item_to_payload(item_value)["kind"])
    if all(str(getattr(kind, "value", kind)) != item_kind for kind in section_config.kinds):
        raise ValueError(f"Item {item!r} does not fit section {section!r}.")
    plan_path = _plan_path(program_root, edition, issue)
    lease = acquire_lease(
        program, f"magazine-plan-{uuid4()}", programs_root=PROGRAMS_ROOT
    )
    try:
        payload = _read_plan_payload(plan_path)
        slots = cast("dict[str, list[str]]", payload["slots"])
        for item_ids in slots.values():
            if item in item_ids:
                item_ids.remove(item)
        selected = slots[section]
        insertion = len(selected) if position is None else position - 1
        if insertion < 0 or insertion > len(selected):
            raise ValueError("position is outside the section.")
        selected.insert(insertion, item)
        dropped = payload.setdefault("dropped_items", {})
        if isinstance(dropped, dict):
            dropped.pop(item, None)
        _write_yaml(plan_path, payload)
        resolve_issue(
            program_root,
            edition_config,
            load_plan(program_root, edition, issue),
        )
    finally:
        release_lease(lease, programs_root=PROGRAMS_ROOT)
    print(f"{item} {section}")


def plan_drop_command(
    program: str,
    edition: str,
    issue: int,
    item: str,
    reason: str,
) -> None:
    """Remove an item placement and record the operator's reason."""
    if not reason.strip():
        raise ValueError("reason is required.")
    program_root = resolve_program_root(PROGRAMS_ROOT, program)
    load_edition(program_root, edition)
    plan_path = _plan_path(program_root, edition, issue)
    lease = acquire_lease(
        program, f"magazine-plan-{uuid4()}", programs_root=PROGRAMS_ROOT
    )
    try:
        payload = _read_plan_payload(plan_path)
        found = False
        slots = cast("dict[str, list[str]]", payload["slots"])
        for item_ids in slots.values():
            if item in item_ids:
                item_ids.remove(item)
                found = True
        if not found:
            raise ValueError(f"Item {item!r} is not placed in the issue.")
        cast(
            "dict[str, str]",
            payload.setdefault("dropped_items", {}),
        )[item] = reason.strip()
        _write_yaml(plan_path, payload)
        load_plan(program_root, edition, issue)
    finally:
        release_lease(lease, programs_root=PROGRAMS_ROOT)
    print(f"{item}: {reason.strip()}")


def item_new_command(
    program: str,
    edition: str,
    kind: str,
    item_id: str,
    from_intake: str | None = None,
) -> None:
    """Create a valid item scaffold for the selected editorial kind."""
    if kind not in {"story", "practice", "update"}:
        raise ValueError("kind must be story, practice, or update.")
    program_root = resolve_program_root(PROGRAMS_ROOT, program)
    edition_config = load_edition(program_root, edition)
    intake_content = (
        _accepted_intake_content(program_root, edition, from_intake)
        if from_intake is not None
        else {}
    )
    intake_kind = str(intake_content.get("Kind", kind)).strip().casefold()
    if from_intake is not None and intake_kind != kind:
        raise ValueError("Intake kind does not match the requested item kind.")
    group = edition_config.groups[0] if edition_config.groups else None
    if group is None or not group.people:
        raise ValueError("Edition has no registered group owner for a scaffold.")
    owner = next(
        (person for row in group.people for person in row if person), None
    )
    if owner is None:
        raise ValueError("Edition group has no registered owner for a scaffold.")
    payload: dict[str, object] = {
        "schema_version": "1.0",
        "id": item_id,
        "program_id": program,
        "revision": 1,
        "kind": kind,
        "owner": owner,
        "group": group.id,
        "sensitivity": "internal",
    }
    if kind == "story":
        payload.update(
            title=str(intake_content.get("Title") or "Untitled story"),
            summary=str(
                intake_content.get("Problem") or "Describe the change."
            ),
            team=str(intake_content["Team"]) if intake_content.get("Team") else None,
            workstream_ids=[],
            status=None,
            headline=[],
            kind_fields={
                "before": str(
                    intake_content.get("Before and after")
                    or "Describe the before state."
                ),
                "after": str(
                    intake_content.get("What changed")
                    or "Describe the after state."
                ),
                "how_it_works": str(
                    intake_content.get("Try it")
                    or "Describe how it works."
                ),
            },
            facts=[],
            cta=None,
            contact=None,
        )
    elif kind == "practice":
        payload.update(
            title=str(intake_content.get("Title") or "Untitled practice"),
            summary=str(
                intake_content.get("Problem")
                or "Describe the repeatable practice."
            ),
            steps=[
                str(intake_content.get("Problem") or "First step."),
                str(intake_content.get("What changed") or "Second step."),
                str(intake_content.get("Try it") or "Third step."),
            ],
            help=None,
            cta=None,
        )
    else:
        payload.update(
            summary=str(
                intake_content.get("What changed")
                or intake_content.get("Problem")
                or "Describe the update."
            ),
            as_of=datetime.now(timezone.utc).date().isoformat(),
            row_label=None,
            cta=None,
            facts=[],
        )
    item_value = item_from_payload(payload)
    target = program_root / "magazine" / "items" / f"{item_value.id}.yaml"
    if target.exists():
        raise ValueError(f"Item {item_value.id!r} already exists.")
    lease = acquire_lease(
        program, f"magazine-item-{uuid4()}", programs_root=PROGRAMS_ROOT
    )
    try:
        print(write_item(program_root, item_value))
    finally:
        release_lease(lease, programs_root=PROGRAMS_ROOT)


def _accepted_intake_content(
    program_root: Path,
    edition: str,
    intake_id: str,
) -> dict[str, object]:
    if not intake_id or _INTAKE_ITEM_ID.fullmatch(intake_id) is None:
        raise ValueError("Intake item id has an invalid format.")
    edition_payload = load_yaml_mapping(
        program_root / "magazine" / "editions" / edition / "edition.yaml"
    )
    intake = edition_payload.get("intake")
    if not isinstance(intake, dict) or intake.get("enabled") is not True:
        raise ValueError("Edition list intake is not enabled.")
    try:
        list_id = str(UUID(str(intake.get("list_id"))))
    except ValueError as error:
        raise ValueError("Edition intake list_id is invalid.") from error
    item_root = (
        program_root / "magazine" / "intake" / list_id / intake_id
    )
    decision_path = item_root / "decision.yaml"
    if not decision_path.is_file():
        raise ValueError(f"Intake item {intake_id!r} has no decision.")
    decision = load_yaml_mapping(decision_path)
    fingerprint = decision.get("decided_fingerprint")
    if decision.get("decision") != "Accepted" or not isinstance(
        fingerprint, str
    ):
        raise ValueError(f"Intake item {intake_id!r} is not accepted.")
    revision = load_yaml_mapping(item_root / f"{fingerprint}.yaml")
    if (
        revision.get("id") != intake_id
        or revision.get("content_sha256") != fingerprint
        or not isinstance(revision.get("content"), dict)
    ):
        raise ValueError(
            f"Accepted intake item {intake_id!r} has no matching revision."
        )
    return dict(revision["content"])


def item_edit_command(
    program: str,
    edition: str,
    item: str,
    file: Path,
    expect_revision: int,
) -> None:
    """Apply an item edit only when the expected revision is current."""
    program_root = resolve_program_root(PROGRAMS_ROOT, program)
    load_edition(program_root, edition)
    source = yaml.safe_load(file.read_text(encoding="utf-8"))
    if not isinstance(source, dict):
        raise ValueError("item edit file must contain a mapping.")
    updated = item_from_payload(source)
    if updated.id != item:
        raise ValueError("item edit file id does not match --item.")
    if updated.program_id != program:
        raise ValueError("item edit file belongs to another program.")
    if updated.revision != expect_revision:
        raise ValueError(
            "ITEM REVISION STALE: file revision does not match "
            f"expected revision {expect_revision}."
        )
    lease = acquire_lease(
        program, f"magazine-item-{uuid4()}", programs_root=PROGRAMS_ROOT
    )
    try:
        current = load_item(program_root, item)
        if current.revision != expect_revision:
            raise ValueError(
                f"ITEM REVISION STALE: expected {expect_revision}, "
                f"current revision is {current.revision}."
            )
        print(write_item(program_root, updated))
    finally:
        release_lease(lease, programs_root=PROGRAMS_ROOT)


def lint_command(program: str, edition: str, issue: int) -> None:
    """Print authoring findings for the issue without failing on findings."""
    program_root = resolve_program_root(PROGRAMS_ROOT, program)
    load_edition(program_root, edition)
    report = run_lint(
        program_root=program_root,
        edition_id=edition,
        issue=issue,
        editorial_rules=load_program_editorial_rules(
            program, programs_root=PROGRAMS_ROOT
        ),
        registry_names=_registry_names(program_root),
    )
    for result in report.gate_results:
        detail = "; ".join(result.diagnostics) if result.diagnostics else "passed"
        print(f"{result.gate_id}: {detail}")
    for proposal in report.proposals:
        print(
            f"{proposal.path}: {proposal.reason}: "
            f"{proposal.original!r} -> {proposal.replacement!r}"
        )
    print(report.proposals_path)


def qa_command(
    program: str,
    edition: str,
    issue: int,
    result: str,
    code: str,
    note: str,
) -> None:
    """Run the pre-publish QA slice for one issue."""
    if result not in {"pass", "issues", "skipped"}:
        raise ValueError("QA result must be pass, issues, or skipped.")
    codes = tuple(
        value.strip()
        for value in code.split(",")
        if value.strip() and value.strip().casefold() != "none"
    )
    valid_codes = {
        "missing_section",
        "order",
        "text_mismatch",
        "link",
        "button",
        "other",
    }
    if result == "issues" and (
        not codes or any(value not in valid_codes for value in codes)
    ):
        raise ValueError(
            "QA issues require comma-separated known issue codes."
        )
    if result != "issues" and codes:
        raise ValueError("QA pass or skipped cannot include issue codes.")
    if result == "skipped" and not note.strip():
        raise ValueError("QA skipped requires a reason.")
    program_root = resolve_program_root(PROGRAMS_ROOT, program)
    load_edition(program_root, edition)
    load_plan(program_root, edition, issue)
    issue_root = resolve_issue_root(
        PROGRAMS_ROOT, program, edition, issue
    )
    state = readiness(
        load_receipts(issue_root / "receipts.jsonl", include_intents=True),
        now=datetime.now(timezone.utc),
    )
    draft = state.latest_draft
    if draft is None or draft.result != "match":
        raise ValueError("QA NOT READY: no verified draft.")
    record = {
        "schema_version": "3.0",
        "record_type": "qa",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "draft_observation_id": draft.observation_id,
        "render_digest": draft.render_digest,
        "pin_epoch": state.pin_epoch,
        "result": result,
        "codes": list(codes),
        "note": note.strip(),
    }
    qa_path = issue_root / "receipts.jsonl"
    lease = acquire_lease(
        program,
        f"magazine-qa-{uuid4()}",
        programs_root=PROGRAMS_ROOT,
    )
    try:
        append_jsonl_line(
            qa_path,
            json.dumps(
                record,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n",
        )
    finally:
        release_lease(
            lease,
            programs_root=PROGRAMS_ROOT,
            require_unchanged=True,
        )
    print(str(qa_path))


def render_command(
    program: str,
    edition: str,
    issue: int,
    check: bool = False,
) -> None:
    """Write the preview, optionally evaluating release gates without output writes."""
    program_root = resolve_program_root(PROGRAMS_ROOT, program)
    edition_config = load_edition(program_root, edition)
    resolved = resolve_issue(
        program_root,
        edition_config,
        load_plan(program_root, edition, issue),
    )
    issue_root = resolve_issue_root(
        PROGRAMS_ROOT, program, edition, issue
    )
    context = _gate_context(
        program_root,
        program,
        edition,
        issue,
        resolved,
        stage="render",
    )
    preliminary = tuple(
        result
        for result in evaluate_for_mode(context, "preview")
        if result.gate_id != "QG-4"
    )
    if check and any(not result.passed for result in preliminary):
        for result in preliminary:
            if not result.passed:
                print(f"{result.gate_id}: {'; '.join(result.diagnostics)}")
        raise typer.Exit(code=1)
    artifacts = render_issue(resolved, preliminary, "1.0.0")
    final = evaluate_for_mode(
        _gate_context(
            program_root,
            program,
            edition,
            issue,
            resolved,
            stage="render",
            rendered_text=artifacts.preview_html,
        ),
        "preview",
    )
    for result in final:
        if result.passed:
            continue
        print(f"{result.gate_id}: {'; '.join(result.diagnostics)}")
    if check:
        if any(not result.passed for result in final):
            raise typer.Exit(code=1)
        return
    meta = {
        "schema_version": "1.0",
        "content_snapshot_hash": _content_snapshot_hash(
            program_root, edition, issue, resolved
        ),
        "render_digest": artifacts.manifest.render_digest,
        "gates": [
            {
                "gate_id": result.gate_id,
                "passed": result.passed,
                "diagnostics": list(result.diagnostics),
            }
            for result in final
        ],
    }
    render_root = issue_root / "render"
    _write_bytes(render_root / "preview.html", artifacts.preview_html.encode("utf-8"))
    _write_bytes(
        render_root / "preview.meta.json",
        json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8"),
    )
    preview_path = render_root / "preview.html"
    print(preview_path)
    print(
        "HANDOFF "
        + json.dumps(
            {
                "actor": "ved",
                "kind": "handoff",
                "argv": [],
                "inputs": {},
                "handoff": {
                    "type": "preview-review",
                    "artifact": str(preview_path),
                    "expect": "the operator's preview review decision",
                },
                "why": "Review the rendered preview before owner packets.",
            },
            sort_keys=True,
            separators=(",", ":"),
        )
    )


def packets_command(
    program: str,
    edition: str,
    issue: int,
    reminders: bool = False,
) -> None:
    """Issue current owner packet drafts or only unanswered reminders."""
    program_root = resolve_program_root(PROGRAMS_ROOT, program)
    edition_config = load_edition(program_root, edition)
    resolved = resolve_issue(
        program_root,
        edition_config,
        load_plan(program_root, edition, issue),
    )
    packet_gates = evaluate_for_mode(
        _gate_context(
            program_root,
            program,
            edition,
            issue,
            resolved,
            stage="packets",
        ),
        "release",
    )
    blocked = tuple(result for result in packet_gates if not result.passed)
    if blocked:
        raise ValueError(
            "PACKETS BLOCKED: "
            + ", ".join(
                f"{result.gate_id}: {'; '.join(result.diagnostics)}"
                for result in blocked
            )
        )
    issue_root = resolve_issue_root(
        PROGRAMS_ROOT, program, edition, issue
    )
    packets_existed = (issue_root / "packets.jsonl").exists()
    lease = acquire_lease(
        program,
        f"magazine-packets-{uuid4()}",
        programs_root=PROGRAMS_ROOT,
    )
    try:
        packets = generate_packets(
            program_root,
            program_id=program,
            edition_id=edition,
            issue=issue,
            resolved_items=resolved.items,
            packet_email=edition_config.packet_email,
            now=datetime.now(timezone.utc),
            reminders=reminders,
            evidence_labels=edition_config.evidence_labels,
            editorial_rules=load_program_editorial_rules(
                program, programs_root=PROGRAMS_ROOT
            ),
            edition_title=edition_config.page.title,
            tiles=getattr(resolved.plan, "tiles", ()),
        )
    finally:
        release_lease(
            lease,
            programs_root=PROGRAMS_ROOT,
            require_unchanged=True,
        )
    for packet in packets:
        print(
            f"{packet.packet_id} {packet.item_id} {packet.digest} "
            f"{packet.reply_code}"
        )
    if packets and (reminders or not packets_existed):
        print(
            "HANDOFF "
            + json.dumps(
                {
                    "actor": "ved",
                    "kind": "handoff",
                    "argv": [],
                    "inputs": {},
                    "handoff": {
                        "type": "outlook",
                        "artifact": str(issue_root / "packets"),
                        "expect": "owner replies arrive",
                    },
                    "why": (
                        "Send the reminder drafts in Outlook."
                        if reminders
                        else "Send the owner drafts in Outlook."
                    ),
                },
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
        )
    elif packets:
        print(
            "ACTION "
            + json.dumps(
                {
                    "actor": "agent",
                    "kind": "command",
                    "argv": [
                        "vertex",
                        "magazine",
                        "packets",
                        "--program",
                        program,
                        "--edition",
                        edition,
                        "--issue",
                        str(issue),
                        "--reminders",
                    ],
                    "inputs": {},
                    "handoff": None,
                    "why": "Prepare reminders for unanswered current packet codes.",
                },
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
        )


def replies_add_command(
    program: str,
    edition: str,
    issue: int,
    code: str,
    verdict: str,
    sender: str,
    received: str,
    excerpt_file: Path,
    message_id: str | None = None,
) -> None:
    """Append one owner reply row with its required confirmed excerpt."""
    now = datetime.now(timezone.utc)
    received_at = _parse_received(received)
    excerpt_path = resolve_ingress_file(excerpt_file, maximum_bytes=256_000)
    excerpt_text = excerpt_path.read_text(encoding="utf-8").strip()
    if not excerpt_text:
        raise ValueError("REPLY REJECTED: excerpt is required.")
    ReplyExcerpt(reply_id="validation", text=excerpt_text)

    program_root = PROGRAMS_ROOT / program
    edition_config = load_edition(program_root, edition)
    resolved = resolve_issue(
        program_root,
        edition_config,
        load_plan(program_root, edition, issue),
    )
    issue_root = resolve_issue_root(
        PROGRAMS_ROOT, program, edition_config.edition_id, issue
    )
    current_packet = None
    current_item = None
    for item in resolved.items:
        packet = latest_packet(
            issue_root / "packets.jsonl",
            program_id=program,
            edition_id=edition_config.edition_id,
            issue=issue,
            item_id=item.item.id,
        )
        if packet is not None and packet.reply_code == code:
            current_packet = packet
            current_item = item
            break
    if current_packet is None or current_item is None:
        raise ValueError("REPLY REJECTED: reply code is not current.")
    expected_digest = packet_digest(
        current_item,
        current_item.placement,
        evidence_labels=edition_config.evidence_labels,
        tiles=resolved.plan.tiles,
    )
    if (
        current_packet.item_revision != current_item.item.revision
        or current_packet.digest != expected_digest
        or current_packet.owner_entity_id != current_item.owner.entity_id
    ):
        raise ValueError("REPLY REJECTED: reply code is stale or mismatched.")

    owner_email = _owner_email(program_root, current_packet.owner_entity_id)
    reply = ReplyRecord(
        reply_id="rpl-" + uuid4().hex,
        code=code,
        packet_id=current_packet.packet_id,
        item_id=current_packet.item_id,
        item_revision=current_packet.item_revision,
        digest=current_packet.digest,
        owner_entity_id=current_packet.owner_entity_id,
        verdict=verdict,  # type: ignore[arg-type]
        sender=sender,
        sender_not_owner=(
            normalize_email_for_lookup(sender)
            != normalize_email_for_lookup(owner_email)
        ),
        received_at=received_at,
        message_id=message_id,
        recorded_at=now,
    )
    replies_path = issue_root / "replies.jsonl"
    appended = append_reply(replies_path, reply)
    if not appended:
        reply = next(
            row
            for row in load_replies(replies_path)
            if row.code == code
            and row.message_id == message_id
            and row.sender == sender
            and row.received_at == received_at
        )
    append_reply_excerpt(
        issue_root / "reply_excerpts.jsonl",
        ReplyExcerpt(reply_id=reply.reply_id, text=excerpt_text),
    )


def approve_command(
    program: str,
    edition: str,
    issue: int,
    stage: str | None = None,
    abandon_save: bool = False,
    reason: str | None = None,
) -> None:
    """Run a TTY-only save, release, or abandon-save approval flow."""
    program_root = resolve_program_root(PROGRAMS_ROOT, program)
    if abandon_save:
        if reason is None or not reason.strip():
            raise ValueError("--reason is required with --abandon-save.")
        result = abandon_save_flow(
            program_root,
            program_id=program,
            edition_id=edition,
            issue=issue,
            reason=reason,
            is_tty=lambda: sys.stdin.isatty() and sys.stdout.isatty(),
            prompt=typer.prompt,
        )
        print(json.dumps(dict(result), default=str, sort_keys=True))
        return
    if stage not in {"save", "release"}:
        raise ValueError("stage must be save or release.")
    flow = approve_save if stage == "save" else approve_release
    result = flow(
        program_root,
        program_id=program,
        edition_id=edition,
        issue=issue,
        is_tty=lambda: sys.stdin.isatty() and sys.stdout.isatty(),
        prompt=typer.prompt,
    )
    print(json.dumps(dict(result), default=str, sort_keys=True))


def _parse_received(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError("REPLY REJECTED: received must be ISO-8601.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("REPLY REJECTED: received must be ISO-8601.") from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("REPLY REJECTED: received must include a timezone.")
    return parsed.astimezone(timezone.utc)


def _owner_email(program_root: Path, owner_entity_id: str) -> str:
    email = _owner_emails(program_root).get(owner_entity_id)
    if not isinstance(email, str) or not email.strip():
        raise ValueError("REPLY REJECTED: owner has no registered email.")
    return email


def _plan_path(program_root: Path, edition: str, issue: int) -> Path:
    if (
        isinstance(issue, bool)
        or not isinstance(issue, int)
        or issue <= 0
    ):
        raise ValueError("issue must be a positive integer.")
    return resolve_issue_root(
        program_root.parent, program_root.name, edition, issue
    ) / "plan.yaml"


def _read_plan_payload(path: Path) -> dict[str, object]:
    if not path.is_file():
        raise ValueError(f"Issue plan {path} does not exist.")
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Issue plan must contain a mapping.")
    slots = payload.get("slots")
    if not isinstance(slots, dict) or any(
        not isinstance(value, list) for value in slots.values()
    ):
        raise ValueError("Issue plan slots must contain lists.")
    return payload


def _write_yaml(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            yaml.safe_dump(
                payload,
                handle,
                sort_keys=False,
                allow_unicode=True,
            )
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _write_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        with temporary.open("wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _gate_context(
    program_root: Path,
    program: str,
    edition: str,
    issue: int,
    resolved: ResolvedIssue,
    *,
    stage: str,
    rendered_text: str | None = None,
) -> GateContext:
    issue_root = resolve_issue_root(
        PROGRAMS_ROOT, program, edition, issue
    )
    packets = tuple(
        packet
        for item in resolved.items
        if (
            packet := latest_packet(
                issue_root / "packets.jsonl",
                program_id=program,
                edition_id=edition,
                issue=issue,
                item_id=item.item.id,
            )
        )
        is not None
    )
    return GateContext(
        issue=resolved,
        packets=packets,
        attestations=(),
        replies=current_replies(load_replies(issue_root / "replies.jsonl")),
        approvals=load_owner_approvals(issue_root / "approvals.jsonl"),
        editorial_rules=load_program_editorial_rules(
            program, programs_root=PROGRAMS_ROOT
        ),
        stage=stage,  # type: ignore[arg-type]
        rendered_text=rendered_text,
        registry_names=_registry_names(program_root),
        ado_binding=_ado_binding(program_root),
    )


def _registry_names(program_root: Path) -> tuple[str, ...]:
    directory_path = program_root / "people_directory.yaml"
    if not directory_path.is_file():
        directory_path = (
            get_shared_knowledge_root(program_root.parent)
            / "people_directory.yaml"
        )
    directory = load_people_directory(directory_path)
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
    payload = load_yaml_mapping(path)
    ado = payload.get("ado")
    if not isinstance(ado, dict):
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


def _content_snapshot_hash(
    program_root: Path,
    edition: str,
    issue: int,
    resolved: ResolvedIssue,
) -> str:
    issue_root = resolve_issue_root(
        PROGRAMS_ROOT, program_root.name, edition, issue
    )
    paths = [
        program_root / "magazine" / "editions" / edition / "edition.yaml",
        issue_root / "plan.yaml",
    ]
    paths.extend(
        program_root / "magazine" / "items" / f"{item.item.id}.yaml"
        for item in resolved.items
    )
    digest = sha256()
    for path in sorted(paths, key=lambda value: str(value)):
        digest.update(str(path.relative_to(program_root)).encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()
