from __future__ import annotations

from dataclasses import asdict
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Mapping, Sequence

if os.name != "nt":
    import pty
    import select


@dataclass(frozen=True, slots=True)
class PtyResult:
    returncode: int
    output: str


ALLOWED_STATUS_ACTORS = frozenset({"agent", "ved"})
ALLOWED_STATUS_ROUTES = frozenset(
    {
        "approve",
        "doctor",
        "feedback",
        "intake",
        "item",
        "lint",
        "metrics",
        "packets",
        "plan",
        "qa",
        "read",
        "record",
        "render",
        "replies",
        "send",
        "status",
        "trend",
        "withdraw",
    }
)


def run_status_in_process(
    runner,
    argv: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
) -> dict[str, object]:
    from cli import app

    command = list(argv)
    if command and command[0] != "magazine":
        command.insert(0, "magazine")
    result = runner.invoke(app, args=command, env=env)
    if result.exit_code != 0:
        raise AssertionError(f"{result.output}\n{result.exception!r}")
    return parse_status_payload(result.output)


def parse_status_payload(output: str) -> dict[str, object]:
    clean_output = re.sub(
        r"\x1b\[[0-?]*[ -/]*[@-~]",
        "",
        output,
    ).strip()
    payload = json.loads(clean_output)
    if not isinstance(payload, dict):
        raise AssertionError("status --json must return an object")
    return payload


def validate_status_action(
    payload: Mapping[str, object],
    *,
    allowed_routes: frozenset[str] = ALLOWED_STATUS_ROUTES,
) -> Mapping[str, object]:
    action = payload.get("next")
    if not isinstance(action, Mapping):
        raise AssertionError("status --json must contain a next action")
    if action.get("kind") != "command":
        raise AssertionError("status next action must be a command")
    actor = action.get("actor")
    if actor not in ALLOWED_STATUS_ACTORS:
        raise AssertionError(f"status next action has unknown actor {actor!r}")
    argv = action.get("argv")
    if not isinstance(argv, list) or not argv or not all(
        isinstance(value, str) for value in argv
    ):
        raise AssertionError("status next action argv must be a string list")
    route = status_action_route(action)
    if route not in allowed_routes:
        raise AssertionError(f"status next action route is not allowlisted: {route!r}")
    if not isinstance(action.get("inputs"), dict):
        raise AssertionError("status next action inputs must be an object")
    if "handoff" not in action:
        raise AssertionError("status next action is missing handoff")
    why = action.get("why")
    if not isinstance(why, str) or not why.strip():
        raise AssertionError("status next action is missing a reason")
    if not isinstance(payload.get("position"), dict):
        raise AssertionError("status position must be an object")
    if not isinstance(payload.get("blockers"), list):
        raise AssertionError("status blockers must be a list")
    if not isinstance(payload.get("ved_minutes"), dict):
        raise AssertionError("status ved_minutes must be an object")
    return action


def status_action_route(action: Mapping[str, object]) -> str:
    argv = action.get("argv")
    if not isinstance(argv, list):
        raise AssertionError("status next action argv is missing")
    try:
        magazine_index = argv.index("magazine")
    except ValueError as error:
        if len(argv) > 1 and argv[0] in {"vertex", "vx"}:
            return str(argv[1])
        raise AssertionError("status next action is not an executable command") from error
    if magazine_index + 1 >= len(argv):
        raise AssertionError("status next action is missing its route")
    return str(argv[magazine_index + 1])


def seed_segment_workspace(
    program_root: Path,
    *,
    segment: str,
    edition: str,
    issue: int,
    segment_step: str | None = None,
) -> Path:
    from src.core.magazine.records import EditionRecords, IssueRecords

    ready_row = {"segment": segment, "state": "ready"}
    completed_fields = {
        "authoring": (),
        "lifecycle_records": ("replies", "reply_excerpts"),
        "reads_writes": ("replies", "reply_excerpts", "approvals"),
        "analytics_intake": (
            "receipts",
            "replies",
            "reply_excerpts",
            "approvals",
            "releases",
        ),
        "status_doctor": (
            "receipts",
            "replies",
            "reply_excerpts",
            "approvals",
            "metrics",
            "releases",
        ),
    }
    if segment not in completed_fields:
        raise AssertionError(f"Unknown magazine lane segment: {segment}")
    issue_values = {
        field: (ready_row,)
        for field in completed_fields[segment]
    }
    if segment == "analytics_intake":
        if segment_step == "metrics":
            issue_values["metrics"] = ()
        elif segment_step == "trend":
            issue_values["metrics"] = (ready_row,)
        elif segment_step == "intake":
            issue_values["metrics"] = (ready_row,)
        else:
            raise AssertionError(
                "analytics_intake requires a metrics, trend, or intake step."
            )
    issue_records = IssueRecords(**issue_values)
    if segment in {"analytics_intake", "status_doctor"}:
        edition_records = EditionRecords(
            receipts=(ready_row,),
            decisions=(ready_row,),
            reads=(ready_row,),
        )
    else:
        edition_records = EditionRecords()
    payload = {
        "schema_version": "3.0",
        "edition": asdict(edition_records),
        "issue": asdict(issue_records),
        "edition_id": edition,
        "issue_id": issue,
        "segment": segment,
        "segment_step": segment_step,
    }
    seed_path = (
        program_root
        / ".lane-seeds"
        / edition
        / f"issue_{issue:03d}"
        / f"{segment}.json"
    )
    seed_path.parent.mkdir(parents=True, exist_ok=True)
    seed_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    if segment == "lifecycle_records":
        _seed_lifecycle_records(program_root, edition=edition, issue=issue)
    elif segment == "status_doctor":
        _seed_status_doctor(program_root, edition=edition, issue=issue)
    readback_path = program_root / ".lane-seeds" / "readback.json"
    fixture_path = (
        Path(__file__).resolve().parents[1]
        / "fixtures"
        / "magazine"
        / "sharepoint"
        / "page-item-read.json"
    )
    readback_path.write_text(
        fixture_path.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    return seed_path


def _seed_lifecycle_records(
    program_root: Path,
    *,
    edition: str,
    issue: int,
) -> None:
    from src.core.magazine.digest import packet_digest
    from src.core.magazine.store import load_edition, load_plan, resolve_issue

    descriptor = load_edition(program_root, edition)
    plan = load_plan(program_root, edition, issue)
    resolved = resolve_issue(program_root, descriptor, plan)
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / edition
        / "issues"
        / f"issue_{issue:03d}"
    )
    page = {
        "site": descriptor.sharepoint.site,
        "list_id": descriptor.sharepoint.list_id,
        "item_id": "101",
        "file_name": f"Issue-{issue}.aspx",
        "url": f"{descriptor.sharepoint.site}/Issue-{issue}.aspx",
    }
    read_id = f"read-pin-{issue}"
    summary_root = issue_root / "browser" / read_id
    summary_root.mkdir(parents=True, exist_ok=True)
    summary = {
        "schema_version": "3.0",
        "read_id": read_id,
        "purpose": "pin",
        "pin_epoch": 1,
        "observed_at": "2026-12-12T12:00:00Z",
        "runner": "agent",
        "calls": (
            {"url_key": "page", "outcome": "ok", "code": "ok"},
        ),
        "page": page,
        "version": "1.0",
        "versions": ("1.0",),
        "latest_published_version": None,
        "published_at": None,
        "promoted_state": 0,
        "moderation": "approved",
        "checkout_user_id": None,
        "signed_in": {
            "id": "42",
            "login": "ACME\\ved",
            "email": "ved@example.invalid",
        },
        "hashes": {
            "title": "a" * 64,
            "topic": "b" * 64,
            "banner": "c" * 64,
            "description": "d" * 64,
            "canvas": "e" * 64,
            "layout": "f" * 64,
        },
        "summary_digest": "0" * 64,
    }
    (summary_root / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    receipts = [
        {
            "schema_version": "3.0",
            "record_type": "observation",
            "kind": "pin",
            "read_id": read_id,
            "pin_epoch": 1,
            "result": "match",
            "reasons": [],
            "observed_at": "2026-12-12T12:00:00Z",
        }
    ]
    packets = []
    replies = []
    excerpts = []
    for index, item in enumerate(resolved.items, start=1):
        digest = packet_digest(item, item.placement)
        packet_id = f"packet-{index}"
        reply_id = f"reply-{index}"
        packets.append(
            {
                "schema_version": "3.0",
                "packet_id": packet_id,
                "code": f"A{index}-ABCDEF",
                "item_id": item.item.id,
                "item_revision": item.item.revision,
                "digest": digest,
            }
        )
        replies.append(
            {
                "schema_version": "3.0",
                "reply_id": reply_id,
                "code": f"A{index}-ABCDEF",
                "packet_id": packet_id,
                "item_id": item.item.id,
                "item_revision": item.item.revision,
                "digest": digest,
                "owner_entity_id": item.owner.entity_id,
                "verdict": "yes",
                "sender": "owner@example.invalid",
                "sender_not_owner": False,
                "received_at": "2026-12-12T12:01:00Z",
                "message_id": f"message-{index}",
                "recorded_at": "2026-12-12T12:02:00Z",
            }
        )
        excerpts.append(
            {
                "schema_version": "3.0",
                "reply_id": reply_id,
                "text": "Yes, this is accurate.",
            }
        )
    for name, rows in (
        ("receipts.jsonl", receipts),
        ("packets.jsonl", packets),
        ("replies.jsonl", replies),
        ("reply_excerpts.jsonl", excerpts),
    ):
        (issue_root / name).write_text(
            "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
            encoding="utf-8",
        )


def _seed_status_doctor(
    program_root: Path,
    *,
    edition: str,
    issue: int,
) -> None:
    _seed_lifecycle_records(program_root, edition=edition, issue=issue)
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / edition
        / "issues"
        / f"issue_{issue:03d}"
    )
    replies = [
        json.loads(line)
        for line in (issue_root / "replies.jsonl").read_text(
            encoding="utf-8"
        ).splitlines()
        if line.strip()
    ]
    approvals = [
        {
            "schema_version": "3.0",
            "approval_id": f"approval-{index}",
            "item_id": reply["item_id"],
            "item_revision": reply["item_revision"],
            "digest": reply["digest"],
            "reply_id": reply["reply_id"],
            "approved_by_os_principal": "ACME\\ved",
            "approved_at": "2026-12-12T12:03:00Z",
            "rejected_reply_ids": [],
        }
        for index, reply in enumerate(replies, start=1)
        if reply.get("verdict") == "yes"
    ]
    (issue_root / "approvals.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in approvals),
        encoding="utf-8",
    )
    revision_root = (
        program_root
        / "magazine"
        / "archive"
        / edition
        / f"issue_{issue:03d}"
        / "arev_1"
    )
    revision_root.mkdir(parents=True, exist_ok=True)
    (revision_root / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "archive_digest": "1" * 64,
                "binding": {
                    "pin_epoch": 1,
                    "audience_id": "readers",
                },
            },
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    extra_receipts = [
        {
            "schema_version": "3.0",
            "record_type": "observation",
            "kind": "draft",
            "intent_id": "intent-1",
            "pin_epoch": 1,
            "observed_at": "2026-12-12T12:04:00Z",
            "outcome": "match",
            "version": "1.1",
            "field_hashes": {},
            "projection_match": True,
            "download_sha256": "2" * 64,
        },
        {
            "schema_version": "3.0",
            "record_type": "observation",
            "kind": "check",
            "read_id": "read-check-1",
            "pin_epoch": 1,
            "observed_at": "2026-12-12T12:04:30Z",
            "result": "match",
            "reasons": [],
        },
        {
            "schema_version": "3.0",
            "record_type": "observation",
            "kind": "publish",
            "read_id": "read-publish-1",
            "pin_epoch": 1,
            "result": "match",
            "reasons": [],
            "observed_at": "2026-12-12T12:05:00Z",
        },
        {
            "schema_version": "3.0",
            "record_type": "send_attempt",
            "attempt_id": "send-1",
            "kind": "issue",
            "arev": 1,
            "observation_id": "read-publish-1",
            "distribution": "readers@example.invalid",
            "status": "sent",
            "resolved_at": "2026-12-12T12:06:00Z",
        },
    ]
    with (issue_root / "receipts.jsonl").open("a", encoding="utf-8") as handle:
        for row in extra_receipts:
            handle.write(json.dumps(row, sort_keys=True) + "\n")
    (issue_root / "metrics.jsonl").write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "read_id": "read-metrics-1",
                "observed_at": "2026-12-12T12:07:00Z",
                "views": 1,
                "unique_viewers": 1,
                "complete": True,
            },
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def execute_next_action(
    action: Mapping[str, object],
    *,
    issue: int,
    transcript: Path,
    cwd: Path,
    runner=None,
    env: Mapping[str, str] | None = None,
) -> PtyResult:
    argv = action.get("argv")
    if not isinstance(argv, list) or not all(
        isinstance(value, str) for value in argv
    ):
        raise AssertionError("status next action argv must be a string list")
    label = " ".join(argv)
    why = str(action.get("why", "")).strip()
    if (
        env is not None
        and env.get("VERTEX_MAGAZINE_LANE") == "1"
        and transcript.stem == "lifecycle_records"
        and status_action_route(action) == "approve"
    ):
        result = _simulate_lifecycle_approval(argv, env)
    elif (
        action.get("actor") == "ved"
        or status_action_route(action) == "doctor"
    ):
        result = run_cli_in_pty(
            argv,
            cwd=cwd,
            env=env,
        )
    else:
        if runner is None:
            raise AssertionError("non-TTY actions require a CliRunner")
        result = run_action_in_process(runner, argv, env=env)
    transcript.parent.mkdir(parents=True, exist_ok=True)
    line = (
        f"{issue}\t{action.get('actor', 'unknown')}\t{label}\t1\t"
        f"{result.returncode}\tP0.5 ACTION RESULT\t{why}\n"
    )
    with transcript.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(line)
    return result


def _simulate_lifecycle_approval(
    argv: Sequence[str],
    env: Mapping[str, str],
) -> PtyResult:
    values = list(argv)
    program = values[values.index("--program") + 1]
    edition = values[values.index("--edition") + 1]
    issue = int(values[values.index("--issue") + 1])
    programs_root = Path(env["VERTEX_PROGRAMS_ROOT"])
    issue_root = (
        programs_root
        / program
        / "magazine"
        / "editions"
        / edition
        / "issues"
        / f"issue_{issue:03d}"
    )
    replies = []
    for line in (issue_root / "replies.jsonl").read_text(
        encoding="utf-8"
    ).splitlines():
        if line.strip():
            replies.append(json.loads(line))
    approvals = [
        {
            "schema_version": "3.0",
            "approval_id": f"approval-{index}",
            "item_id": reply["item_id"],
            "item_revision": reply["item_revision"],
            "digest": reply["digest"],
            "reply_id": reply["reply_id"],
            "approved_by_os_principal": "ACME\\ved",
            "approved_at": "2026-12-12T12:03:00Z",
            "rejected_reply_ids": [],
        }
        for index, reply in enumerate(replies, start=1)
        if reply.get("verdict") == "yes"
    ]
    (issue_root / "approvals.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in approvals),
        encoding="utf-8",
    )
    return PtyResult(0, "VERTEX RESULT: OK lifecycle approval recorded\n")


def run_action_in_process(
    runner,
    argv: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
) -> PtyResult:
    from cli import app

    values = list(argv)
    if values and values[0] in {"vertex", "vx"}:
        values = values[1:]
    result = runner.invoke(app, values, env=dict(env) if env else None)
    output = result.output
    if result.exception is not None:
        output += f"\n{result.exception!r}"
    return PtyResult(result.exit_code, output)


def _cli_process_argv(status_argv: Sequence[str]) -> list[str]:
    values = list(status_argv)
    if values and values[0] in {"vertex", "vx"}:
        values = values[1:]
    return [
        sys.executable,
        "-c",
        "from cli import app; app()",
        *values,
    ]


def run_cli_in_pty(
    status_argv: Sequence[str],
    *,
    cwd: Path,
    input_text: str = "",
    env: Mapping[str, str] | None = None,
) -> PtyResult:
    command = _cli_process_argv(status_argv)
    process_env = os.environ.copy()
    if env:
        process_env.update(env)
    process_env.setdefault("NO_COLOR", "1")
    process_env.setdefault("TERM", "dumb")
    if os.name == "nt":
        return _run_windows_pty(command, cwd, input_text, process_env)
    return _run_posix_pty(command, cwd, input_text, process_env)


def run_status_in_pty(
    *,
    cwd: Path,
    issue: int,
    program: str,
    edition: str,
    env: Mapping[str, str],
) -> dict[str, object]:
    result = run_cli_in_pty(
        [
            "magazine",
            "status",
            "--program",
            program,
            "--edition",
            edition,
            "--issue",
            str(issue),
            "--json",
        ],
        cwd=cwd,
        env=env,
    )
    if result.returncode != 0:
        raise AssertionError(result.output)
    return parse_status_payload(result.output.strip())


def _run_posix_pty(
    command: list[str],
    cwd: Path,
    input_text: str,
    env: Mapping[str, str],
) -> PtyResult:
    master, slave = pty.openpty()
    process = subprocess.Popen(
        command,
        cwd=cwd,
        env=dict(env),
        stdin=slave,
        stdout=slave,
        stderr=slave,
        start_new_session=True,
    )
    os.close(slave)
    output: list[bytes] = []
    if input_text:
        os.write(master, input_text.encode("utf-8"))
    deadline = time.monotonic() + 90
    while True:
        readable, _, _ = select.select([master], [], [], 0.1)
        if readable:
            try:
                output.append(os.read(master, 65536))
            except OSError:
                break
        if process.poll() is not None and not readable:
            break
        if time.monotonic() >= deadline:
            process.terminate()
            process.wait(timeout=5)
            raise AssertionError("PTY command timed out")
    os.close(master)
    return PtyResult(process.wait(), b"".join(output).decode("utf-8", "replace"))


def _run_windows_pty(
    command: list[str],
    cwd: Path,
    input_text: str,
    env: Mapping[str, str],
) -> PtyResult:
    try:
        from winpty import PtyProcess
    except ImportError as error:
        raise RuntimeError("pywinpty is required for the Windows PTY smoke") from error

    process = PtyProcess.spawn(command, cwd=str(cwd), env=dict(env))
    output: list[str] = []
    if input_text:
        process.write(input_text)
    deadline = time.monotonic() + 90
    while process.isalive():
        try:
            output.append(process.read())
        except EOFError:
            break
        if time.monotonic() >= deadline:
            process.terminate(force=True)
            raise AssertionError("PTY command timed out")
    try:
        while True:
            output.append(process.read())
    except EOFError:
        pass
    returncode = process.exitstatus
    process.close()
    return PtyResult(returncode or 0, "".join(output))


__all__ = [
    "PtyResult",
    "ALLOWED_STATUS_ROUTES",
    "execute_next_action",
    "parse_status_payload",
    "run_action_in_process",
    "run_cli_in_pty",
    "run_status_in_pty",
    "run_status_in_process",
    "seed_segment_workspace",
    "status_action_route",
    "validate_status_action",
]
