from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import portalocker

from src.core.jsonl_utils import parse_jsonl_line

_SCHEMA_VERSION = "3.0"
_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")


@dataclass(frozen=True, slots=True)
class OwnerApproval:
    approval_id: str
    item_id: str
    item_revision: int
    digest: str
    reply_id: str
    approved_by_os_principal: str
    approved_at: datetime
    rejected_reply_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        for name in (
            "approval_id",
            "item_id",
            "digest",
            "reply_id",
            "approved_by_os_principal",
        ):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be non-empty text.")
        if (
            isinstance(self.item_revision, bool)
            or not isinstance(self.item_revision, int)
            or self.item_revision <= 0
        ):
            raise ValueError("item_revision must be a positive integer.")
        if _SHA256_RE.fullmatch(self.digest) is None:
            raise ValueError("digest must be a lowercase SHA-256 value.")
        if self.approved_at.tzinfo is None or self.approved_at.utcoffset() is None:
            raise ValueError("approved_at must include a timezone.")
        if any(
            not isinstance(value, str) or not value.strip()
            for value in self.rejected_reply_ids
        ):
            raise ValueError("rejected_reply_ids must contain non-empty IDs.")


def append_owner_approval(path: Path, approval: OwnerApproval) -> bool:
    payload = _to_payload(approval)
    path.parent.mkdir(parents=True, exist_ok=True)
    with portalocker.Lock(
        str(path), mode="a+", timeout=5, encoding="utf-8"
    ) as handle:
        handle.seek(0)
        for number, line in enumerate(iter(handle.readline, ""), 1):
            existing = _decode(line, number)
            if existing.get("approval_id") != approval.approval_id:
                continue
            if existing == payload:
                return False
            raise ValueError(
                f"approval_id {approval.approval_id!r} is already bound."
            )
        handle.seek(0, os.SEEK_END)
        handle.write(
            json.dumps(
                payload,
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            )
            + "\n"
        )
        handle.flush()
        os.fsync(handle.fileno())
    return True


def load_owner_approvals(path: Path) -> tuple[OwnerApproval, ...]:
    if not path.exists():
        return ()
    with path.open(encoding="utf-8") as handle:
        records = tuple(_decode(line, number) for number, line in enumerate(handle, 1))
    return tuple(
        _from_payload(record)
        for record in records
        if "reply_id" in record
    )


def current_owner_approval(
    approvals: tuple[OwnerApproval, ...],
    *,
    item_id: str,
    item_revision: int,
    digest: str,
) -> OwnerApproval | None:
    current = None
    for approval in approvals:
        if (
            approval.item_id == item_id
            and approval.item_revision == item_revision
            and approval.digest == digest
        ):
            current = approval
    return current


def _decode(line: str, number: int) -> dict[str, Any]:
    try:
        payload = parse_jsonl_line(line)
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid approval JSONL record at line {number}.") from error
    if not isinstance(payload, dict):
        raise ValueError(f"Approval record at line {number} must be an object.")
    if "reply_id" not in payload:
        return payload
    if payload.get("schema_version") != _SCHEMA_VERSION:
        raise ValueError("Approval records require schema_version 3.0.")
    return payload


def _to_payload(approval: OwnerApproval) -> dict[str, Any]:
    return {
        "schema_version": _SCHEMA_VERSION,
        "approval_id": approval.approval_id,
        "item_id": approval.item_id,
        "item_revision": approval.item_revision,
        "digest": approval.digest,
        "reply_id": approval.reply_id,
        "approved_by_os_principal": approval.approved_by_os_principal,
        "approved_at": approval.approved_at.astimezone(timezone.utc).isoformat().replace(
            "+00:00", "Z"
        ),
        "rejected_reply_ids": list(approval.rejected_reply_ids),
    }


def _from_payload(payload: dict[str, Any]) -> OwnerApproval:
    try:
        approved_at = datetime.fromisoformat(
            str(payload["approved_at"]).replace("Z", "+00:00")
        )
        rejected = payload["rejected_reply_ids"]
        if not isinstance(rejected, list):
            raise TypeError
        return OwnerApproval(
            approval_id=str(payload["approval_id"]),
            item_id=str(payload["item_id"]),
            item_revision=int(payload["item_revision"]),
            digest=str(payload["digest"]),
            reply_id=str(payload["reply_id"]),
            approved_by_os_principal=str(payload["approved_by_os_principal"]),
            approved_at=approved_at,
            rejected_reply_ids=tuple(str(value) for value in rejected),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("Owner approval record is invalid.") from error
