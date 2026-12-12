"""ADO transport capability contract after the interactive write guard."""

from __future__ import annotations

from pathlib import Path

from src.core.ado_client import ADOClient


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_wiql_read_retry_enabled() -> None:
    client = object.__new__(ADOClient)
    adapter = client._build_session().get_adapter("https://example.com")
    assert adapter.max_retries.total == 5
    assert "GET" in adapter.max_retries.allowed_methods
    assert "POST" in adapter.max_retries.allowed_methods


def test_ado_client_has_no_mutation_transport() -> None:
    assert not hasattr(ADOClient, "_build_mutation_session")
    assert not hasattr(ADOClient, "create_saved_query")


def test_writer_has_no_direct_provider_transport() -> None:
    source = (REPO_ROOT / "src/m365/ado_writer.py").read_text(encoding="utf-8")
    assert "_mutation_session" not in source
    assert ".request(" not in source
