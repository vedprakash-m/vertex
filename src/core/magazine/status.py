from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from src.core.magazine.approvals import load_owner_approvals
from src.core.magazine.archive import load_release, verify_release
from src.core.magazine.digest import packet_digest
from src.core.magazine.packets import latest_packet
from src.core.magazine.paths import resolve_issue_root
from src.core.magazine.receipts import (
    ObservationMode,
    Readiness,
    Receipt,
    latest_observation,
    load_receipts,
    readiness,
)
from src.core.magazine.replies import current_replies, load_replies
from src.core.magazine.store import load_edition, load_plan, resolve_issue


@dataclass(frozen=True, slots=True)
class StatusTrail:
    item_id: str | None
    step: str
    state: str
    detail: str


@dataclass(frozen=True, slots=True)
class IssueStatus:
    program_id: str
    edition_id: str
    issue: int
    trail: tuple[StatusTrail, ...]


@dataclass(frozen=True, slots=True)
class NextAction:
    command: str
    reason: str


def issue_status(
    *,
    program_root: Path,
    edition_id: str,
    issue: int,
) -> IssueStatus:
    """Derive the complete governance trail for one newsletter issue."""
    program_root = program_root.resolve()
    edition = load_edition(program_root, edition_id)
    plan = load_plan(program_root, edition_id, issue)
    resolved = resolve_issue(program_root, edition, plan)
    issue_root = resolve_issue_root(
        program_root.parent,
        program_root.name,
        edition_id,
        issue,
    )
    receipt_rows = load_receipts(
        issue_root / "receipts.jsonl",
        include_intents=True,
    )
    observations = tuple(
        row for row in receipt_rows if isinstance(row, Receipt)
    )
    receipt_state = readiness(
        receipt_rows,
        now=datetime.now(timezone.utc),
    )
    render_rows = tuple(
        path
        for path in (issue_root / "render").glob("rev_*")
        if path.is_dir()
    )
    preview = issue_root / "render" / "preview.html"
    render_state = "rendered" if render_rows or preview.is_file() else "missing"
    replies = {
        reply.code: reply
        for reply in current_replies(load_replies(issue_root / "replies.jsonl"))
    }
    approvals = load_owner_approvals(issue_root / "approvals.jsonl")
    trail: list[StatusTrail] = [
        StatusTrail(None, "setup", "ready", "Edition, plan and references resolve."),
        _lint_trail(issue_root),
        StatusTrail(None, "render", render_state, f"{len(render_rows)} render revision(s)."),
    ]
    for item in resolved.items:
        item_id = item.item.id
        trail.append(StatusTrail(item_id, "draft", "ready", f"Item revision {item.item.revision}."))
        packet = latest_packet(
            issue_root / "packets.jsonl",
            program_id=edition.program_id,
            edition_id=edition_id,
            issue=issue,
            item_id=item_id,
        )
        if packet is None:
            trail.extend((
                StatusTrail(item_id, "packet", "missing", "Current packet is missing."),
                StatusTrail(item_id, "reply", "missing", "No owner reply is recorded."),
                StatusTrail(item_id, "approval", "missing", "Owner approval is missing."),
            ))
            continue
        packet_current = (
            packet.item_revision == item.item.revision
            and packet.owner_entity_id == item.owner.entity_id
            and packet.digest
            == packet_digest(
                item,
                item.placement,
                evidence_labels=edition.evidence_labels,
            )
        )
        trail.append(StatusTrail(
            item_id,
            "packet",
            "current" if packet_current else "stale",
            "Current owner packet is available." if packet_current else "Packet must be re-issued.",
        ))
        reply = replies.get(packet.reply_code)
        trail.append(StatusTrail(
            item_id,
            "reply",
            reply.verdict if reply is not None else "missing",
            (
                f"{reply.code}: {reply.verdict}; "
                f"sender {'flagged' if reply.sender_not_owner else 'registered'}."
                if reply is not None
                else "No owner reply is recorded."
            ),
        ))
        approval = next(
            (
                row
                for row in approvals
                if row.item_id == item_id
                and row.item_revision == item.item.revision
                and row.digest == packet.digest
                and reply is not None
                and row.reply_id == reply.reply_id
            ),
            None,
        )
        trail.append(StatusTrail(
            item_id,
            "approval",
            "yes" if approval is not None else "blocked",
            (
                f"Ved confirmed reply {reply.code}."
                if approval is not None and reply is not None
                else "Confirmed current yes reply is required."
            ),
        ))

    trail.extend((
        _receipt_trail("pin", receipt_state.latest_pin),
        _intent_trail(receipt_state),
        _receipt_trail("draft", receipt_state.latest_draft),
        _screens_trail(issue_root),
        _release_trail(program_root, edition_id, issue),
        _receipt_trail("pre_publish_check", receipt_state.latest_check),
        _receipt_trail("publish", receipt_state.latest_publish),
        _receipt_trail(
            "send",
            latest_observation(observations, ObservationMode.SEND),
        ),
        _metrics_trail(issue_root),
    ))
    return IssueStatus(edition.program_id, edition_id, issue, tuple(trail))


def next_action(status: IssueStatus) -> NextAction:
    """Choose the exact next command from derived newsletter state."""
    def command(route: str, options: str = "") -> str:
        base = (
            f"vertex magazine {route} --program {status.program_id} "
            f"--edition {status.edition_id} --issue {status.issue}"
        )
        return f"{base} {options}".strip()

    states: dict[tuple[str | None, str], list[StatusTrail]] = {}
    for row in status.trail:
        states.setdefault((row.item_id, row.step), []).append(row)

    def latest(step: str) -> StatusTrail | None:
        rows = states.get((None, step), ())
        return rows[-1] if rows else None

    setup = latest("setup")
    if setup is not None and setup.state not in {"ready", "passed"}:
        return NextAction(
            command=command("render", "--preview"),
            reason="Resolve the magazine setup error before continuing.",
        )
    lint = latest("lint")
    if lint is None or lint.state in {"missing", "failed", "blocked"}:
        return NextAction(
            command=command("lint"),
            reason="Run authoring lint and review its fix proposals.",
        )
    blocked_packets = [
        row
        for row in status.trail
        if row.item_id is not None
        and row.step == "packet"
        and row.state not in {"current", "ready", "passed"}
    ]
    if blocked_packets:
        return NextAction(
            command=command("packets"),
            reason="Issue current packets for items with missing or stale digests.",
        )
    blocked_replies = [
        row
        for row in status.trail
        if row.item_id is not None
        and row.step == "reply"
        and row.state not in {"yes"}
    ]
    if blocked_replies:
        return NextAction(
            command=command("replies add", "--code <code> --verdict yes|no|edit"),
            reason="Record the owner's current decision for every packet code.",
        )
    blocked_approvals = [
        row
        for row in status.trail
        if row.item_id is not None
        and row.step == "approval"
        and row.state != "yes"
    ]
    if blocked_approvals:
        return NextAction(
            command=command("approve", "--stage save"),
            reason="Ved must confirm each current yes reply.",
        )
    render = latest("render")
    if render is None or render.state != "rendered":
        return NextAction(
            command=command("render", "--preview"),
            reason="Create the authoring preview after replies and approvals are current.",
        )
    pin = latest("pin")
    if pin is None or pin.state not in {"current", "matched"}:
        return NextAction(
            command=command(
                "record",
                "--pin --item-id <item-id> --file-name <file> --readback <file>",
            ),
            reason="Pin the SharePoint target from a fresh readback.",
        )
    open_intent = latest("open_intent")
    if open_intent is not None and open_intent.state == "blocked":
        return NextAction(
            command=command("record", "--draft --readback <file>"),
            reason="Reconcile the open save intent with its independent draft readback.",
        )
    draft = latest("draft")
    if draft is None or draft.state not in {"matched", "current"}:
        return NextAction(
            command=command("approve", "--stage save"),
            reason="Approve and issue the save operation for the pinned current render.",
        )
    release = latest("release")
    if release is None or release.state != "confirmed":
        return NextAction(
            command=command("approve", "--stage release"),
            reason="Approve the verified draft and archive its release.",
        )
    check = latest("pre_publish_check")
    if check is None or check.state != "matched":
        return NextAction(
            command=command("record", "--check --readback <file>"),
            reason="Run a fresh matching check before publication.",
        )
    publish = latest("publish")
    if publish is None or publish.state != "matched":
        return NextAction(
            command=command("record", "--publish --readback <file>"),
            reason="After Ved publishes, record the matching publication readback.",
        )
    send = latest("send")
    if send is None or send.state not in {"sent", "failed", "unknown"}:
        return NextAction(
            command=command("send"),
            reason="Record the human send decision after the release is published.",
        )
    metrics = latest("metrics")
    if metrics is None or metrics.state != "recorded":
        return NextAction(
            command=command("record", "--metrics --readback <file>"),
            reason="Record T+7 or T+30 provider metrics for the published issue.",
        )
    return NextAction(
        command="none",
        reason="The scripted issue has completed its local status trail.",
    )


def _jsonl(path: Path) -> tuple[dict[str, Any], ...]:
    if not path.exists():
        return ()
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        value = json.loads(line)
        if not isinstance(value, dict):
            raise ValueError(f"{path.name} entries must be objects.")
        records.append(value)
    return tuple(records)


def _lint_trail(issue_root: Path) -> StatusTrail:
    path = issue_root / "lint" / "proposals.yaml"
    if not path.exists():
        return StatusTrail(None, "lint", "missing", "Run lint before preview.")
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("proposals"), list):
        return StatusTrail(None, "lint", "failed", "Lint proposals file is invalid.")
    count = len(payload["proposals"])
    return StatusTrail(
        None,
        "lint",
        "failed" if count else "passed",
        f"Lint has {count} proposal(s) requiring author action."
        if count
        else "Lint passed without proposals.",
    )


def _receipt_trail(step: str, row: Receipt | None) -> StatusTrail:
    actual_step = "pre_publish_check" if step == "pre_publish_check" else step
    if row is None:
        return StatusTrail(None, actual_step, "missing", f"No {actual_step} receipt is recorded.")
    result = row.result
    if result == "match":
        state = "matched"
    elif result in {"sent", "failed", "unknown"}:
        state = result
    else:
        state = "failed"
    return StatusTrail(None, actual_step, state, f"Latest {actual_step} result is {result}.")


def _intent_trail(state: Readiness) -> StatusTrail:
    if state.open_intents:
        return StatusTrail(
            None,
            "open_intent",
            "blocked",
            "; ".join(state.blocked_by)
            or f"{len(state.open_intents)} open intent(s) require reconciliation.",
        )
    return StatusTrail(None, "open_intent", "none", "No open intents.")


def _screens_trail(issue_root: Path) -> StatusTrail:
    screens = tuple(path for path in (issue_root / "screens").glob("*.png"))
    return StatusTrail(
        None,
        "screenshots",
        "present" if screens else "missing",
        f"{len(screens)} screenshot(s) available.",
    )


def _release_trail(program_root: Path, edition_id: str, issue: int) -> StatusTrail:
    releases = []
    archive_root = program_root / "magazine" / "archive" / edition_id / f"issue_{issue:03d}"
    if archive_root.exists():
        for path in sorted(archive_root.glob("arev_*")):
            try:
                arev = int(path.name.removeprefix("arev_"))
            except ValueError:
                continue
            revision = load_release(program_root, edition_id, issue, arev)
            if revision is not None and verify_release(revision):
                releases.append(revision)
    return StatusTrail(
        None,
        "release",
        "confirmed" if releases else "missing",
        f"{len(releases)} verified release revision(s).",
    )


def _metrics_trail(issue_root: Path) -> StatusTrail:
    rows = _jsonl(issue_root / "metrics.jsonl")
    return StatusTrail(
        None,
        "metrics",
        "recorded" if rows else "missing",
        f"{len(rows)} metric observation(s).",
    )


__all__ = [
    "IssueStatus",
    "NextAction",
    "StatusTrail",
    "issue_status",
    "next_action",
]
