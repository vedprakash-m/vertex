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


def run_status_in_process(runner, argv: Sequence[str]) -> dict[str, object]:
    from cli import app

    values = list(argv)
    if values and values[0] != "magazine":
        values.insert(0, "magazine")
    result = runner.invoke(app, values)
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
    if action.get("actor") == "ved":
        result = run_cli_in_pty(
            argv,
            cwd=cwd,
            env=env,
        )
    else:
        if runner is None:
            raise AssertionError("non-TTY actions require a CliRunner")
        result = run_action_in_process(
            runner,
            argv,
            cwd=cwd,
            env=env,
        )
    transcript.parent.mkdir(parents=True, exist_ok=True)
    line = (
        f"{issue}\t{action.get('actor', 'unknown')}\t{label}\t1\t"
        f"{result.returncode}\tP0.5 ACTION RESULT\t{why}\n"
    )
    with transcript.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(line)
    return result


def run_action_in_process(
    runner,
    argv: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str] | None = None,
) -> PtyResult:
    if env:
        process_env = os.environ.copy()
        process_env.update(env)
        completed = subprocess.run(
            _cli_process_argv(argv),
            cwd=cwd,
            env=process_env,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        return PtyResult(
            completed.returncode,
            completed.stdout + completed.stderr,
        )
    from cli import app

    values = list(argv)
    if values and values[0] in {"vertex", "vx"}:
        values = values[1:]
    result = runner.invoke(app, values, env=dict(env) if env else None)
    return PtyResult(result.exit_code, result.output)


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
