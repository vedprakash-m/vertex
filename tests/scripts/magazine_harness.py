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

    values = list(argv)
    if values and values[0] != "magazine":
        values.insert(0, "magazine")
    result = runner.invoke(app, args=values, env=dict(env) if env else None)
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
    kind = action.get("kind")
    if kind not in {"command", "handoff"}:
        raise AssertionError("status next action must be a command or handoff")
    actor = action.get("actor")
    if actor not in ALLOWED_STATUS_ACTORS:
        raise AssertionError(f"status next action has unknown actor {actor!r}")
    if kind == "command":
        argv = action.get("argv")
        if not isinstance(argv, list) or not argv or not all(
            isinstance(value, str) for value in argv
        ):
            raise AssertionError("status next action argv must be a string list")
        route = status_action_route(action)
        if route not in allowed_routes:
            raise AssertionError(
                f"status next action route is not allowlisted: {route!r}"
            )
    elif not isinstance(action.get("handoff"), dict):
        raise AssertionError("status handoff action must contain a handoff object")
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
    if action.get("kind") == "handoff":
        return "handoff"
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


def status_action_signature(action: Mapping[str, object]) -> str:
    if action.get("kind") == "handoff":
        handoff = action.get("handoff")
        if not isinstance(handoff, Mapping):
            raise AssertionError("handoff action payload is missing")
        return f"handoff:{handoff.get('type', 'unknown')}"
    argv = action.get("argv")
    if not isinstance(argv, list):
        raise AssertionError("status command action argv is missing")
    route = status_action_route(action)
    magazine_index = argv.index("magazine")
    tail = [str(value) for value in argv[magazine_index + 1 :]]
    if route in {"plan", "item", "replies", "intake"} and len(tail) > 1:
        if route == "intake" and "--status-result" in tail:
            return "intake:import:status-result"
        if route == "intake" and tail[1] == "vet" and "--propose" in tail:
            return "intake:vet:propose"
        return ":".join(tail[:2])
    if route == "read" and "--purpose" in tail:
        purpose = tail[tail.index("--purpose") + 1]
        if purpose == "metrics" and "--interval" in tail:
            purpose += ":" + tail[tail.index("--interval") + 1]
        return f"read:{purpose}"
    if route == "record":
        for mode in ("pin", "draft", "check", "publish", "metrics"):
            if f"--{mode}" in tail:
                return f"record:{mode}"
        return "record:read"
    if route == "approve" and "--stage" in tail:
        return "approve:" + tail[tail.index("--stage") + 1]
    if route == "packets" and "--reminders" in tail:
        return "packets:reminders"
    return route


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
        if segment_step in {None, "metrics"}:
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
    inputs = action.get("inputs")
    if not isinstance(inputs, Mapping):
        inputs = {}
    kind = action.get("kind")
    if kind == "handoff":
        result = _execute_handoff_action(action, cwd=cwd, transcript=transcript)
        label = status_action_signature(action)
        why = str(action.get("why", "")).strip()
        transcript.parent.mkdir(parents=True, exist_ok=True)
        with transcript.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(
                f"{issue}\t{action.get('actor', 'unknown')}\t{label}\t1\t"
                f"{result.returncode}\tP0.5 ACTION RESULT\t{why}\n"
            )
        return result
    argv = action.get("argv")
    if not isinstance(argv, list) or not all(
        isinstance(value, str) for value in argv
    ):
        raise AssertionError("status next action argv must be a string list")
    resolved_argv = [
        str(inputs.get(value[1:-1], value))
        if value.startswith("<") and value.endswith(">")
        else value
        for value in argv
    ]
    unresolved = [
        value for value in resolved_argv
        if value.startswith("<") and value.endswith(">")
    ]
    if unresolved:
        raise AssertionError(
            f"status action has unresolved placeholders: {unresolved}"
        )
    label = " ".join(resolved_argv)
    why = str(action.get("why", "")).strip()
    if action.get("actor") == "ved":
        result = run_cli_in_pty(
            resolved_argv,
            cwd=cwd,
            env=env,
        )
    else:
        if runner is None:
            raise AssertionError("non-TTY actions require a CliRunner")
        result = run_action_in_process(runner, resolved_argv, env=env)
    transcript.parent.mkdir(parents=True, exist_ok=True)
    line = (
        f"{issue}\t{action.get('actor', 'unknown')}\t{label}\t1\t"
        f"{result.returncode}\tP0.5 ACTION RESULT\t{why}\n"
    )
    with transcript.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(line)
    return result


def _execute_handoff_action(
    action: Mapping[str, object],
    *,
    cwd: Path,
    transcript: Path,
) -> PtyResult:
    handoff = action.get("handoff")
    if not isinstance(handoff, Mapping):
        raise AssertionError("handoff action payload is missing")
    script = handoff.get("script")
    runner_path = (
        Path(__file__).resolve().parent / "magazine_node_runner.mjs"
    )
    if isinstance(script, str) and script.strip():
        command = ["node", str(runner_path), "--script", script]
    else:
        transcript.parent.mkdir(parents=True, exist_ok=True)
        payload_path = transcript.with_suffix(".handoff.json")
        payload_path.write_text(
            json.dumps(dict(handoff), sort_keys=True),
            encoding="utf-8",
        )
        command = ["node", str(runner_path), "--handoff", str(payload_path)]
    completed = subprocess.run(
        command,
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    return PtyResult(
        completed.returncode,
        completed.stdout + completed.stderr,
    )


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
    "status_action_signature",
    "validate_status_action",
]
