from __future__ import annotations

import json
import io
import os
from pathlib import Path
import subprocess
import threading
import time
from datetime import timedelta

import pytest

from src.core.circuit_breaker import CircuitBreaker, CircuitBreakerState
from src.m365.agency_bridge import (
    AgencyBridge,
    AgencyCapabilities,
    WorkIQCommandResult,
)


def _completed_process(
    *command: str,
    returncode: int = 0,
    stdout: str = "",
    stderr: str = "",
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=list(command), returncode=returncode, stdout=stdout, stderr=stderr)


def test_probe_reports_unavailable_when_agency_is_missing() -> None:
    bridge = AgencyBridge(runner=lambda *args, **kwargs: (_ for _ in ()).throw(FileNotFoundError()))
    # Force the local WorkIQ CLI to be absent so the probe is hermetic regardless of
    # whether workiq.exe happens to be installed on the host running the test.
    bridge._resolve_workiq_executable = lambda: (_ for _ in ()).throw(FileNotFoundError())  # type: ignore[method-assign]

    caps = bridge.probe()

    assert caps == AgencyCapabilities()


def test_probe_preserves_fractional_deadline() -> None:
    timeouts: list[float] = []

    def _runner(command, **kwargs):
        timeouts.append(float(kwargs["timeout"]))
        stdout = "agency 1.0" if command[1:] == ["--version"] else '{"servers":[]}'
        return _completed_process(*command, stdout=stdout)

    bridge = AgencyBridge(runner=_runner, clock=lambda: 100.0)
    bridge._resolve_workiq_executable = lambda: (_ for _ in ()).throw(  # type: ignore[method-assign]
        FileNotFoundError("workiq")
    )

    assert bridge.probe(timeout_seconds=0.25).available is True
    assert timeouts == [0.25, 0.25]


def test_ask_workiq_caches_successful_answers_and_retries_failures() -> None:
    bridge = AgencyBridge(runner=lambda *args, **kwargs: (_ for _ in ()).throw(FileNotFoundError()))
    calls: list[str] = []

    def _fake_uncached(question: str, *, timeout_seconds=None, allow_cli_fallback=True):
        calls.append(question)
        return {"response": "ok"} if question == "answered" else None

    bridge._ask_workiq_uncached = _fake_uncached  # type: ignore[method-assign]

    # Successful answers are memoized for the bridge's lifetime (one real call).
    assert bridge.ask_workiq("answered") == {"response": "ok"}
    assert bridge.ask_workiq("answered") == {"response": "ok"}
    assert calls.count("answered") == 1

    # None (failure / no result) is NOT cached -> the next identical ask retries.
    assert bridge.ask_workiq("empty") is None
    assert bridge.ask_workiq("empty") is None
    assert calls.count("empty") == 2


def test_ask_workiq_can_bypass_success_cache_for_stability_probes() -> None:
    bridge = AgencyBridge(runner=lambda *args, **kwargs: (_ for _ in ()).throw(FileNotFoundError()))
    calls: list[str] = []

    def _fake_uncached(question: str, *, timeout_seconds=None, allow_cli_fallback=True):
        calls.append(question)
        return {"response": f"answer-{len(calls)}"}

    bridge._ask_workiq_uncached = _fake_uncached  # type: ignore[method-assign]

    assert bridge.ask_workiq("probe") == {"response": "answer-1"}
    assert bridge.ask_workiq("probe", use_cache=False) == {"response": "answer-2"}
    assert bridge.ask_workiq("probe") == {"response": "answer-1"}
    assert calls == ["probe", "probe"]


def test_probe_reports_workiq_cli_when_agency_is_missing() -> None:
    bridge = AgencyBridge(runner=lambda *args, **kwargs: (_ for _ in ()).throw(FileNotFoundError()))
    bridge._resolve_workiq_executable = lambda: "workiq"  # type: ignore[method-assign]

    caps = bridge.probe()

    assert caps.available is False
    assert caps.has_workiq is False
    assert caps.has_workiq_cli is True


def test_probe_parses_available_mcp_servers() -> None:
    calls: list[list[str]] = []

    def _runner(command, **kwargs):
        del kwargs
        calls.append(command)
        if command == ["agency", "--version"]:
            return _completed_process(*command, stdout="agency 1.2.3")
        return _completed_process(*command, stdout="workiq\nbluebird\nado\nicm\n")

    bridge = AgencyBridge(runner=_runner)

    caps = bridge.probe()

    assert calls == [["agency", "--version"], ["agency", "mcp", "list"]]
    assert caps.available is True
    assert caps.has_workiq is True
    assert caps.has_bluebird is True
    assert caps.has_ado is True
    assert caps.has_icm is True
    assert caps.tier == "msft"
    assert caps.server_tools == {}


def test_probe_inventory_timeout_defers_to_bounded_workiq_route() -> None:
    inventory_calls: list[list[str]] = []
    route_calls: list[float | None] = []

    def _runner(command, **kwargs):
        if command == ["agency", "--version"]:
            return _completed_process(*command, stdout="agency 1.2.3")
        inventory_calls.append(command)
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    bridge = AgencyBridge(runner=_runner, clock=lambda: 100.0)
    bridge.invoke_mcp_tool = lambda server, tool, args, timeout_seconds=None: (  # type: ignore[method-assign]
        route_calls.append(timeout_seconds) or {"response": "route available"}
    )
    bridge.inspect_workiq = lambda *_args, **_kwargs: (  # type: ignore[method-assign]
        _ for _ in ()
    ).throw(AssertionError("CLI fallback should not run"))

    caps = bridge.probe()
    result = bridge.ask_workiq(
        "find Acme updates",
        timeout_seconds=30,
        allow_cli_fallback=False,
    )

    assert caps.available is True
    assert caps.has_workiq is True
    assert result == {"response": "route available"}
    assert route_calls == [20.0]
    assert inventory_calls == [["agency", "mcp", "list"]]


def test_probe_inventory_failure_does_not_imply_workiq_route() -> None:
    def _runner(command, **kwargs):
        del kwargs
        if command == ["agency", "--version"]:
            return _completed_process(*command, stdout="agency 1.2.3")
        return _completed_process(*command, returncode=2, stderr="inventory failed")

    bridge = AgencyBridge(runner=_runner)
    bridge.invoke_mcp_tool = lambda *_args, **_kwargs: (  # type: ignore[method-assign]
        _ for _ in ()
    ).throw(AssertionError("definitive inventory failure must not trigger a route probe"))

    caps = bridge.probe()

    assert caps.available is True
    assert caps.has_workiq is False
    assert bridge.ask_workiq("status?", allow_cli_fallback=False) is None


def test_probe_parses_predefined_server_inventory_with_suffixes_and_chatter() -> None:
    def _runner(command, **kwargs):
        del kwargs
        if command == ["agency", "--version"]:
            return _completed_process(*command, stdout="agency 1.2.3")
        return _completed_process(
            *command,
            stdout=(
                "🤖 Agency 2026.5.6.4\n"
                "Available Predefined MCP Servers:\n"
                "=====================================\n"
                "\n"
                "bluebird:\n"
                "📦 Local (STDIO)\n"
                "LocalConfig {...}\n"
                "workiq:\n"
                "📦 Local (STDIO)\n"
                "LocalConfig {...}\n"
            ),
        )

    bridge = AgencyBridge(runner=_runner)

    caps = bridge.probe()

    assert caps.available is True
    assert caps.has_bluebird is True
    assert caps.has_workiq is True
    assert caps.tier == "msft"


def test_probe_parses_structured_inventory_and_discovers_server_tools() -> None:
    def _runner(command, **kwargs):
        del kwargs
        if command == ["agency", "--version"]:
            return _completed_process(*command, stdout="agency 1.2.3")
        return _completed_process(
            *command,
            stdout='{"servers": [{"name": "ado", "tools": ["get_work_items", "query_wiql"]}, {"name": "icm", "tools": ["list_incidents", "get_incident"]}]}',
        )

    bridge = AgencyBridge(runner=_runner)

    caps = bridge.probe()

    assert caps.available is True
    assert caps.has_ado is True
    assert caps.has_icm is True
    assert caps.server_tools == {
        "ado": ("get_work_items", "query_wiql"),
        "icm": ("list_incidents", "get_incident"),
    }


def test_ask_workiq_returns_parsed_json() -> None:
    payload = {
        "isError": False,
        "response": '  {"emails":[]}\n\nVerbatim answer.  \n',
        "conversationId": "conversation-1",
        "references": [{"url": "https://example.test/thread/1"}],
    }
    bridge = AgencyBridge(
        runner=lambda command, **kwargs: _completed_process(
            *command,
            stdout=json.dumps(payload),
        )
    )
    bridge._resolve_workiq_executable = lambda: "workiq"  # type: ignore[method-assign]

    result = bridge.ask_workiq("find Acme Weekly threads")

    assert result == payload


def test_ask_workiq_prefers_mcp_tool_when_available() -> None:
    bridge = AgencyBridge(runner=lambda command, **kwargs: _completed_process(*command, stdout="WorkIQ answer"))
    bridge._capabilities_cache = AgencyCapabilities(available=True, has_workiq=True)
    bridge.invoke_mcp_tool = lambda server, tool, args, timeout_seconds=None: {  # type: ignore[method-assign]
        "response": '{"emails":[{"id":"mail-1"}]}'
    }
    bridge._resolve_workiq_executable = lambda: (_ for _ in ()).throw(AssertionError("CLI fallback should not run"))  # type: ignore[method-assign]

    result = bridge.ask_workiq("find Acme Weekly threads")

    assert result == {"response": '{"emails":[{"id":"mail-1"}]}'}


def test_ask_workiq_mcp_fallback_stays_inside_one_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}
    clock = iter((100.0, 117.0, 117.0))
    monkeypatch.setattr("src.m365.agency_bridge.monotonic", lambda: next(clock))

    def _runner(command, **kwargs):
        captured["timeout"] = kwargs["timeout"]
        return _completed_process(
            *command,
            stdout='{"isError":false,"response":"CLI fallback"}',
        )

    bridge = AgencyBridge(runner=_runner)
    bridge._capabilities_cache = AgencyCapabilities(
        available=True,
        has_workiq=True,
        has_workiq_cli=True,
    )
    bridge.invoke_mcp_tool = lambda *_args, **_kwargs: None  # type: ignore[method-assign]
    bridge._resolve_workiq_executable = lambda: "workiq"  # type: ignore[method-assign]

    result = bridge.ask_workiq("status?", timeout_seconds=20)

    assert result == {"isError": False, "response": "CLI fallback"}
    assert captured["timeout"] == 3


def test_ask_workiq_opens_phase_mcp_circuit_after_first_failure() -> None:
    bridge = AgencyBridge(clock=lambda: 100.0)
    bridge._capabilities_cache = AgencyCapabilities(
        available=True,
        has_workiq=True,
        has_workiq_cli=True,
    )
    mcp_questions: list[str] = []
    cli_questions: list[str] = []

    def _invoke(*, server: str, tool: str, args: dict[str, object], timeout: float) -> None:
        del server, tool, timeout
        mcp_questions.append(str(args["question"]))
        bridge._last_mcp_error = "MCP transport closed"
        return None

    def _run(
        command: list[str],
        *,
        timeout: float,
    ) -> subprocess.CompletedProcess[str]:
        del timeout
        cli_questions.append(command[3])
        return _completed_process(
            *command,
            stdout=json.dumps({
                "isError": False,
                "response": f"CLI {command[3]}",
            }),
        )

    bridge._invoke_stdio_mcp_tool = _invoke  # type: ignore[method-assign]
    bridge._resolve_workiq_executable = lambda: "workiq"  # type: ignore[method-assign]
    bridge._run = _run  # type: ignore[method-assign]

    first = bridge.ask_workiq("one", timeout_seconds=30)
    first_transport = bridge.consume_workiq_transport_receipt()
    second = bridge.ask_workiq("two", timeout_seconds=30)
    second_transport = bridge.consume_workiq_transport_receipt()

    assert first == {"isError": False, "response": "CLI one"}
    assert second == {"isError": False, "response": "CLI two"}
    assert mcp_questions == ["one"]
    assert cli_questions == ["one", "two"]
    assert first_transport == (
        "ask_workiq:mcp_circuit_open_cli_fallback"
    )
    assert second_transport == (
        "ask_workiq:cli_only_mcp_circuit_open"
    )

    bridge._ask_cache["cached"] = {"response": "cached result"}
    assert bridge.ask_workiq("cached") == {"response": "cached result"}
    assert bridge.consume_workiq_transport_receipt() is None


def test_open_mcp_circuit_records_no_cli_receipt_when_fallback_disabled() -> None:
    bridge = AgencyBridge(clock=lambda: 100.0)
    bridge._capabilities_cache = AgencyCapabilities(
        available=True,
        has_workiq=True,
        has_workiq_cli=True,
    )
    bridge._invoke_stdio_mcp_tool = (  # type: ignore[method-assign]
        lambda **kwargs: None
    )
    bridge.inspect_workiq = (  # type: ignore[method-assign]
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("CLI fallback is disabled")
        )
    )

    assert bridge.ask_workiq(
        "no fallback",
        timeout_seconds=30,
        allow_cli_fallback=False,
    ) is None
    assert bridge.workiq_mcp_circuit_open() is True
    assert bridge.consume_workiq_transport_receipt() is None


def test_workiq_transport_scope_clears_prior_plan_receipt() -> None:
    bridge = AgencyBridge()
    bridge._workiq_last_transport_receipt = (
        "ask_workiq:cli_only_mcp_circuit_open"
    )

    bridge.begin_workiq_transport_scope()

    assert bridge.consume_workiq_transport_receipt() is None


def test_ask_workiq_provider_error_does_not_open_mcp_circuit() -> None:
    bridge = AgencyBridge(clock=lambda: 100.0)
    bridge._capabilities_cache = AgencyCapabilities(
        available=True,
        has_workiq=True,
        has_workiq_cli=True,
    )
    provider_error = {
        "isError": True,
        "response": "provider quota exhausted",
    }
    bridge._invoke_stdio_mcp_tool = (  # type: ignore[method-assign]
        lambda **kwargs: provider_error
    )
    bridge.inspect_workiq = (  # type: ignore[method-assign]
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("provider failure is terminal for MCP")
        )
    )

    assert bridge.ask_workiq("provider failure", timeout_seconds=30) is None
    assert bridge.workiq_mcp_circuit_open() is False
    assert bridge.last_mcp_error() == "provider quota exhausted"


def test_invoke_workiq_alias_classifies_provider_error() -> None:
    bridge = AgencyBridge()
    bridge._invoke_stdio_mcp_tool = (  # type: ignore[method-assign]
        lambda **kwargs: {
            "isError": True,
            "response": "Provider denied request",
        }
    )

    assert bridge.invoke_mcp_tool(
        server="msft-workiq",
        tool="search_emails",
        args={"query": "acme"},
    ) is None
    assert bridge.workiq_provider_failure_terminal() is True
    assert bridge.workiq_mcp_circuit_open() is False


def test_invoke_stdio_preserves_jsonrpc_transport_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Pipe:
        def write(self, payload: bytes) -> None:
            del payload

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
        returncode = 0

        def wait(self, timeout: float) -> int:
            del timeout
            return 0

        def terminate(self) -> None:
            pass

        def kill(self) -> None:
            pass

    monkeypatch.setattr(
        "src.m365.agency_bridge.subprocess.Popen",
        lambda *args, **kwargs: _Process(),
    )
    bridge = AgencyBridge(clock=lambda: 100.0)
    monkeypatch.setattr(
        bridge,
        "_read_stdio_jsonrpc_messages",
        lambda *args, **kwargs: [
            {
                "jsonrpc": "2.0",
                "id": 2,
                "error": {"code": -32603, "message": "server unavailable"},
            }
        ],
    )

    assert bridge._invoke_stdio_mcp_tool(
        server="workiq",
        tool="ask_work_iq",
        args={"question": "status"},
        timeout=5,
    ) == {"error": {"code": -32603, "message": "server unavailable"}}


def test_ask_workiq_jsonrpc_error_falls_back_to_cli_and_opens_circuit() -> None:
    bridge = AgencyBridge(clock=lambda: 100.0)
    bridge._capabilities_cache = AgencyCapabilities(
        available=True,
        has_workiq=True,
        has_workiq_cli=True,
    )
    bridge._invoke_stdio_mcp_tool = lambda **kwargs: {  # type: ignore[method-assign]
        "error": {
            "code": -32603,
            "message": "server unavailable",
        }
    }
    bridge.inspect_workiq = lambda *_args, **_kwargs: WorkIQCommandResult(  # type: ignore[method-assign]
        executable="workiq",
        returncode=0,
        stdout='{"isError":false,"response":"CLI fallback"}',
        stderr="",
    )

    assert bridge.ask_workiq("status") == {
        "isError": False,
        "response": "CLI fallback",
    }
    assert bridge.workiq_mcp_circuit_open() is True
    assert bridge.workiq_provider_failure_terminal() is False


def test_ask_workiq_mcp_is_error_payload_does_not_open_circuit() -> None:
    bridge = AgencyBridge(clock=lambda: 100.0)
    bridge._capabilities_cache = AgencyCapabilities(
        available=True,
        has_workiq=True,
        has_workiq_cli=True,
    )
    bridge._invoke_stdio_mcp_tool = (  # type: ignore[method-assign]
        lambda **kwargs: {
            "isError": True,
            "response": "MCP provider rejected request",
        }
    )
    bridge.inspect_workiq = (  # type: ignore[method-assign]
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("provider failure is terminal for MCP")
        )
    )

    assert bridge.ask_workiq("provider failure", timeout_seconds=30) is None
    assert bridge.workiq_mcp_circuit_open() is False
    assert bridge.last_mcp_error() == "MCP provider rejected request"


def test_ask_workiq_cache_hit_clears_stale_provider_failure() -> None:
    bridge = AgencyBridge()
    cached = {"response": '{"emails":[{"id":"cached"}]}'}
    bridge._ask_cache["cached question"] = cached
    bridge._last_mcp_error = "prior provider failure"
    bridge._last_mcp_failure_kind = "provider"

    assert bridge.ask_workiq("cached question") == cached
    assert bridge.last_mcp_error() is None
    assert bridge.workiq_provider_failure_terminal() is False


def test_ask_workiq_skips_cli_after_deadline_expires(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = iter((100.0, 121.0, 121.0))
    monkeypatch.setattr("src.m365.agency_bridge.monotonic", lambda: next(clock))
    bridge = AgencyBridge()
    bridge._capabilities_cache = AgencyCapabilities(
        available=True,
        has_workiq=True,
        has_workiq_cli=True,
    )
    bridge.invoke_mcp_tool = lambda *_args, **_kwargs: None  # type: ignore[method-assign]
    bridge.inspect_workiq = lambda *_args, **_kwargs: (_ for _ in ()).throw(  # type: ignore[method-assign]
        AssertionError("expired deadline must not start CLI")
    )

    assert bridge.ask_workiq("status?", timeout_seconds=20) is None
    assert bridge.last_mcp_error() == "WorkIQ deadline exhausted before CLI fallback."


def test_ask_workiq_bounds_uncached_capability_probe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = 100.0

    def _monotonic() -> float:
        return clock

    def _probe(*, timeout_seconds: int | None = None) -> AgencyCapabilities:
        nonlocal clock
        assert timeout_seconds == 1
        clock = 101.1
        return AgencyCapabilities(available=True, has_workiq=True)

    bridge = AgencyBridge(clock=_monotonic)
    bridge.probe = _probe  # type: ignore[method-assign]
    bridge.invoke_mcp_tool = (  # type: ignore[method-assign]
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("expired deadline must not start MCP")
        )
    )
    bridge.inspect_workiq = (  # type: ignore[method-assign]
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("expired deadline must not start CLI")
        )
    )

    assert bridge.ask_workiq("status?", timeout_seconds=1) is None
    assert bridge.last_mcp_error() == "WorkIQ deadline exhausted before CLI fallback."


def test_ask_workiq_records_cli_fallback_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = iter((100.0, 101.0, 101.0))
    monkeypatch.setattr("src.m365.agency_bridge.monotonic", lambda: next(clock))
    bridge = AgencyBridge()
    bridge._capabilities_cache = AgencyCapabilities(
        available=True,
        has_workiq=True,
        has_workiq_cli=True,
    )
    bridge.invoke_mcp_tool = lambda *_args, **_kwargs: None  # type: ignore[method-assign]
    bridge.inspect_workiq = lambda *_args, **_kwargs: WorkIQCommandResult(  # type: ignore[method-assign]
        executable="workiq",
        returncode=None,
        stdout="",
        stderr="",
        error="CLI timed out",
    )

    assert bridge.ask_workiq("status?", timeout_seconds=20) is None
    assert bridge.last_mcp_error() == "CLI timed out"


def test_ask_workiq_treats_cli_is_error_as_terminal_provider_failure() -> None:
    class _Breaker:
        def __init__(self) -> None:
            self.failures = 0
            self.successes = 0

        def should_allow_request(self, *, now=None):
            del now
            return True, False

        def get_state(self):
            raise AssertionError("breaker remains closed")

        def record_success(self, *, is_probe=False, now=None):
            del is_probe, now
            self.successes += 1

        def record_failure(self, *, error=None, is_probe=False, now=None):
            del error, is_probe, now
            self.failures += 1

    breaker = _Breaker()
    bridge = AgencyBridge(
        clock=lambda: 100.0,
        workiq_breaker=breaker,
    )
    bridge._capabilities_cache = AgencyCapabilities(
        available=True,
        has_workiq_cli=True,
    )
    bridge.inspect_workiq = lambda *_args, **_kwargs: WorkIQCommandResult(  # type: ignore[method-assign]
        executable="workiq",
        returncode=0,
        stdout='{"isError":true,"response":"provider quota exhausted"}',
        stderr="",
    )

    assert bridge.ask_workiq("quota") is None
    assert bridge.workiq_provider_failure_terminal() is True
    assert bridge.last_mcp_error() == "WorkIQ CLI returned a provider error."
    assert breaker.failures == 0


@pytest.mark.parametrize("transport", ["mcp", "cli"])
def test_ask_workiq_provider_error_resolves_half_open_breaker(
    transport: str,
) -> None:
    class _Breaker:
        def __init__(self) -> None:
            self.successes: list[bool] = []

        def should_allow_request(self, *, now=None):
            del now
            return True, True

        def get_state(self):
            raise AssertionError("probe is allowed")

        def record_success(self, *, is_probe=False, now=None):
            del now
            self.successes.append(is_probe)

        def record_failure(self, *, error=None, is_probe=False, now=None):
            raise AssertionError(
                f"provider response recorded as failure: {error=}, {is_probe=}, {now=}"
            )

    breaker = _Breaker()
    bridge = AgencyBridge(clock=lambda: 100.0, workiq_breaker=breaker)
    if transport == "mcp":
        bridge._capabilities_cache = AgencyCapabilities(
            available=True,
            has_workiq=True,
        )
        bridge._invoke_stdio_mcp_tool = lambda **kwargs: {  # type: ignore[method-assign]
            "isError": True,
            "response": "Access denied. Delegated scope is required.",
        }
        allow_cli_fallback = False
    else:
        bridge._capabilities_cache = AgencyCapabilities(has_workiq_cli=True)
        bridge.inspect_workiq = lambda *_args, **_kwargs: WorkIQCommandResult(  # type: ignore[method-assign]
            executable="workiq",
            returncode=0,
            stdout='{"isError":true,"response":"provider quota exhausted"}',
            stderr="",
        )
        allow_cli_fallback = True

    assert bridge.ask_workiq(
        "quota",
        allow_cli_fallback=allow_cli_fallback,
    ) is None
    assert bridge.workiq_provider_failure_terminal() is True
    assert breaker.successes == [True]


def test_ask_workiq_open_breaker_skips_mcp_and_uses_cli(
    tmp_path,
) -> None:
    breaker = CircuitBreaker(
        state_path=tmp_path / "breaker.json",
        failure_threshold=1,
        recovery_timeout=timedelta(hours=4),
    )
    breaker.record_failure()
    bridge = AgencyBridge(
        clock=lambda: 100.0,
        workiq_breaker=breaker,
    )
    bridge._capabilities_cache = AgencyCapabilities(
        available=True,
        has_workiq=True,
        has_workiq_cli=True,
    )
    bridge._invoke_stdio_mcp_tool = lambda **kwargs: (_ for _ in ()).throw(  # type: ignore[method-assign]
        AssertionError("open breaker must skip MCP")
    )
    bridge.inspect_workiq = lambda *_args, **_kwargs: WorkIQCommandResult(  # type: ignore[method-assign]
        executable="workiq",
        returncode=0,
        stdout='{"isError":false,"response":"CLI fallback"}',
        stderr="",
    )

    assert bridge.ask_workiq("status") == {
        "isError": False,
        "response": "CLI fallback",
    }
    assert breaker.get_state().state == CircuitBreakerState.CLOSED


def test_ask_workiq_rejects_deadline_exhausted_before_probe() -> None:
    times = iter((100.0, 100.2, 100.2))
    bridge = AgencyBridge(clock=lambda: next(times))

    assert bridge.ask_workiq(
        "status",
        timeout_seconds=0.1,
        allow_cli_fallback=False,
    ) is None
    assert bridge.last_mcp_error() == (
        "WorkIQ deadline exhausted before capability probe."
    )


def test_ask_workiq_direct_provider_error_resolves_probe_with_safe_message() -> None:
    class _Breaker:
        def should_allow_request(self, *, now=None):
            del now
            return True, True

        def record_success(self, *, is_probe=False, now=None):
            del now
            assert is_probe is True

        def record_failure(self, *, error=None, is_probe=False, now=None):
            raise AssertionError(error, is_probe, now)

        def get_state(self):
            raise AssertionError("request allowed")

    bridge = AgencyBridge(clock=lambda: 100.0, workiq_breaker=_Breaker())
    bridge._capabilities_cache = AgencyCapabilities(
        available=True,
        has_workiq=True,
    )
    bridge.invoke_mcp_tool = lambda *_args, **_kwargs: {  # type: ignore[method-assign]
        "isError": True,
        "response": "",
    }

    assert bridge.ask_workiq(
        "quota",
        allow_cli_fallback=False,
    ) is None
    assert bridge.last_mcp_error() == "WorkIQ provider returned an MCP error."


def test_ask_workiq_surfaces_mcp_access_denied_without_cli_fallback() -> None:
    bridge = AgencyBridge(
        runner=lambda command, **kwargs: _completed_process(
            *command, stdout="WorkIQ answer"
        )
    )
    bridge._capabilities_cache = AgencyCapabilities(available=True, has_workiq=True)
    bridge.invoke_mcp_tool = lambda server, tool, args, timeout_seconds=None: {  # type: ignore[method-assign]
        "isError": True,
        "response": "Access denied. Delegated M365 scope is required.",
    }
    bridge._resolve_workiq_executable = lambda: (_ for _ in ()).throw(  # type: ignore[method-assign]
        AssertionError("access denial must not fall through to an unrelated CLI attempt")
    )

    assert bridge.ask_workiq("find synthetic weekly threads") is None
    assert bridge.last_mcp_error() == (
        "Access denied. Delegated M365 scope is required."
    )


def test_ask_workiq_does_not_cli_fallback_after_mcp_access_denied() -> None:
    bridge = AgencyBridge()
    bridge._capabilities_cache = AgencyCapabilities(available=True, has_workiq=True)
    bridge.invoke_mcp_tool = lambda server, tool, args, timeout_seconds=None: (  # type: ignore[method-assign]
        {
            "isError": True,
            "response": "Access denied. Delegated M365 scope is required.",
        }
    )
    bridge._resolve_workiq_executable = lambda: (_ for _ in ()).throw(  # type: ignore[method-assign]
        AssertionError("terminal MCP access denial must not run unrelated CLI fallback")
    )

    assert bridge.ask_workiq("find synthetic mail", allow_cli_fallback=True) is None
    assert bridge.last_mcp_error() == (
        "Access denied. Delegated M365 scope is required."
    )


def test_ask_workiq_invokes_direct_workiq_cli() -> None:
    captured: dict[str, object] = {}

    def _runner(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        return _completed_process(*command, stdout='{"isError":false,"response":"WorkIQ answer"}')

    bridge = AgencyBridge(runner=_runner, clock=lambda: 100.0)
    bridge._resolve_workiq_executable = lambda: "workiq"  # type: ignore[method-assign]

    result = bridge.ask_workiq("find Acme Weekly threads")

    assert result == {"isError": False, "response": "WorkIQ answer"}
    assert captured["command"] == ["workiq", "ask", "--question", "find Acme Weekly threads", "--json", "--no-streaming"]
    assert captured["kwargs"] == {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": 120,
        "shell": False,
    }


def test_ask_workiq_accepts_timeout_override() -> None:
    captured: dict[str, object] = {}

    def _runner(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        return _completed_process(*command, stdout='{"isError":false,"response":"WorkIQ answer"}')

    bridge = AgencyBridge(runner=_runner, clock=lambda: 100.0)
    bridge._resolve_workiq_executable = lambda: "workiq"  # type: ignore[method-assign]

    result = bridge.ask_workiq("find Acme Weekly threads", timeout_seconds=17)

    assert result == {"isError": False, "response": "WorkIQ answer"}
    assert captured["kwargs"] == {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": 17,
        "shell": False,
    }


def test_invoke_mcp_tool_reports_open_circuit_without_transport() -> None:
    bridge = AgencyBridge()
    bridge._workiq_mcp_circuit_open = True
    bridge._invoke_stdio_mcp_tool = lambda **_kwargs: (_ for _ in ()).throw(  # type: ignore[method-assign]
        AssertionError("open MCP circuit must not run transport")
    )

    assert bridge.invoke_mcp_tool(
        "workiq",
        "ask_work_iq",
        {"question": "status"},
    ) is None
    assert bridge.last_mcp_error() == (
        "WorkIQ MCP circuit is open; transport must use CLI fallback."
    )


def test_invoke_mcp_tool_records_transport_exception_once() -> None:
    bridge = AgencyBridge()
    bridge._invoke_stdio_mcp_tool = lambda **_kwargs: (_ for _ in ()).throw(  # type: ignore[method-assign]
        OSError("pipe failed")
    )

    assert bridge.invoke_mcp_tool(
        "workiq",
        "ask_work_iq",
        {"question": "status"},
    ) is None
    assert bridge.workiq_mcp_circuit_open() is True
    assert bridge.workiq_provider_failure_terminal() is False
    bridge._open_workiq_mcp_circuit()


@pytest.mark.parametrize("transport", ["mcp", "cli"])
def test_ask_workiq_preserves_fractional_transport_deadline(
    transport: str,
) -> None:
    observed: list[float] = []
    bridge = AgencyBridge(clock=lambda: 100.0)
    if transport == "mcp":
        bridge._capabilities_cache = AgencyCapabilities(
            available=True,
            has_workiq=True,
        )

        def _invoke(
            server, tool, args, timeout_seconds=None
        ):
            del server, tool, args
            observed.append(float(timeout_seconds))
            return {"response": "answer"}

        bridge.invoke_mcp_tool = _invoke  # type: ignore[method-assign]
    else:
        bridge._capabilities_cache = AgencyCapabilities(has_workiq_cli=True)

        def _inspect(*_args, **kwargs):
            observed.append(float(kwargs["timeout_seconds"]))
            return WorkIQCommandResult(
                executable="workiq",
                returncode=0,
                stdout='{"isError":false,"response":"answer"}',
                stderr="",
            )

        bridge.inspect_workiq = _inspect  # type: ignore[method-assign]

    assert bridge.ask_workiq("status", timeout_seconds=0.25) is not None
    assert observed == [0.25]


def test_inspect_workiq_returns_raw_process_details() -> None:
    bridge = AgencyBridge(
        runner=lambda command, **kwargs: _completed_process(
            *command,
            returncode=1,
            stdout="request-id: abc\n",
            stderr="Error: upstream failure\n",
        )
    )
    bridge._resolve_workiq_executable = lambda: "workiq"  # type: ignore[method-assign]

    result = bridge.inspect_workiq("find Acme Weekly threads")

    assert result.executable == "workiq"
    assert result.returncode == 1
    assert result.stdout == "request-id: abc\n"
    assert result.stderr == "Error: upstream failure\n"


def test_inspect_workiq_avoids_windows_cmd_metacharacters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workiq_cmd = tmp_path / "workiq.CMD"
    workiq_cmd.write_text("@ECHO off\n", encoding="utf-8")
    workiq_js = tmp_path / "node_modules" / "@microsoft" / "workiq" / "bin" / "workiq.js"
    workiq_js.parent.mkdir(parents=True)
    workiq_js.write_text("// entrypoint\n", encoding="utf-8")
    node_exe = tmp_path / "node.exe"
    node_exe.write_bytes(b"")
    captured: dict[str, object] = {}

    def _runner(command, **kwargs):
        captured["command"] = command
        return _completed_process(*command, stdout='{"isError":false,"response":"ok"}')

    monkeypatch.setattr(os, "name", "nt")
    bridge = AgencyBridge(runner=_runner)
    bridge._resolve_workiq_executable = lambda: str(workiq_cmd)  # type: ignore[method-assign]

    result = bridge.inspect_workiq("Find Acme Scenarios & Perf evidence")

    assert result.returncode == 0
    assert captured["command"] == [
        str(node_exe),
        str(workiq_js),
        "ask",
        "--question",
        "Find Acme Scenarios & Perf evidence",
        "--json",
        "--no-streaming",
    ]


def test_ask_workiq_returns_none_on_nonzero_exit() -> None:
    bridge = AgencyBridge(
        runner=lambda command, **kwargs: _completed_process(
            *command,
            returncode=1,
            stdout="request-id: abc\n",
            stderr="Error: upstream failure\n",
        )
    )
    bridge._resolve_workiq_executable = lambda: "workiq"  # type: ignore[method-assign]

    result = bridge.ask_workiq("find Acme Weekly threads")

    assert result is None


@pytest.mark.parametrize("stdout", ["", '{"isError":false,"response":"answer"}'])
def test_ask_workiq_reports_unsuccessful_cli_exit_without_caching(stdout: str, caplog) -> None:
    calls: list[list[str]] = []

    def _runner(command, **kwargs):
        calls.append(command)
        return _completed_process(*command, returncode=1, stdout=stdout)

    bridge = AgencyBridge(runner=_runner)
    bridge._capabilities_cache = AgencyCapabilities(has_workiq_cli=True)
    bridge._resolve_workiq_executable = lambda: "workiq"  # type: ignore[method-assign]

    assert bridge.ask_workiq("same question") is None
    assert bridge.ask_workiq("same question") is None
    assert len(calls) == 2
    assert bridge.last_mcp_error()
    assert caplog.records


def test_ask_workiq_returns_none_on_eula_prompt() -> None:
    bridge = AgencyBridge(
        runner=lambda command, **kwargs: _completed_process(
            *command,
            stdout=(
                "In order to use this tool you must accept the End User License Agreement\n"
                "workiq accept-eula\n"
            ),
        )
    )
    bridge._resolve_workiq_executable = lambda: "workiq"  # type: ignore[method-assign]

    result = bridge.ask_workiq("find Acme Weekly threads")

    assert result is None


@pytest.mark.parametrize(
    "stdout",
    [
        "",
        "   ",
        "WorkIQ answer",
        'request-id: abc\n{"isError":false,"response":"answer"}',
        '\x1b[32m{"isError":false,"response":"answer"}\x1b[0m',
        '{"isError":false,"response":"hard\nwrapped"}',
        "null",
        "[]",
        '"answer"',
        "false",
        '{"response":"answer"}',
        '{"isError":0,"response":"answer"}',
        '{"isError":"false","response":"answer"}',
        '{"isError":true,"response":"provider failed"}',
        '{"isError":false}',
        '{"isError":false,"response":null}',
        '{"isError":false,"response":42}',
        '{"isError":false,"response":{}}',
        '{"isError":false,"response":""}',
        '{"isError":false,"response":"  \\n  "}',
        '{"isError":false,"response":"End User License Agreement: workiq accept-eula"}',
    ],
)
def test_ask_workiq_rejects_invalid_cli_envelopes_without_caching(stdout: str, caplog) -> None:
    calls: list[list[str]] = []

    def _runner(command, **kwargs):
        calls.append(command)
        return _completed_process(*command, stdout=stdout)

    bridge = AgencyBridge(runner=_runner)
    bridge._capabilities_cache = AgencyCapabilities(has_workiq_cli=True)
    bridge._resolve_workiq_executable = lambda: "workiq"  # type: ignore[method-assign]

    assert bridge.ask_workiq("same question") is None
    assert bridge.ask_workiq("same question") is None
    assert len(calls) == 2
    assert bridge.last_mcp_error()
    assert caplog.records
    assert "provider failed" not in caplog.text


def test_ask_workiq_retries_cli_provider_failure_and_caches_recovered_envelope() -> None:
    payload = {"isError": False, "response": '{"emails":[]}', "references": []}
    responses = iter(
        [
            '{"isError":true,"response":"provider failed"}',
            json.dumps(payload),
        ]
    )
    bridge = AgencyBridge(
        runner=lambda command, **kwargs: _completed_process(*command, stdout=next(responses))
    )
    bridge._capabilities_cache = AgencyCapabilities(has_workiq_cli=True)
    bridge._resolve_workiq_executable = lambda: "workiq"  # type: ignore[method-assign]

    assert bridge.ask_workiq("same question") is None
    assert bridge.last_mcp_error()
    assert bridge.ask_workiq("same question") == payload
    assert bridge.last_mcp_error() is None
    assert bridge.ask_workiq("same question") == payload


def test_normalize_workiq_cli_output_strips_request_ids() -> None:
    bridge = AgencyBridge(runner=lambda command, **kwargs: _completed_process(*command, stdout='{}'))

    result = bridge._normalize_workiq_cli_output("  request-id: one\n  request-id: two\nUseful output\n\n")

    assert result == "Useful output"


def test_coerce_mcp_tool_result_prefers_structured_content() -> None:
    bridge = AgencyBridge(runner=lambda command, **kwargs: _completed_process(*command, stdout='{}'))

    result = bridge._coerce_mcp_tool_result(
        {
            "structuredContent": {"response": "grounded", "conversationId": "123"},
            "content": [{"type": "text", "text": "ignored"}],
        }
    )

    assert result == {"response": "grounded", "conversationId": "123"}


def test_coerce_mcp_tool_result_falls_back_to_text_blocks() -> None:
    bridge = AgencyBridge(runner=lambda command, **kwargs: _completed_process(*command, stdout='{}'))

    result = bridge._coerce_mcp_tool_result(
        {
            "content": [
                {"type": "text", "text": "WorkIQ summary line 1"},
                {"type": "text", "text": "WorkIQ summary line 2"},
            ]
        }
    )

    assert result == {"response": "WorkIQ summary line 1\nWorkIQ summary line 2"}


def test_coerce_mcp_tool_result_preserves_provider_error_marker() -> None:
    bridge = AgencyBridge()

    result = bridge._coerce_mcp_tool_result(
        {
            "isError": True,
            "content": [
                {"type": "text", "text": "Provider quota exhausted"},
            ],
        }
    )

    assert result == {
        "response": "Provider quota exhausted",
        "isError": True,
    }


def test_coerce_mcp_tool_result_marks_structured_provider_error() -> None:
    result = AgencyBridge()._coerce_mcp_tool_result(
        {
            "structuredContent": {"items": []},
            "isError": True,
        }
    )

    assert result == {"items": [], "isError": True}


def test_coerce_mcp_tool_result_decodes_json_text_block() -> None:
    result = AgencyBridge()._coerce_mcp_tool_result(
        {
            "content": [
                {
                    "type": "text",
                    "text": '{"items":[{"id":"1"}]}',
                }
            ]
        }
    )

    assert result == {"items": [{"id": "1"}]}


def test_decode_mcp_messages_parses_json_lines() -> None:
    bridge = AgencyBridge(runner=lambda command, **kwargs: _completed_process(*command, stdout='{}'))
    payload = bridge._encode_stdio_jsonrpc_messages(
        (
            {"jsonrpc": "2.0", "id": 1, "result": {"ok": True}},
            {"jsonrpc": "2.0", "id": 2, "result": {"value": 7}},
        )
    )

    messages = bridge._decode_mcp_messages(payload)

    assert messages == [
        {"jsonrpc": "2.0", "id": 1, "result": {"ok": True}},
        {"jsonrpc": "2.0", "id": 2, "result": {"value": 7}},
    ]


def test_invoke_mcp_tool_normalizes_server_alias_and_passes_json_args() -> None:
    captured: dict[str, object] = {}

    bridge = AgencyBridge()

    def _fake_stdio(*, server: str, tool: str, args: dict, timeout: int):
        captured["server"] = server
        captured["tool"] = tool
        captured["args"] = args
        captured["timeout"] = timeout
        return {"rows": 2}

    bridge._invoke_stdio_mcp_tool = _fake_stdio  # type: ignore[method-assign]

    result = bridge.invoke_mcp_tool(
        server="msft-ado",
        tool="query_wiql",
        args={"query": "newsletter feedback", "limit": 5},
    )

    assert result == {"rows": 2}
    assert captured["server"] == "ado"
    assert captured["tool"] == "query_wiql"
    assert captured["args"] == {"query": "newsletter feedback", "limit": 5}
    assert captured["timeout"] == 30


def test_invoke_mcp_tool_rejects_unknown_server() -> None:
    bridge = AgencyBridge(runner=lambda command, **kwargs: _completed_process(*command, stdout="{}"))

    with pytest.raises(ValueError, match="server"):
        bridge.invoke_mcp_tool(server="unknown-server", tool="search_emails", args={})


def test_invoke_mcp_tool_rejects_unknown_tool() -> None:
    bridge = AgencyBridge(runner=lambda command, **kwargs: _completed_process(*command, stdout="{}"))

    with pytest.raises(ValueError, match="tool"):
        bridge.invoke_mcp_tool(server="bluebird", tool="drop_database", args={})


@pytest.mark.parametrize("stale_tool", ["search_calendar_events", "search_teams_messages"])
def test_invoke_mcp_tool_rejects_hallucinated_workiq_tools(stale_tool: str) -> None:
    """Ratchet: these tool names never existed and must always be rejected."""
    bridge = AgencyBridge(runner=lambda command, **kwargs: _completed_process(*command, stdout="{}"))

    with pytest.raises(ValueError, match="tool"):
        bridge.invoke_mcp_tool(server="workiq", tool=stale_tool, args={})


def test_invoke_mcp_tool_allows_discovered_icm_tool_after_probe() -> None:
    calls: list[list[str]] = []

    def _runner(command, **kwargs):
        del kwargs
        calls.append(command)
        if command == ["agency", "--version"]:
            return _completed_process(*command, stdout="agency 1.2.3")
        return _completed_process(
            *command,
            stdout='{"servers": [{"name": "icm", "tools": ["list_incidents"]}]}',
        )

    bridge = AgencyBridge(runner=_runner)
    bridge._invoke_stdio_mcp_tool = (  # type: ignore[method-assign]
        lambda *, server, tool, args, timeout: {"items": [{"incidentId": "12345"}]}
    )

    result = bridge.invoke_mcp_tool(server="icm", tool="list_incidents", args={"severity": 2})

    assert result == {"items": [{"incidentId": "12345"}]}
    assert calls == [
        ["agency", "--version"],
        ["agency", "mcp", "list"],
    ]


def test_invoke_mcp_tool_records_last_error_on_failure_and_clears_on_success() -> None:
    bridge = AgencyBridge()
    bridge._invoke_stdio_mcp_tool = (  # type: ignore[method-assign]
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("workiq timed out"))
    )

    failed = bridge.invoke_mcp_tool(server="ado", tool="query_wiql", args={"query": "acme"})

    assert failed is None
    assert bridge.last_mcp_error() == "workiq timed out"

    bridge._invoke_stdio_mcp_tool = lambda **kwargs: {"items": []}  # type: ignore[method-assign]

    succeeded = bridge.invoke_mcp_tool(server="ado", tool="query_wiql", args={"query": "acme"})

    assert succeeded == {"items": []}
    assert bridge.last_mcp_error() is None


def test_invoke_stdio_mcp_tool_does_not_block_on_held_stderr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release = threading.Event()

    class _Stdin:
        def write(self, payload: bytes) -> None:
            del payload

        def flush(self) -> None:
            pass

        def close(self) -> None:
            pass

    class _Stdout:
        def readline(self) -> bytes:
            return b""

    class _HeldStderr:
        def read(self) -> bytes:
            release.wait(5)
            return b""

    class _Process:
        stdin = _Stdin()
        stdout = _Stdout()
        stderr = _HeldStderr()
        returncode = 1

        def __enter__(self):
            return self

        def __exit__(self, *args: object) -> None:
            del args

        def wait(self, timeout: float) -> int:
            del timeout
            return 1

        def terminate(self) -> None:
            pass

        def kill(self) -> None:
            pass

    monkeypatch.setattr(
        "src.m365.agency_bridge.subprocess.Popen",
        lambda *args, **kwargs: _Process(),
    )
    bridge = AgencyBridge()
    monkeypatch.setattr(
        bridge,
        "_read_stdio_jsonrpc_messages",
        lambda *args, **kwargs: (),
    )
    started_at = time.monotonic()
    try:
        result = bridge._invoke_stdio_mcp_tool(
            server="workiq",
            tool="ask_work_iq",
            args={"question": "OK?"},
            timeout=1,
        )
        elapsed = time.monotonic() - started_at
    finally:
        release.set()

    assert result is None
    assert elapsed < 1.5


def test_invoke_stdio_mcp_tool_kills_after_wait_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    killed = False

    class _Pipe:
        def read(self) -> bytes:
            return b""

        def readline(self) -> bytes:
            return b""

        def write(self, payload: bytes) -> None:
            del payload

        def flush(self) -> None:
            pass

        def close(self) -> None:
            pass

    class _Process:
        stdin = _Pipe()
        stdout = _Pipe()
        stderr = _Pipe()
        returncode = 1

        def __enter__(self):
            return self

        def __exit__(self, *args: object) -> None:
            del args

        def wait(self, timeout: float) -> int:
            if killed:
                return 1
            raise subprocess.TimeoutExpired("agency", timeout)

        def terminate(self) -> None:
            pass

        def kill(self) -> None:
            nonlocal killed
            killed = True

    monkeypatch.setattr(
        "src.m365.agency_bridge.subprocess.Popen",
        lambda *args, **kwargs: _Process(),
    )
    bridge = AgencyBridge()
    monkeypatch.setattr(
        bridge,
        "_read_stdio_jsonrpc_messages",
        lambda *args, **kwargs: (),
    )

    assert bridge._invoke_stdio_mcp_tool(
        server="workiq",
        tool="ask_work_iq",
        args={"question": "OK?"},
        timeout=2,
    ) is None
    assert killed is True


def test_invoke_stdio_mcp_tool_reserves_cleanup_inside_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    waits: list[float] = []
    read_timeouts: list[float] = []

    class _Pipe:
        def read(self) -> bytes:
            return b""

        def readline(self) -> bytes:
            return b""

        def write(self, payload: bytes) -> None:
            del payload

        def flush(self) -> None:
            pass

        def close(self) -> None:
            pass

    class _Process:
        stdin = _Pipe()
        stdout = _Pipe()
        stderr = _Pipe()
        returncode = 1

        def __enter__(self):
            return self

        def __exit__(self, *args: object) -> None:
            del args

        def wait(self, timeout: float) -> int:
            waits.append(timeout)
            raise subprocess.TimeoutExpired("agency", timeout)

        def terminate(self) -> None:
            pass

        def kill(self) -> None:
            pass

    monkeypatch.setattr(
        "src.m365.agency_bridge.subprocess.Popen",
        lambda *args, **kwargs: _Process(),
    )
    bridge = AgencyBridge()

    def _read_messages(*args: object, **kwargs: object) -> tuple[()]:
        read_timeouts.append(float(kwargs["timeout"]))
        time.sleep(read_timeouts[-1])
        return ()

    monkeypatch.setattr(bridge, "_read_stdio_jsonrpc_messages", _read_messages)

    started_at = time.monotonic()
    result = bridge._invoke_stdio_mcp_tool(
        server="workiq",
        tool="ask_work_iq",
        args={"question": "OK?"},
        timeout=1,
    )

    assert result is None
    assert read_timeouts and read_timeouts[0] <= 0.3
    assert waits and all(wait <= 0.25 for wait in waits)
    assert time.monotonic() - started_at < 1.25


def test_invoke_stdio_mcp_tool_bounds_blocked_request_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release = threading.Event()

    class _Pipe:
        def read(self) -> bytes:
            return b""

        def readline(self) -> bytes:
            return b""

        def close(self) -> None:
            pass

    class _Stdin(_Pipe):
        def write(self, payload: bytes) -> None:
            del payload
            release.wait(5)

        def flush(self) -> None:
            pass

    class _Process:
        stdin = _Stdin()
        stdout = _Pipe()
        stderr = _Pipe()
        returncode = 1

        def wait(self, timeout: float) -> int:
            del timeout
            return 1

        def terminate(self) -> None:
            pass

        def kill(self) -> None:
            pass

    monkeypatch.setattr(
        "src.m365.agency_bridge.subprocess.Popen",
        lambda *args, **kwargs: _Process(),
    )
    bridge = AgencyBridge()
    started_at = time.monotonic()
    try:
        result = bridge._invoke_stdio_mcp_tool(
            server="workiq",
            tool="ask_work_iq",
            args={"question": "OK?"},
            timeout=1,
        )
        elapsed = time.monotonic() - started_at
    finally:
        release.set()

    assert result is None
    assert elapsed < 1.25


def test_bounded_stream_helpers_suppress_expected_pipe_failures() -> None:
    class _BrokenWriter:
        def write(self, payload: bytes) -> None:
            del payload
            raise OSError("pipe closed")

        def flush(self) -> None:
            pass

    class _BrokenCloser:
        def close(self) -> None:
            raise OSError("pipe closed")

    assert AgencyBridge._write_stream_bounded(
        _BrokenWriter(),
        b"request",
        timeout=0.1,
    ) is False
    assert AgencyBridge._close_stream_bounded(None, timeout=0.1) is None
    assert AgencyBridge._close_stream_bounded(
        _BrokenCloser(),
        timeout=0.1,
    ) is None


def test_close_stream_bounded_times_out_blocked_close() -> None:
    release = threading.Event()

    class _BlockedCloser:
        def close(self) -> None:
            release.wait()

    try:
        assert AgencyBridge._close_stream_bounded(
            _BlockedCloser(),
            timeout=0.01,
        ) is None
    finally:
        release.set()


def test_read_stdio_jsonrpc_messages_bounds_and_decodes_response() -> None:
    payload = (
        b'{"jsonrpc":"2.0","id":2,"result":{"items":[]}}\n'
    )

    assert AgencyBridge()._read_stdio_jsonrpc_messages(
        io.BytesIO(payload),
        timeout=0.1,
        clock=time.monotonic,
    ) == [
        {
            "jsonrpc": "2.0",
            "id": 2,
            "result": {"items": []},
        }
    ]


def test_read_stream_bounded_handles_reader_error() -> None:
    class _BrokenStream:
        def read(self) -> bytes:
            raise OSError("pipe closed")

    assert AgencyBridge._read_stream_bounded(_BrokenStream(), timeout=0.1) == b""


def test_invoke_mcp_tool_classifies_workiq_provider_error() -> None:
    bridge = AgencyBridge()
    bridge._invoke_stdio_mcp_tool = (  # type: ignore[method-assign]
        lambda **kwargs: {
            "isError": True,
            "response": "Access denied. Delegated scope is required.",
        }
    )

    result = bridge.invoke_mcp_tool(
        server="workiq", tool="search_emails", args={"query": "synthetic"}
    )

    assert result is None
    assert bridge.last_mcp_error() == "Access denied. Delegated scope is required."


def test_invoke_mcp_tool_rejects_undiscovered_icm_tool() -> None:
    def _runner(command, **kwargs):
        del kwargs
        if command == ["agency", "--version"]:
            return _completed_process(*command, stdout="agency 1.2.3")
        return _completed_process(*command, stdout='{"servers": [{"name": "icm", "tools": ["get_incident"]}]}')

    bridge = AgencyBridge(runner=_runner)

    with pytest.raises(ValueError, match="tool"):
        bridge.invoke_mcp_tool(server="icm", tool="list_incidents", args={})
