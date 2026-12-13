from __future__ import annotations

import json
import os
from pathlib import Path
import socket


if os.environ.get("VERTEX_MAGAZINE_TEST_HARNESS") == "1":
    from src.core import ado_client

    record_path = Path(os.environ["VERTEX_MAGAZINE_ADO_RECORD"])
    record_path.parent.mkdir(parents=True, exist_ok=True)
    record_path.touch(exist_ok=True)

    def _record(operation: str, **fields: object) -> None:
        row = {"operation": operation, **fields}
        with record_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, sort_keys=True) + "\n")

    class RecordedADOClient:
        def __init__(
            self,
            organization: str,
            project: str,
            **_kwargs: object,
        ) -> None:
            self.organization = organization
            self.project = project

        def get_work_items(
            self,
            ids: list[int],
            **_kwargs: object,
        ) -> list[dict[str, int]]:
            _record(
                "get_work_items",
                organization=self.organization,
                project=self.project,
                ids=list(ids),
            )
            return [{"id": item_id, "rev": 1} for item_id in ids]

        def __getattr__(self, operation: str):
            def blocked(*args, **kwargs):
                _record(
                    operation,
                    organization=self.organization,
                    project=self.project,
                )
                raise AssertionError(
                    "P0.5 PLACEHOLDER: ADO access is not allowed in the lane skeleton"
                )
            return blocked

    def _blocked_connect(*args, **kwargs):
        _record("network-connect")
        raise AssertionError(
            "P0.5 PLACEHOLDER: network access is not allowed in the lane skeleton"
        )

    ado_client.ADOClient = RecordedADOClient
    socket.socket.connect = _blocked_connect
    socket.socket.connect_ex = _blocked_connect
    socket.socket.send = _blocked_connect
    socket.socket.sendall = _blocked_connect
    socket.socket.sendto = _blocked_connect
    if hasattr(socket.socket, "sendmsg"):
        socket.socket.sendmsg = _blocked_connect

    downloads_dir = Path(os.environ["VERTEX_MAGAZINE_DOWNLOADS_DIR"])
    downloads_dir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault(
        "MAGAZINE_DOWNLOADS_DIR",
        str(downloads_dir),
    )
