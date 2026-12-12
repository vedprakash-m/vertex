from __future__ import annotations

import base64
from collections.abc import MutableMapping
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from getpass import getpass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import sys
from typing import Any, Callable, Protocol
from urllib.parse import quote
import uuid

import portalocker
import requests

from src.core.exceptions import CredentialExpired, MutationOutcomeUnknown, QueryError, StateError


JsonValue = None | bool | int | float | str | list["JsonValue"] | dict[str, "JsonValue"]
Transport = Callable[..., Any]


class AdoWriteRefused(StateError):
    pass


class _StdinLike(Protocol):
    def isatty(self) -> bool: ...


class _StdoutLike(Protocol):
    def isatty(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class AdoWriteOperation:
    org: str
    project: str
    resource_type: str
    resource_id: str | int | None
    method: str
    url_path: str
    content_type: str
    old_values: tuple[tuple[str, JsonValue], ...] | None
    new_values: tuple[tuple[str, JsonValue], ...] | None
    request_body: JsonValue

    def __post_init__(self) -> None:
        if not all(
            isinstance(value, str) and value
            for value in (
                self.org,
                self.project,
                self.resource_type,
                self.url_path,
                self.content_type,
            )
        ):
            raise ValueError("ADO write descriptor strings must be nonempty.")
        if self.method != "POST" or self.url_path != "workitems/$Task?api-version=7.1":
            raise AdoWriteRefused("Only qualified ADO task creation is dispatchable.")
        if self.resource_type != "work_item" or self.resource_id is not None:
            raise AdoWriteRefused("ADO task creation requires an unbound work-item resource.")
        if not isinstance(self.request_body, (dict, list, tuple)):
            raise AdoWriteRefused("ADO task creation requires a complete request body.")
        json.dumps(self.request_body)


@dataclass(frozen=True, slots=True)
class AdoWriteResult:
    operation_hash: str
    status_code: int
    response: dict[str, Any]


def canonical_operation_bytes(operation: AdoWriteOperation) -> bytes:
    return json.dumps(
        asdict(operation),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")


def operation_hash(operation: AdoWriteOperation) -> str:
    return hashlib.sha256(canonical_operation_bytes(operation)).hexdigest()


def canonical_request_bytes(operation: AdoWriteOperation) -> bytes:
    return json.dumps(
        operation.request_body,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")


def dispatch_ado_write(operation: AdoWriteOperation) -> AdoWriteResult:
    return _dispatch_ado_write(operation)


def _dispatch_ado_write(
    operation: AdoWriteOperation,
    *,
    stdin: _StdinLike | None = None,
    stdout: _StdoutLike | None = None,
    prompt_hash: Callable[[str], str] | None = None,
    prompt_pat: Callable[[str], str] | None = None,
    now: Callable[[], datetime] | None = None,
    audit_path: Path | None = None,
    transport: Transport | None = None,
) -> AdoWriteResult:
    resolved_stdin = stdin or sys.stdin
    resolved_stdout = stdout or sys.stdout
    resolved_audit_path = audit_path or _default_audit_path()
    resolved_now = now or (lambda: datetime.now(timezone.utc))
    resolved_prompt_hash = prompt_hash or input
    resolved_prompt_pat = prompt_pat or getpass
    digest = operation_hash(operation)

    if not resolved_stdin.isatty() or not resolved_stdout.isatty():
        _append_refusal(
            resolved_audit_path,
            operation,
            digest,
            "non_tty",
            resolved_now(),
        )
        raise AdoWriteRefused("ADO writes require an interactive TTY.")

    _render_operation(operation, digest, resolved_stdout)
    entered_hash = resolved_prompt_hash("Enter the first 8 hexadecimal characters: ")
    if (
        len(entered_hash) != 8
        or re.fullmatch(r"[0-9a-fA-F]{8}", entered_hash) is None
        or not hmac.compare_digest(entered_hash.lower(), digest[:8])
    ):
        _append_refusal(
            resolved_audit_path,
            operation,
            digest,
            "invalid_hash",
            resolved_now(),
        )
        raise AdoWriteRefused("ADO write approval hash was not accepted.")

    approved_at = resolved_now()
    pat_text = resolved_prompt_pat("ADO write PAT (one-time, hidden): ")
    pat = bytearray(pat_text.encode("utf-8"))
    pat_text = ""
    del pat_text
    if not bytes(pat).strip():
        _zero(pat)
        _append_refusal(
            resolved_audit_path,
            operation,
            digest,
            "missing_pat",
            resolved_now(),
        )
        raise AdoWriteRefused("ADO write PAT was empty.")

    consumed_at = resolved_now()
    if consumed_at - approved_at >= timedelta(minutes=10):
        _zero(pat)
        _append_refusal(
            resolved_audit_path,
            operation,
            digest,
            "expired",
            consumed_at,
        )
        raise AdoWriteRefused("ADO write approval hash expired.")

    approval_id = uuid.uuid4().hex
    request_headers: dict[str, str] | None = None
    try:
        if not _consume_once(
            resolved_audit_path,
            operation,
            digest,
            approval_id,
            approved_at,
            consumed_at,
        ):
            _append_refusal(
                resolved_audit_path,
                operation,
                digest,
                "already_consumed",
                consumed_at,
            )
            raise AdoWriteRefused("ADO write approval was already consumed.")

        request_headers = _headers(operation, pat)
        response = (transport or _send_once)(
            method=operation.method,
            url=_operation_url(operation),
            headers=request_headers,
            data=canonical_request_bytes(operation),
            timeout=30,
            allow_redirects=False,
        )
    except AdoWriteRefused:
        raise
    except (requests.Timeout, TimeoutError):
        _append_outcome(
            resolved_audit_path,
            digest,
            approval_id,
            "transport_timeout",
            status_code=None,
            finished_at=resolved_now(),
        )
        raise MutationOutcomeUnknown(
            "ADO write outcome unknown after timeout; reconciliation required, no retry."
        ) from None
    except requests.RequestException as error:
        _append_outcome(
            resolved_audit_path,
            digest,
            approval_id,
            "transport_error",
            status_code=None,
            finished_at=resolved_now(),
        )
        raise MutationOutcomeUnknown(
            "ADO write outcome unknown after transport failure; reconciliation required, no retry."
        ) from error
    finally:
        _zero(pat)
        if request_headers is not None:
            request_headers.pop("Authorization", None)

    _scrub_response_credentials(response)

    status_code = int(getattr(response, "status_code", 0) or 0)
    if status_code == 401:
        _append_outcome(
            resolved_audit_path,
            digest,
            approval_id,
            "unauthorized",
            status_code=status_code,
            finished_at=resolved_now(),
        )
        raise CredentialExpired(
            "ADO write returned 401 Unauthorized.",
            auth_method="pat",
            connector="ADO",
        )
    if status_code == 429:
        _append_outcome(
            resolved_audit_path,
            digest,
            approval_id,
            "rejected",
            status_code=status_code,
            finished_at=resolved_now(),
        )
        raise QueryError(f"ADO write failed with status {status_code}.")
    if (
        status_code == 408
        or status_code < 200
        or 300 <= status_code < 400
        or status_code >= 500
    ):
        _append_outcome(
            resolved_audit_path,
            digest,
            approval_id,
            "uncertain",
            status_code=status_code,
            finished_at=resolved_now(),
        )
        raise MutationOutcomeUnknown(
            f"ADO write outcome unknown after HTTP {status_code}; reconciliation required, no retry."
        )
    if 400 <= status_code < 500:
        _append_outcome(
            resolved_audit_path,
            digest,
            approval_id,
            "rejected",
            status_code=status_code,
            finished_at=resolved_now(),
        )
        raise QueryError(f"ADO write failed with status {status_code}.")
    try:
        body = response.json()
    except ValueError as error:
        _append_outcome(
            resolved_audit_path,
            digest,
            approval_id,
            "invalid_response",
            status_code=status_code,
            finished_at=resolved_now(),
        )
        raise MutationOutcomeUnknown(
            "ADO write response is not valid JSON; reconciliation required, no retry."
        ) from error
    if not isinstance(body, dict):
        _append_outcome(
            resolved_audit_path,
            digest,
            approval_id,
            "invalid_response",
            status_code=status_code,
            finished_at=resolved_now(),
        )
        raise MutationOutcomeUnknown(
            "ADO write response is not an object; reconciliation required, no retry."
        )
    _append_outcome(
        resolved_audit_path,
        digest,
        approval_id,
        "accepted",
        status_code=status_code,
        finished_at=resolved_now(),
    )
    return AdoWriteResult(
        operation_hash=digest,
        status_code=status_code,
        response=body,
    )


def _send_once(**kwargs: Any) -> requests.Response:
    with requests.Session() as session:
        return session.request(**kwargs)


def _operation_url(operation: AdoWriteOperation) -> str:
    return (
        f"https://dev.azure.com/{quote(operation.org, safe='')}/"
        f"{quote(operation.project, safe='')}/_apis/wit/"
        f"{operation.url_path}"
    )


def _headers(operation: AdoWriteOperation, pat: bytearray) -> dict[str, str]:
    raw = bytearray(b":")
    raw.extend(pat)
    encoded = base64.b64encode(bytes(raw))
    try:
        return {
            "Authorization": f"Basic {encoded.decode('ascii')}",
            "Accept": "application/json",
            "Content-Type": operation.content_type,
        }
    finally:
        _zero(raw)
        _zero(bytearray(encoded))


def _zero(value: bytearray) -> None:
    for index in range(len(value)):
        value[index] = 0


def _scrub_response_credentials(response: Any) -> None:
    prepared = getattr(response, "request", None)
    headers = getattr(prepared, "headers", None)
    if isinstance(headers, MutableMapping):
        headers.pop("Authorization", None)


def _default_audit_path() -> Path:
    configured = os.environ.get("VERTEX_DB_PATH")
    return (
        Path(configured)
        if configured
        else Path.cwd() / "vertex-db"
    ) / "security" / "ado-write-audit.jsonl"


def _render_operation(
    operation: AdoWriteOperation,
    digest: str,
    stdout: _StdoutLike,
) -> None:
    writer = getattr(stdout, "write", None)
    if writer is None:
        return
    writer(f"ADO write operation {digest}\n")
    writer(f"Destination: {operation.org}/{operation.project}\n")
    writer(f"Method/path: {operation.method} {operation.url_path}\n")
    if operation.old_values or operation.new_values:
        old = dict(operation.old_values or ())
        new = dict(operation.new_values or ())
        for field in sorted(set(old) | set(new)):
            writer(
                f"{field}: {old.get(field)!r} -> {new.get(field)!r}\n"
            )
    writer("Request body:\n")
    writer(json.dumps(operation.request_body, indent=2, sort_keys=True) + "\n")


def _consume_once(
    audit_path: Path,
    operation: AdoWriteOperation,
    digest: str,
    approval_id: str,
    approved_at: datetime,
    consumed_at: datetime,
) -> bool:
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = audit_path.with_suffix(".lock")
    with portalocker.Lock(str(lock_path), mode="a+", timeout=10) as lock:
        records = _read_audit_records(audit_path)
        if any(
            record.get("kind") == "consumed"
            and record.get("operation_hash") == digest
            for record in records
        ):
            return False
        _append_record(
            audit_path,
            {
                "kind": "consumed",
                "approval_id": approval_id,
                "operation_hash": digest,
                "operation": json.loads(canonical_operation_bytes(operation)),
                "approved_at": approved_at.isoformat(),
                "consumed_at": consumed_at.isoformat(),
                "expires_at": (approved_at + timedelta(minutes=10)).isoformat(),
            },
        )
        lock.flush()
        os.fsync(lock.fileno())
        return True


def _append_refusal(
    audit_path: Path,
    operation: AdoWriteOperation,
    digest: str,
    reason: str,
    observed_at: datetime,
) -> None:
    _append_record(
        audit_path,
        {
            "kind": "refused",
            "operation_hash": digest,
            "operation": json.loads(canonical_operation_bytes(operation)),
            "reason": reason,
            "observed_at": observed_at.isoformat(),
        },
        locked=True,
    )


def _append_outcome(
    audit_path: Path,
    digest: str,
    approval_id: str,
    outcome: str,
    *,
    status_code: int | None,
    finished_at: datetime,
) -> None:
    _append_record(
        audit_path,
        {
            "kind": "outcome",
            "approval_id": approval_id,
            "operation_hash": digest,
            "outcome": outcome,
            "status_code": status_code,
            "finished_at": finished_at.isoformat(),
        },
        locked=True,
    )


def _append_record(
    audit_path: Path,
    record: dict[str, Any],
    *,
    locked: bool = False,
) -> None:
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = audit_path.with_suffix(".lock")
    if locked:
        with portalocker.Lock(str(lock_path), mode="a+", timeout=10):
            _write_record(audit_path, record)
        return
    _write_record(audit_path, record)


def _write_record(audit_path: Path, record: dict[str, Any]) -> None:
    with audit_path.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                record,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=True,
            )
            + "\n"
        )
        handle.flush()
        os.fsync(handle.fileno())


def _read_audit_records(audit_path: Path) -> list[dict[str, Any]]:
    if not audit_path.exists():
        return []
    records: list[dict[str, Any]] = []
    with audit_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            value = json.loads(line)
            if isinstance(value, dict):
                records.append(value)
    return records
