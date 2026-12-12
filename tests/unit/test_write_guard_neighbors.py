from __future__ import annotations

import pytest

from src.core.ado_client import ADOClient
from src.core.exceptions import QueryError
from src.core.kusto_client import KustoClient
from src.m365.agency_bridge import AgencyBridge


@pytest.mark.parametrize(
    ("method", "url"),
    (
        (
            "POST",
            "https://dev.azure.com/fabrikam/program/_apis/wit/workitemsbatch?api-version=7.1",
        ),
        (
            "POST",
            "https://dev.azure.com/fabrikam/program/_apis/wit/wiql?api-version=7.1",
        ),
        (
            "POST",
            "https://dev.azure.com/fabrikam/program/_apis/wit/queries/Shared/Vertex"
            "?api-version=7.1&validateWiqlOnly=true",
        ),
        ("GET", "https://dev.azure.com/fabrikam/program/_apis/wit/workitems/1"),
    ),
)
def test_ado_client_admits_only_enumerated_read_requests(method: str, url: str) -> None:
    client = object.__new__(ADOClient)
    client._require_read_request(method, url)


@pytest.mark.parametrize(
    ("method", "url"),
    (
        ("PATCH", "https://dev.azure.com/fabrikam/program/_apis/wit/workitems/1"),
        (
            "POST",
            "https://dev.azure.com/fabrikam/program/_apis/wit/queries/Shared?api-version=7.1",
        ),
        (
            "POST",
            "https://dev.azure.com/fabrikam/program/_apis/wit/workitems/$Task?api-version=7.1",
        ),
    ),
)
def test_ado_client_refuses_mutation_and_unenumerated_post(
    method: str, url: str
) -> None:
    client = object.__new__(ADOClient)
    with pytest.raises(QueryError, match="read-only"):
        client._require_read_request(method, url)


def test_kusto_refuses_management_command_before_client_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = KustoClient()
    monkeypatch.setattr(
        client,
        "_get_or_create_client",
        lambda _cluster: (_ for _ in ()).throw(AssertionError("client accessed")),
    )

    with pytest.raises(QueryError, match="management commands"):
        client.execute_with_schema("cluster", "database", "  .drop table Synthetic")


@pytest.mark.parametrize("tool", ("list_incidents", "get_incident"))
def test_agency_icm_read_tools_are_static(tool: str) -> None:
    bridge = AgencyBridge(runner=lambda *_args, **_kwargs: None)
    assert bridge._is_allowed_tool("icm", tool)


@pytest.mark.parametrize(
    "tool",
    (
        "create_incident",
        "update_incident",
        "delete_incident",
        "add_comment",
        "upload_attachment",
    ),
)
def test_agency_icm_write_tools_are_refused(tool: str) -> None:
    bridge = AgencyBridge(runner=lambda *_args, **_kwargs: None)
    assert not bridge._is_allowed_tool("icm", tool)
