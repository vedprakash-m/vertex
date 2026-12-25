from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import pytest

from src.m365.agency_bridge import AgencyBridge, AgencyCapabilities


@pytest.mark.parametrize(
    ("failure", "category"),
    [
        (TimeoutError("private details"), "timeout"),
        (subprocess.TimeoutExpired("agency", 1), "timeout"),
        (OSError("private details"), "exception"),
        (None, "no_response"),
        ({"error": {"code": -32603}}, "protocol_error"),
        ({"isError": True, "response": "private provider details"}, None),
    ],
)
def test_mcp_failure_category_is_fixed_once(failure: object, category: str | None) -> None:
    bridge = AgencyBridge(clock=lambda: 100.0)
    bridge._capabilities_cache = AgencyCapabilities(available=True, has_workiq=True)

    def _invoke(**kwargs: object) -> object:
        if isinstance(failure, Exception):
            raise failure
        return failure

    bridge._invoke_stdio_mcp_tool = _invoke  # type: ignore[method-assign]
    assert bridge.mcp_failure_category is None
    assert bridge.ask_workiq("first", allow_cli_fallback=False) is None
    assert bridge.mcp_failure_category == category
    assert bridge.ask_workiq("second", allow_cli_fallback=False) is None
    assert bridge.mcp_failure_category == category
    with pytest.raises(AttributeError):
        setattr(bridge, "mcp_failure_category", "other")


def test_mcp_nonzero_exit_category_is_distinct_from_no_response(monkeypatch: pytest.MonkeyPatch) -> None:
    bridge = AgencyBridge(clock=lambda: 100.0)
    bridge._capabilities_cache = AgencyCapabilities(available=True, has_workiq=True)
    monkeypatch.setattr("src.m365.agency_bridge.subprocess.Popen", lambda *args, **kwargs: _Process())
    monkeypatch.setattr(bridge, "_read_stdio_jsonrpc_messages", lambda *args, **kwargs: [])
    assert bridge.ask_workiq("first", allow_cli_fallback=False) is None
    assert bridge.mcp_failure_category == "nonzero_exit"


@pytest.mark.parametrize(
    ("output", "elapsed", "category"),
    [(b"", 0, "no_response"), (b"not-json\n", 0, "protocol_error"), (b"", 5, "timeout")],
)
def test_mcp_process_classifies_empty_invalid_and_hung_output(
    monkeypatch: pytest.MonkeyPatch, output: bytes, elapsed: float, category: str
) -> None:
    now = 100.0
    bridge = AgencyBridge(clock=lambda: now)
    bridge._capabilities_cache = AgencyCapabilities(available=True, has_workiq=True)
    monkeypatch.setattr("src.m365.agency_bridge.subprocess.Popen", lambda *args, **kwargs: _Process(returncode=0))

    def _read(*args: object, **kwargs: object) -> list[dict[str, object]]:
        nonlocal now
        now += elapsed
        return bridge._decode_mcp_messages(output)

    monkeypatch.setattr(bridge, "_read_stdio_jsonrpc_messages", _read)
    assert bridge.ask_workiq("first", timeout_seconds=5, allow_cli_fallback=False) is None
    assert bridge.mcp_failure_category == category


class _Pipe:
    def write(self, payload: bytes) -> None:
        pass

    def flush(self) -> None:
        pass

    def close(self) -> None:
        pass

    def read(self) -> bytes:
        return b""

    def readline(self) -> bytes:
        return b""


class _Process:
    stdin = _Pipe()
    stdout = _Pipe()
    stderr = _Pipe()

    def __init__(self, returncode: int = 7) -> None:
        self.returncode = returncode

    def wait(self, timeout: float) -> int:
        return self.returncode

    def terminate(self) -> None:
        pass

    def kill(self) -> None:
        pass


@pytest.mark.parametrize("suffix", [".cmd", ".bat", ".ps1"])
def test_unsupported_workiq_wrapper_is_unavailable_not_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str) -> None:
    wrapper = tmp_path / ("workiq" + suffix)
    wrapper.write_text("@echo bad\n", encoding="utf-8")
    monkeypatch.setattr("src.m365.agency_bridge._is_windows_platform", lambda: True)
    def _runner(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert command == ["agency", "--version"]
        return subprocess.CompletedProcess(command, 1, "", "")

    bridge = AgencyBridge(runner=_runner)
    bridge._resolve_workiq_executable = lambda: str(wrapper)  # type: ignore[method-assign]
    assert bridge.workiq_cli_available() is False
    assert bridge.probe().has_workiq_cli is False
    assert bridge.inspect_workiq("question & text").error == "unsupported_wrapper"


def test_recognized_workiq_wrapper_uses_direct_entrypoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    wrapper = tmp_path / "workiq.cmd"
    wrapper.write_text("@echo bad\n", encoding="utf-8")
    entrypoint = tmp_path / "node_modules" / "@microsoft" / "workiq" / "bin" / "workiq.js"
    entrypoint.parent.mkdir(parents=True)
    entrypoint.write_text("// test\n", encoding="utf-8")
    node = tmp_path / "node.exe"
    node.write_bytes(b"")
    monkeypatch.setattr("src.m365.agency_bridge._is_windows_platform", lambda: True)
    captured: list[list[str]] = []

    def _runner(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured.append(command)
        assert kwargs["shell"] is False
        return subprocess.CompletedProcess(command, 0, '{"isError":false,"response":"ok"}', "")

    bridge = AgencyBridge(runner=_runner)
    bridge._resolve_workiq_executable = lambda: str(wrapper)  # type: ignore[method-assign]
    assert bridge.workiq_cli_available() is True
    assert bridge.inspect_workiq('name & "quote" %PATH% ^ more').returncode == 0
    assert captured == [[str(node), str(entrypoint), "ask", "--question", 'name & "quote" %PATH% ^ more', "--json", "--no-streaming"]]


def test_workiq_resolver_prefers_native_binary_then_installed_then_wrapper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    wrapper = tmp_path / "workiq.cmd"
    native = tmp_path / "workiq.exe"
    monkeypatch.setattr("src.m365.agency_bridge._is_windows_platform", lambda: True)
    monkeypatch.setattr("src.m365.agency_bridge.Path.home", lambda: tmp_path)
    bridge = AgencyBridge()
    monkeypatch.setattr("src.m365.agency_bridge.shutil.which", lambda name: str(native) if name == "workiq.exe" else str(wrapper))
    assert bridge._resolve_workiq_executable() == str(native)
    monkeypatch.setattr("src.m365.agency_bridge.shutil.which", lambda name: str(wrapper) if name == "workiq" else None)
    assert bridge._resolve_workiq_executable() == str(wrapper)
    installed = tmp_path / ".agency" / "WorkIQ.Cli.win-x64" / "1.0" / "tools" / "workiq.exe"
    installed.parent.mkdir(parents=True)
    installed.write_bytes(b"")
    assert bridge._resolve_workiq_executable() == str(installed)


def test_mcp_missing_pipe_is_protocol_error(monkeypatch: pytest.MonkeyPatch) -> None:
    process = _Process(returncode=0)
    process.stdin = None  # type: ignore[assignment]
    monkeypatch.setattr("src.m365.agency_bridge.subprocess.Popen", lambda *args, **kwargs: process)
    bridge = AgencyBridge()
    assert bridge.invoke_mcp_tool("workiq", "ask_work_iq", {"question": "q"}) is None
    assert bridge.mcp_failure_category == "protocol_error"


def test_mcp_process_poll_and_content_length_framing(monkeypatch: pytest.MonkeyPatch) -> None:
    process = _Process(returncode=0)
    process.returncode = None  # type: ignore[assignment]
    process.poll = lambda: 0  # type: ignore[attr-defined]
    monkeypatch.setattr("src.m365.agency_bridge.subprocess.Popen", lambda *args, **kwargs: process)
    bridge = AgencyBridge(clock=lambda: 100.0)
    message = b'{"jsonrpc":"2.0","id":2,"result":{}}'
    framed = b"Content-Length: " + str(len(message)).encode() + b"\r\n\r\n" + message
    assert bridge._decode_mcp_messages(framed) == [{"jsonrpc": "2.0", "id": 2, "result": {}}]
    monkeypatch.setattr(bridge, "_read_stdio_jsonrpc_messages", lambda *args, **kwargs: [])
    assert bridge.invoke_mcp_tool("workiq", "ask_work_iq", {"question": "q"}) is None
    assert bridge.mcp_failure_category == "no_response"


def test_windows_node_cmd_is_rejected_even_with_recognized_wrapper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    wrapper = tmp_path / "workiq.cmd"
    wrapper.write_text("@echo bad\n", encoding="utf-8")
    entrypoint = tmp_path / "node_modules" / "@microsoft" / "workiq" / "bin" / "workiq.js"
    entrypoint.parent.mkdir(parents=True)
    entrypoint.write_text("// test\n", encoding="utf-8")
    node_cmd = tmp_path / "node.cmd"
    node_cmd.write_text("@echo bad\n", encoding="utf-8")
    monkeypatch.setattr("src.m365.agency_bridge._is_windows_platform", lambda: True)
    monkeypatch.setattr("src.m365.agency_bridge.shutil.which", lambda name: str(node_cmd) if name == "node" else None)
    bridge = AgencyBridge(runner=lambda *args, **kwargs: pytest.fail("batch wrapper must not run"))
    bridge._resolve_workiq_executable = lambda: str(wrapper)  # type: ignore[method-assign]
    assert bridge.workiq_cli_available() is False
    assert bridge.inspect_workiq("question & text").error == "unsupported_wrapper"


def test_bridge_absolute_deadline_is_forwarded_and_bounds_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [100.0]
    bridge = AgencyBridge(clock=lambda: now[0], runner=lambda command, **kwargs: subprocess.CompletedProcess(command, 0, "", ""))
    bridge._capabilities_cache = AgencyCapabilities(available=True, has_workiq=True)
    seen: list[tuple[float, float | None]] = []

    def _invoke(**kwargs: object) -> dict[str, object]:
        seen.append((float(kwargs["timeout"]), kwargs.get("deadline")))  # type: ignore[arg-type]
        return {"response": "ok"}

    monkeypatch.setattr(bridge, "_invoke_stdio_mcp_tool", _invoke)
    assert bridge.ask_workiq("first", timeout_seconds=20, deadline=101.5) == {"response": "ok"}
    assert seen == [(1.5, 101.5)]
    assert bridge.ask_workiq("second", timeout_seconds=20, deadline=99) is None
    assert len(seen) == 1


def test_bridge_deadline_reaps_real_process_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    parent = tmp_path / "parent.py"
    child = tmp_path / "child.py"
    pid_file = tmp_path / "child.pid"
    child.write_text("import time\nwhile True: time.sleep(1)\n", encoding="utf-8")
    parent.write_text(
        "import signal, subprocess, sys\nfrom pathlib import Path\n"
        "p = subprocess.Popen([sys.executable, sys.argv[1]])\n"
        "Path(sys.argv[2]).write_text(str(p.pid))\n"
        "def stop(*args):\n"
        "    p.wait(timeout=2)\n"
        "    sys.exit(0)\n"
        "signal.signal(signal.SIGTERM, stop)\n"
        "print(p.pid, flush=True)\n"
        "p.wait()\n",
        encoding="utf-8",
    )
    bridge = AgencyBridge()
    process: list[subprocess.Popen[bytes]] = []
    popen = subprocess.Popen

    def _spawn(*args: object, **kwargs: object) -> subprocess.Popen[bytes]:
        value = popen(*args, **kwargs)  # type: ignore[arg-type]
        if isinstance(args[0], list) and args[0][0] == sys.executable:
            process.append(value)
        return value

    monkeypatch.setattr("src.m365.agency_bridge.subprocess.Popen", _spawn)
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired) as expired:
        bridge._run([sys.executable, str(parent), str(child), str(pid_file)], timeout=8, deadline=started + 4)
    assert time.monotonic() - started < 7
    assert expired.value.timeout <= 4
    assert len(process) == 1 and process[0].poll() is not None
    assert pid_file.exists(), expired.value.stderr
    child_pid = int(pid_file.read_text())
    if sys.platform == "win32":
        listing = subprocess.run(["tasklist", "/FI", f"PID eq {child_pid}", "/FO", "CSV"], capture_output=True, text=True, check=False)
        assert str(child_pid) not in listing.stdout
    else:
        def _child_state() -> str:
            try:
                return Path(f"/proc/{child_pid}/stat").read_text().split()[2]
            except (FileNotFoundError, ProcessLookupError):
                return "gone"

        # The kill signal is asynchronous; the endless child can only stop because of it.
        limit = time.monotonic() + 5
        while _child_state() not in {"Z", "X", "gone"} and time.monotonic() < limit:
            time.sleep(0.05)
        assert _child_state() in {"Z", "X", "gone"}


def test_bridge_deadline_process_group_flags_are_platform_specific(monkeypatch: pytest.MonkeyPatch) -> None:
    bridge = AgencyBridge()
    seen: list[dict[str, object]] = []
    class _QuickProcess:
        returncode = 0
        def communicate(self, *, timeout: float) -> tuple[bytes, bytes]:
            return b"", b""
    def _spawn(*args: object, **kwargs: object) -> _QuickProcess:
        seen.append(kwargs)
        return _QuickProcess()
    monkeypatch.setattr("src.m365.agency_bridge.subprocess.Popen", _spawn)
    result = bridge._run([sys.executable, "-c", "pass"], timeout=5, deadline=time.monotonic() + 1)
    assert result.returncode == 0
    if sys.platform == "win32":
        assert seen[0]["creationflags"] == subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        assert seen[0]["start_new_session"] is True


def test_mcp_stdio_absolute_deadline_stops_process_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    parent = tmp_path / "parent.py"
    child = tmp_path / "child.py"
    pid_file = tmp_path / "child.pid"
    child.write_text("import time\nwhile True: time.sleep(1)\n", encoding="utf-8")
    parent.write_text(
        "import subprocess, sys\nfrom pathlib import Path\n"
        "p = subprocess.Popen([sys.executable, sys.argv[1]])\n"
        "Path(sys.argv[2]).write_text(str(p.pid))\np.wait()\n",
        encoding="utf-8",
    )
    popen = subprocess.Popen
    def _spawn(command: list[str], **kwargs: object) -> subprocess.Popen[bytes]:
        if command[0] == "agency":
            command = [sys.executable, str(parent), str(child), str(pid_file)]
        return popen(command, **kwargs)  # type: ignore[arg-type]
    monkeypatch.setattr("src.m365.agency_bridge.subprocess.Popen", _spawn)
    bridge = AgencyBridge()
    assert bridge.invoke_mcp_tool("workiq", "ask_work_iq", {"question": "q"}, deadline=time.monotonic() + 4) is None
    assert bridge.mcp_failure_category == "timeout"
    assert pid_file.exists()


def test_process_tree_fallback_and_posix_cleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.m365.agency_bridge import _process_group_options, _terminate_process_tree

    class _Process:
        def __init__(self, pid: int | None = None) -> None:
            if pid is not None:
                self.pid = pid
            self.waits = 0
            self.actions: list[str] = []
        def terminate(self) -> None:
            self.actions.append("terminate")
        def kill(self) -> None:
            self.actions.append("kill")
        def wait(self, timeout: float | None = None) -> int:
            self.waits += 1
            if self.waits == 1:
                raise subprocess.TimeoutExpired("fake", timeout or 0)
            return 0

    process = _Process()
    _terminate_process_tree(process)  # type: ignore[arg-type]
    assert process.actions == ["terminate", "kill"]
    process = _Process(pid=123)
    monkeypatch.setattr("src.m365.agency_bridge._is_windows_platform", lambda: False)
    assert _process_group_options() == {"start_new_session": True}
    signals: list[tuple[int, int]] = []
    def _killpg(pid: int, sig: int) -> None:
        signals.append((pid, sig))
        if len(signals) in (1, 2):
            raise ProcessLookupError()
    monkeypatch.setattr("src.m365.agency_bridge.os.killpg", _killpg, raising=False)
    monkeypatch.setattr("src.m365.agency_bridge.signal.SIGKILL", 9, raising=False)
    _terminate_process_tree(process)  # type: ignore[arg-type]
    assert signals == [(123, 9)]


def test_windows_process_tree_taskkill_failure_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.m365.agency_bridge import _terminate_process_tree
    class _Process:
        pid = 123
        actions: list[str] = []
        def kill(self) -> None:
            self.actions.append("kill")
        def wait(self, timeout: float | None = None) -> int:
            self.actions.append("wait")
            return 0
    monkeypatch.setattr("src.m365.agency_bridge._is_windows_platform", lambda: True)
    def _fail(*args: object, **kwargs: object) -> None:
        raise OSError("taskkill unavailable")
    monkeypatch.setattr("src.m365.agency_bridge.subprocess.run", _fail)
    process = _Process()
    _terminate_process_tree(process)  # type: ignore[arg-type]
    assert process.actions == ["kill", "wait"]


def test_process_cleanup_suppresses_already_exited_errors() -> None:
    from src.m365.agency_bridge import _terminate_process_tree
    class _Process:
        def terminate(self) -> None:
            raise ProcessLookupError()
        def kill(self) -> None:
            raise ProcessLookupError()
        def wait(self, timeout: float | None = None) -> int:
            assert timeout == 0.25
            raise subprocess.TimeoutExpired("fake", timeout)
    _terminate_process_tree(_Process())  # type: ignore[arg-type]


@pytest.mark.parametrize("taskkill", ["nonzero", "timeout"])
def test_windows_taskkill_failure_bounds_cleanup_and_kills_direct_child(monkeypatch: pytest.MonkeyPatch, taskkill: str) -> None:
    from src.m365.agency_bridge import _terminate_process_tree
    actions: list[tuple[str, object]] = []
    class _Process:
        pid = 123
        def kill(self) -> None:
            actions.append(("kill", None))
        def wait(self, timeout: float | None = None) -> int:
            actions.append(("wait", timeout))
            return 0
    def _taskkill(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        actions.append(("taskkill", kwargs["timeout"]))
        if taskkill == "timeout":
            raise subprocess.TimeoutExpired(command, float(kwargs["timeout"]))  # type: ignore[arg-type]
        return subprocess.CompletedProcess(command, 1, "", "")
    monkeypatch.setattr("src.m365.agency_bridge._is_windows_platform", lambda: True)
    monkeypatch.setattr("src.m365.agency_bridge.subprocess.run", _taskkill)
    _terminate_process_tree(_Process())  # type: ignore[arg-type]
    assert actions[0][0] == "taskkill" and 0 < float(actions[0][1]) <= 1  # type: ignore[arg-type]
    assert actions[1] == ("kill", None)
    assert actions[2][0] == "wait" and 0 < float(actions[2][1]) <= 1  # type: ignore[arg-type]


def test_posix_group_is_signaled_once_before_reaping_exited_leader(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.m365.agency_bridge import _terminate_process_tree
    actions: list[tuple[str, object]] = []
    class _Process:
        pid = 123
        returncode = None
        def wait(self, timeout: float | None = None) -> int:
            actions.append(("wait", timeout))
            self.returncode = 0
            return 0
    def _killpg(pid: int, sig: int) -> None:
        assert actions == []
        actions.append(("signal", (pid, sig)))
    monkeypatch.setattr("src.m365.agency_bridge._is_windows_platform", lambda: False)
    monkeypatch.setattr("src.m365.agency_bridge.os.killpg", _killpg, raising=False)
    monkeypatch.setattr("src.m365.agency_bridge.signal.SIGKILL", 9, raising=False)
    process = _Process()
    _terminate_process_tree(process)  # type: ignore[arg-type]
    _terminate_process_tree(process)  # type: ignore[arg-type]
    assert actions == [("signal", (123, 9)), ("wait", 0.25)]


def test_timeout_cleanup_communicate_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    bridge = AgencyBridge()
    class _Process:
        returncode = None
        stdout = None
        stderr = None
        calls = 0
        def communicate(self, timeout: float | None = None) -> tuple[bytes, bytes]:
            self.calls += 1
            if self.calls == 1:
                raise subprocess.TimeoutExpired("fake", timeout or 0, output=b"partial")
            assert timeout is not None and 0 < timeout <= 1
            raise subprocess.TimeoutExpired("fake", timeout)
    process = _Process()
    monkeypatch.setattr("src.m365.agency_bridge.subprocess.Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr("src.m365.agency_bridge._terminate_process_tree", lambda proc: None)
    with pytest.raises(subprocess.TimeoutExpired) as expired:
        bridge._run_process_tree(["fake"], timeout=5, deadline=time.monotonic() + 1)
    assert expired.value.output == b"partial"


def test_stdio_signals_group_before_polling_exited_leader(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [100.0]
    bridge = AgencyBridge(clock=lambda: now[0])
    actions: list[str] = []
    class _Process:
        stdin = _Pipe()
        stdout = _Pipe()
        stderr = _Pipe()
        returncode = None
        def poll(self) -> int:
            actions.append("poll")
            return 0
        def wait(self, timeout: float | None = None) -> int:
            actions.append("wait")
            return 0
    def _read(*args: object, **kwargs: object) -> list[dict[str, object]]:
        now[0] = 101
        return []
    monkeypatch.setattr("src.m365.agency_bridge.subprocess.Popen", lambda *args, **kwargs: _Process())
    monkeypatch.setattr(bridge, "_read_stdio_jsonrpc_messages", _read)
    monkeypatch.setattr("src.m365.agency_bridge._terminate_process_tree", lambda proc: actions.append("group"))
    assert bridge.invoke_mcp_tool("workiq", "ask_work_iq", {"question": "q"}, timeout_seconds=1, deadline=101) is None
    assert actions[0] == "group" and actions.count("group") == 1


def test_explicit_deadline_probe_and_guarded_command(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[list[str], float]] = []
    def _runner(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append((command, float(kwargs["timeout"])))  # type: ignore[arg-type]
        return subprocess.CompletedProcess(command, 0, "ok", "")
    bridge = AgencyBridge(runner=_runner, clock=lambda: 100.0)
    monkeypatch.setattr(bridge, "_resolve_workiq_executable", lambda: "workiq")
    assert bridge.probe(deadline=101).available
    assert bridge.run_workiq_command("workiq", ["--version"], deadline=101).stdout == "ok"
    assert calls == [(["agency", "--version"], 1.0), (["agency", "mcp", "list"], 1.0), (["workiq", "--version"], 1.0)]
    assert bridge._invoke_stdio_mcp_tool(server="workiq", tool="ask_work_iq", args={}, timeout=5, deadline=99) is None
    assert bridge._stdio_failure_category == "timeout"
    with pytest.raises(subprocess.TimeoutExpired):
        bridge._run_process_tree(["workiq"], timeout=5, deadline=99)


if sys.platform == "win32":
    def test_windows_query_reaches_child_process_as_one_unchanged_argument(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        wrapper = tmp_path / "workiq.cmd"
        wrapper.write_text("@echo never run\n", encoding="utf-8")
        entrypoint = tmp_path / "node_modules" / "@microsoft" / "workiq" / "bin" / "workiq.js"
        entrypoint.parent.mkdir(parents=True)
        entrypoint.write_text(
            "import json, sys\n"
            "print(json.dumps({'isError': False, 'response': json.dumps(sys.argv[1:])}))\n",
            encoding="utf-8",
        )
        monkeypatch.setattr("src.m365.agency_bridge._is_windows_platform", lambda: True)
        node = tmp_path / "node.exe"
        base = Path(sys._base_executable)
        shutil.copy2(base, node)
        for dll in base.parent.glob("python*.dll"):
            shutil.copy2(dll, tmp_path / dll.name)
        for dll in base.parent.glob("vcruntime*.dll"):
            shutil.copy2(dll, tmp_path / dll.name)
        monkeypatch.setenv("PYTHONHOME", sys.base_prefix)
        monkeypatch.setattr("src.m365.agency_bridge.shutil.which", lambda name: str(node) if name in {"node", "node.exe"} else None)
        capture_script = tmp_path / "capture.py"
        shutil.copy2(entrypoint, capture_script)
        real_popen = subprocess.Popen

        def spawn_synthetic(command, **kwargs):
            assert command[:2] == [str(node), str(entrypoint)]
            return real_popen([str(node), str(capture_script), *command[2:]], **kwargs)

        monkeypatch.setattr("src.m365.agency_bridge.subprocess.Popen", spawn_synthetic)
        bridge = AgencyBridge()
        bridge._resolve_workiq_executable = lambda: str(wrapper)  # type: ignore[method-assign]
        question = 'name & "quoted" %PATH% ^ caret and spaces\nnext line\r\ntrailing\\'
        result = bridge.inspect_workiq(question)
        assert result.returncode == 0, result.stderr
        assert result.stdout
        assert json.loads(json.loads(result.stdout)["response"]) == ["ask", "--question", question, "--json", "--no-streaming"]
