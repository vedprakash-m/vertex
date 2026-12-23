from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import re
from typing import Any

from src.core.magazine.intent_state import open_save_intents
from src.core.magazine.models import EditionConfig
from src.core.magazine.records import EditionRecords, IssueRecords, active_release, receipt_matches_release


@dataclass(frozen=True, slots=True)
class LifecycleNext:
    """Executable command or external handoff derived by the lifecycle."""

    actor: str
    kind: str
    argv: tuple[str, ...] = ()
    inputs: Mapping[str, object] = field(default_factory=dict)
    handoff: Mapping[str, object] | None = None
    why: str = ""

    def __post_init__(self) -> None:
        placeholders = {
            placeholder
            for argument in self.argv
            for placeholder in re.findall(r"<([^<>]+)>", argument)
        }
        missing = sorted(placeholders - set(self.inputs))
        if missing:
            raise ValueError(
                "undeclared argv placeholder: " + ", ".join(missing)
            )


@dataclass(frozen=True, slots=True)
class Lifecycle:
    """Derived issue positions, blockers and single next action."""

    position: Mapping[str, object]
    blockers: tuple[str, ...] = ()
    next: LifecycleNext | None = None


@dataclass(frozen=True, slots=True)
class EditionLifecycle:
    """Derived edition intake position and single next action."""

    position: Mapping[str, object]
    blockers: tuple[str, ...] = ()
    next: LifecycleNext | None = None


def evaluate(
    records: IssueRecords,
    items: object,
    config: EditionConfig,
    now: datetime,
) -> Lifecycle:
    """Derive issue positions and the next permitted action."""
    _require_utc(now)
    item_rows = _items(items)
    item_states: dict[str, str] = {}
    plan = _issue_plan(records)
    placed = _placed_items(plan, item_rows)
    selected = {item_id: item_rows[item_id] for item_id in placed if item_id in item_rows}
    for item_id, item in selected.items():
        item_states[item_id] = _content_state(records, item_id, item)
    if not plan:
        content = "none"
    elif not selected:
        content = "planned"
    elif any(state == "authoring" for state in item_states.values()):
        content = "authoring"
    elif any(state == "packets_out" for state in item_states.values()):
        content = "packets_out"
    else:
        content = "replied"

    epoch = _current_epoch(records.receipts)
    latest_pin = _latest(
        records.receipts,
        lambda row: row.get("record_type") == "observation"
        and row.get("kind") == "pin"
        and _positive_epoch(row.get("pin_epoch")) == epoch,
    )
    pin = _latest(
        records.receipts,
        lambda row: row.get("record_type") == "observation"
        and row.get("kind") == "pin"
        and _positive_epoch(row.get("pin_epoch")) == epoch
        and row.get("result") == "match",
    )
    page = "pinned" if pin is not None else "unpinned"
    unresolved_intents = _open_intents(records.receipts)
    open_intents = tuple(
        intent
        for intent in unresolved_intents
        if _positive_epoch(intent.get("pin_epoch")) == epoch
        and not _expired(intent, now)
    )
    old_intents = tuple(
        intent
        for intent in unresolved_intents
        if _positive_epoch(intent.get("pin_epoch")) < epoch
        and not _expired(intent, now)
    )
    pending_attempt = _pending_send_attempt(records.receipts)
    newest_release = _latest_release(records.releases)
    latest_release = _latest_release(records.releases, epoch=epoch)
    state = active_release(records)
    withdrawn = bool(
        newest_release is not None and newest_release.get("state") == "withdrawn"
    )
    withdrawn_binding = (
        newest_release.get("binding")
        if withdrawn and newest_release is not None
        else None
    )
    withdrawn_epoch = (
        _positive_epoch(withdrawn_binding.get("pin_epoch"))
        if isinstance(withdrawn_binding, dict)
        else 0
    )
    current_draft = _latest(
        records.receipts,
        lambda row: row.get("record_type") == "observation"
        and row.get("kind") == "draft"
        and _positive_epoch(row.get("pin_epoch")) == epoch,
    )
    failed_draft = bool(
        current_draft is not None
        and (
            current_draft.get("outcome") == "mismatch"
            or (
                current_draft.get("projection_match") is False
                and current_draft.get("outcome")
                not in {"failed", "fail", "no_change", "abandoned"}
            )
        )
    )
    verified_draft = bool(
        current_draft is not None
        and current_draft.get("outcome") == "match"
        and current_draft.get("projection_match") is not False
    )
    check = _latest(
        records.receipts,
        lambda row: row.get("record_type") == "observation"
        and row.get("kind") == "check"
        and _positive_epoch(row.get("pin_epoch")) == epoch
        and row.get("result") == "match"
        and (state.draft_observation_id is None or receipt_matches_release(row, state)),
    )
    publish = _latest(
        records.receipts,
        lambda row: row.get("record_type") == "observation"
        and row.get("kind") == "publish"
        and _positive_epoch(row.get("pin_epoch")) == epoch
        and row.get("result") == "match"
        and (state.draft_observation_id is None or receipt_matches_release(row, state)),
    )
    sent = _latest(
        records.receipts,
        lambda row: row.get("record_type") == "send_attempt"
        and row.get("status") == "sent"
        and (
            latest_release is None
            or row.get("arev") == latest_release.get("arev")
        ),
    )
    current_metrics = _has_current_metrics(records, epoch)

    release = "none"
    if open_intents:
        release = "save_issued"
    elif failed_draft:
        release = "draft_failed"
    elif verified_draft:
        release = "draft_verified"
    if latest_release is not None:
        newer_draft = state.refusal == "draft changed after approval; a new release approval is required"
        if not newer_draft:
            release = "released"
            if check is not None:
                release = "ready_to_publish"
            if (
                publish is not None
                and check is not None
                and _row_index(records.receipts, publish)
                > _row_index(records.receipts, check)
            ):
                release = "published"
                if pending_attempt is not None:
                    release = "send_pending"
                elif sent is not None:
                    release = "sent"
                    if current_metrics:
                        release = "measured"
        elif verified_draft:
            release = "draft_verified"
        elif failed_draft:
            release = "draft_failed"
    if plan.get("publication") == "manual":
        release = "none"

    blockers: list[str] = []
    if state.refusal is not None and state.release is not None and state.refusal != "release was withdrawn" and not (
        state.refusal == "release binding is incomplete" and state.draft_observation_id is None
    ):
        blockers.append(state.refusal)
    if pending_attempt is not None:
        blockers.append("SEND NOT READY: resolve the pending send attempt")
    if open_intents:
        expired = any(_expired(intent, now) for intent in open_intents)
        blockers.append(
            "SAVE NOT READY: an expired save intent is open"
            if expired
            else "SAVE NOT READY: a save intent is open"
        )
    if old_intents:
        blockers.append(
            "SAVE NOT READY: unreconciled old-epoch save intent requires "
            "re-pin or abandon-save"
        )
    if failed_draft:
        blockers.append(
            "RELEASE NOT READY: save observation failed or did not match"
        )
    abandoned = _abandoned_without_repin(records.receipts, epoch)
    if abandoned:
        blockers.append(
            "SAVE NOT READY: abandoned save requires a re-pin"
        )
    if latest_pin is not None and latest_pin.get("result") != "match":
        reasons = latest_pin.get("reasons")
        reason = (
            str(next(iter(reasons)))
            if isinstance(reasons, (list, tuple)) and reasons
            else "pin read did not match"
        )
        if reason == "UNRECORDED CHANGE":
            blockers.append(
                "PIN REFUSED: UNRECORDED CHANGE: run record --draft with the "
                "download, or approve --abandon-save"
            )
        elif reason == "PAGE CHECKED OUT":
            blockers.append(
                "PIN REFUSED: PAGE CHECKED OUT: discard check-out in "
                "SharePoint, then re-pin"
            )
        else:
            blockers.append(f"PIN REFUSED: {reason}")
    identity_blocker = _identity_blocker(records, open_intents, epoch)
    if identity_blocker is not None:
        blockers.append(identity_blocker)
    if withdrawn:
        blockers.append("NOTHING TO WITHDRAW")
    if publish is not None and pending_attempt is None and sent is None:
        observed = _timestamp(publish.get("observed_at"))
        publish_stale = (
            observed is None
            or not timedelta(0) <= now - observed <= timedelta(minutes=120)
        )
        if publish_stale:
            blockers.append("SEND NOT READY: record a matching publish observation")
    else:
        publish_stale = False

    position: dict[str, object] = {
        "content": content,
        "items": item_states,
        "page": page,
        "release": release,
        "side": "withdrawn" if withdrawn else "active",
        "pin_epoch": epoch,
    }
    if plan.get("publication") == "manual":
        position["metrics"] = "measured" if page == "pinned" and current_metrics else "none"
    next_action = _next_issue_action(
        records=records,
        config=config,
        position=position,
        withdrawn_epoch=withdrawn_epoch,
        selected=selected,
        open_intents=open_intents,
        pending_attempt=pending_attempt,
        latest_release=latest_release,
        old_intents=old_intents,
        abandoned=abandoned,
        content=content,
        blockers=tuple(blockers),
        check=check,
        publish=publish,
        publish_stale=publish_stale,
    )
    return Lifecycle(position, tuple(blockers), next_action)


def evaluate_edition(
    records: EditionRecords,
    config: EditionConfig,
    now: datetime,
) -> EditionLifecycle:
    """Derive edition intake position and the next permitted action."""
    _require_utc(now)
    index = _latest_read(records.reads, "intake-index")
    if index is None:
        position = "none"
        next_read = LifecycleNext(
            actor="agent",
            kind="command",
            argv=(
                "vertex", "magazine", "read",
                "--program", _config_value(config, "program_id"),
                "--edition", _config_value(config, "edition_id"),
                "--purpose", "intake-index",
            ),
            why="Read the complete intake index before vetting.",
        )
        return EditionLifecycle({"intake": position}, next=next_read)
    if index.get("complete") is not True:
        raise ValueError("RECORD REFUSED: intake index is incomplete")
    rows = index.get("rows")
    row_list = list(rows) if isinstance(rows, (list, tuple)) else []
    content = _latest_read(records.reads, "intake-content")
    content_rows = content.get("rows") if content is not None else ()
    content_hashes = {
        str(row.get("id")): str(row.get("content_sha256", ""))
        for row in content_rows
        if isinstance(row, Mapping)
    } if isinstance(content_rows, list) else {}
    decided = {
        (
            str(row.get("item_id", row.get("id"))),
            str(row.get("decided_fingerprint", "")),
        )
        for row in records.decisions
    }
    all_vetted = bool(row_list) and all(
        (
            str(row.get("id")),
            content_hashes.get(
                str(row.get("id")),
                str(row.get("content_sha256", "")),
            ),
        ) in decided
        and (
            content_hashes.get(str(row.get("id")))
            or row.get("content_sha256")
        )
        for row in row_list
    )
    if not all_vetted:
        position = "read"
        next_action: LifecycleNext | None = LifecycleNext(
            actor="agent",
            kind="command",
            argv=(
                "vertex", "magazine", "intake", "vet",
                "--program", _config_value(config, "program_id"),
                "--edition", _config_value(config, "edition_id"),
                "--propose",
            ),
            why="Prepare agent proposals for the intake decisions.",
        )
    else:
        completed_intents = {
            str(row.get("intent_id"))
            for row in records.receipts
            if row.get("record_type") == "intake_status_result"
        }
        status_result = _latest(
            records.receipts,
            lambda row: (
                row.get("record_type") == "observation"
                and row.get("kind") == "intake-status"
                and row.get("result") == "match"
            )
            or row.get("record_type") == "intake_status_result",
        )
        open_status_intent = _latest(
            records.receipts,
            lambda row: row.get("record_type") == "intent"
            and row.get("operation") == "intake_status"
            and row.get("outcome") == "open"
            and str(row.get("intent_id")) not in completed_intents,
        )
        position = (
            "status_written"
            if status_result is not None and open_status_intent is None
            else "vetted"
        )
        if open_status_intent is not None:
            intent_id = str(open_status_intent.get("intent_id", ""))
            next_action = LifecycleNext(
                actor="agent",
                kind="command",
                argv=(
                    "vertex", "magazine", "intake", "import",
                    "--program", _config_value(config, "program_id"),
                    "--edition", _config_value(config, "edition_id"),
                    "--status-result",
                    "--intent", intent_id,
                ),
                inputs={
                    "intent_id": (
                        "issued intake status intent "
                        "(recorded in the edition receipts)"
                    )
                },
                why="Import the issued intake status result before metrics.",
            )
        elif status_result is not None:
            next_action = None
        else:
            next_action = LifecycleNext(
                actor="ved",
                kind="handoff",
                handoff={
                    "type": "run_script",
                    "artifact": "<intake-status-script>",
                    "expect": "the intake status result download",
                },
                why="Run the issued intake status script.",
            )
    return EditionLifecycle({"intake": position}, next=next_action)


def _require_utc(value: datetime) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("now must include a UTC offset.")


def _timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _positive_epoch(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _current_epoch(rows: tuple[Mapping[str, object], ...]) -> int:
    return max(
        (
            _positive_epoch(row.get("pin_epoch"))
            for row in rows
            if row.get("record_type") in {"intent", "observation"}
        ),
        default=0,
    )


def _latest(
    rows: tuple[Mapping[str, object], ...],
    predicate: Any,
) -> Mapping[str, object] | None:
    matches = [row for row in rows if predicate(row)]
    return matches[-1] if matches else None


def _latest_read(
    rows: tuple[Mapping[str, object], ...],
    purpose: str,
) -> Mapping[str, object] | None:
    return _latest(rows, lambda row: row.get("purpose") == purpose)


def _latest_release(
    rows: tuple[Mapping[str, object], ...],
    *,
    epoch: int | None = None,
) -> Mapping[str, object] | None:
    if not rows:
        return None
    eligible = list(rows) if epoch is None else [
        row for row in rows if _release_epoch(row) == epoch
    ]
    return max(eligible, key=lambda row: _int(row.get("arev")), default=None)


def _release_epoch(row: Mapping[str, object]) -> int:
    direct = _positive_epoch(row.get("pin_epoch"))
    if direct:
        return direct
    binding = row.get("binding")
    return (
        _positive_epoch(binding.get("pin_epoch"))
        if isinstance(binding, Mapping)
        else 0
    )


def _int(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _row_index(
    rows: tuple[Mapping[str, object], ...],
    target: Mapping[str, object],
) -> int:
    return next(
        (index for index, row in enumerate(rows) if row is target),
        -1,
    )


def _open_intents(
    rows: tuple[Mapping[str, object], ...],
) -> tuple[Mapping[str, object], ...]:
    return open_save_intents(rows)


def _pending_send_attempt(
    rows: tuple[Mapping[str, object], ...],
) -> Mapping[str, object] | None:
    attempts: dict[str, Mapping[str, object]] = {}
    for row in rows:
        if (
            row.get("record_type") == "send_attempt"
            and isinstance(row.get("attempt_id"), str)
        ):
            attempts[str(row["attempt_id"])] = row
    pending = [
        (index, row)
        for index, row in enumerate(attempts.values())
        if row.get("status") == "pending"
    ]
    return pending[-1][1] if pending else None


def _abandoned_without_repin(
    rows: tuple[Mapping[str, object], ...],
    epoch: int,
) -> bool:
    for index in range(len(rows) - 1, -1, -1):
        row = rows[index]
        if (
            row.get("record_type") == "intent"
            and _positive_epoch(row.get("pin_epoch")) == epoch
            and row.get("outcome") == "abandoned"
        ):
            return not any(
                later.get("record_type") == "observation"
                and later.get("kind") == "pin"
                and _positive_epoch(later.get("pin_epoch")) > epoch
                for later in rows[index + 1:]
            )
    return False


def _expired(intent: Mapping[str, object], now: datetime) -> bool:
    expires = _timestamp(intent.get("expires_at"))
    return expires is not None and expires <= now


def _identity_blocker(
    records: IssueRecords,
    open_intents: tuple[Mapping[str, object], ...],
    epoch: int,
) -> str | None:
    if not open_intents:
        return None
    pin_read = _latest(
        _issue_reads(records),
        lambda row: row.get("purpose") == "pin"
        and _positive_epoch(row.get("pin_epoch")) == epoch,
    )
    signed_in = pin_read.get("signed_in") if pin_read is not None else None
    login = (
        signed_in.get("login")
        if isinstance(signed_in, Mapping)
        else None
    )
    for intent in open_intents:
        principal = intent.get("os_principal")
        if not isinstance(principal, str) or not principal.strip():
            return "SAVE NOT READY: intent OS principal is required"
        if isinstance(login, str) and str(intent.get("login")).casefold() != login.casefold():
            return "SAVE NOT READY: intent login does not match the pinned login"
    return None


def _items(value: object) -> dict[str, object]:
    if isinstance(value, Mapping):
        rows: tuple[object, ...] = tuple(value.values())
    elif isinstance(value, (list, tuple)):
        rows = tuple(value)
    else:
        candidate = getattr(value, "items", None)
        rows = tuple(candidate) if isinstance(candidate, (list, tuple)) else ()
    result: dict[str, object] = {}
    for row in rows:
        item = getattr(row, "item", row)
        item_id = (
            str(item.get("id"))
            if isinstance(item, Mapping) and item.get("id") is not None
            else getattr(item, "id", None)
        )
        if isinstance(item_id, str):
            result[item_id] = row
    return result


def _placed_items(
    plan: Mapping[str, object],
    item_rows: Mapping[str, object],
) -> tuple[str, ...]:
    slots = plan.get("slots")
    if not isinstance(slots, Mapping):
        return tuple(item_rows)
    placed = [
        str(item_id)
        for values in slots.values()
        if isinstance(values, (list, tuple))
        for item_id in values
    ]
    return tuple(dict.fromkeys(placed))


def _content_state(
    records: IssueRecords,
    item_id: str,
    resolved: object,
) -> str:
    raw = getattr(resolved, "item", resolved)
    revision = (
        raw.get("revision")
        if isinstance(raw, Mapping)
        else getattr(raw, "revision", None)
    )
    packet = _latest(
        _issue_packets(records),
        lambda row: row.get("item_id") == item_id
        and row.get("item_revision") == revision,
    )
    if packet is None:
        return "authoring"
    excerpt_ids = {
        str(row.get("reply_id"))
        for row in records.reply_excerpts
        if row.get("text")
    }
    reply = _latest(
        records.replies,
        lambda row: row.get("item_id") == item_id
        and row.get("item_revision") == revision
        and row.get("digest") == packet.get("digest"),
    )
    if (
        reply is None
        or str(reply.get("verdict")) != "yes"
        or str(reply.get("reply_id")) not in excerpt_ids
    ):
        return "packets_out"
    return "replied"


def _item_needing_edit(
    records: IssueRecords,
    selected: Mapping[str, object],
) -> tuple[str, int] | None:
    excerpt_ids = {
        str(row.get("reply_id"))
        for row in records.reply_excerpts
        if row.get("text")
    }
    for item_id, resolved in selected.items():
        raw = getattr(resolved, "item", resolved)
        revision = (
            raw.get("revision")
            if isinstance(raw, Mapping)
            else getattr(raw, "revision", None)
        )
        packet = _latest(
            _issue_packets(records),
            lambda row: row.get("item_id") == item_id
            and row.get("item_revision") == revision,
        )
        if packet is None:
            continue
        reply = _latest(
            records.replies,
            lambda row: row.get("item_id") == item_id
            and row.get("item_revision") == revision
            and row.get("digest") == packet.get("digest"),
        )
        if (
            reply is not None
            and str(reply.get("verdict")) == "edit"
            and str(reply.get("reply_id")) in excerpt_ids
            and revision is not None
        ):
            return item_id, int(revision)
    return None


def _config_value(config: object, name: str) -> str:
    value = getattr(config, name, "")
    return value if isinstance(value, str) and value else f"<{name}>"


def _issue_plan(records: IssueRecords) -> Mapping[str, object]:
    value = getattr(records, "plan", {})
    return value if isinstance(value, Mapping) else {}


def _issue_reads(
    records: IssueRecords,
) -> tuple[Mapping[str, object], ...]:
    value = getattr(records, "reads", ())
    return value if isinstance(value, tuple) else tuple(value)


def _has_current_metrics(records: IssueRecords, epoch: int) -> bool:
    read_ids = {
        str(row.get("read_id"))
        for row in _issue_reads(records)
        if row.get("purpose") == "metrics"
        and _positive_epoch(row.get("pin_epoch")) == epoch
    }
    return any(
        str(row.get("read_id") or row.get("observation_id") or "") in read_ids
        for row in records.metrics
    )


def _issue_packets(
    records: IssueRecords,
) -> tuple[Mapping[str, object], ...]:
    value = getattr(records, "packets", ())
    return value if isinstance(value, tuple) else tuple(value)


def _issue_command(
    records: IssueRecords,
    config: object,
    route: tuple[str, ...],
    options: tuple[str, ...] = (),
    *,
    include_issue: bool = True,
) -> tuple[str, ...]:
    program_id = (
        str(getattr(records, "program_id", ""))
        or _config_value(config, "program_id")
    )
    edition_id = (
        str(getattr(records, "edition_id", ""))
        or _config_value(config, "edition_id")
    )
    issue_value = getattr(records, "issue", 0)
    issue = issue_value if isinstance(issue_value, int) and issue_value > 0 else 0
    identity = ("--program", program_id, "--edition", edition_id)
    issue_option = ("--issue", str(issue)) if include_issue else ()
    return ("vertex", "magazine", *route, *identity, *issue_option, *options)


def _unrecorded_read(
    records: IssueRecords,
    pin_epoch: int,
) -> Mapping[str, object] | None:
    recorded = {
        str(row.get("read_id"))
        for row in (*records.receipts, *records.metrics)
        if row.get("read_id")
    }
    return next(
        (
            summary
            for summary in reversed(_issue_reads(records))
            if _positive_epoch(summary.get("pin_epoch")) == pin_epoch
            and str(summary.get("read_id")) not in recorded
        ),
        None,
    )


def _record_read_command(
    records: IssueRecords,
    config: object,
    read_id: str,
) -> tuple[str, ...]:
    program_id = (
        str(getattr(records, "program_id", ""))
        or _config_value(config, "program_id")
    )
    edition_id = (
        str(getattr(records, "edition_id", ""))
        or _config_value(config, "edition_id")
    )
    return (
        "vertex", "magazine", "record",
        "--program", program_id,
        "--edition", edition_id,
        "--read", read_id,
    )


def _next_issue_action(
    *,
    records: IssueRecords,
    config: object,
    position: Mapping[str, object],
    withdrawn_epoch: int = 0,
    selected: Mapping[str, object],
    open_intents: tuple[Mapping[str, object], ...],
    old_intents: tuple[Mapping[str, object], ...],
    abandoned: bool,
    pending_attempt: Mapping[str, object] | None,
    latest_release: Mapping[str, object] | None,
    content: str,
    blockers: tuple[str, ...],
    check: Mapping[str, object] | None,
    publish: Mapping[str, object] | None,
    publish_stale: bool,
) -> LifecycleNext | None:
    if old_intents:
        return LifecycleNext(
            actor="ved",
            kind="handoff",
            handoff={
                "type": "external_input",
                "artifact": None,
                "expect": "the old save intent is abandoned or reconciled by re-pin",
            },
            why="Recover the unreconciled old-epoch save intent before continuing.",
        )
    if abandoned:
        return LifecycleNext(
            actor="agent",
            kind="command",
            argv=_issue_command(
                records, config, ("read",),
                ("--purpose", "pin", "--page-url", "<page_url>"),
            ),
            inputs={
                "page_url": (
                    "SharePoint issue page URL (external input: operator)"
                )
            },
            why="Re-pin after abandoning the save.",
        )
    pending_read = _unrecorded_read(
        records,
        _positive_epoch(position.get("pin_epoch")),
    )
    if pending_read is not None:
        read_id = str(pending_read.get("read_id", ""))
        return LifecycleNext(
            actor="agent",
            kind="command",
            argv=_record_read_command(records, config, read_id),
            why="Record the completed read summary before advancing.",
        )
    if pending_attempt is not None:
        return LifecycleNext(
            actor="ved", kind="command",
            argv=_issue_command(records, config, ("send",)),
            why="Resolve the pending send attempt before starting another send.",
        )
    if (
        open_intents
        and any(
            row.get("record_type") == "observation"
            and row.get("kind") == "draft"
            and row.get("outcome") == "failed"
            and row.get("intent_id") == open_intents[-1].get("intent_id")
            for row in records.receipts
        )
    ):
        return LifecycleNext(
            actor="ved",
            kind="handoff",
            handoff={
                "type": "external_input",
                "artifact": None,
                "expect": "a re-pin or an explicit abandon-save decision",
            },
            why="Re-pin or abandon the failed save; do not rerun its script.",
        )
    if publish_stale and publish is not None:
        return LifecycleNext(
            actor="agent",
            kind="command",
            argv=_issue_command(
                records, config, ("read",), ("--purpose", "publish"),
            ),
            why="Refresh the stale or future publish observation before send.",
        )
    if open_intents:
        intent = open_intents[-1]
        return LifecycleNext(
            actor="ved",
            kind="handoff",
            handoff={
                "type": "run_script",
                "artifact": f"scripts/save-{intent.get('intent_id')}.js",
                "expect": f"vertex-save-{intent.get('intent_id')}.json",
            },
            why="Run the issued save script, then record its result.",
        )
    if (
        position["side"] == "withdrawn"
        and content == "replied"
        and _positive_epoch(position.get("pin_epoch")) <= withdrawn_epoch
    ):
        return LifecycleNext(
            actor="agent",
            kind="handoff",
            handoff={
                "type": "external_input",
                "artifact": None,
                "expect": "a corrected pin URL or content change",
            },
            why="A withdrawn release requires a correction and a new pin epoch.",
        )
    if (
        _issue_plan(records).get("publication") == "manual"
        and position["page"] == "pinned"
    ):
        if position.get("metrics") != "measured":
            return LifecycleNext(
                actor="agent",
                kind="command",
                argv=_issue_command(
                    records, config, ("read",), ("--purpose", "metrics"),
                ),
                why="Measure the pinned manual-publication baseline issue.",
            )
        return None
    if latest_release is not None and content != "replied":
        return LifecycleNext(
            actor="agent",
            kind="command",
            argv=_issue_command(
                records, config, ("read",),
                ("--purpose", "pin", "--page-url", "<page_url>"),
            ),
            inputs={
                "page_url": (
                    "SharePoint issue page URL (external input: operator)"
                )
            },
            why=(
                "Re-pin after a released item change before reissuing owner "
                "packets."
            ),
        )
    if content == "none":
        return LifecycleNext(
            actor="agent", kind="command",
            argv=_issue_command(
                records, config, ("plan", "new"),
                ("--date", "<date>"),
            ),
            inputs={
                "date": (
                    "issue target send date "
                    "(external input: plan date from the edition calendar)"
                )
            },
            why="Create the issue plan before placing content.",
        )
    if content == "planned" or not selected:
        return LifecycleNext(
            actor="agent", kind="command",
            argv=_issue_command(
                records, config, ("plan", "place"),
                ("--item", "<item>", "--section", "<section>"),
            ),
            inputs={
                "item": "item ID selected for the issue",
                "section": "target section selected from the edition",
            },
            why="Place an item in the planned issue.",
        )
    if content in {"authoring", "packets_out"}:
        if content == "authoring":
            return LifecycleNext(
                actor="agent", kind="command",
                argv=_issue_command(records, config, ("packets",)),
                why="Issue owner packets after content is lint-clean.",
            )
        edit_item = _item_needing_edit(records, selected)
        if edit_item is not None:
            item_id, revision = edit_item
            return LifecycleNext(
                actor="agent",
                kind="command",
                argv=_issue_command(
                    records,
                    config,
                    ("item", "edit"),
                    (
                        "--item",
                        item_id,
                        "--file",
                        "<file>",
                        "--expect-revision",
                        str(revision),
                    ),
                    include_issue=False,
                ),
                inputs={
                    "file": (
                        "edited YAML file containing the item at revision "
                        f"{revision}"
                    )
                },
                why=f"Apply the owner edit request for {item_id}.",
            )
        return LifecycleNext(
            actor="agent",
            kind="handoff",
            handoff={
                "type": "reply_search",
                "artifact": None,
                "expect": "owner reply codes with source excerpts",
            },
            why="Record every owner reply before save approval.",
        )
    if position["page"] != "pinned":
        return LifecycleNext(
            actor="agent",
            kind="command",
            argv=_issue_command(
                records, config, ("read",),
                ("--purpose", "pin", "--page-url", "<page_url>"),
            ),
            inputs={
                "page_url": (
                    "SharePoint issue page URL (external input: operator)"
                )
            },
            why="Pin the issue page and start a fresh epoch.",
        )
    if position["release"] == "none":
        return LifecycleNext(
            actor="ved", kind="command",
            argv=_issue_command(
                records, config, ("approve",), ("--stage", "save"),
            ),
            why="Approve the current replies and issue the save script.",
        )
    if position["release"] == "draft_failed":
        return LifecycleNext(
            actor="ved", kind="handoff",
            handoff={
                "type": "external_input",
                "artifact": None,
                "expect": "a re-pin or explicit save abandonment",
            },
            why="Reconcile the failed save by re-pinning or abandoning it.",
        )
    if position["release"] == "draft_verified":
        qa = any(
            row.get("record_type") == "qa"
            and _positive_epoch(row.get("pin_epoch"))
            == _positive_epoch(position.get("pin_epoch"))
            for row in records.receipts
        )
        route = ("approve",) if qa else ("qa",)
        options = (
            ("--stage", "release")
            if qa
            else (
                "--result", "<result>",
                "--code", "<code>",
                "--note", "<note>",
            )
        )
        return LifecycleNext(
            actor="ved" if qa else "agent", kind="command",
            argv=_issue_command(records, config, route, options),
            inputs={} if qa else {
                "result": "pass, issues, or skipped",
                "code": "QA code associated with the result",
                "note": "short QA evidence note",
            },
            why=(
                "Approve the verified draft for release."
                if qa
                else "Record structural QA before release approval."
            ),
        )
    if position["release"] == "released":
        return LifecycleNext(
            actor="agent", kind="command",
            argv=_issue_command(
                records, config, ("read",), ("--purpose", "check"),
            ),
            why="Run the post-release pre-publish check.",
        )
    if position["release"] == "ready_to_publish":
        return LifecycleNext(
            actor="ved",
            kind="handoff",
            handoff={
                "type": "ui_action",
                "artifact": None,
                "expect": "the SharePoint page is published",
            },
            why="Publish the checked release in SharePoint.",
        )
    if position["release"] == "published":
        return LifecycleNext(
            actor="ved", kind="command",
            argv=_issue_command(records, config, ("send",)),
            why="Send the freshly published release.",
        )
    if position["release"] == "sent":
        return LifecycleNext(
            actor="agent", kind="command",
            argv=_issue_command(
                records, config, ("read",), ("--purpose", "metrics"),
            ),
            why="Record the configured engagement windows.",
        )
    return None


__all__ = [
    "EditionLifecycle",
    "Lifecycle",
    "LifecycleNext",
    "evaluate",
    "evaluate_edition",
]
