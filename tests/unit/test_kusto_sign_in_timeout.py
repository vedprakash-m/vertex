from __future__ import annotations

import pytest

pytest.importorskip("azure.identity")
pytest.importorskip("azure.kusto.data")


def test_kusto_sign_in_waits_for_a_slow_azure_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    import azure.identity

    from src.core.kusto_client import KustoClient

    seen: dict[str, object] = {}

    class SlowCliCredential:
        def __init__(self, **kwargs: object) -> None:
            seen.update(kwargs)

        def get_token(self, *_scopes: str, **_kwargs: object) -> object:
            raise AssertionError("no sign-in in this test")

    monkeypatch.setattr(azure.identity, "DefaultAzureCredential", SlowCliCredential)

    KustoClient()._get_or_create_client("https://example.kusto.windows.net")

    assert seen["process_timeout"] == 120
