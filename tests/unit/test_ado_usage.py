from __future__ import annotations

import json
import os
import sys
import tarfile
import threading
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

from src.core import ado_usage
from src.core.ado_client import ADOClient
from src.core.exceptions import CredentialExpired, QueryError, QueryTimeoutError
from src.core.support_bundle import build_support_bundle


def _client(progress: bool, timeout: int = 1) -> ADOClient:
    client = object.__new__(ADOClient)
    client.show_progress = progress
    client.timeout = timeout
    client.slow_warning_seconds = 15
    client.progress_poll_seconds = 0.01
    client.progress_stream = StringIO()
    client.auth_method = "pat"
    client._headers = lambda: {}
    client._session = Mock()
    client._rest_base_url = "https://example.test/_apis/wit/"
    client._odata_base_url = "https://example.test/_odata/"
    return client


def _response(status: int = 200, headers: dict[str, str] | None = None) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response.headers.update(headers or {})
    response._content = b'{"workItems":[]}'
    return response


def _rows(folder: Path) -> list[dict]:
    path = folder / f"{datetime.now(timezone.utc).date()}-{os.getpid()}.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()]


@pytest.mark.parametrize("progress", [False, True])
def test_requests_record_exact_wiql_and_allowlisted_headers(progress: bool, isolate_ado_usage: Path) -> None:
    client = _client(progress)
    wiql = "SELECT [System.Id]\nFROM WorkItems WHERE [System.Title] = 'casey'"
    client._session.request.return_value = _response(headers={
        "Retry-After": "7", "X-RateLimit-Resource": "workitems",
        "X-RateLimit-Limit": "10", "X-RateLimit-Remaining": "3",
        "X-RateLimit-Reset": "20", "X-RateLimit-Delay": "4",
        "X-RateLimit-Cost": "2", "X-RateLimit-Unknown": "private",
        "Authorization": "private", "Location": "private",
    })
    ado_usage.set_command("gather")
    assert client.execute_wiql(wiql) == []
    row = _rows(isolate_ado_usage)[0]
    assert set(row) == {"time", "who", "query", "kind", "ms", "status", "headers"}
    assert datetime.fromisoformat(row["time"]).utcoffset() == timedelta(0)
    assert row["who"] == "vertex gather"
    assert row["query"] == wiql and row["kind"] == "wiql"
    assert isinstance(row["ms"], int) and row["ms"] >= 0
    assert row["status"] == 200
    assert row["headers"] == {
        "Retry-After": "7", "X-RateLimit-Resource": "workitems",
        "X-RateLimit-Limit": "10", "X-RateLimit-Remaining": "3",
        "X-RateLimit-Reset": "20", "X-RateLimit-Delay": "4", "X-RateLimit-Cost": "2",
    }
    assert "private" not in json.dumps(row) and "example.test" not in json.dumps(row)


@pytest.mark.parametrize("progress", [False, True])
def test_non_wiql_records_fixed_kinds_not_urls_or_filters(progress: bool, isolate_ado_usage: Path) -> None:
    client = _client(progress)
    client._session.request.return_value = _response()
    client.query_work_items("Title eq 'private'")
    client.probe_rest_batch([123])
    client.get_saved_query("private")
    rows = _rows(isolate_ado_usage)
    assert [row["kind"] for row in rows] == ["odata", "workitemsbatch", "other"]
    assert all(row["query"] is None and "headers" not in row for row in rows)
    assert "private" not in json.dumps(rows) and "example.test" not in json.dumps(rows)


@pytest.mark.parametrize("progress", [False, True])
@pytest.mark.parametrize(("outcome", "status"), [
    (400, 400), (401, 401), (408, "timeout"), (504, "timeout"),
    (requests.Timeout("private"), "timeout"), (requests.ConnectionError("private"), "error"),
    (QueryTimeoutError("private"), "timeout"),
])
def test_request_failures_are_recorded_once(progress: bool, outcome: object, status: object, isolate_ado_usage: Path) -> None:
    client = _client(progress)
    if isinstance(outcome, int):
        client._session.request.return_value = _response(outcome, {"Retry-After": "9"})
    else:
        client._session.request.side_effect = outcome
    with pytest.raises((CredentialExpired, QueryError, QueryTimeoutError, requests.RequestException)):
        client._request_json("GET", "https://example.test/private")
    row = _rows(isolate_ado_usage)[0]
    assert row["status"] == status
    assert row["query"] is None and row["kind"] == "other"
    assert "private" not in json.dumps(row)
    if isinstance(outcome, int):
        assert row["headers"] == {"Retry-After": "9"}


def test_late_worker_reply_does_not_add_a_second_line(isolate_ado_usage: Path) -> None:
    client = _client(True, timeout=0)
    started = threading.Event()
    release = threading.Event()
    finished = threading.Event()

    def request(*args, **kwargs):
        started.set()
        release.wait(2)
        finished.set()
        return _response()

    client._session.request.side_effect = request
    with pytest.raises(QueryTimeoutError):
        client._request_json("GET", "https://example.test/private")
    assert started.wait(1)
    assert len(_rows(isolate_ado_usage)) == 1
    release.set()
    assert finished.wait(1)
    assert len(_rows(isolate_ado_usage)) == 1
    assert _rows(isolate_ado_usage)[0]["status"] == "timeout"


def test_command_script_fallback_and_cleanup(isolate_ado_usage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    old = isolate_ado_usage / "2000-01-01-999.jsonl"
    boundary = isolate_ado_usage / f"{datetime.now(timezone.utc).date() - timedelta(days=90)}-999.jsonl"
    malformed = isolate_ado_usage / "unrelated.jsonl"
    outside = isolate_ado_usage.parent / "2000-01-01-123.jsonl"
    isolate_ado_usage.mkdir()
    for path in (old, boundary, malformed, outside):
        path.write_text("sentinel")
    monkeypatch.setattr(sys, "argv", ["/folder/script.py", "private-argument"])
    ado_usage.record(kind="other", ms=0, status=200)
    monkeypatch.setattr(sys, "argv", [""])
    ado_usage.record(kind="other", ms=0, status=200)
    monkeypatch.setattr(sys, "argv", ["-"])
    ado_usage.record(kind="other", ms=0, status=200)
    monkeypatch.setattr(sys, "argv", ["-c"])
    ado_usage.record(kind="other", ms=0, status=200)
    rows = _rows(isolate_ado_usage)
    assert [row["who"] for row in rows] == ["script.py", "python-inline", "python-inline", "python-inline"]
    assert not old.exists() and boundary.exists() and malformed.exists() and outside.exists()
    assert "private-argument" not in json.dumps(rows)


def test_failed_write_warns_once_and_never_fails_request(isolate_ado_usage: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    client = _client(False)
    client._session.request.return_value = _response()
    def fail(*args, **kwargs):
        raise OSError("private path")
    monkeypatch.setattr(Path, "mkdir", fail)
    for _ in range(2):
        assert client._request_json("GET", "https://example.test") == {"workItems": []}
    stderr = capsys.readouterr().err
    assert stderr.count("ADO usage") == 1
    assert "private path" not in stderr


def test_cleanup_failure_warns_once_but_still_writes(isolate_ado_usage: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    isolate_ado_usage.mkdir()
    invalid = isolate_ado_usage / "not-a-date-123.jsonl"
    old = isolate_ado_usage / "2000-01-01-123.jsonl"
    invalid.write_text("keep")
    old.write_text("keep")
    original = Path.unlink

    def fail(path, *args, **kwargs):
        if path == old:
            raise OSError("private path")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail)
    ado_usage.record(kind="other", ms=0, status=200)
    ado_usage.record(kind="other", ms=0, status=200)
    assert invalid.exists() and old.exists()
    assert len(_rows(isolate_ado_usage)) == 2
    stderr = capsys.readouterr().err
    assert stderr.count("ADO usage") == 1 and "private path" not in stderr


def test_record_never_raises_for_bad_headers(isolate_ado_usage: Path, capsys) -> None:
    class BrokenHeaders:
        def items(self):
            raise RuntimeError("private header failure")

    for _ in range(2):
        ado_usage.record(kind="other", ms=0, status=200, headers=BrokenHeaders())
    assert capsys.readouterr().err.count("ADO usage") == 1
    assert not isolate_ado_usage.exists()


def test_record_never_raises_when_warning_stderr_fails(isolate_ado_usage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class BrokenStderr:
        def __init__(self):
            self.calls = 0

        def write(self, text):
            self.calls += 1
            raise RuntimeError("private stderr failure")

    stderr = BrokenStderr()
    with monkeypatch.context() as patch:
        patch.setattr(sys, "stderr", stderr)
        patch.setattr(Path, "mkdir", Mock(side_effect=OSError("private path")))
        for _ in range(2):
            ado_usage.record(kind="other", ms=0, status=200)
    assert stderr.calls == 1


@pytest.mark.parametrize("status", [200, 400])
def test_client_header_lookup_never_masks_response(status: int, isolate_ado_usage: Path) -> None:
    class BrokenResponse:
        status_code = status
        text = "private response"

        @property
        def headers(self):
            raise RuntimeError("private header failure")

        def json(self):
            return {"workItems": []}

    client = _client(False)
    client._session.request.return_value = BrokenResponse()
    if status == 200:
        assert client._request_json("GET", "https://example.test") == {"workItems": []}
    else:
        with pytest.raises(QueryError, match="status 400"):
            client._request_json("GET", "https://example.test")
    row = _rows(isolate_ado_usage)[0]
    assert row["status"] == status and "headers" not in row


def test_support_bundle_does_not_collect_usage(isolate_ado_usage: Path, tmp_path: Path) -> None:
    ado_usage.record(kind="wiql", query="private search text", ms=0, status=200)
    programs = tmp_path / "programs"
    (programs / "example").mkdir(parents=True)
    bundle = build_support_bundle("example", programs_root=programs)
    with tarfile.open(bundle.bundle_path) as archive:
        names = archive.getnames()
        assert not any("usage" in name or "jsonl" in name and "ado" in name for name in names)
        assert all(b"private search text" not in archive.extractfile(name).read() for name in names)


def test_cli_sets_command_before_sources_early_return(monkeypatch: pytest.MonkeyPatch, isolate_ado_usage: Path) -> None:
    import cli
    from types import SimpleNamespace

    seen = []
    monkeypatch.setattr(cli, "set_ado_usage_command", seen.append)
    cli.main(SimpleNamespace(invoked_subcommand="sources"), False, None, False, "")
    assert seen == ["sources"]
    ado_usage.set_command(None)
    ado_usage.record(kind="other", ms=0, status=200)
    assert _rows(isolate_ado_usage)[0]["who"] == "vertex"


def test_missing_home_folder_never_fails_the_caller(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def no_home() -> Path:
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(ado_usage, "_usage_dir", None)
    monkeypatch.setattr(ado_usage.Path, "home", staticmethod(no_home))
    ado_usage.record(kind="other", ms=0, status=200)
    assert "could not be written" in capsys.readouterr().err
