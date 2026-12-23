from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime, timezone
from hashlib import sha256
from pathlib import Path
from time import monotonic
from typing import Callable, Literal
from uuid import uuid4

import click
import typer

from src.core.journal import PROGRAMS_ROOT
from src.core.jsonl_utils import read_jsonl_records
from src.core.magazine import lifecycle
from src.core.magazine import records as lifecycle_records
from src.core.magazine.archive import load_release, verify_release
from src.core.magazine.cards import (
    VedCard,
    publish_card,
    render_card,
    run_intake_status_script_card,
    run_save_script_card,
)
from src.core.magazine.models import EditionConfig
from src.core.magazine.paths import resolve_program_root
from src.core.magazine.send_draft import (
    SendDraft,
    resolve_send_draft_path,
    send_draft_relative_path,
    verify_send_draft,
    write_send_draft,
)
from src.core.magazine.status import issue_status, next_action, status_json
from src.core.magazine.store import load_edition, load_plan, resolve_issue
from src.core.operator_identity import capture_operator_identity
from src.core.workspace_lease import (
    LeaseRenewalHeartbeat,
    acquire_lease,
    release_lease,
)
from src.core.yaml_utils import load_yaml_mapping


def status_command(
    program: str,
    edition: str,
    issue: int | None = None,
    intake: bool = False,
    json_output: bool = False,
    *,
    programs_root: Path | None = None,
) -> None:
    """Print lifecycle-derived issue or intake status without mutation."""
    if (issue is None) == (not intake):
        raise typer.BadParameter("Specify exactly one of --issue or --intake.")
    program_id = program.strip()
    edition_id = edition.strip()
    effective_programs_root = programs_root
    if effective_programs_root is None:
        configured = os.environ.get("VERTEX_PROGRAMS_ROOT")
        effective_programs_root = Path(configured) if configured else PROGRAMS_ROOT
    program_root = resolve_program_root(effective_programs_root, program_id)
    config = load_edition(program_root, edition_id)
    if intake:
        intake_derived = lifecycle.evaluate_edition(
            lifecycle_records.load_edition(program_root, edition_id),
            config,
            datetime.now(timezone.utc),
        )
        payload = {
            "position": dict(intake_derived.position),
            "blockers": list(intake_derived.blockers),
            "next": _next_payload(intake_derived.next),
            "ved_minutes": {},
        }
        if json_output:
            typer.echo(json.dumps(payload, sort_keys=True))
            return
        typer.echo(f"{config.program_id}/{edition_id} intake")
        typer.echo(json.dumps(payload["position"], sort_keys=True))
        next_payload = payload["next"]
        assert isinstance(next_payload, dict)
        typer.echo(f"Next: {_next_label(next_payload)}")
        card = _ved_action_card(
            next_payload,
            lifecycle_records.load_edition(program_root, edition_id),
            config,
        )
        if card is not None:
            typer.echo(card)
        return

    assert issue is not None
    issue_derived = issue_status(
        program_root=program_root,
        edition_id=edition_id,
        issue=issue,
    )
    if json_output:
        typer.echo(
            json.dumps(
                status_json(
                    issue_derived,
                    _ved_minutes(
                        lifecycle_records.load_issue(
                            program_root, edition_id, issue
                        ).receipts
                    ),
                ),
                sort_keys=True,
            )
        )
        return
    action = next_action(issue_derived)
    typer.echo(
        f"{issue_derived.program_id}/{issue_derived.edition_id} "
        f"issue {issue_derived.issue}"
    )
    for row in issue_derived.trail:
        item = f" [{row.item_id}]" if row.item_id is not None else ""
        typer.echo(f"{row.step}{item}: {row.state} - {row.detail}")
    typer.echo(f"Next: {action.command} - {action.reason}")
    card = _ved_action_card(
        {
            "actor": action.actor,
            "kind": action.kind,
            "argv": list(action.argv),
            "inputs": dict(action.inputs),
            "handoff": action.handoff,
            "why": action.reason,
        },
        lifecycle_records.load_issue(program_root, edition_id, issue),
        config,
    )
    if card is not None:
        typer.echo(card)


def _next_payload(action: lifecycle.LifecycleNext | None) -> dict[str, object]:
    if action is None:
        return {
            "actor": "agent",
            "kind": "command",
            "argv": [],
            "inputs": {},
            "handoff": None,
            "why": "The lifecycle has no pending action.",
        }
    return {
        "actor": action.actor,
        "kind": action.kind,
        "argv": list(action.argv),
        "inputs": dict(action.inputs),
        "handoff": dict(action.handoff) if action.handoff is not None else None,
        "why": action.why,
    }


def _next_label(action: dict[str, object]) -> str:
    argv = action.get("argv")
    command = " ".join(argv) if isinstance(argv, list) else "none"
    return f"{command} - {action['why']}"


def _ved_action_card(
    action: dict[str, object],
    records: object,
    config: EditionConfig,
) -> str | None:
    if action.get("actor") != "ved":
        return None
    handoff = action.get("handoff")
    handoff_type = (
        str(handoff.get("type"))
        if isinstance(handoff, Mapping)
        else None
    )
    page_url = _latest_page_url(records, config.sharepoint.site)
    if handoff_type == "run_script":
        assert isinstance(handoff, Mapping)
        artifact = handoff.get("artifact")
        if not isinstance(artifact, str):
            return None
        card = (
            run_intake_status_script_card(
                issued_file=artifact,
                page_url=page_url,
            )
            if "intake-status" in artifact
            else run_save_script_card(
                issued_file=artifact,
                page_url=page_url,
            )
        )
        return render_card(card)
    if handoff_type == "ui_action":
        return render_card(_publish_action_card(page_url))
    argv = action.get("argv")
    if (
        action.get("kind") == "command"
        and isinstance(argv, list)
        and "send" in argv
    ):
        releases = tuple(getattr(records, "releases", ()))
        latest_release = _latest_release(releases)
        binding = (
            latest_release.get("binding")
            if isinstance(latest_release, Mapping)
            else None
        )
        audience_id = (
            binding.get("audience_id")
            if isinstance(binding, Mapping)
            else None
        )
        distribution_list = next(
            (
                audience.distribution_list
                for audience in config.audiences
                if audience.id == audience_id
            ),
            None,
        )
        if distribution_list is not None:
            return render_card(
                _send_action_card(page_url, distribution_list)
            )
    return None


def _publish_action_card(page_url: str) -> VedCard:
    card = publish_card(page_url=page_url)
    warning = "do not save the page in the SharePoint editor"
    if warning in card.expect or any(warning in step for step in card.steps):
        return card
    return replace(card, expect=f"{card.expect} {warning}.")


def _send_action_card(page_url: str, distribution_list: str) -> VedCard:
    return VedCard(
        "Send",
        (
            f"Open {page_url}.",
            "Choose Share > Send as email.",
            f"Confirm To is {distribution_list} and confirm Cc in the send command.",
            "Send manually; do not save the page in the SharePoint editor.",
        ),
        f"The published page is sent from SharePoint to {distribution_list}.",
        "sent or failed",
        (
            ("Send as email missing", "confirm the page uses Article layout"),
            ("Wrong envelope", "cancel and type failed"),
        ),
    )


def _latest_page_url(records: object, fallback: str) -> str:
    for receipt in reversed(tuple(getattr(records, "receipts", ()))):
        if not isinstance(receipt, Mapping) or receipt.get("kind") != "publish":
            continue
        url = _row_page_url(receipt)
        if url:
            return url
    reads = getattr(records, "reads", ())
    for read in reversed(tuple(reads)):
        if isinstance(read, Mapping):
            url = _row_page_url(read)
            if url:
                return url
    return fallback


def _row_page_url(row: Mapping[str, object]) -> str | None:
    page = row.get("page")
    if isinstance(page, Mapping):
        for key in ("page_url", "url"):
            value = page.get(key)
            if isinstance(value, str) and value.strip():
                return value
        site, file_name = page.get("site"), page.get("file_name")
        if isinstance(site, str) and site and isinstance(file_name, str) and file_name:
            return f"{site.rstrip('/')}/SitePages/{file_name}"
    value = row.get("page_url")
    return value if isinstance(value, str) and value.strip() else None


def _published_page_url(
    observation: Mapping[str, object],
    records: object,
    config: EditionConfig,
) -> str:
    url = _row_page_url(observation)
    if url:
        return url
    for read in reversed(tuple(getattr(records, "reads", ()))):
        if not isinstance(read, Mapping) or read.get("read_id") != observation.get("read_id"):
            continue
        url = _row_page_url(read)
        if url:
            return url
    sharepoint = getattr(config, "sharepoint", None)
    page_config = getattr(config, "page", None)
    if sharepoint is not None and page_config is not None:
        site = getattr(sharepoint, "site", "")
        file_name = getattr(page_config, "file_name", "")
        issue = getattr(records, "issue", 0)
        if site and file_name and isinstance(issue, int) and issue > 0:
            return f"{site.rstrip('/')}/SitePages/{file_name.format(issue=issue)}"
    raise ValueError("SEND NOT READY: published page URL is missing")


def _require_article_publish(observation: Mapping[str, object]) -> None:
    if "page_layout_type" not in observation:
        raise ValueError(
            "SEND NOT READY: publish observation is missing page_layout_type; expected Article"
        )
    if observation["page_layout_type"] != "Article":
        raise ValueError(
            "SEND NOT READY: publish observation page_layout_type must be exactly Article"
        )


def _sharepoint_send_attempt(attempt: Mapping[str, object]) -> bool:
    return (
        attempt.get("kind") == "issue"
        and attempt.get("method") == "sharepoint_send_as_email"
    )


def _require_tty(is_tty: Callable[[], bool], action: str) -> None:
    if not is_tty():
        raise click.ClickException(
            f"TERMINAL REQUIRED: {action} requires an interactive terminal."
        )


def _ved_minutes(
    receipts: tuple[dict[str, object] | object, ...],
) -> dict[str, int]:
    elapsed: dict[str, int] = {}
    for row in receipts:
        seconds = row.get("elapsed_seconds") if isinstance(row, dict) else None
        if (
            not isinstance(row, dict)
            or row.get("record_type") != "ved_minutes"
            or not isinstance(row.get("step"), str)
            or isinstance(seconds, bool)
            or not isinstance(seconds, int)
        ):
            continue
        step = str(row["step"])
        elapsed[step] = elapsed.get(step, 0) + seconds
    return {
        step: round(seconds / 60)
        for step, seconds in elapsed.items()
    }


def _record_ved_time(
    program_root: Path,
    edition: str,
    issue: int,
    step: str,
    started: float,
    ended: float,
    recorded_at: datetime,
) -> None:
    lifecycle_records.append_ved_minutes(
        (
            program_root
            / "magazine"
            / "editions"
            / edition
            / "issues"
            / f"issue_{issue:03d}"
            / "receipts.jsonl"
        ),
        step=step,
        elapsed_seconds=max(0, round(ended - started)),
        recorded_at=recorded_at,
    )


def _require_exact(
    prompt: Callable[[str], str],
    question: str,
    expected: str,
) -> None:
    if str(prompt(question)).strip() != expected:
        raise ValueError(f"Confirmation did not match: {expected}.")


def _has_open_save(result: lifecycle.Lifecycle) -> bool:
    return result.position.get("release") == "save_issued" or any(
        blocker.startswith("SAVE NOT READY:")
        and "save intent is open" in blocker
        for blocker in result.blockers
    )


def _first_blocker(
    result: lifecycle.Lifecycle,
    fallback: str,
) -> str:
    return result.blockers[0] if result.blockers else fallback


def _derive_issue(
    program_root: Path,
    edition: str,
    issue: int,
    now: datetime,
) -> tuple[
    lifecycle_records.LoadedIssueRecords,
    EditionConfig,
    lifecycle.Lifecycle,
]:
    config = load_edition(program_root, edition)
    loaded = lifecycle_records.load_issue(program_root, edition, issue)
    items: tuple[object, ...] = ()
    plan_path = (
        program_root
        / "magazine"
        / "editions"
        / edition
        / "issues"
        / f"issue_{issue:03d}"
        / "plan.yaml"
    )
    if plan_path.is_file():
        plan = load_plan(program_root, edition, issue)
        items = resolve_issue(program_root, config, plan).items
    return loaded, config, lifecycle.evaluate(loaded, items, config, now)


def _positive_int(value: object) -> int:
    return (
        value
        if isinstance(value, int) and not isinstance(value, bool) and value > 0
        else 0
    )


def _open_intent(
    receipts: tuple[dict[str, object] | object, ...],
) -> dict[str, object] | None:
    states: dict[str, dict[str, object]] = {}
    for raw in receipts:
        if not isinstance(raw, dict):
            continue
        if raw.get("record_type") == "intent":
            intent_id = raw.get("intent_id")
            if isinstance(intent_id, str):
                states[intent_id] = raw
    opened = [
        row
        for row in states.values()
        if row.get("outcome") == "open"
    ]
    return opened[-1] if opened else None


def _pending_send(
    receipts: tuple[dict[str, object] | object, ...],
) -> dict[str, object] | None:
    attempts: dict[str, dict[str, object]] = {}
    for raw in receipts:
        if not isinstance(raw, dict):
            continue
        if raw.get("record_type") == "send_attempt":
            attempt_id = raw.get("attempt_id")
            if isinstance(attempt_id, str):
                attempts[attempt_id] = raw
    pending = [
        row for row in attempts.values() if row.get("status") == "pending"
    ]
    return pending[-1] if pending else None


def _latest_release(
    releases: tuple[dict[str, object] | object, ...],
) -> dict[str, object] | None:
    rows = [row for row in releases if isinstance(row, dict)]
    return max(rows, key=lambda row: _positive_int(row.get("arev")), default=None)


def _latest_publish(
    receipts: tuple[dict[str, object] | object, ...],
    pin_epoch: int,
) -> dict[str, object] | None:
    rows = [
        raw
        for raw in receipts
        if isinstance(raw, dict)
        and raw.get("record_type") == "observation"
        and raw.get("kind") == "publish"
        and raw.get("pin_epoch") == pin_epoch
    ]
    return max(
        enumerate(rows),
        key=lambda item: (
            _timestamp(item[1].get("observed_at")) or datetime.min.replace(tzinfo=UTC),
            item[0],
        ),
        default=(0, None),
    )[1]


def _matching_publish(
    observation: Mapping[str, object] | None,
) -> Mapping[str, object]:
    if observation is None or observation.get("result") != "match":
        raise ValueError("SEND NOT READY: matching publish read is required")
    return observation


def _require_release_publish(
    state: lifecycle_records.ReleaseState, publish: Mapping[str, object],
) -> None:
    if not lifecycle_records.receipt_matches_release(publish, state):
        raise ValueError("SEND NOT READY: publish observation does not match the active release")


def _latest_attempt_publish(
    attempt: Mapping[str, object],
    records: lifecycle_records.LoadedIssueRecords,
) -> Mapping[str, object] | None:
    observation_id = attempt.get("observation_id")
    revision = attempt.get("arev")
    state = lifecycle_records.active_release(
        records, revision=revision if isinstance(revision, int) else None, allow_withdrawn=True,
    )
    epoch = state.pin_epoch or 0
    if not epoch and state.release is not None:
        binding = state.release.get("binding")
        if isinstance(binding, Mapping):
            epoch = _positive_int(binding.get("pin_epoch"))
    exact = next(
        (
            row for row in reversed(records.receipts)
            if isinstance(row, Mapping)
            and row.get("kind") == "publish"
            and row.get("read_id") == observation_id
            and (not epoch or row.get("pin_epoch") == epoch)
        ),
        None,
    )
    if not epoch and exact is not None:
        epoch = _positive_int(exact.get("pin_epoch"))
    if not epoch:
        return None
    scoped = tuple(
        row for row in records.receipts
        if isinstance(row, Mapping) and (
            not isinstance(revision, int)
            or not isinstance(row.get("release_revision"), int)
            or row.get("release_revision") == revision
        )
    )
    return _latest_publish(scoped, epoch)


def _attempt_publish(
    attempt: Mapping[str, object],
    records: lifecycle_records.LoadedIssueRecords,
) -> Mapping[str, object]:
    publish = _matching_publish(_latest_attempt_publish(attempt, records))
    if publish.get("read_id") != attempt.get("observation_id"):
        raise ValueError("INPUTS CHANGED: publish check changed during send")
    revision = attempt.get("arev")
    state = lifecycle_records.active_release(
        records, revision=revision if isinstance(revision, int) else None, allow_withdrawn=True,
    )
    if state.release is not None:
        _require_release_publish(state, publish)
    _require_article_publish(publish)
    return publish


def _timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(timezone.utc) if parsed.tzinfo is not None else None


def _wire_time(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _require_publish_age(observation: Mapping[str, object], when: datetime) -> None:
    observed = _timestamp(observation.get("observed_at"))
    if observed is None or not 0 <= (when - observed).total_seconds() <= 7200:
        raise ValueError(
            "SEND NOT READY: matching publish must be 0 to 120 minutes old; "
            "record a fresh publish check of the published page, then run send again"
        )


def _send_time(
    attempt: Mapping[str, object],
    observation: Mapping[str, object],
    prompt: Callable[[str], str],
    recorded: datetime,
    current: Callable[[], datetime] | None = None,
    *,
    force: bool = False,
) -> datetime:
    observed = _timestamp(observation.get("observed_at"))
    if observed is None and not force:
        raise ValueError(
            "SEND NOT READY: matching publish must be 0 to 120 minutes old; "
            "record a fresh publish check of the published page, then run send again"
        )
    if observed is not None and recorded < observed and not force:
        _require_publish_age(observation, recorded)
    if not force and observed is not None and (recorded - observed).total_seconds() <= 7200:
        return recorded
    started = _timestamp(attempt.get("started_at"))
    if started is None and not force:
        raise ValueError("SEND NOT READY: actual send time cannot be verified without the attempt start")
    actual = _timestamp(prompt("Actual send time (ISO-8601 with UTC offset)"))
    if started is None:
        raise ValueError("SEND NOT READY: actual send time cannot be verified without the attempt start")
    if actual is None or actual < started or actual > (current() if current is not None else recorded):
        raise ValueError("SEND NOT READY: actual send time must be between the attempt start and now")
    if observed is None:
        raise ValueError("SEND NOT READY: matching publish must be 0 to 120 minutes old")
    if not 0 <= (actual - observed).total_seconds() <= 7200:
        raise ValueError("SEND NOT READY: actual send time must be within 120 minutes of publish")
    return actual


def _validate_send_time(
    attempt: Mapping[str, object],
    observation: Mapping[str, object],
    sent_at: datetime,
    recorded: datetime,
    explicit: bool,
) -> None:
    observed = _timestamp(observation.get("observed_at"))
    if observed is None or not 0 <= (sent_at - observed).total_seconds() <= 7200:
        raise ValueError("SEND NOT READY: actual send time must be within 120 minutes of publish")
    if explicit:
        started = _timestamp(attempt.get("started_at"))
        if started is None or not started <= sent_at <= recorded:
            raise ValueError("SEND NOT READY: actual send time must be between the attempt start and now")


def _publish_unchanged(
    before: Mapping[str, object] | None,
    after: Mapping[str, object],
) -> None:
    if before != after:
        raise ValueError("INPUTS CHANGED: publish observation changed while waiting; rerun send")


def _withdrawal_for_attempt(
    attempt: Mapping[str, object],
    records: lifecycle_records.LoadedIssueRecords,
) -> datetime | None:
    latest = _latest_release(records.releases)
    if (
        latest is None
        or latest.get("state") != "withdrawn"
        or latest.get("arev") != attempt.get("arev")
    ):
        return None
    tombstone = latest.get("tombstone")
    raw = tombstone.get("withdrawn_at") if isinstance(tombstone, Mapping) else latest.get("withdrawn_at")
    withdrawn = _timestamp(raw)
    if withdrawn is None:
        raise ValueError("SEND NOT READY: release withdrawal time is missing or invalid")
    return withdrawn


def _validate_withdrawal(sent_at: datetime, withdrawal: datetime | None) -> None:
    if withdrawal is not None and sent_at >= withdrawal:
        raise ValueError("SEND NOT READY: actual send time must be before release withdrawal")


def _operator(action: str) -> dict[str, object]:
    identity = capture_operator_identity(
        f"magazine-{action}",
        require_os_principal=True,
    )
    return {
        "asserted_by": identity.actor,
        "principal": identity.principal,
        "machine": identity.machine,
        "session": identity.session,
    }


def approve_command(
    program: str,
    edition: str,
    issue: int,
    stage: Literal["save", "release"] | None = None,
    abandon_save: bool = False,
    reason: str | None = None,
    *,
    programs_root: Path = PROGRAMS_ROOT,
    is_tty: Callable[[], bool] = lambda: False,
    prompt: Callable[[str], str] = typer.prompt,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    clock: Callable[[], float] = monotonic,
) -> object:
    """Handle the Ved-only save or release approval route."""
    started = clock()
    program_root = resolve_program_root(programs_root, program)
    _require_tty(is_tty, "approve")
    if abandon_save:
        if stage is not None:
            raise typer.BadParameter(
                "--abandon-save cannot be combined with --stage."
            )
        if reason is None or not reason.strip():
            raise ValueError("ABANDON SAVE: reason is required")
        issue_root = (
            program_root
            / "magazine"
            / "editions"
            / edition
            / "issues"
            / f"issue_{issue:03d}"
        )
        loaded, config, derived = _derive_issue(
            program_root, edition, issue, now()
        )
        if not _has_open_save(derived):
            raise ValueError("NO OPEN SAVE")
        intent = _open_intent(loaded.receipts)
        if intent is None:
            raise ValueError("NO OPEN SAVE")
        _require_exact(
            prompt,
            f"Abandon the open save for issue {issue}? Type yes",
            "yes",
        )
        lease = acquire_lease(
            program, f"magazine-abandon-save-{uuid4()}",
            programs_root=programs_root,
        )
        try:
            current = lifecycle_records.load_issue(program_root, edition, issue)
            current_intent = _open_intent(current.receipts)
            if (
                current_intent is None
                or current_intent.get("intent_id") != intent.get("intent_id")
            ):
                raise ValueError(
                    "INPUTS CHANGED: rerun approve --abandon-save"
                )
            closure = lifecycle_records.close_save_intent(
                issue_root / "receipts.jsonl",
                str(current_intent["intent_id"]),
                outcome="abandoned",
                reason=reason,
                closed_at=now(),
            )
            script = issue_root / "scripts" / (
                f"save-{current_intent['intent_id']}.js"
            )
            if script.is_file():
                script.unlink()
            closure_result = dict(closure)
            _record_ved_time(
                program_root,
                edition,
                issue,
                "approve-abandon-save",
                started,
                clock(),
                now(),
            )
            return closure_result
        finally:
            release_lease(
                lease,
                programs_root=programs_root,
                require_unchanged=True,
            )

    from src.core.magazine.approval import approve_release, approve_save

    if stage == "save":
        loaded, config, derived = _derive_issue(
            program_root, edition, issue, now()
        )
        if loaded.plan and loaded.plan.get("publication") == "manual":
            raise ValueError("This is a manual publication; metrics only are supported. Save and release approval are unavailable.")
        if (
            loaded.plan
            and (
                derived.position.get("content") != "replied"
                or derived.position.get("page") != "pinned"
                or derived.position.get("release") != "none"
                or _has_open_save(derived)
            )
        ):
            raise ValueError(
                "SAVE NOT READY: "
                + _first_blocker(derived, "content, page, and replies are not ready")
            )
        approval_result = approve_save(
            program_root,
            program_id=program,
            edition_id=edition,
            issue=issue,
            is_tty=is_tty,
            prompt=prompt,
        )
        _record_ved_time(
            program_root,
            edition,
            issue,
            "approve-save",
            started,
            clock(),
            now(),
        )
        return approval_result
    if stage == "release":
        loaded, config, derived = _derive_issue(
            program_root, edition, issue, now()
        )
        if loaded.plan and loaded.plan.get("publication") == "manual":
            raise ValueError("This is a manual publication; metrics only are supported. Save and release approval are unavailable.")
        if derived.position.get("release") != "draft_verified":
            raise ValueError(
                "RELEASE NOT READY: "
                + _first_blocker(derived, "a verified draft is required")
            )
        approval_result = approve_release(
            program_root,
            program_id=program,
            edition_id=edition,
            issue=issue,
            is_tty=is_tty,
            prompt=prompt,
        )
        _record_ved_time(
            program_root,
            edition,
            issue,
            "approve-release",
            started,
            clock(),
            now(),
        )
        return approval_result
    raise typer.BadParameter("Specify --stage save or --stage release.")


def send_command(
    program: str,
    edition: str,
    issue: int,
    *,
    programs_root: Path = PROGRAMS_ROOT,
    is_tty: Callable[[], bool] = lambda: False,
    prompt: Callable[[str], str] = typer.prompt,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    clock: Callable[[], float] = monotonic,
) -> dict[str, object]:
    """Handle the Ved-only send route and pending-attempt resolution."""
    current_publish: Mapping[str, object] | None
    started = clock()
    _require_tty(is_tty, "send")
    program_root = resolve_program_root(programs_root, program)
    receipts_path = (
        program_root
        / "magazine"
        / "editions"
        / edition
        / "issues"
        / f"issue_{issue:03d}"
        / "receipts.jsonl"
    )
    loaded, config, derived = _derive_issue(
        program_root, edition, issue, now()
    )
    pending = _pending_send(loaded.receipts)
    if pending is not None:
        baseline = (
            _latest_attempt_publish(pending, loaded)
            if _sharepoint_send_attempt(pending) else None
        )
        outcome = str(
            prompt("Resolve interrupted send: sent or failed")
        ).strip()
        if outcome not in {"sent", "failed"}:
            raise ValueError(
                "SEND NOT READY: outcome must be sent or failed"
            )
        outcome_time = now()
        sent_at = outcome_time if outcome == "sent" else None
        explicit = False
        if outcome == "sent" and _sharepoint_send_attempt(pending):
            current = lifecycle_records.load_issue(program_root, edition, issue)
            publish = _attempt_publish(pending, current)
            _publish_unchanged(baseline, publish)
            observed = _timestamp(publish.get("observed_at"))
            if observed is not None:
                explicit = (outcome_time - observed).total_seconds() > 7200
            sent_at = _send_time(pending, publish, prompt, outcome_time, now)
        withdrawal_seen = None
        while True:
            lease = acquire_lease(
                program, f"magazine-send-resolve-{uuid4()}",
                programs_root=programs_root,
            )
            released = False
            try:
                current = lifecycle_records.load_issue(program_root, edition, issue)
                current_pending = _pending_send(current.receipts)
                if (
                    current_pending is None
                    or current_pending.get("attempt_id") != pending.get("attempt_id")
                    or (outcome == "sent" and current_pending != pending)
                ):
                    raise ValueError(
                        "INPUTS CHANGED: rerun send to resolve the attempt"
                    )
                recorded = now()
                if outcome == "sent":
                    withdrawal = _withdrawal_for_attempt(current_pending, current)
                    if withdrawal_seen is not None and withdrawal != withdrawal_seen:
                        raise ValueError("INPUTS CHANGED: release withdrawal changed while waiting; rerun send")
                    if withdrawal is not None and not explicit:
                        publish = _latest_attempt_publish(current_pending, current) or {}
                        release_lease(lease, programs_root=programs_root, require_unchanged=True)
                        released = True
                        withdrawal_seen = withdrawal
                        sent_at = _send_time(current_pending, publish, prompt, now(), now, force=True)
                        explicit = True
                        continue
                    assert sent_at is not None
                    _validate_withdrawal(sent_at, withdrawal)
                if outcome == "sent" and _sharepoint_send_attempt(current_pending):
                    publish = _attempt_publish(current_pending, current)
                    _publish_unchanged(baseline, publish)
                    _verify_send_attempt_inputs(
                        current_pending, current, load_edition(program_root, edition)
                    )
                    assert sent_at is not None
                    _validate_send_time(current_pending, publish, sent_at, recorded, explicit)
                elif outcome == "sent":
                    current_draft = _recorded_send_draft(
                        current_pending, issue_root=receipts_path.parent,
                    )
                    if current_draft is None:
                        raise ValueError(
                            "SEND NOT READY: pending send has no bound verified "
                            "draft; record failed if no send occurred, then rerun send"
                        )
                    _verify_send_draft_inputs(
                        current_draft, current, load_edition(program_root, edition),
                    )
                if outcome == "sent":
                    _prepare_sent_intake_status(
                        program_root,
                        edition,
                        issue,
                        current.plan,
                    )
                lifecycle_records.resolve_send_attempt(
                    receipts_path,
                    str(current_pending["attempt_id"]),
                    status=outcome,
                    resolved_at=recorded,
                    sent_at=sent_at,
                )
                result = {**dict(current_pending), "status": outcome}
                result["resolved_at"] = _wire_time(recorded)
                if sent_at is not None:
                    result["sent_at"] = _wire_time(sent_at)
                _record_ved_time(
                    program_root,
                    edition,
                    issue,
                    "send-resolve",
                    started,
                    clock(),
                    now(),
                )
                return result
            finally:
                if not released:
                    release_lease(lease, programs_root=programs_root, require_unchanged=True)

    state = lifecycle_records.active_release(loaded)
    latest = state.release
    if latest is None or latest.get("state") == "withdrawn":
        raise ValueError("SEND NOT READY: no active release")
    binding = latest.get("binding")
    if not isinstance(binding, dict):
        raise ValueError("SEND NOT READY: release binding is missing")
    pin_epoch = _positive_int(binding.get("pin_epoch"))
    if pin_epoch < 1:
        raise ValueError("SEND NOT READY: release binding pin_epoch is invalid")
    if state.refusal is not None and not (
        state.refusal == "release binding is incomplete" and state.draft_observation_id is None
    ):
        raise ValueError(f"SEND NOT READY: {state.refusal}")
    latest_publish = _latest_publish(loaded.receipts, pin_epoch)
    if latest_publish is None and state.draft_observation_id is not None and any(
        row.get("kind") == "publish" for row in loaded.receipts
    ):
        raise ValueError("SEND NOT READY: publish observation does not match active release pin epoch")
    publish = _matching_publish(latest_publish)
    _require_release_publish(state, publish)
    _require_article_publish(publish)
    _require_publish_age(publish, now())
    if (
        derived.position.get("release") != "published"
        or any(
            blocker.startswith("SEND NOT READY:")
            for blocker in derived.blockers
        )
    ):
        raise ValueError(
            "SEND NOT READY: "
            + _first_blocker(derived, "release is not published")
        )
    audience_id = binding.get("audience_id")
    audience = next(
        (row for row in config.audiences if row.id == audience_id),
        None,
    )
    if audience is None:
        raise ValueError("SEND NOT READY: release audience is not configured")
    arev = _positive_int(latest.get("arev"))
    revision = load_release(
        program_root,
        edition,
        issue,
        arev,
    )
    if revision is None or not verify_release(revision):
        raise ValueError(
            "SEND NOT READY: archive revision is missing or corrupt"
        )
    lease = acquire_lease(
        program, f"magazine-send-pending-{uuid4()}",
        programs_root=programs_root,
    )
    try:
        current_records = lifecycle_records.load_issue(
            program_root, edition, issue
        )
        if _pending_send(current_records.receipts) is not None:
            raise ValueError(
                "SEND NOT READY: resolve the pending send attempt "
                "before starting another send"
            )
        current_latest = _latest_release(current_records.releases)
        current_publish = _latest_publish(
            current_records.receipts, pin_epoch
        )
        if current_latest is not None and current_latest.get("state") == "withdrawn":
            raise ValueError("SEND NOT READY: release was withdrawn; no new send attempt")
        if (
            current_latest != latest
            or current_publish is None
        ):
            raise ValueError("INPUTS CHANGED: rerun send")
        _matching_publish(current_publish)
        _require_release_publish(lifecycle_records.active_release(current_records), current_publish)
        if current_publish.get("read_id") != publish.get("read_id"):
            raise ValueError("INPUTS CHANGED: rerun send")
        _require_article_publish(current_publish)
        _require_publish_age(current_publish, now())
        current_revision = load_release(
            program_root,
            edition,
            issue,
            _positive_int(current_latest.get("arev")),
        )
        if current_revision is None or not verify_release(current_revision):
            raise ValueError(
                "SEND NOT READY: archive revision is missing or corrupt"
            )
        page_url = _published_page_url(current_publish, current_records, config)
    finally:
        release_lease(lease, programs_root=programs_root, require_unchanged=True)
    typer.echo(render_card(_send_action_card(page_url, audience.distribution_list)))
    _require_exact(prompt, f"Type issue number {issue} to send", str(issue))
    _require_exact(
        prompt,
        f"Page access matches audience {audience.id} "
        f"({audience.description})? Type yes",
        "yes",
    )
    cc = str(prompt("Cc recipients (type none if empty)")).strip()
    if cc == "none":
        cc = ""
    _require_exact(
        prompt,
        f"To is exactly {audience.distribution_list}, Cc is "
        f"{cc or 'empty'} and Bcc is empty? Type yes",
        "yes",
    )
    lease = acquire_lease(
        program, f"magazine-send-pending-{uuid4()}",
        programs_root=programs_root,
    )
    lease_heartbeat: LeaseRenewalHeartbeat | None = None
    try:
        lease_heartbeat = LeaseRenewalHeartbeat(lease, programs_root=programs_root)
        lease_heartbeat.start()
        lease_heartbeat.renew_now()
        current_records = lifecycle_records.load_issue(
            program_root, edition, issue
        )
        if _pending_send(current_records.receipts) is not None:
            raise ValueError(
                "SEND NOT READY: resolve the pending send attempt "
                "before starting another send"
            )
        current_latest = _latest_release(current_records.releases)
        current_publish = _latest_publish(
            current_records.receipts, pin_epoch
        )
        if current_latest is not None and current_latest.get("state") == "withdrawn":
            raise ValueError("SEND NOT READY: release was withdrawn; no new send attempt")
        if (
            current_latest != latest
            or current_publish is None
        ):
            raise ValueError("INPUTS CHANGED: rerun send")
        _matching_publish(current_publish)
        if current_publish.get("read_id") != publish.get("read_id"):
            raise ValueError("INPUTS CHANGED: rerun send")
        _publish_unchanged(publish, current_publish)
        _require_article_publish(current_publish)
        _require_publish_age(current_publish, now())
        current_audience = next(
            (
                row
                for row in load_edition(program_root, edition).audiences
                if row.id == audience_id
            ),
            None,
        )
        if (
            current_audience is None
            or current_audience.distribution_list
            != audience.distribution_list
        ):
            raise ValueError(
                "INPUTS CHANGED: release audience changed during send"
            )
        current_revision = load_release(
            program_root,
            edition,
            issue,
            _positive_int(current_latest.get("arev")),
        )
        if current_revision is None or not verify_release(current_revision):
            raise ValueError(
                "SEND NOT READY: archive revision is missing or corrupt"
            )
        attempt = {
            "schema_version": "3.0",
            "record_type": "send_attempt",
            "attempt_id": "send-" + sha256(
                f"{uuid4().hex}:{edition}:{issue}:{latest['arev']}".encode()
            ).hexdigest()[:16],
            "kind": "issue",
            "arev": _positive_int(latest.get("arev")),
            "observation_id": str(publish["read_id"]),
            "distribution": audience.distribution_list,
            "method": "sharepoint_send_as_email",
            "cc": cc,
            "status": "pending",
            "started_at": _wire_time(now()),
            "resolved_at": None,
        }
        _verify_send_attempt_inputs(
            attempt, current_records, load_edition(program_root, edition)
        )
        lifecycle_records.append_send_attempt(receipts_path, attempt)
    finally:
        try:
            if lease_heartbeat is not None:
                lease_heartbeat.stop()
        finally:
            release_lease(
                lease_heartbeat.handle
                if lease_heartbeat is not None
                else lease,
                programs_root=programs_root,
                require_unchanged=True,
            )
    outcome = str(prompt("Send outcome: sent or failed")).strip()
    if outcome not in {"sent", "failed"}:
        raise ValueError("SEND NOT READY: outcome must be sent or failed")
    outcome_time = now()
    sent_at = outcome_time if outcome == "sent" else None
    explicit = False
    if outcome == "sent":
        current = lifecycle_records.load_issue(program_root, edition, issue)
        current_publish = _attempt_publish(attempt, current)
        _publish_unchanged(publish, current_publish)
        observed = _timestamp(current_publish.get("observed_at"))
        if observed is not None:
            explicit = (outcome_time - observed).total_seconds() > 7200
        sent_at = _send_time(attempt, current_publish, prompt, outcome_time, now)
    withdrawal_seen = None
    while True:
        lease = acquire_lease(
            program, f"magazine-send-outcome-{uuid4()}",
            programs_root=programs_root,
        )
        released = False
        try:
            current = lifecycle_records.load_issue(program_root, edition, issue)
            current_pending = _pending_send(current.receipts)
            if (
                current_pending is None
                or current_pending.get("attempt_id") != attempt["attempt_id"]
            ):
                raise ValueError("INPUTS CHANGED: rerun send")
            recorded = now()
            if outcome == "sent":
                withdrawal = _withdrawal_for_attempt(attempt, current)
                if withdrawal_seen is not None and withdrawal != withdrawal_seen:
                    raise ValueError("INPUTS CHANGED: release withdrawal changed while waiting; rerun send")
                if withdrawal is not None and not explicit:
                    current_publish = _latest_attempt_publish(attempt, current) or {}
                    release_lease(lease, programs_root=programs_root, require_unchanged=True)
                    released = True
                    withdrawal_seen = withdrawal
                    sent_at = _send_time(attempt, current_publish, prompt, now(), now, force=True)
                    explicit = True
                    continue
                current_publish = _attempt_publish(attempt, current)
                _publish_unchanged(publish, current_publish)
                _verify_send_attempt_inputs(
                    attempt, current, load_edition(program_root, edition)
                )
                assert sent_at is not None
                _validate_send_time(attempt, current_publish, sent_at, recorded, explicit)
                _validate_withdrawal(sent_at, withdrawal)
                _prepare_sent_intake_status(
                    program_root,
                    edition,
                    issue,
                    current.plan,
                )
            lifecycle_records.resolve_send_attempt(
                receipts_path,
                str(attempt["attempt_id"]),
                status=outcome,
                resolved_at=recorded,
                sent_at=sent_at,
            )
            result = {
                **attempt,
                "status": outcome,
                "resolved_at": _wire_time(recorded),
            }
            if sent_at is not None:
                result["sent_at"] = _wire_time(sent_at)
            _record_ved_time(
                program_root,
                edition,
                issue,
                "send",
                started,
                clock(),
                now(),
            )
            return result
        finally:
            if not released:
                release_lease(lease, programs_root=programs_root, require_unchanged=True)


def _recorded_send_draft(
    record: Mapping[str, object],
    *,
    issue_root: Path,
) -> SendDraft | None:
    path = record.get("draft_path")
    digest = record.get("draft_sha256")
    recipient = record.get("distribution")
    if not isinstance(path, str) or not isinstance(digest, str):
        return None
    if not isinstance(recipient, str):
        raise ValueError("SEND NOT READY: pending draft recipient is invalid")
    issue_number = int(
        issue_root.name.removeprefix("issue_")
    ) if issue_root.name.startswith("issue_") else 0
    return SendDraft(
        path=resolve_send_draft_path(
            issue_root,
            path,
            issue=issue_number,
        ),
        recipient=recipient,
        digest=digest,
    )


def _verify_send_draft_inputs(
    draft: SendDraft,
    records: lifecycle_records.LoadedIssueRecords,
    config: EditionConfig,
) -> None:
    verify_send_draft(draft)
    _verify_send_release_audience(
        records,
        config,
        distribution=draft.recipient,
    )


def _verify_send_attempt_inputs(
    attempt: Mapping[str, object],
    records: lifecycle_records.LoadedIssueRecords,
    config: EditionConfig,
) -> None:
    revision = attempt.get("arev")
    state = lifecycle_records.active_release(
        records, revision=revision if isinstance(revision, int) else None, allow_withdrawn=True,
    )
    latest = state.release
    if latest is None:
        if isinstance(revision, int) and records.releases:
            raise ValueError("INPUTS CHANGED: release revision changed during send")
        return
    binding = latest.get("binding")
    if isinstance(binding, Mapping):
        observation_id = attempt.get("observation_id")
        publish = _latest_attempt_publish(attempt, records)
        if (
            isinstance(observation_id, str)
            and publish is not None
            and publish.get("read_id") != observation_id
        ):
            raise ValueError("INPUTS CHANGED: publish check changed during send")
        if _sharepoint_send_attempt(attempt) and publish is not None:
            _matching_publish(publish)
            _require_release_publish(state, publish)
            _require_article_publish(publish)
    distribution = attempt.get("distribution")
    if not isinstance(distribution, str):
        raise ValueError("SEND NOT READY: pending draft recipient is invalid")
    _verify_send_release_audience(
        records,
        config,
        distribution=distribution,
        revision=revision if isinstance(revision, int) else None,
    )


def _verify_send_release_audience(
    records: lifecycle_records.LoadedIssueRecords,
    config: EditionConfig,
    *,
    distribution: str,
    revision: int | None = None,
) -> None:
    state = lifecycle_records.active_release(records, revision=revision, allow_withdrawn=True)
    latest = state.release
    if latest is None:
        return
    binding = latest.get("binding") if isinstance(latest, Mapping) else None
    audience_id = (
        binding.get("audience_id")
        if isinstance(binding, Mapping)
        else None
    )
    audience = next(
        (row for row in config.audiences if row.id == audience_id),
        None,
    )
    if audience is None or audience.distribution_list != distribution:
        raise ValueError("INPUTS CHANGED: release audience changed during send")


def _prepare_sent_intake_status(
    program_root: Path,
    edition: str,
    issue: int,
    plan: Mapping[str, object],
) -> Path | None:
    if plan.get("intake") != "list":
        return None
    from src.commands.magazine_intake import write_intake_status_script

    edition_path = (
        program_root
        / "magazine"
        / "editions"
        / edition
        / "edition.yaml"
    )
    config_raw = load_yaml_mapping(edition_path).get("intake")
    if not isinstance(config_raw, Mapping) or config_raw.get("enabled") is not True:
        return None
    list_id = config_raw.get("list_id")
    if not isinstance(list_id, str) or not list_id.strip():
        raise ValueError("Intake list_id is missing.")
    intake_root = program_root / "magazine" / "intake" / list_id.strip()
    index = load_yaml_mapping(intake_root / "index.json", required=False)
    if not index:
        index = json.loads(
            (intake_root / "index.json").read_text(encoding="utf-8")
        )
    signed_in = index.get("signed_in")
    if not isinstance(signed_in, Mapping):
        raise ValueError("Intake signed-in identity is missing.")
    login = signed_in.get("login")
    if not isinstance(login, str) or not login.strip():
        raise ValueError("Intake signed-in login is missing.")
    slots = plan.get("slots")
    if not isinstance(slots, Mapping):
        raise ValueError("Issue plan slots are invalid.")  # noqa: TRY004
    bound_ids = sorted({
        str(item_id).removeprefix("itm-intake-")
        for item_ids in slots.values()
        if isinstance(item_ids, (list, tuple))
        for item_id in item_ids
        if isinstance(item_id, str) and item_id.startswith("itm-intake-")
    })
    index_rows = index.get("rows")
    if not isinstance(index_rows, list):
        raise ValueError("Intake index rows are invalid.")  # noqa: TRY004
    indexed = {
        str(row["id"]): row
        for row in index_rows
        if isinstance(row, Mapping) and row.get("id") is not None
    }
    accepted_rows: list[dict[str, object]] = []
    for item_id in bound_ids:
        item_root = intake_root / item_id
        decision_path = item_root / "decision.yaml"
        if not decision_path.is_file():
            raise ValueError(f"Intake item {item_id} has no decision.")
        decision = load_yaml_mapping(decision_path)
        fingerprint = decision.get("decided_fingerprint")
        if (
            decision.get("decision") != "Accepted"
            or not isinstance(fingerprint, str)
        ):
            raise ValueError(f"Intake item {item_id} is not currently accepted.")
        revisions = [
            load_yaml_mapping(path)
            for path in item_root.glob("*.yaml")
            if path.name != "decision.yaml"
        ]
        latest = max(
            revisions,
            key=lambda row: (
                str(row.get("imported_at", "")),
                str(row.get("read_id", "")),
            ),
            default=None,
        )
        index_row = indexed.get(item_id)
        if (
            latest is None
            or latest.get("content_sha256") != fingerprint
            or not isinstance(index_row, Mapping)
            or index_row.get("content_sha256") != fingerprint
        ):
            raise ValueError(
                f"Intake item {item_id} has a stale or changed decision."
            )
        accepted_rows.append({
            "id": item_id,
            "etag": index_row.get("etag"),
            "decision": "Published",
            "status_note": decision.get("note", ""),
            "issue": str(issue),
        })
    if not accepted_rows:
        return None
    receipts_path = intake_root / "receipts.jsonl"
    receipts = read_jsonl_records(receipts_path, repair_corruption=False)
    published_intents = {
        str(row["intent_id"]): row
        for row in receipts
        if (
            row.get("record_type") == "intent"
            and row.get("operation") == "intake_status"
            and row.get("intent_id")
            and isinstance(row.get("rows"), list)
            and row["rows"]
            and all(
                isinstance(item, Mapping)
                and item.get("decision") == "Published"
                and str(item.get("issue", "")) == str(issue)
                for item in row["rows"]
            )
        )
    }
    closed_ids: set[str] = set()
    resolved_intents: set[str] = set()
    resolved_positions: list[int] = []
    for position, row in enumerate(receipts):
        intent_id = row.get("intent_id")
        if (
            row.get("record_type") != "intake_status_result"
            or not isinstance(intent_id, str)
            or intent_id not in published_intents
        ):
            continue
        resolved_intents.add(intent_id)
        resolved_positions.append(position)
        closed = row.get("closed_ids")
        if isinstance(closed, list):
            closed_ids.update(str(item_id) for item_id in closed)
    outstanding_rows = [
        row for row in accepted_rows if str(row["id"]) not in closed_ids
    ]
    if not outstanding_rows:
        return None
    if resolved_positions:
        index_read_position = next(
            (
                position
                for position, row in enumerate(receipts)
                if (
                    row.get("record_type") == "intake_read"
                    and row.get("purpose") == "intake-index"
                    and row.get("read_id") == index.get("read_id")
                )
            ),
            -1,
        )
        if index_read_position <= max(resolved_positions):
            raise ValueError(
                "A fresh intake index is required after a partial status result."
            )
    now = datetime.now(UTC)
    for intent_id, intent in reversed(tuple(published_intents.items())):
        if (
            intent_id in resolved_intents
            or intent.get("outcome") != "open"
            or intent.get("rows") != outstanding_rows
        ):
            continue
        expires_at = _timestamp(intent.get("expires_at"))
        if expires_at is None or expires_at <= now:
            continue
        script = intake_root / "scripts" / f"intake-status-{intent_id}.js"
        if not script.is_file():
            raise ValueError("Issued intake status script is missing.")
        return script
    identity = capture_operator_identity(
        "magazine-send-intake-status",
        require_os_principal=True,
    )
    return write_intake_status_script(
        intake_root,
        config=config_raw,
        rows=tuple(outstanding_rows),
        intent_id=uuid4().hex,
        login=login,
        os_principal=str(identity.principal),
    )


def withdraw_command(
    program: str,
    edition: str,
    issue: int,
    arev: int,
    reason: str,
    *,
    programs_root: Path = PROGRAMS_ROOT,
    is_tty: Callable[[], bool] = lambda: False,
    prompt: Callable[[str], str] = typer.prompt,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    clock: Callable[[], float] = monotonic,
) -> dict[str, object]:
    """Handle the Ved-only release withdrawal route."""
    started = clock()
    _require_tty(is_tty, "withdraw")
    if str(prompt(f"Type issue number {issue} to withdraw")).strip() != str(issue):
        raise ValueError("Typed issue number did not match --issue.")
    program_root = resolve_program_root(programs_root, program)
    loaded, config, derived = _derive_issue(
        program_root, edition, issue, now()
    )
    if (
        derived.position.get("release")
        not in {"released", "ready_to_publish", "published", "sent", "measured"}
        or derived.position.get("side") == "withdrawn"
    ):
        raise ValueError(
            "NOTHING TO WITHDRAW"
            + (
                ": " + derived.blockers[0]
                if derived.blockers
                else ""
            )
        )
    latest = _latest_release(loaded.releases)
    if latest is None or latest.get("state") == "withdrawn":
        raise ValueError("NOTHING TO WITHDRAW")
    if _positive_int(latest.get("arev")) != arev:
        raise ValueError("NOTHING TO WITHDRAW: latest release does not match --arev")
    _require_exact(
        prompt,
        f"Withdraw issue {issue} arev {arev}? Type yes",
        "yes",
    )
    lease = acquire_lease(
        program,
        f"magazine-withdraw-{uuid4()}",
        programs_root=programs_root,
    )
    try:
        current = lifecycle_records.load_issue(program_root, edition, issue)
        current_latest = _latest_release(current.releases)
        if (
            current_latest is None
            or _positive_int(current_latest.get("arev")) != arev
            or current_latest.get("state") == "withdrawn"
        ):
            raise ValueError("NOTHING TO WITHDRAW")
        archive_path = (
            program_root
            / "magazine"
            / "archive"
            / edition
            / f"issue_{issue:03d}"
            / f"arev_{arev}"
        )
        tombstone = lifecycle_records.write_release_tombstone(
            archive_path,
            reason=reason,
            withdrawn_at=now(),
            recorded=_operator("withdraw"),
        )
        result = {"arev": arev, **dict(tombstone)}
        _record_ved_time(
            program_root,
            edition,
            issue,
            "withdraw",
            started,
            clock(),
            now(),
        )
        return result
    finally:
        release_lease(
            lease,
            programs_root=programs_root,
            require_unchanged=True,
        )


def confirm_command(
    program: str,
    edition: str,
    issue: int,
) -> None:
    """Return the v3 removed-command refusal for confirm."""
    raise typer.BadParameter("REMOVED: use approve --stage release")


def attest_command(
    program: str,
    edition: str,
) -> None:
    """Return the v3 removed-command refusal for attest."""
    raise typer.BadParameter(
        "REMOVED: replies are recorded with replies add and confirmed in "
        "approve --stage save"
    )


__all__ = [
    "approve_command",
    "attest_command",
    "confirm_command",
    "send_command",
    "send_draft_relative_path",
    "status_command",
    "withdraw_command",
    "write_send_draft",
]
