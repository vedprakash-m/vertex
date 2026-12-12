from __future__ import annotations

import json
import logging
import os
from queue import Empty, Queue
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
import threading
from time import monotonic
from typing import Any, Callable, Protocol

from src.core.circuit_breaker import BreakerSnapshot, CircuitBreaker


log = logging.getLogger(__name__)
SubprocessRunner = Callable[..., subprocess.CompletedProcess[str]]


class CircuitBreakerLike(Protocol):
    def get_state(self) -> BreakerSnapshot: ...

    def should_allow_request(self, *, now: datetime | None = None) -> tuple[bool, bool]: ...

    def record_success(self, *, is_probe: bool = False, now: datetime | None = None) -> None: ...

    def record_failure(
        self,
        *,
        error: str | None = None,
        is_probe: bool = False,
        now: datetime | None = None,
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class AgencyCapabilities:
    """What MCP servers are available via Agency CLI."""

    available: bool = False
    has_workiq: bool = False
    has_workiq_cli: bool = False
    has_ado: bool = False
    has_bluebird: bool = False
    has_icm: bool = False
    tier: str = "none"
    server_tools: dict[str, tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class WorkIQCommandResult:
    executable: str | None
    returncode: int | None
    stdout: str
    stderr: str
    error: str | None = None


class AgencyBridge:
    """Subprocess wrapper around Agency CLI for MCP tool invocation."""

    TIMEOUT = 30
    PROBE_TIMEOUT = 5
    WORKIQ_TIMEOUT = 120
    # The MCP `ask_work_iq` tool is supposed to be the fast path, but in some
    # environments it hangs without ever returning instead of failing fast. Bound it
    # tightly so a non-responsive MCP server can't burn the full WORKIQ_TIMEOUT budget
    # before falling through to the (working) CLI fallback.
    MCP_ASK_WORKIQ_TIMEOUT = 20

    _SERVER_ALIASES = {
        "ado": "ado",
        "msft-ado": "ado",
        "workiq": "workiq",
        "msft-workiq": "workiq",
        "artha-work-msft": "workiq",
        "bluebird": "bluebird",
        "icm": "icm",
        "msft-icm": "icm",
    }
    _STATIC_ALLOWED_TOOLS = {
        "ado": frozenset({"get_work_items", "get_revisions", "get_comments", "query_wiql"}),
        "bluebird": frozenset(),  # ADO/code search only — no M365 personal data tools
        "workiq": frozenset(
            {
                "ask_work_iq",
                "accept_eula",
                "get_debug_link",
                "search_emails",
                "search_teams",
                "get_meetings",
                "get_transcript",
            }
        ),
        "icm": frozenset(),
    }

    def __init__(
        self,
        *,
        executable: str = "agency",
        runner: SubprocessRunner | None = None,
        workiq_breaker: CircuitBreakerLike | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._executable = executable
        self._clock = clock or monotonic
        # WS-17: wrap the runner in a bounded-retry policy. The retry helper
        # is opt-out via ``runner=None`` + ``subprocess.run`` if a caller
        # passes a custom runner (test-injected runners bypass retry by
        # design — they assert call counts).
        if runner is None:
            from src.m365.retry_subprocess import build_subprocess_runner
            self._runner: SubprocessRunner = build_subprocess_runner(
                subprocess.run,
                clock=self._clock,
            )
        else:
            self._runner = runner
        self._capabilities_cache: AgencyCapabilities | None = None
        self._last_mcp_error: str | None = None
        self._last_mcp_failure_kind: str | None = None
        self._workiq_mcp_circuit_open = False
        self._workiq_mcp_circuit_notice: str | None = None
        self._workiq_last_transport_receipt: str | None = None
        self._workiq_breaker = workiq_breaker
        # In-run memoization of successful WorkIQ answers. Discovery re-issues identical
        # questions within a single gather (seeded resolution runs before AND after the
        # broad pass; overlapping per-workstream queries), and each WorkIQ call is slow
        # (36-180s). Caching successful answers for the bridge instance's lifetime cuts
        # those duplicate calls without changing results (M365 data is stable within a run).
        self._ask_cache: dict[str, dict[str, Any]] = {}

    def probe(self, *, timeout_seconds: float | None = None) -> AgencyCapabilities:
        """Check Agency CLI installation and available MCP servers."""

        has_workiq_cli = self._workiq_cli_available()
        caps = AgencyCapabilities(has_workiq_cli=has_workiq_cli)
        try:
            deadline = (
                self._clock() + timeout_seconds
                if timeout_seconds is not None
                else None
            )
            version_timeout: float = self.PROBE_TIMEOUT
            if deadline is not None:
                remaining = deadline - self._clock()
                if remaining <= 0:
                    raise TimeoutError("Agency probe deadline exhausted.")
                version_timeout = min(version_timeout, remaining)
            result = self._run(
                [self._executable, "--version"],
                timeout=version_timeout,
            )
            if result.returncode != 0:
                return caps
            caps = AgencyCapabilities(available=True, has_workiq_cli=has_workiq_cli)

            inventory_timeout: float = self.PROBE_TIMEOUT
            if deadline is not None:
                remaining = deadline - self._clock()
                if remaining <= 0:
                    raise TimeoutError("Agency probe deadline exhausted.")
                inventory_timeout = min(inventory_timeout, remaining)
            try:
                mcp_result = self._run(
                    [self._executable, "mcp", "list"],
                    timeout=inventory_timeout,
                )
            except (TimeoutError, subprocess.TimeoutExpired) as exc:
                log.warning(
                    "Agency MCP inventory timed out; deferring WorkIQ availability to the exact route: %s",
                    exc,
                )
                caps = AgencyCapabilities(
                    available=True,
                    has_workiq=True,
                    has_workiq_cli=has_workiq_cli,
                    tier="msft",
                )
                self._capabilities_cache = caps
                return caps
            if mcp_result.returncode != 0:
                self._capabilities_cache = caps
                return caps

            servers, server_tools = self._parse_mcp_inventory(mcp_result.stdout or "")
            has_workiq = "workiq" in servers
            has_bluebird = "bluebird" in servers
            has_ado = "ado" in servers
            has_icm = "icm" in servers

            tier = "baseline"
            if has_workiq or has_bluebird:
                tier = "msft"
            elif has_ado or has_icm:
                tier = "enterprise"

            caps = AgencyCapabilities(
                available=True,
                has_workiq=has_workiq,
                has_workiq_cli=has_workiq_cli,
                has_ado=has_ado,
                has_bluebird=has_bluebird,
                has_icm=has_icm,
                tier=tier,
                server_tools=server_tools,
            )
            self._capabilities_cache = caps
            return caps
        except FileNotFoundError:
            log.info("Agency CLI not installed — M365 features unavailable")
            self._capabilities_cache = caps
            return caps
        except Exception as exc:
            log.warning("Agency probe failed: %s", exc)
            self._capabilities_cache = caps
            return caps

    def ask_workiq(
        self,
        question: str,
        *,
        timeout_seconds: float | None = None,
        allow_cli_fallback: bool = True,
        use_cache: bool = True,
    ) -> dict[str, Any] | None:
        """Ask WorkIQ a question, memoizing successful answers for this bridge's lifetime.

        Discovery re-issues identical questions within one run (seeded resolution runs
        before and after the broad pass); each WorkIQ call is slow, so a cache hit avoids a
        duplicate round-trip. Only non-``None`` results are cached, so a transient failure
        (``None``) is retried rather than stuck.
        """

        self._last_mcp_error = None
        self._last_mcp_failure_kind = None
        if use_cache:
            cached = self._ask_cache.get(question)
            if cached is not None:
                return cached
        result = self._ask_workiq_uncached(
            question, timeout_seconds=timeout_seconds, allow_cli_fallback=allow_cli_fallback
        )
        if result is not None and use_cache:
            self._ask_cache[question] = result
        return result

    def _ask_workiq_uncached(
        self,
        question: str,
        *,
        timeout_seconds: float | None = None,
        allow_cli_fallback: bool = True,
    ) -> dict[str, Any] | None:
        """Ask WorkIQ a question about M365 data (no caching).

        The MCP ``ask_work_iq`` path is meant to be the fast path, so it gets only
        ``MCP_ASK_WORKIQ_TIMEOUT`` seconds: if the MCP server doesn't respond quickly it
        is treated as unavailable rather than allowed to consume the full budget. The
        local ``workiq.exe`` CLI fallback is reliable but can be slow (often 90–180s),
        which blows latency-sensitive discovery budgets; callers in that hot path pass
        ``allow_cli_fallback=False`` to fail fast on the MCP path instead of degrading
        into the slow CLI.
        """

        self._last_mcp_error = None
        breaker_probe = False
        breaker_request_allowed = True
        if self._workiq_breaker is not None:
            breaker_request_allowed, breaker_probe = (
                self._workiq_breaker.should_allow_request()
            )
            if not breaker_request_allowed:
                snapshot = self._workiq_breaker.get_state()
                opened_at = snapshot.last_opened_at.isoformat() if snapshot.last_opened_at is not None else "unknown"
                self._last_mcp_error = (
                    "WorkIQ circuit breaker is open; "
                    f"last_opened_at={opened_at}; "
                    "retry after the recovery timeout or reset the breaker state."
                )
        timeout = self.WORKIQ_TIMEOUT if timeout_seconds is None or timeout_seconds <= 0 else timeout_seconds
        deadline = self._clock() + timeout
        # The MCP attempt gets its own short budget (capped at the caller's timeout, in
        # case a caller passes something smaller), separate from `timeout`, which is
        # reserved for the CLI fallback below.
        payload: dict[str, Any] | None = None
        capabilities = self._capabilities_cache
        if capabilities is None:
            probe_remaining = deadline - self._clock()
            if probe_remaining <= 0:
                self._last_mcp_error = "WorkIQ deadline exhausted before capability probe."
                capabilities = AgencyCapabilities()
            else:
                capabilities = self.probe(timeout_seconds=probe_remaining)
        if (
            capabilities.available
            and capabilities.has_workiq
            and not self._workiq_mcp_circuit_open
            and breaker_request_allowed
        ):
            mcp_timeout_remaining = deadline - self._clock()
            if mcp_timeout_remaining <= 0:
                self._last_mcp_error = "WorkIQ deadline exhausted before MCP call."
            else:
                payload = self.invoke_mcp_tool(
                    "workiq",
                    "ask_work_iq",
                    {"question": question},
                    timeout_seconds=min(
                        self.MCP_ASK_WORKIQ_TIMEOUT,
                        mcp_timeout_remaining,
                    ),
                )
            if payload is not None:
                provider_error = self._workiq_provider_error(payload)
                if provider_error is not None:
                    self._last_mcp_error = provider_error
                    self._last_mcp_failure_kind = "provider"
                    if self._workiq_breaker is not None:
                        self._workiq_breaker.record_success(is_probe=breaker_probe)
                    return None
                if self._workiq_breaker is not None:
                    self._workiq_breaker.record_success(is_probe=breaker_probe)
                return payload
            if self._last_mcp_failure_kind == "provider":
                if self._workiq_breaker is not None:
                    self._workiq_breaker.record_success(is_probe=breaker_probe)
                return None
            if self._last_mcp_error and "access denied" in self._last_mcp_error.casefold():
                return None

        if allow_cli_fallback:
            remaining_seconds = deadline - self._clock()
            if remaining_seconds <= 0:
                self._last_mcp_error = "WorkIQ deadline exhausted before CLI fallback."
            else:
                result = self.inspect_workiq(
                    question,
                    timeout_seconds=remaining_seconds,
                )
                if result.error is not None:
                    self._last_mcp_error = result.error
                    log.warning("WorkIQ query failed: %s", result.error)
                elif result.returncode != 0:
                    details = self._normalize_workiq_cli_output(result.stderr) or self._normalize_workiq_cli_output(result.stdout)
                    self._last_mcp_error = details or f"WorkIQ CLI exited with code {result.returncode}."
                    log.warning(
                        "WorkIQ query failed via %s with exit code %s: %s",
                        result.executable,
                        result.returncode,
                        self._last_mcp_error,
                    )
                else:
                    if not result.stdout.strip():
                        self._last_mcp_error = (
                            self._normalize_workiq_cli_output(result.stderr) or "WorkIQ CLI returned no response."
                        )
                    else:
                        try:
                            decoded = json.loads(result.stdout)
                        except json.JSONDecodeError:
                            if self._looks_like_eula_prompt(result.stdout):
                                self._last_mcp_error = "WorkIQ CLI requires EULA acceptance (`workiq accept-eula`)."
                            else:
                                self._last_mcp_error = "WorkIQ CLI returned invalid JSON."
                        else:
                            if isinstance(decoded, dict) and decoded.get("isError") is True:
                                self._last_mcp_error = (
                                    "WorkIQ CLI returned a provider error."
                                )
                                self._last_mcp_failure_kind = "provider"
                            elif (
                                not isinstance(decoded, dict)
                                or decoded.get("isError") is not False
                                or not isinstance(decoded.get("response"), str)
                                or not decoded["response"].strip()
                            ):
                                self._last_mcp_error = "WorkIQ CLI returned an invalid response envelope."
                            elif self._looks_like_eula_prompt(decoded["response"]):
                                self._last_mcp_error = "WorkIQ CLI requires EULA acceptance (`workiq accept-eula`)."
                            else:
                                self._last_mcp_error = None
                                if self._workiq_breaker is not None and (
                                    breaker_request_allowed or allow_cli_fallback
                                ):
                                    self._workiq_breaker.record_success(is_probe=breaker_probe)
                                return decoded
                    log.warning("WorkIQ query failed: %s", self._last_mcp_error)

        if self._workiq_breaker is not None:
            if self._last_mcp_failure_kind == "provider":
                self._workiq_breaker.record_success(is_probe=breaker_probe)
            elif breaker_request_allowed:
                self._workiq_breaker.record_failure(
                    error=self._last_mcp_error,
                    is_probe=breaker_probe,
                )
        return None

    @staticmethod
    def _workiq_provider_error(payload: object) -> str | None:
        if not isinstance(payload, dict):
            return None
        if payload.get("isError") is True:
            response = payload.get("response")
            if isinstance(response, str) and response.strip():
                return response.strip()
            return "WorkIQ provider returned an MCP error."
        return None

    def inspect_workiq(self, question: str, *, timeout_seconds: float | None = None) -> WorkIQCommandResult:
        """Run the local WorkIQ CLI and return raw process diagnostics."""

        executable: str | None = None
        try:
            executable = self._resolve_workiq_executable()
            resolved_timeout = self.WORKIQ_TIMEOUT if timeout_seconds is None or timeout_seconds <= 0 else timeout_seconds
            if self._workiq_mcp_circuit_open:
                if self._workiq_mcp_circuit_notice is not None:
                    self._workiq_last_transport_receipt = (
                        "ask_workiq:mcp_circuit_open_cli_fallback"
                    )
                    self._workiq_mcp_circuit_notice = None
                elif self._workiq_last_transport_receipt is None:
                    self._workiq_last_transport_receipt = (
                        "ask_workiq:cli_only_mcp_circuit_open"
                    )
            result = self._run(
                self._workiq_cli_command(executable, question),
                timeout=resolved_timeout,
            )
            return WorkIQCommandResult(
                executable=executable,
                returncode=result.returncode,
                stdout=result.stdout or "",
                stderr=result.stderr or "",
            )
        except Exception as exc:
            return WorkIQCommandResult(
                executable=executable,
                returncode=None,
                stdout="",
                stderr="",
                error=str(exc),
            )

    def invoke_mcp_tool(
        self,
        server: str,
        tool: str,
        args: dict[str, Any],
        *,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any] | None:
        """Invoke an allowlisted MCP tool through Agency CLI."""

        canonical_server = self._normalize_server(server)
        if not self._is_allowed_tool(canonical_server, tool):
            raise ValueError(f"MCP tool not in allowlist for server {canonical_server!r}: {tool!r}")
        self._last_mcp_error = None
        self._last_mcp_failure_kind = None
        if canonical_server == "workiq" and self._workiq_mcp_circuit_open:
            self._last_mcp_error = (
                "WorkIQ MCP circuit is open; transport must use CLI fallback."
            )
            self._last_mcp_failure_kind = "circuit_open"
            return None
        timeout = self.TIMEOUT if timeout_seconds is None or timeout_seconds <= 0 else timeout_seconds
        try:
            result = self._invoke_stdio_mcp_tool(
                server=canonical_server,
                tool=tool,
                args=args,
                timeout=timeout,
            )
            provider_error = self._workiq_provider_error(result)
            if canonical_server == "workiq" and provider_error is not None:
                self._last_mcp_error = provider_error
                self._last_mcp_failure_kind = "provider"
                return None
            if canonical_server == "workiq" and self._workiq_transport_error(
                result
            ):
                self._last_mcp_error = (
                    "WorkIQ MCP transport returned a protocol error."
                )
                self._last_mcp_failure_kind = "transport"
                self._open_workiq_mcp_circuit()
                return None
            if result is None and canonical_server == "workiq":
                self._last_mcp_failure_kind = "transport"
                self._open_workiq_mcp_circuit()
            return result
        except Exception as exc:
            self._last_mcp_error = str(exc)
            self._last_mcp_failure_kind = (
                "transport" if canonical_server == "workiq" else None
            )
            if canonical_server == "workiq":
                self._open_workiq_mcp_circuit()
            log.warning("MCP tool %s/%s failed: %s", canonical_server, tool, exc)
            return None

    @staticmethod
    def _workiq_transport_error(payload: object) -> bool:
        return isinstance(payload, dict) and payload.get("error") is not None

    def last_mcp_error(self) -> str | None:
        return self._last_mcp_error

    def consume_workiq_transport_receipt(self) -> str | None:
        receipt = self._workiq_last_transport_receipt
        self._workiq_last_transport_receipt = None
        return receipt

    def begin_workiq_transport_scope(self) -> None:
        self._workiq_last_transport_receipt = None

    def workiq_mcp_circuit_open(self) -> bool:
        return self._workiq_mcp_circuit_open

    def workiq_provider_failure_terminal(self) -> bool:
        return self._last_mcp_failure_kind == "provider"

    def _open_workiq_mcp_circuit(self) -> None:
        if self._workiq_mcp_circuit_open:
            return
        self._workiq_mcp_circuit_open = True
        self._workiq_mcp_circuit_notice = (
            "mcp_circuit_open_cli_fallback"
        )

    def workiq_cli_available(self) -> bool:
        return self._workiq_cli_available()

    def _normalize_server(self, server: str) -> str:
        canonical = self._SERVER_ALIASES.get(server.strip().lower())
        if canonical is None:
            raise ValueError(f"MCP server not in allowlist: {server!r}")
        return canonical

    def _is_allowed_tool(self, server: str, tool: str) -> bool:
        if tool in self._STATIC_ALLOWED_TOOLS.get(server, frozenset()):
            return True
        if server != "icm":
            return False

        capabilities = self._capabilities_cache or self.probe()
        return tool in capabilities.server_tools.get(server, ())

    def _parse_mcp_inventory(self, payload: str) -> tuple[set[str], dict[str, tuple[str, ...]]]:
        parsed = self._load_json_value(payload)
        if parsed is not None:
            servers, tools = self._parse_structured_inventory(parsed)
            if servers:
                return servers, tools
        return self._parse_text_inventory(payload)

    def _parse_structured_inventory(self, payload: Any) -> tuple[set[str], dict[str, tuple[str, ...]]]:
        if isinstance(payload, dict):
            if isinstance(payload.get("servers"), list):
                return self._inventory_from_entries(payload["servers"])
            if isinstance(payload.get("mcpServers"), list):
                return self._inventory_from_entries(payload["mcpServers"])
            entries: list[dict[str, Any]] = []
            for raw_server, raw_details in payload.items():
                canonical = self._SERVER_ALIASES.get(str(raw_server).strip().lower())
                if canonical is None:
                    continue
                details = raw_details if isinstance(raw_details, dict) else {"tools": raw_details}
                entry = {"name": canonical, **details}
                entries.append(entry)
            if entries:
                return self._inventory_from_entries(entries)
            return set(), {}
        if isinstance(payload, list):
            return self._inventory_from_entries(payload)
        return set(), {}

    def _inventory_from_entries(self, entries: list[Any]) -> tuple[set[str], dict[str, tuple[str, ...]]]:
        servers: set[str] = set()
        server_tools: dict[str, tuple[str, ...]] = {}
        for entry in entries:
            if isinstance(entry, str):
                canonical = self._SERVER_ALIASES.get(entry.strip().lower())
                if canonical is None:
                    continue
                servers.add(canonical)
                continue
            if not isinstance(entry, dict):
                continue
            raw_name = entry.get("server") or entry.get("name") or entry.get("id") or entry.get("alias")
            if raw_name is None:
                continue
            canonical = self._SERVER_ALIASES.get(str(raw_name).strip().lower())
            if canonical is None:
                continue
            servers.add(canonical)
            tools = self._coerce_tool_names(
                entry.get("tools")
                or entry.get("toolNames")
                or entry.get("allowed_tools")
                or entry.get("allowedTools")
            )
            if tools:
                server_tools[canonical] = tools
        return servers, server_tools

    def _parse_text_inventory(self, payload: str) -> tuple[set[str], dict[str, tuple[str, ...]]]:
        servers: set[str] = set()
        for line in payload.splitlines():
            canonical = self._SERVER_ALIASES.get(line.strip().lower().rstrip(":"))
            if canonical is not None:
                servers.add(canonical)
        return servers, {}

    def _coerce_tool_names(self, payload: Any) -> tuple[str, ...]:
        if payload in (None, ""):
            return ()
        raw_values: Any = payload
        if isinstance(payload, dict):
            raw_values = payload.keys()
        elif isinstance(payload, str):
            raw_values = (payload,)
        if not isinstance(raw_values, (list, tuple, set, frozenset, type({}.keys()))):
            return ()

        tool_names: list[str] = []
        for raw_value in raw_values:
            text = str(raw_value).strip()
            if not text or text in tool_names:
                continue
            tool_names.append(text)
        return tuple(tool_names)

    def _run(self, command: list[str], *, timeout: float) -> subprocess.CompletedProcess[str]:
        return self._runner(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            shell=False,
        )

    def _resolve_workiq_executable(self) -> str:
        direct_binary = shutil.which("workiq")
        if direct_binary:
            return direct_binary

        install_root = Path.home() / ".agency" / "WorkIQ.Cli.win-x64"
        candidates = sorted(install_root.glob("*/tools/workiq.exe"), reverse=True)
        if candidates:
            return str(candidates[0])
        raise FileNotFoundError("Unable to locate workiq.exe")

    def _workiq_cli_command(self, executable: str, question: str) -> list[str]:
        prefix = [executable]
        if os.name == "nt" and Path(executable).suffix.casefold() in {".bat", ".cmd"}:
            wrapper_dir = Path(executable).resolve().parent
            entrypoint = (
                wrapper_dir
                / "node_modules"
                / "@microsoft"
                / "workiq"
                / "bin"
                / "workiq.js"
            )
            if entrypoint.is_file():
                local_node = wrapper_dir / "node.exe"
                node = str(local_node) if local_node.is_file() else shutil.which("node")
                if node:
                    prefix = [str(node), str(entrypoint)]
        return [
            *prefix,
            "ask",
            "--question",
            question,
            "--json",
            "--no-streaming",
        ]

    def _workiq_cli_available(self) -> bool:
        try:
            self._resolve_workiq_executable()
        except Exception:
            return False
        return True

    def _normalize_workiq_cli_output(self, payload: str) -> str | None:
        if not payload:
            return None
        lines = [line.rstrip() for line in payload.splitlines()]
        filtered_lines = [line for line in lines if not line.lstrip().startswith("request-id:")]
        response = "\n".join(line for line in filtered_lines if line.strip()).strip()
        return response or None

    def _looks_like_eula_prompt(self, payload: str) -> bool:
        normalized = payload.lower()
        return "end user license agreement" in normalized and "accept-eula" in normalized

    def _invoke_stdio_mcp_tool(
        self,
        *,
        server: str,
        tool: str,
        args: dict[str, Any],
        timeout: float,
    ) -> dict[str, Any] | None:
        command = [self._executable, "mcp", server, "--transport", "stdio"]
        log_dir = Path(os.environ.get("AGENCY_LOG_DIR", Path.home() / ".agency" / "logs"))
        log_dir.mkdir(parents=True, exist_ok=True)
        environment = os.environ.copy()
        environment.setdefault("AGENCY_LOG_DIR", str(log_dir))
        call_started_at = self._clock()
        deadline = call_started_at + timeout
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=environment,
        )
        messages: list[dict[str, Any]] = []
        stderr = b""
        try:
            payload = self._encode_stdio_jsonrpc_messages(
                (
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "initialize",
                        "params": {
                            "protocolVersion": "2024-11-05",
                            "capabilities": {},
                            "clientInfo": {"name": "vertex", "version": "1.0"},
                        },
                    },
                    {
                        "jsonrpc": "2.0",
                        "method": "notifications/initialized",
                        "params": {},
                    },
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "tools/call",
                        "params": {"name": tool, "arguments": args},
                    },
                )
            )
            if (
                process.stdin is None
                or process.stdout is None
                or process.stderr is None
            ):
                return None
            if self._write_stream_bounded(
                process.stdin,
                payload,
                timeout=max(0.0, deadline - self._clock()),
            ):
                messages = self._read_stdio_jsonrpc_messages(
                    process.stdout,
                    timeout=max(0.0, deadline - self._clock() - 0.75),
                    clock=self._clock,
                )
            self._stop_process_bounded(process, deadline, clock=self._clock)
            stderr = self._read_stream_bounded(
                process.stderr,
                timeout=max(0.0, min(1.0, deadline - self._clock())),
            )
        finally:
            self._stop_process_bounded(process, deadline, clock=self._clock)
            self._close_stream_bounded(
                process.stdin,
                timeout=max(0.0, min(0.05, deadline - self._clock())),
            )
            self._close_stream_bounded(
                process.stdout,
                timeout=max(0.0, min(0.05, deadline - self._clock())),
            )
            self._close_stream_bounded(
                process.stderr,
                timeout=max(0.0, min(0.05, deadline - self._clock())),
            )

        if process.returncode not in (0, None):
            stderr_text = stderr.decode("utf-8", errors="replace").strip()
            if stderr_text:
                log.warning("Agency MCP tool %s/%s exited with %s: %s", server, tool, process.returncode, stderr_text)
            return None

        call_response = next(
            (
                message
                for message in messages
                if message.get("jsonrpc") == "2.0" and message.get("id") == 2 and isinstance(message.get("result"), dict)
            ),
            None,
        )
        if call_response is None:
            error_response = next(
                (
                    message
                    for message in messages
                    if message.get("jsonrpc") == "2.0"
                    and message.get("id") == 2
                    and isinstance(message.get("error"), dict)
                ),
                None,
            )
            if error_response is not None:
                return {"error": error_response["error"]}
            return None
        return self._coerce_mcp_tool_result(call_response["result"])

    @staticmethod
    def _write_stream_bounded(stream: Any, payload: bytes, *, timeout: float) -> bool:
        queue: Queue[bool] = Queue()

        def _writer() -> None:
            try:
                stream.write(payload)
                stream.flush()
                queue.put(True)
            except Exception:
                queue.put(False)

        threading.Thread(target=_writer, daemon=True).start()
        try:
            return queue.get(timeout=max(0.0, timeout))
        except Empty:
            return False

    @staticmethod
    def _stop_process_bounded(
        process: subprocess.Popen[bytes],
        deadline: float,
        *,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        for action in ("wait", "terminate", "wait", "kill", "wait"):
            if action == "terminate":
                process.terminate()
            elif action == "kill":
                process.kill()
            else:
                try:
                    process.wait(
                        timeout=max(0.0, min(0.25, deadline - clock()))
                    )
                    return
                except subprocess.TimeoutExpired:
                    pass

    @staticmethod
    def _close_stream_bounded(stream: Any, *, timeout: float) -> None:
        if stream is None:
            return
        queue: Queue[bool] = Queue()

        def _closer() -> None:
            try:
                stream.close()
            except Exception:
                pass
            finally:
                queue.put(True)

        threading.Thread(target=_closer, daemon=True).start()
        try:
            queue.get(timeout=max(0.0, timeout))
        except Empty:
            pass

    @staticmethod
    def _read_stream_bounded(stream: Any, *, timeout: float) -> bytes:
        queue: Queue[bytes] = Queue()

        def _reader() -> None:
            try:
                queue.put(stream.read())
            except Exception:
                queue.put(b"")

        thread = threading.Thread(target=_reader, daemon=True)
        thread.start()
        try:
            return queue.get(timeout=timeout)
        except Empty:
            return b""

    def _read_stdio_jsonrpc_messages(
        self,
        stream: Any,
        *,
        timeout: float,
        clock: Callable[[], float] = monotonic,
    ) -> list[dict[str, Any]]:
        queue: Queue[bytes | None] = Queue()

        def _reader() -> None:
            while True:
                line = stream.readline()
                if not line:
                    break
                queue.put(line)
            queue.put(None)

        thread = threading.Thread(target=_reader, daemon=True)
        thread.start()

        deadline = clock() + timeout
        payload_parts: list[bytes] = []
        while clock() < deadline:
            remaining = max(0.01, deadline - clock())
            try:
                item = queue.get(timeout=remaining)
            except Empty:
                break
            if item is None:
                break
            payload_parts.append(item)
            messages = self._decode_mcp_messages(b"".join(payload_parts))
            if any(message.get("id") == 2 and isinstance(message.get("result"), dict) for message in messages):
                return messages
        return self._decode_mcp_messages(b"".join(payload_parts))

    def _encode_stdio_jsonrpc_messages(self, payloads: tuple[dict[str, Any], ...]) -> bytes:
        body = "\n".join(json.dumps(payload) for payload in payloads) + "\n"
        return body.encode("utf-8")

    def _decode_mcp_messages(self, payload: bytes) -> list[dict[str, Any]]:
        text = payload.decode("utf-8", errors="replace")
        json_lines: list[dict[str, Any]] = []
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            try:
                parsed_line = json.loads(stripped)
            except json.JSONDecodeError:
                json_lines = []
                break
            if isinstance(parsed_line, dict):
                json_lines.append(parsed_line)
        if json_lines:
            return json_lines

        messages: list[dict[str, Any]] = []
        cursor = 0
        total_length = len(payload)
        while cursor < total_length:
            header_end = payload.find(b"\r\n\r\n", cursor)
            if header_end < 0:
                break
            header_text = payload[cursor:header_end].decode("ascii", errors="replace")
            content_length: int | None = None
            for line in header_text.split("\r\n"):
                name, separator, value = line.partition(":")
                if separator and name.strip().lower() == "content-length":
                    content_length = int(value.strip())
                    break
            if content_length is None:
                break
            body_start = header_end + 4
            body_end = body_start + content_length
            if body_end > total_length:
                break
            try:
                parsed = json.loads(payload[body_start:body_end].decode("utf-8"))
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, dict):
                messages.append(parsed)
            cursor = body_end
        return messages

    def _coerce_mcp_tool_result(self, result: dict[str, Any]) -> dict[str, Any] | None:
        structured_content = result.get("structuredContent")
        if isinstance(structured_content, dict):
            payload = dict(structured_content)
            if result.get("isError") is True:
                payload["isError"] = True
            return payload

        content = result.get("content")
        if not isinstance(content, list):
            return result

        text_blocks = [
            str(entry.get("text"))
            for entry in content
            if isinstance(entry, dict) and entry.get("type") == "text" and isinstance(entry.get("text"), str)
        ]
        if not text_blocks:
            return result

        joined_text = "\n".join(block for block in text_blocks if block.strip())
        if not joined_text.strip():
            return result
        parsed = self._load_json_value(joined_text)
        if isinstance(parsed, dict):
            payload = parsed
        else:
            payload = {"response": joined_text}
        if result.get("isError") is True:
            payload["isError"] = True
        return payload

    def _load_json_value(self, payload: str) -> Any | None:
        if not payload:
            return None
        try:
            return json.loads(payload)
        except json.JSONDecodeError:
            return None

    def _load_json(self, payload: str) -> dict[str, Any] | None:
        if not payload:
            return None
        parsed = json.loads(payload)
        if isinstance(parsed, dict):
            return parsed
        log.warning("Agency CLI returned non-object JSON payload")
        return None
