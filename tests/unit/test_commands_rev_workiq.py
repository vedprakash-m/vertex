from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

from typer.testing import CliRunner

import src.commands.rev as command
from src.m365.graph_mail_client import MailSearchPage, MailRecord


def test_tombstone_later_page_is_recorded_and_checkpoint_commits(tmp_path, monkeypatch) -> None:
    calls = []
    class Bridge:
        WORKIQ_TIMEOUT = 90
        def probe(self):
            return SimpleNamespace(available=True, has_workiq=True)
    class Client:
        def __init__(self, bridge): pass
        def search_emails(self, *, query, limit, cursor, timeout_seconds):
            calls.append(cursor)
            if cursor is None:
                return MailSearchPage((MailRecord(source_id="native", subject="Synthetic",
                    sender="", recipients=(), received_at="2026-11-01T00:00:00Z",
                    web_url="", preview="Synthetic"),), "next", "workiq")
            return MailSearchPage((MailRecord(source_id="native", subject="", sender="",
                recipients=(), received_at=None, web_url="", preview="", deleted=True),), None, "workiq")
    monkeypatch.setattr("src.m365.agency_bridge.AgencyBridge", Bridge)
    monkeypatch.setattr("src.m365.graph_mail_client.GraphMailClient", Client)
    monkeypatch.setattr(command, "load_program", lambda *args, **kwargs: None)
    monkeypatch.setattr(command, "_resolve_profile", lambda *args, **kwargs:
        command.RevRetrievalProfile(profile=command.REV_PROFILE_SEARCH_HYDRATE))
    args = ["run", "--program", "synthetic", "--mailbox", "operator@example.net",
            "--workiq-query", "status", "--programs-root", str(tmp_path)]
    runner = CliRunner()
    assert runner.invoke(command.app, args).exit_code == 1
    second = runner.invoke(command.app, args)
    assert second.exit_code == 0, second.output
    assert '"deletions_recorded": 1' in second.output
    assert '"quarantined": 0' in second.output
    third = runner.invoke(command.app, args)
    assert third.exit_code == 0, third.output
    assert calls == [None, "next"]


def test_rev_and_gather_share_authorized_workiq_capability_policy(tmp_path, monkeypatch) -> None:
    from src.commands import gather
    from src.m365 import workiq_retriever

    calls = []
    original = workiq_retriever.workiq_access_available

    def policy(capabilities, *, allow_cli=False):
        calls.append(allow_cli)
        return original(capabilities, allow_cli=allow_cli)

    monkeypatch.setattr(workiq_retriever, "workiq_access_available", policy)
    assert not policy(SimpleNamespace(available=True, has_workiq=False, has_workiq_cli=True))
    assert policy(SimpleNamespace(available=True, has_workiq=False, has_workiq_cli=True), allow_cli=True)
    calls.clear()

    class Bridge:
        WORKIQ_TIMEOUT = 90
        def probe(self):
            return SimpleNamespace(available=False, has_workiq=False, has_workiq_cli=False)

    monkeypatch.setattr("src.m365.agency_bridge.AgencyBridge", Bridge)
    monkeypatch.setattr(command, "load_program", lambda *args, **kwargs: None)
    result = CliRunner().invoke(command.app, [
        "run", "--program", "synthetic", "--mailbox", "operator@example.net",
        "--workiq-query", "status", "--programs-root", str(tmp_path),
    ])
    assert result.exit_code == 2
    assert calls == [False]
    calls.clear()
    from src.commands.gather_workiq_helpers import WorkIQQueryPlan
    from src.core.models_v2 import M365Config, Program
    monkeypatch.setattr(gather, "_build_workiq_query_plans", lambda **_: (WorkIQQueryPlan("one", "one"),))
    program = Program(schema_version="2.0", id="acme", name="Acme", m365=M365Config(enabled=True))
    import pytest
    with pytest.raises(Exception, match="WorkIQ access is unavailable"):
        gather._build_workiq_signals(program=program, program_id="acme",
            as_of=datetime(2026, 5, 10, tzinfo=timezone.utc), items=(), workstreams=(), bridge=Bridge)
    assert calls == []

def test_rev_cli_only_workiq_still_runs_when_connector_unavailable(tmp_path, monkeypatch) -> None:
    from src.m365.agency_bridge import AgencyCapabilities
    class Bridge:
        def probe(self):
            return AgencyCapabilities(available=False, has_workiq_cli=True)
        def ask_workiq(self, question, **kwargs):
            return {"emails": []}
    monkeypatch.setattr(command, "AgencyBridge", Bridge)
    monkeypatch.setattr(command, "load_program", lambda *args, **kwargs: None)
    result = CliRunner().invoke(command.app, ["run", "--program", "synthetic", "--mailbox",
        "operator@example.net", "--workiq", "--subject", "status", "--from-date", "2026-11-01",
        "--to-date", "2026-11-02", "--programs-root", str(tmp_path)])
    assert result.exit_code == 1, result.output
    assert "coverage_unverified:empty" in result.output
    assert "not available" not in result.output


def test_rev_windowed_cli_cursor_is_reported_incomplete_without_saving(tmp_path, monkeypatch) -> None:
    calls = []
    class Bridge:
        def probe(self):
            return SimpleNamespace(available=True, has_workiq=True, has_workiq_cli=True)
        def ask_workiq(self, question, **kwargs):
            calls.append(question)
            if "continuation cursor" not in question:
                return {"emails": [{"id": "native", "receivedDateTime": "2026-11-01T10:00:00Z"}],
                        "nextCursor": "next"}
            return {"emails": []}
    monkeypatch.setattr(command, "AgencyBridge", Bridge)
    monkeypatch.setattr(command, "load_program", lambda *args, **kwargs: None)
    args = ["run", "--program", "synthetic", "--mailbox", "operator@example.net",
            "--workiq", "--subject", "status", "--from-date", "2026-11-01",
            "--to-date", "2026-11-01", "--programs-root", str(tmp_path)]
    first = CliRunner().invoke(command.app, args)
    assert first.exit_code == 1, first.output
    assert "incomplete_coverage:continuation" in first.output
    state_file = tmp_path / "synthetic" / "ledger" / "candidates" / "rev_sync_states.json"
    assert not state_file.exists() or "next" not in state_file.read_text(encoding="utf-8")
    second = CliRunner().invoke(command.app, args)
    assert second.exit_code == 1, second.output
    assert len(calls) == 2
    assert "continuation cursor" not in calls[1]

def test_rev_run_workiq_uses_window_checkpoint_and_does_not_replay(
    tmp_path, monkeypatch,
) -> None:
    record = MailRecord(
        source_id="native-message",
        subject="Deployment completed",
        sender="fixture@example.net",
        recipients=(),
        received_at=datetime.now(timezone.utc).isoformat(),
        web_url="https://outlook.office.com/mail/native-message",
        preview="The rollout deployment completed successfully.",
        thread_id="native-thread",
        conversation_id="native-thread",
    )
    calls: list[tuple[str, str | None]] = []

    class Bridge:
        WORKIQ_TIMEOUT = 90

        def probe(self):
            return SimpleNamespace(available=True, has_workiq=True)

    class Client:
        def __init__(self, bridge):
            self.bridge = bridge

        def search_emails(self, *, query, limit, cursor, timeout_seconds):
            calls.append((query, cursor))
            if cursor is None:
                return MailSearchPage((record,), "cursor-2", "workiq")
            assert cursor == "cursor-2"
            return MailSearchPage((), None, "workiq")

    configured = SimpleNamespace(
        m365=SimpleNamespace(
            retrieval=SimpleNamespace(
                discovery_lookback_days=14,
                max_wall_clock_seconds=30,
            )
        )
    )
    monkeypatch.setattr("src.m365.agency_bridge.AgencyBridge", Bridge)
    monkeypatch.setattr("src.m365.graph_mail_client.GraphMailClient", Client)
    monkeypatch.setattr(command, "load_program", lambda *args, **kwargs: configured)
    monkeypatch.setattr(
        command,
        "_resolve_profile",
        lambda *args, **kwargs: command.RevRetrievalProfile(
            profile=command.REV_PROFILE_SEARCH_HYDRATE
        ),
    )

    args = [
        "run",
        "--program", "synthetic",
        "--mailbox", "operator@example.net",
        "--workiq-query", "deployment status",
        "--programs-root", str(tmp_path),
    ]
    runner = CliRunner()

    first = runner.invoke(command.app, args)
    second = runner.invoke(command.app, args)
    third = runner.invoke(command.app, args)

    assert first.exit_code == 1, first.output
    assert second.exit_code == 0, second.output
    assert third.exit_code == 0, third.output
    assert calls == [
        ("deployment status", None),
        ("deployment status", "cursor-2"),
    ]
    assert '"enumerated": 1' in first.output
    assert '"enumerated": 0' in second.output
    assert '"enumerated": 0' in third.output


def test_rev_run_workiq_reports_unavailable_provider(
    tmp_path, monkeypatch,
) -> None:
    class Bridge:
        WORKIQ_TIMEOUT = 90

        def probe(self):
            return SimpleNamespace(available=False, has_workiq=False)

    monkeypatch.setattr("src.m365.agency_bridge.AgencyBridge", Bridge)
    monkeypatch.setattr(command, "load_program", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        command,
        "_resolve_profile",
        lambda *args, **kwargs: command.RevRetrievalProfile(
            profile=command.REV_PROFILE_SEARCH_HYDRATE
        ),
    )

    result = CliRunner().invoke(command.app, [
        "run",
        "--program", "synthetic",
        "--mailbox", "operator@example.net",
        "--workiq-query", "deployment status",
        "--programs-root", str(tmp_path),
    ])

    assert result.exit_code == 2
    assert "WorkIQ access unavailable" in result.output


def test_rev_run_workiq_query_preserves_provider_access_denial(
    tmp_path, monkeypatch
) -> None:
    class Bridge:
        WORKIQ_TIMEOUT = 90

        def probe(self):
            return SimpleNamespace(available=True, has_workiq=True)

        def last_mcp_error(self):
            return "Access denied. Delegated scope is required."

    class Client:
        def __init__(self, bridge):
            self.bridge = bridge

        def search_emails(self, **kwargs):
            return MailSearchPage((), None, "workiq")

    monkeypatch.setattr("src.m365.agency_bridge.AgencyBridge", Bridge)
    monkeypatch.setattr("src.m365.graph_mail_client.GraphMailClient", Client)
    monkeypatch.setattr(command, "load_program", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        command,
        "_resolve_profile",
        lambda *args, **kwargs: command.RevRetrievalProfile(
            profile=command.REV_PROFILE_SEARCH_HYDRATE
        ),
    )

    result = CliRunner().invoke(command.app, [
        "run",
        "--program", "synthetic",
        "--mailbox", "operator@example.net",
        "--workiq-query", "deployment status",
        "--programs-root", str(tmp_path),
    ])

    assert result.exit_code == 1
    assert "provider_error:Access denied. Delegated scope is required." in result.output
