from __future__ import annotations

from typing import Any

import requests

from src.core.exceptions import CredentialExpired, MutationOutcomeUnknown, QueryError
from src.m365.ado_writer import ADOWriter


def install_legacy_write_transport(monkeypatch: Any) -> None:
    def dispatch(
        writer: ADOWriter,
        method: str,
        url_path: str,
        *,
        json_body: Any,
        content_type: str,
    ) -> dict[str, Any]:
        session = writer._client._mutation_session
        try:
            response = session.request(
                method,
                f"{writer._client._rest_base_url}{url_path}",
                headers=writer._client._headers(),
                timeout=writer._client.timeout,
                json=json_body,
                allow_redirects=False,
            )
        except (requests.RequestException, ConnectionError, OSError) as error:
            raise MutationOutcomeUnknown(
                "ADO write outcome unknown after transport failure."
            ) from error
        status = int(response.status_code)
        if status == 401:
            raise CredentialExpired(
                "ADO write returned 401 Unauthorized.",
                auth_method="pat",
                connector="ADO",
            )
        if status == 408 or status < 200 or 300 <= status < 400 or status >= 500:
            raise MutationOutcomeUnknown(
                f"ADO write outcome unknown after HTTP {status}."
            )
        if status == 429 or 400 <= status < 500:
            raise QueryError(f"ADO write failed with status {status}.")
        if not getattr(response, "text", ""):
            return {}
        try:
            body = response.json()
        except ValueError as error:
            raise MutationOutcomeUnknown(
                "ADO write response is not valid JSON."
            ) from error
        if not isinstance(body, dict):
            raise MutationOutcomeUnknown("ADO write response is not an object.")
        return body

    monkeypatch.setattr(ADOWriter, "_dispatch_write_operation", dispatch)
