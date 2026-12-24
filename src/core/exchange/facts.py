from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from src.core.eml_writer import write_eml_atomic
from src.core.exchange.checks import Fact, normalized_claim


MARKER = re.compile(r"<!--\s*fact:\s*([A-Za-z0-9]+-[0-9]+)\s*-->", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class FactRecord:
    fact: Fact
    request_id: str
    root: str
    answer_sha256: str


@dataclass(frozen=True, slots=True)
class FactAnswer:
    request_id: str
    data: bytes
    facts: tuple[Fact, ...]


@dataclass(frozen=True, slots=True)
class Citation:
    file: str
    line: int
    id: str
    text: str
    fact: Fact | None
    reason: str | None


def _id(value: str) -> bool:
    return re.fullmatch(r"[a-z0-9]+-[1-9][0-9]*", value) is not None


def read_index(path: Path, root: Path) -> dict[str, FactRecord]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        if any(path.parent.glob("facts.damaged-*.json")):
            raise ValueError("The fact index (facts.json) is missing after damage; run vertex context refresh repair.")
        return {}
    except (OSError, UnicodeError, ValueError, RecursionError) as error:
        raise ValueError("The fact index (facts.json) is unreadable; run vertex context refresh repair.") from error
    if not isinstance(data, dict) or data.get("version") != 1 or data.get("root") != str(root) or not isinstance(data.get("facts"), list):
        raise ValueError("The fact index (facts.json) is unreadable or belongs to another root; run vertex context refresh repair.")
    records = {}
    for row in data["facts"]:
        if (not isinstance(row, dict) or not all(isinstance(row.get(key), str) for key in
                ("id", "program", "date", "label", "claim", "source", "request_id", "root", "answer_sha256"))
                or not _id(row["id"]) or row["id"].rsplit("-", 1)[0] != row["program"]
                or row["label"] not in {"confirmed", "reported", "inferred", "unknown"}
                or not row["claim"].strip() or not row["source"].strip() or row["root"] != str(root)
                or re.fullmatch(r"REQ-[0-9]{8}-[0-9]{2}", row["request_id"]) is None
                or re.fullmatch(r"[0-9a-f]{64}", row["answer_sha256"]) is None):
            raise ValueError("The fact index is unreadable.")
        try:
            date.fromisoformat(row["date"])
        except ValueError as error:
            raise ValueError("The fact index is unreadable.") from error
        if row["id"] in records:
            raise ValueError("The fact index has a duplicate ID.")
        records[row["id"]] = FactRecord(Fact(row["id"], row["program"], row["date"], row["label"], row["claim"], row["source"]),
                                         row["request_id"], row["root"], row["answer_sha256"])
    if validate(records, ()):
        raise ValueError("The fact index has conflicting facts.")
    return records


def validate(index: dict[str, FactRecord], answers: tuple[FactAnswer, ...]) -> tuple[str, ...]:
    ids = {ident: (record.fact.program, normalized_claim(record.fact.claim)) for ident, record in index.items()}
    claims = {value: ident for ident, value in ids.items()}
    errors = []
    if len(claims) != len(ids):
        errors.append("Fact claim already has a different ID.")
    for answer in answers:
        seen = set()
        for fact in answer.facts:
            if not fact.claim.strip() or not fact.source.strip():
                errors.append(f"Blank fact claim or source for {fact.id}.")
                continue
            if fact.id in seen:
                errors.append(f"Duplicate fact ID {fact.id} in {answer.request_id}.")
                continue
            seen.add(fact.id)
            key = (fact.program, normalized_claim(fact.claim))
            if fact.id in ids and ids[fact.id] != key:
                errors.append(f"Fact ID {fact.id} has a changed claim.")
            if key in claims and claims[key] != fact.id:
                errors.append(f"Fact claim already has a different ID: {claims[key]}.")
            ids[fact.id] = key
            claims[key] = fact.id
    return tuple(dict.fromkeys(errors))


def apply(index: dict[str, FactRecord], answers: tuple[FactAnswer, ...], root: Path) -> dict[str, FactRecord]:
    result = dict(index)
    for answer in answers:
        for fact in answer.facts:
            old = result.get(fact.id)
            if old is None or answer.request_id >= old.request_id:
                result[fact.id] = FactRecord(replace(fact, line=None), answer.request_id, str(root), hashlib.sha256(answer.data).hexdigest())
    return result


def save(path: Path, root: Path, records: dict[str, FactRecord]) -> None:
    rows = [{"id": ident, "program": item.fact.program, "date": item.fact.date, "label": item.fact.label,
             "claim": item.fact.claim, "source": item.fact.source, "request_id": item.request_id,
             "root": item.root, "answer_sha256": item.answer_sha256} for ident, item in sorted(records.items())]
    write_eml_atomic(path, eml_bytes=json.dumps({"version": 1, "root": str(root), "facts": rows}, sort_keys=True, indent=2).encode())


def next_numbers(programs: tuple[str, ...], index: dict[str, FactRecord]) -> dict[str, int]:
    result = {program: 1 for program in programs}
    for ident in index:
        program, number = ident.rsplit("-", 1)
        if program in result:
            result[program] = max(result[program], int(number) + 1)
    return result
