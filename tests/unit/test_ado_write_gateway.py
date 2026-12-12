from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
import requests

import src.core.ado_write_gateway as gateway
from src.core.ado_write_gateway import (
    AdoWriteOperation,
    AdoWriteRefused,
    canonical_operation_bytes,
    _dispatch_ado_write,
    operation_hash,
    dispatch_ado_write,
    _send_once,
    _scrub_response_credentials,
    _default_audit_path,
)
from src.core.exceptions import CredentialExpired, MutationOutcomeUnknown, QueryError


class _TTY:
    def __init__(self, *, tty: bool = True) -> None:
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty


class _Response:
    def __init__(self, *, status_code: int = 200, body: object | None = None) -> None:
        self.status_code = status_code
        self.text = json.dumps(body or {"id": 42, "rev": 1})
        self.headers: dict[str, str] = {}

    def json(self) -> object:
        return json.loads(self.text)


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("org", ""),
        ("method", "PATCH"),
        ("url_path", "workitems/1?api-version=7.1"),
        ("resource_type", "query"),
        ("request_body", None),
    ),
)
def test_operation_rejects_unqualified_shape(field: str, value: object) -> None:
    values = {
        "org": "fabrikam",
        "project": "program",
        "resource_type": "work_item",
        "resource_id": None,
        "method": "POST",
        "url_path": "workitems/$Task?api-version=7.1",
        "content_type": "application/json-patch+json",
        "old_values": None,
        "new_values": (("System.Title", "Synthetic task"),),
        "request_body": [
            {"op": "add", "path": "/fields/System.Title", "value": "Synthetic task"}
        ],
    }
    values[field] = value
    with pytest.raises((ValueError, AdoWriteRefused)):
        AdoWriteOperation(**values)


def _operation() -> AdoWriteOperation:
    return AdoWriteOperation(
        org="fabrikam",
        project="program",
        resource_type="work_item",
        resource_id=None,
        method="POST",
        url_path="workitems/$Task?api-version=7.1",
        content_type="application/json-patch+json",
        old_values=None,
        new_values=(("System.Title", "Synthetic task"),),
        request_body=(
            {"op": "add", "path": "/fields/System.Title", "value": "Synthetic task"},
        ),
    )


def test_canonical_operation_bytes_are_stable_and_hash_exact_bytes() -> None:
    operation = _operation()

    assert canonical_operation_bytes(operation) == canonical_operation_bytes(_operation())
    assert operation_hash(operation) == operation_hash(_operation())
    assert b'": "' not in canonical_operation_bytes(operation)
    assert b"\n" not in canonical_operation_bytes(operation)


def test_public_gateway_uses_hidden_getpass_and_live_tty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    operation = _operation()
    hash_prompts: list[str] = []
    pat_prompts: list[str] = []
    sent: list[object] = []
    monkeypatch.setenv("VERTEX_DB_PATH", str(tmp_path / "vertex-db"))
    monkeypatch.setattr(gateway.sys, "stdin", _TTY())
    monkeypatch.setattr(gateway.sys, "stdout", _TTY())
    monkeypatch.setattr(
        gateway,
        "input",
        lambda prompt: hash_prompts.append(prompt)
        or operation_hash(operation)[:8],
        raising=False,
    )
    monkeypatch.setattr(
        gateway,
        "getpass",
        lambda prompt: pat_prompts.append(prompt) or "secret",
    )
    monkeypatch.setattr(
        gateway,
        "_send_once",
        lambda **kwargs: sent.append(kwargs) or _Response(),
    )

    dispatch_ado_write(operation)

    assert len(hash_prompts) == 1
    assert pat_prompts == ["ADO write PAT (one-time, hidden): "]
    assert len(sent) == 1


@pytest.mark.parametrize(
    ("stdin_tty", "stdout_tty"),
    ((False, True), (True, False), (False, False)),
)
def test_non_tty_refuses_before_prompt_or_transport(
    tmp_path: Path, stdin_tty: bool, stdout_tty: bool
) -> None:
    prompted: list[str] = []
    sent: list[object] = []

    with pytest.raises(AdoWriteRefused, match="TTY"):
        _dispatch_ado_write(
            _operation(),
            stdin=_TTY(tty=stdin_tty),
            stdout=_TTY(tty=stdout_tty),
            prompt_hash=lambda prompt: prompted.append(prompt) or "",
            prompt_pat=lambda prompt: prompted.append(prompt) or "",
            audit_path=tmp_path / "audit.jsonl",
            transport=lambda **kwargs: sent.append(kwargs) or _Response(),
        )

    assert prompted == []
    assert sent == []


@pytest.mark.parametrize("pat", ("", " ", "\t"))
def test_empty_hidden_pat_refuses_before_transport(
    tmp_path: Path, pat: str
) -> None:
    sent: list[object] = []
    operation = _operation()

    with pytest.raises(AdoWriteRefused, match="PAT"):
        _dispatch_ado_write(
            operation,
            stdin=_TTY(),
            stdout=_TTY(),
            prompt_hash=lambda _prompt: operation_hash(operation)[:8],
            prompt_pat=lambda _prompt: pat,
            audit_path=tmp_path / "audit.jsonl",
            transport=lambda **kwargs: sent.append(kwargs) or _Response(),
        )

    assert sent == []


@pytest.mark.parametrize("prefix", ("", "123", "zzzzzzzz", "ffffffff"))
def test_invalid_hash_prefix_refuses_without_pat_prompt(
    tmp_path: Path, prefix: str
) -> None:
    pat_prompts: list[str] = []

    with pytest.raises(AdoWriteRefused, match="approval hash"):
        _dispatch_ado_write(
            _operation(),
            stdin=_TTY(),
            stdout=_TTY(),
            prompt_hash=lambda _prompt: prefix,
            prompt_pat=lambda prompt: pat_prompts.append(prompt) or "secret",
            audit_path=tmp_path / "audit.jsonl",
            transport=lambda **_kwargs: _Response(),
        )

    assert pat_prompts == []


def test_exact_bytes_are_consumed_before_one_transport_call(tmp_path: Path) -> None:
    operation = _operation()
    audit_path = tmp_path / "security" / "ado-write-audit.jsonl"
    observed_records: list[dict[str, Any]] = []

    def transport(**kwargs: Any) -> _Response:
        records = [
            json.loads(line)
            for line in audit_path.read_text(encoding="utf-8").splitlines()
        ]
        observed_records.extend(records)
        assert records[-1]["kind"] == "consumed"
        assert kwargs["data"] == json.dumps(
            operation.request_body,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
        assert kwargs["method"] == operation.method
        assert kwargs["allow_redirects"] is False
        assert kwargs["headers"]["Authorization"].startswith("Basic ")
        return _Response()

    result = _dispatch_ado_write(
        operation,
        stdin=_TTY(),
        stdout=_TTY(),
        prompt_hash=lambda _prompt: operation_hash(operation)[:8].upper(),
        prompt_pat=lambda _prompt: "secret",
        audit_path=audit_path,
        transport=transport,
    )

    assert result.response == {"id": 42, "rev": 1}
    assert [record["kind"] for record in json.loads(
        f"[{','.join(audit_path.read_text(encoding='utf-8').splitlines())}]"
    )] == ["consumed", "outcome"]
    assert observed_records[-1]["kind"] == "consumed"
    assert "secret" not in audit_path.read_text(encoding="utf-8")
    assert "Authorization" not in audit_path.read_text(encoding="utf-8")


def test_response_authorization_header_is_scrubbed() -> None:
    headers = requests.structures.CaseInsensitiveDict(
        {"Authorization": "Basic secret"}
    )
    response = type(
        "_ResponseWithRequest",
        (),
        {"request": type("_Prepared", (), {"headers": headers})()},
    )()

    _scrub_response_credentials(response)

    assert "Authorization" not in headers


def test_operation_hash_is_single_use(tmp_path: Path) -> None:
    operation = _operation()
    sent = 0

    def transport(**_kwargs: Any) -> _Response:
        nonlocal sent
        sent += 1
        return _Response()

    common = {
        "stdin": _TTY(),
        "stdout": _TTY(),
        "prompt_hash": lambda _prompt: operation_hash(operation)[:8],
        "prompt_pat": lambda _prompt: "secret",
        "audit_path": tmp_path / "audit.jsonl",
        "transport": transport,
    }
    _dispatch_ado_write(operation, **common)
    with pytest.raises(AdoWriteRefused, match="already consumed"):
        _dispatch_ado_write(operation, **common)

    assert sent == 1


def test_concurrent_consumers_send_at_most_once(tmp_path: Path) -> None:
    operation = _operation()
    sent = 0

    def transport(**_kwargs: Any) -> _Response:
        nonlocal sent
        sent += 1
        return _Response()

    def dispatch() -> object:
        try:
            return _dispatch_ado_write(
                operation,
                stdin=_TTY(),
                stdout=_TTY(),
                prompt_hash=lambda _prompt: operation_hash(operation)[:8],
                prompt_pat=lambda _prompt: "secret",
                audit_path=tmp_path / "audit.jsonl",
                transport=transport,
            )
        except AdoWriteRefused:
            return None

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _index: dispatch(), range(2)))

    assert sum(result is not None for result in results) == 1
    assert sent == 1


@pytest.mark.parametrize(
    ("elapsed", "allowed"),
    ((timedelta(minutes=9, seconds=59), True), (timedelta(minutes=10), False)),
)
def test_hash_approval_expires_at_ten_minutes(
    tmp_path: Path, elapsed: timedelta, allowed: bool
) -> None:
    operation = _operation()
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    times = iter((start, start + elapsed, start + elapsed))
    sent: list[object] = []
    prompt_pat = lambda _prompt: "secret"

    if allowed:
        _dispatch_ado_write(
            operation,
            stdin=_TTY(),
            stdout=_TTY(),
            prompt_hash=lambda _prompt: operation_hash(operation)[:8],
            prompt_pat=prompt_pat,
            now=lambda: next(times),
            audit_path=tmp_path / "audit.jsonl",
            transport=lambda **kwargs: sent.append(kwargs) or _Response(),
        )
        assert len(sent) == 1
    else:
        with pytest.raises(AdoWriteRefused, match="expired"):
            _dispatch_ado_write(
                operation,
                stdin=_TTY(),
                stdout=_TTY(),
                prompt_hash=lambda _prompt: operation_hash(operation)[:8],
                prompt_pat=prompt_pat,
                now=lambda: next(times),
                audit_path=tmp_path / "audit.jsonl",
                transport=lambda **kwargs: sent.append(kwargs) or _Response(),
            )
        assert sent == []


def test_changed_descriptor_does_not_match_approved_hash(tmp_path: Path) -> None:
    original = _operation()
    changed = replace(
        original,
        request_body=(
            {"op": "add", "path": "/fields/System.Title", "value": "Changed"},
        ),
    )

    with pytest.raises(AdoWriteRefused, match="approval hash"):
        _dispatch_ado_write(
            changed,
            stdin=_TTY(),
            stdout=_TTY(),
            prompt_hash=lambda _prompt: operation_hash(original)[:8],
            prompt_pat=lambda _prompt: "secret",
            audit_path=tmp_path / "audit.jsonl",
            transport=lambda **_kwargs: _Response(),
        )


@pytest.mark.parametrize("status", (101, 301, 307, 408, 500, 503, 504))
def test_ambiguous_http_status_has_no_retry(
    tmp_path: Path, status: int
) -> None:
    operation = _operation()
    sent = 0

    def transport(**_kwargs: Any) -> _Response:
        nonlocal sent
        sent += 1
        return _Response(status_code=status)

    with pytest.raises(MutationOutcomeUnknown):
        _dispatch_ado_write(
            operation,
            stdin=_TTY(),
            stdout=_TTY(),
            prompt_hash=lambda _prompt: operation_hash(operation)[:8],
            prompt_pat=lambda _prompt: "secret",
            audit_path=tmp_path / "audit.jsonl",
            transport=transport,
        )
    assert sent == 1


@pytest.mark.parametrize("status", (400, 403, 404, 409, 429))
def test_definite_rejection_has_no_retry(tmp_path: Path, status: int) -> None:
    operation = _operation()
    sent = 0

    def transport(**_kwargs: Any) -> _Response:
        nonlocal sent
        sent += 1
        return _Response(status_code=status)

    with pytest.raises(QueryError):
        _dispatch_ado_write(
            operation,
            stdin=_TTY(),
            stdout=_TTY(),
            prompt_hash=lambda _prompt: operation_hash(operation)[:8],
            prompt_pat=lambda _prompt: "secret",
            audit_path=tmp_path / "audit.jsonl",
            transport=transport,
        )
    assert sent == 1


@pytest.mark.parametrize(
    ("error", "message"),
    (
        (TimeoutError("timeout"), "timeout"),
        (requests.ConnectionError("connection"), "transport failure"),
    ),
)
def test_transport_failure_is_uncertain(
    tmp_path: Path, error: BaseException, message: str
) -> None:
    operation = _operation()

    with pytest.raises(MutationOutcomeUnknown, match=message):
        _dispatch_ado_write(
            operation,
            stdin=_TTY(),
            stdout=_TTY(),
            prompt_hash=lambda _prompt: operation_hash(operation)[:8],
            prompt_pat=lambda _prompt: "secret",
            audit_path=tmp_path / "audit.jsonl",
            transport=lambda **_kwargs: (_ for _ in ()).throw(error),
        )


def test_unauthorized_response_is_typed(tmp_path: Path) -> None:
    operation = _operation()

    with pytest.raises(CredentialExpired):
        _dispatch_ado_write(
            operation,
            stdin=_TTY(),
            stdout=_TTY(),
            prompt_hash=lambda _prompt: operation_hash(operation)[:8],
            prompt_pat=lambda _prompt: "secret",
            audit_path=tmp_path / "audit.jsonl",
            transport=lambda **_kwargs: _Response(status_code=401),
        )


@pytest.mark.parametrize("body", ([], "payload", None))
def test_invalid_success_body_is_uncertain(
    tmp_path: Path, body: object
) -> None:
    operation = _operation()
    response = _Response()
    response.json = lambda: body  # type: ignore[method-assign]

    with pytest.raises(MutationOutcomeUnknown, match="not an object"):
        _dispatch_ado_write(
            operation,
            stdin=_TTY(),
            stdout=_TTY(),
            prompt_hash=lambda _prompt: operation_hash(operation)[:8],
            prompt_pat=lambda _prompt: "secret",
            audit_path=tmp_path / "audit.jsonl",
            transport=lambda **_kwargs: response,
        )


def test_send_once_uses_one_session_request(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, object]] = []

    class _Session:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def request(self, **kwargs):
            calls.append(kwargs)
            return _Response()

    monkeypatch.setattr(requests, "Session", _Session)
    result = _send_once(method="POST", url="https://example.test")

    assert result.status_code == 200
    assert calls == [{"method": "POST", "url": "https://example.test"}]


def test_default_audit_path_honors_selected_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VERTEX_DB_PATH", str(tmp_path / "vertex-db"))
    assert _default_audit_path() == (
        tmp_path / "vertex-db" / "security" / "ado-write-audit.jsonl"
    )
