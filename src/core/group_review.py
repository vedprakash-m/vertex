from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any
from uuid import uuid4

from src.core.journal import (
    PROGRAMS_ROOT, append_group_review, assert_review_tail_complete, load_latest_review_decisions,
    read_group_reviews, read_signals, review_lock,
)
from src.core.models_v2 import Signal
from src.core.signal_review import signal_needs_review
from src.core.store_factory import build_signal_store_for_program_id, resolve_sor_aware_backend


@dataclass(frozen=True, slots=True)
class GroupToken:
    id: str
    count: int
    digest: str


def _hash(value: object) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _meta(signal: Signal, *keys: str) -> str | None:
    for key in keys:
        value = (signal.metadata or {}).get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _identity(signal: Signal) -> tuple[str, str]:
    if signal.source == "vertex/catchup":
        return "record", signal.id
    series = _meta(signal, "series_master_id", "series_id")
    if series:
        return "meeting_series", series
    thread = (signal.thread_id or "").strip() or _meta(signal, "thread_id", "conversation_id")
    source_type = _meta(signal, "source_type")
    if thread and (signal.source.casefold() == "workiq/email" or (source_type and source_type.casefold() == "email")):
        return "email_thread", thread
    return "record", signal.id


def _group_id(program_id: str, kind: str, key: str) -> str:
    return _hash([program_id, kind, key])


def _digest(members: tuple[Signal, ...]) -> str:
    variants = {(s.id, s.text, s.workstream_id, (s.metadata or {}).get("label_unverified") is True)
                for s in members}
    return _hash(sorted(variants, key=lambda value: (value[0], value[1], value[2] or "", value[3])))


def _groups(program_id: str, programs_root: Path) -> dict[str, tuple[Signal, ...]]:
    store = build_signal_store_for_program_id(program_id, programs_root=programs_root)
    states = store.read_reviews(program_id)
    grouped: dict[str, list[Signal]] = {}
    for signal in store.read(program_id):
        if not signal_needs_review(signal, states):
            continue
        kind, key = _identity(signal)
        grouped.setdefault(_group_id(program_id, kind, key), []).append(signal)
    return {key: tuple(sorted(members, key=lambda entry: (entry.id, entry.timestamp, entry.text))) for key, members in grouped.items()}


def _ambiguous(groups: dict[str, tuple[Signal, ...]]) -> dict[str, set[str]]:
    locations: dict[str, set[str]] = {}
    variants: dict[tuple[str, str], set[tuple[str, str, bool]]] = {}
    for group_id, members in groups.items():
        for signal in members:
            locations.setdefault(signal.id, set()).add(group_id)
            variants.setdefault((group_id, signal.id), set()).add(
                (signal.text, signal.workstream_id or "", (signal.metadata or {}).get("label_unverified") is True)
            )
    return {
        group_id: {
            signal.id for signal in members
            if len(locations[signal.id]) > 1 or len(variants[(group_id, signal.id)]) > 1
        }
        for group_id, members in groups.items()
    }


def list_signal_groups(program_id: str, *, programs_root: Path = PROGRAMS_ROOT) -> list[dict[str, Any]]:
    groups = _groups(program_id, programs_root)
    ambiguous = _ambiguous(groups)
    rows = []
    for group_id, members in sorted(groups.items()):
        dates = [signal.timestamp for signal in members]
        workstreams = sorted({signal.workstream_id for signal in members if signal.workstream_id})
        rows.append({
            "id": group_id, "group_id": group_id, "digest": _digest(members),
            "subject": next((value for signal in members if (value := _meta(signal, "record_subject", "subject", "title"))), None),
            "sender_alias": next((value for signal in members if (value := _meta(signal, "sender_alias", "sender", "organizer"))), None),
            "start": min(dates).isoformat(), "end": max(dates).isoformat(),
            "count": len({s.id for s in members}), "workstream": workstreams[0] if len(workstreams) == 1 else None,
            "workstream_id": workstreams[0] if len(workstreams) == 1 else None, "workstreams": workstreams,
            "unverified_label_count": len({s.id for s in members if (s.metadata or {}).get("label_unverified") is True}),
            "ambiguous": bool(ambiguous[group_id]), "ambiguous_signal_ids": sorted(ambiguous[group_id]),
        })
    return rows


def parse_group_tokens(values: list[str]) -> tuple[GroupToken, ...]:
    tokens = []
    ids = set()
    for value in values:
        parts = value.split(":")
        if len(parts) != 3 or not all(parts):
            raise ValueError("Invalid group token; expected <id>:<count>:<digest>.")
        try:
            count = int(parts[1])
        except ValueError:
            raise ValueError("Invalid group token count.") from None
        if count <= 0 or parts[0] in ids:
            raise ValueError("Group tokens need a positive count and unique IDs.")
        ids.add(parts[0])
        tokens.append(GroupToken(parts[0], count, parts[2]))
    if not tokens:
        raise ValueError("At least one --group is required.")
    return tuple(tokens)


def _same_group_tokens(record: dict[str, Any], tokens: tuple[GroupToken, ...]) -> bool:
    return sorted((g["group_id"], len(g["members"]), g["digest"]) for g in record["groups"]) == sorted(
        (token.id, token.count, token.digest) for token in tokens
    )


def _refuse_sqlite(program_id: str, programs_root: Path) -> None:
    if resolve_sor_aware_backend(program_id, programs_root=programs_root) != "file":
        raise ValueError("Group review is file backend only; SQLite is not supported. Nothing was written.")


def validate_batch_id(value: object) -> str:
    if not isinstance(value, str) or re.fullmatch(r"[A-Za-z0-9._-]{1,64}", value) is None:
        raise ValueError("Invalid batch ID; expected 1 to 64 letters, digits, dot, dash or underscore.")
    return value


def _find_batch(program_id: str, programs_root: Path, batch_id: str) -> dict[str, Any] | None:
    return next((record for record in read_group_reviews(program_id, programs_root) if record["batch_id"] == batch_id), None)


def _group_record(group_id: str, members: tuple[Signal, ...]) -> dict[str, Any]:
    return {"group_id": group_id, "digest": _digest(members), "members": list(dict.fromkeys(signal.id for signal in members))}


def decide_groups(
    program_id: str, *, tokens: tuple[GroupToken, ...], decision: str, reviewer: str, note: str,
    batch_id: str | None = None, dry_run: bool = False, programs_root: Path = PROGRAMS_ROOT,
) -> tuple[str, bool]:
    batch_id = str(uuid4()) if batch_id is None else validate_batch_id(batch_id)
    with review_lock(program_id, programs_root):
        _refuse_sqlite(program_id, programs_root)
        assert_review_tail_complete(program_id, programs_root)
        groups = _groups(program_id, programs_root)
        ambiguous = _ambiguous(groups)
        if any(ambiguous.get(token.id) for token in tokens):
            raise ValueError("Ambiguous group signal IDs; nothing was written.")
        prior = _find_batch(program_id, programs_root, batch_id)
        if prior is not None:
            if (prior["decision"] != decision or prior["reviewed_by"] != reviewer
                    or prior["note"] != note or prior.get("undo_of") is not None
                    or not _same_group_tokens(prior, tokens)):
                raise ValueError("Batch ID was already used with different content; nothing was written.")
            return batch_id, False
        requested = []
        for token in tokens:
            members = groups.get(token.id)
            if members is None or len({s.id for s in members}) != token.count or _digest(members) != token.digest:
                raise ValueError("Group membership or digest changed; nothing was written.")
            requested.append(_group_record(token.id, members))
        record = {"record_type": "group_review", "batch_id": batch_id, "decision": decision,
                  "reviewed_by": reviewer, "reviewed_at": datetime.now(timezone.utc).isoformat(),
                  "note": note, "undo_of": None, "groups": requested}
        if not dry_run:
            append_group_review(program_id, record, programs_root)
        return batch_id, not dry_run


def reopen_group(
    program_id: str, *, target: str, group_id: str | None, reviewer: str, note: str,
    batch_id: str | None = None, dry_run: bool = False, programs_root: Path = PROGRAMS_ROOT,
) -> tuple[str, bool, list[str]]:
    batch_id = str(uuid4()) if batch_id is None else validate_batch_id(batch_id)
    validate_batch_id(target)
    with review_lock(program_id, programs_root):
        _refuse_sqlite(program_id, programs_root)
        assert_review_tail_complete(program_id, programs_root)
        prior = _find_batch(program_id, programs_root, target)
        if prior is None:
            raise ValueError("Unknown batch ID; nothing was written.")
        if prior.get("undo_of") is not None:
            raise ValueError("Cannot undo an undo; nothing was written.")
        if group_id is not None and not any(g["group_id"] == group_id for g in prior["groups"]):
            raise ValueError("Group is not in the target batch; nothing was written.")
        latest = load_latest_review_decisions(program_id, programs_root=programs_root)
        signals = {s.id: s for s in read_signals(program_id, programs_root=programs_root)}
        groups = []
        skipped = []
        for group in prior["groups"]:
            if group_id is not None and group["group_id"] != group_id:
                continue
            members = []
            for member in group["members"]:
                state = latest.get(member)
                if state is not None and state.batch_id == target:
                    members.append(signals.get(member))
                else:
                    skipped.append(member)
            if any(member is None for member in members):
                raise ValueError("Group member is missing from the journal; nothing was written.")
            if members:
                groups.append(_group_record(group["group_id"], tuple(m for m in members if m is not None)))
        if not groups:
            return batch_id, False, skipped
        record = {"record_type": "group_review", "batch_id": batch_id, "decision": "deferred",
                  "reviewed_by": reviewer, "reviewed_at": datetime.now(timezone.utc).isoformat(),
                  "note": note, "undo_of": target, "groups": groups}
        if not dry_run:
            append_group_review(program_id, record, programs_root)
        return batch_id, not dry_run, skipped
