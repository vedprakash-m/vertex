from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from enum import Enum
from pathlib import Path
from typing import Any
from uuid import UUID

import yaml

from src.core.exchange.requests import (
    Request,
    RequestFormatError,
    _header,
    _utc,
    kind_rule,
)
from src.core.privacy_scan import _SECRET_PATTERNS
from src.core.rev.privacy import scan_credentials


class DraftRole(str, Enum):
    ANSWER = "answer"
    ROLLING = "rolling"
    STUB = "stub"


@dataclass(frozen=True, slots=True)
class ProgramName:
    name: str
    aliases: tuple[str, ...]
    id: str | None = None


@dataclass(frozen=True, slots=True)
class Finding:
    code: str
    message: str
    line: int | None


@dataclass(frozen=True, slots=True)
class ReviewRecord:
    sha256: str
    reviewer: str
    verdict: str


@dataclass(frozen=True, slots=True)
class Fact:
    id: str
    program: str
    date: str
    label: str
    claim: str
    source: str
    line: int | None = None


_HEADING = re.compile(r"^##\s+([0-9]+)(?:\.(?:\s+.*)?|\s*)$")
_FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})(.*)$")
_LINK = re.compile(r"!?\[([^\]]*)\]\((?:\\.|[^)])*\)|!?\[([^\]]*)\]\[[^\]]*\]")
_REF = re.compile(r"^\s{0,3}\[[^\]]+\]:\s+\S+")
_URL = re.compile(r"https?://[^\s)>]+")
_BARE_ID = re.compile(r"(?<![A-Za-z0-9_])\d{8}(?![A-Za-z0-9_])")
_REQUEST_ID = re.compile(r"\bREQ-[0-9]{8}-[0-9]{2}\b")
_FACT = re.compile(r"^\s*-\s+\[F:([A-Za-z0-9]+)-([0-9]+)\]\s+(\d{4}-\d{2}-\d{2})\s+\|\s+([^|]+?)\s+\|\s+(.+?)\s+\|\s+source:\s+(.+?)\s*$")


def _finding(code: str, message: str, line: int | None = None) -> Finding:
    return Finding(code, message, line)


def _fences(lines: list[str]) -> tuple[set[int], list[tuple[int, int, str]]]:
    ignored: set[int] = set()
    fences: list[tuple[int, int, str]] = []
    opened: tuple[int, str, str] | None = None
    for i, line in enumerate(lines):
        match = _FENCE.match(line)
        if opened:
            ignored.add(i)
            if match and match.group(1)[0] == opened[1][0] and len(match.group(1)) >= len(opened[1]) and not match.group(2).strip():
                fences.append((opened[0], i, opened[2]))
                opened = None
        elif match:
            ignored.add(i)
            opened = (i, match.group(1), match.group(2).strip())
    if opened:
        fences.append((opened[0], len(lines), opened[2]))
    return ignored, fences


def _comment_free(lines: list[str]) -> list[str]:
    result: list[str] = []
    opened: str | None = None
    comment = False
    for line in lines:
        if opened:
            result.append(line)
            match = _FENCE.match(line)
            if match and match.group(1)[0] == opened[0] and len(match.group(1)) >= len(opened) and not match.group(2).strip():
                opened = None
            continue
        visible = ""
        pos = 0
        while pos < len(line):
            if comment:
                end = line.find("-->", pos)
                if end == -1:
                    break
                pos = end + 3
                comment = False
            else:
                start = line.find("<!--", pos)
                if start == -1:
                    visible += line[pos:]
                    break
                visible += line[pos:start]
                pos = start + 4
                comment = True
        result.append(visible)
        match = _FENCE.match(visible)
        if not comment and match:
            opened = match.group(1)
    return result


def _visible(line: str) -> str:
    line = _LINK.sub(lambda match: match.group(1) or match.group(2) or "", line)
    return _URL.sub("", line) if not _REF.match(line) else ""


def _sections(lines: list[str], ignored: set[int]) -> tuple[dict[int, list[str]], list[int]]:
    sections: dict[int, list[str]] = {}
    duplicates: list[int] = []
    current: int | None = None
    for i, line in enumerate(lines):
        if i in ignored:
            continue
        match = _HEADING.match(line)
        if match:
            current = int(match.group(1))
            if current in sections:
                duplicates.append(i + 1)
            sections.setdefault(current, [])
        elif current is not None and line.strip() and line.strip() != "END OF ANSWER" and not line.startswith("#"):
            sections[current].append(_visible(line))
    return sections, duplicates


def _indented_code(line: str) -> bool:
    return line.startswith("\t") or line.startswith("    ")


def _terminators(visible: list[str], ignored: set[int]) -> list[int]:
    return [i for i, line in enumerate(visible) if i not in ignored and not _indented_code(line) and line.strip() == "END OF ANSWER"]


def answer_structure(data: bytes, request: Request, *, full: bool = False, strict: bool = True) -> tuple[str, dict[int, bytes]] | None:
    try:
        text = data.decode("utf-8")
        fields, _ = _header(text)
    except (UnicodeDecodeError, RequestFormatError):
        return None
    if fields.get("id") != request.request_id:
        return None
    if full:
        if fields.get("source") != "vertex":
            return None
        try:
            _utc(fields.get("updated", ""))
            _utc(fields.get("data_as_of", ""))
        except RequestFormatError:
            return None
    lines = text.splitlines(keepends=True)
    end = next((i for i, line in enumerate(lines[1:], 1) if line.rstrip("\r\n") == "---"), None)
    if end is None:
        return None
    body = lines[end + 1:]
    visible = _comment_free([line.rstrip("\r\n") for line in body])
    ignored, _ = _fences(visible)
    headings = [(i, int(match.group(1))) for i, line in enumerate(visible) if i not in ignored
                and (match := _HEADING.match(line))]
    numbers = [number for _, number in headings]
    if (strict and numbers != [question.number for question in request.questions]) or (not strict and
            (not numbers or numbers != sorted(set(numbers)))):
        return None
    terminators = _terminators(visible, ignored)
    if len(terminators) != 1:
        return None
    end_line = terminators[0]
    if any(line.strip() and line.strip() != "END OF ANSWER" for i, line in enumerate(visible[end_line + 1:], end_line + 1) if i not in ignored):
        return None
    sections = {}
    for index, (start, number) in enumerate(headings):
        stop = headings[index + 1][0] if index + 1 < len(headings) else end_line
        if full and not any(line.strip() for line in visible[start + 1:stop]):
            return None
        sections[number] = "".join(body[start + 1:stop]).encode("utf-8")
    return "".join(lines[:end + 1]), sections


def normalized_claim(value: str) -> str:
    return " ".join(value.split()).casefold()


def extract_facts(data: bytes, request: Request, programs: tuple[ProgramName, ...], *, strict: bool = True) -> tuple[tuple[Fact, ...], tuple[Finding, ...]]:
    structure = answer_structure(data, request, strict=strict)
    if structure is None:
        return (), (_finding("fact", "Facts cannot be read: malformed answer structure or terminator."),)
    _, sections = structure
    facts: list[Fact] = []
    findings: list[Finding] = []
    seen = set()
    for section in sections.values():
        lines = section.decode("utf-8").splitlines()
        visible = _comment_free(lines)
        ignored, _ = _fences(visible)
        for index, line in enumerate(visible):
            if index in ignored or _indented_code(line) or "[F:" not in line:
                continue
            match = _FACT.fullmatch(line)
            if not match:
                parts = line.split("|")
                if len(parts) >= 4 and (not parts[2].strip() or not parts[3].partition("source:")[2].strip()):
                    findings.append(_finding("fact", "Blank fact claim or source", index + 1))
                    continue
                findings.append(_finding("fact", "Malformed fact marker", index + 1))
                continue
            prefix, number, day, label, claim, source = match.groups()
            if not claim.strip() or not source.strip():
                findings.append(_finding("fact", "Blank fact claim or source", index + 1))
                continue
            if int(number) < 1:
                findings.append(_finding("fact", "Fact ID number must be positive", index + 1))
                continue
            try:
                date.fromisoformat(day)
            except ValueError:
                findings.append(_finding("fact", "Fact date must be YYYY-MM-DD", index + 1))
                continue
            if label not in {"confirmed", "reported", "inferred", "unknown"}:
                findings.append(_finding("fact", "Invalid fact label", index + 1))
                continue
            program = next((item.id for item in programs if item.id == prefix.casefold()), None)
            if program is None:
                findings.append(_finding("fact", f"Unknown fact program prefix: {prefix}", index + 1))
                continue
            ident = f"{program}-{int(number)}"
            if ident in seen:
                findings.append(_finding("fact", f"Duplicate fact ID {ident} in one answer.", index + 1))
                continue
            seen.add(ident)
            facts.append(Fact(ident, program, day, label, claim.strip(), source.strip(), index + 1))
    return tuple(facts), tuple(findings)


def compare_answer(current: bytes, previous: bytes, request: Request) -> tuple[Finding, ...]:
    now = answer_structure(current, request)
    try:
        fields, _ = _header(previous.decode("utf-8"))
    except (UnicodeDecodeError, RequestFormatError):
        return ()
    prior = replace(request, request_id=fields.get("id", ""))
    old = answer_structure(previous, prior, full=True)
    if now is None or old is None:
        return ()
    findings = []
    if now[0] != old[0]:
        findings.append(_finding("header_changed", "Header changed from the pinned answer."))
    for number, body in now[1].items():
        if body == old[1][number]:
            findings.append(_finding("section_unchanged", f"Section {number} unchanged; bytes retained."))
        else:
            findings.append(_finding("section_changed", f"Section {number} changed; review the whole draft."))
    return tuple(findings)


def _header_findings(text: str, request: Request) -> tuple[dict[str, str], str, list[Finding]]:
    try:
        fields, body = _header(text)
    except RequestFormatError as error:
        return {}, "", [_finding("header", str(error))]
    findings: list[Finding] = []
    if fields.get("id") != request.request_id:
        findings.append(_finding("header", "id does not match the request"))
    if fields.get("source") != "vertex":
        findings.append(_finding("header", "source must be vertex"))
    for key in ("updated", "data_as_of"):
        try:
            _utc(fields.get(key, ""))
        except RequestFormatError:
            findings.append(_finding("header", f"{key} must have an offset"))
    return fields, body, findings


def _secrets(text: str) -> bool:
    for line in text.splitlines():
        if any(pattern.search(line) for _, pattern in _SECRET_PATTERNS):
            return True
    for finding in scan_credentials(text):
        if finding.kind != "high_entropy":
            return True
        token = text[finding.start:finding.end]
        if not re.fullmatch(r"[0-9a-fA-F]{40}", token):
            return True
    return False


class _MapLoader(yaml.SafeLoader):
    pass


def _mapping(loader: _MapLoader, node: yaml.MappingNode) -> dict[Any, Any]:
    values: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        if key_node.tag == "tag:yaml.org,2002:merge" or key_node.value == "<<":
            raise ValueError("YAML merges are refused")
        key = loader.construct_object(key_node, deep=True)
        if not isinstance(key, str) or key in values:
            raise ValueError("YAML keys must be unique strings")
        values[key] = loader.construct_object(value_node, deep=True)
    return values


_MapLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


_STRING_LIST = {"aliases", "area_paths", "tags", "services", "teams", "meetings", "chats", "methods"}
_PROGRAM = {"name", "aliases", "role", "status", "ado", "icm", "workstreams", "meetings", "chats", "documents", "methods"}
_QUERY = {"id", "program", "title", "answers", "engine", "organization", "project", "query_id", "wiql", "cluster", "database", "kql", "target", "caveats"}
_M365 = {"id", "program", "question", "days"}
_ROLES = {"own", "co-lead", "support", "advise"}
_ENGINES = {"saved_query", "wiql", "kql"}
_GUID = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\Z")


def _keys(value: Any, allowed: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict) or not set(value) <= allowed:
        raise ValueError("unknown or invalid map keys")
    return value


def _strings(value: Any, key: str) -> None:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"{key} must be a list of strings")


def _ids(value: Any, key: str, required: str = "id") -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise TypeError(f"{key} must be a list")
    ids: set[str] = set()
    for item in value:
        if not isinstance(item, dict) or not isinstance(item.get(required), str) or not item[required] or item[required] in ids:
            raise ValueError(f"{key} entries need unique {required} values")
        ids.add(item[required])
    return value


def _scalar(item: dict[str, Any], keys: set[str]) -> None:
    if any(key in item and not isinstance(item[key], str) for key in keys):
        raise ValueError("invalid map string")


def _guid(value: Any) -> bool:
    if not isinstance(value, str) or not _GUID.fullmatch(value):
        return False
    try:
        UUID(value)
        return True
    except ValueError:
        return False


def _map(text: str) -> None:
    if any(isinstance(token, yaml.AliasToken) for token in yaml.scan(text)):
        raise ValueError("YAML aliases are refused")
    data = _keys(yaml.load(text, Loader=_MapLoader), {"confirmed", "programs", "queries", "m365", "retired"})
    node = yaml.compose(text, Loader=_MapLoader)
    literal = next((value.value for key, value in node.value if isinstance(key, yaml.ScalarNode) and key.value == "confirmed" and isinstance(value, yaml.ScalarNode)), None) if isinstance(node, yaml.MappingNode) else None
    if data.get("confirmed") is not True or literal != "true":
        raise ValueError("confirmed must be true")
    if "programs" in data:
        for raw in _ids(data["programs"], "programs", "name"):
            item = _keys(raw, _PROGRAM)
            _scalar(item, {"name", "role", "status"})
            if "role" in item and item["role"] not in _ROLES:
                raise ValueError("invalid program role")
            if "status" in item and item["status"] not in {"active", "paused", "ended"}:
                raise ValueError("invalid program status")
            for key in _STRING_LIST & set(item):
                _strings(item[key], key)
            for key, allowed in (("ado", {"organization", "project", "area_paths", "tags"}), ("icm", {"services", "teams"})):
                if key in item:
                    section = _keys(item[key], allowed)
                    _scalar(section, set(section) - _STRING_LIST)
                    for field in _STRING_LIST & set(section):
                        _strings(section[field], field)
            if "workstreams" in item:
                for work in _ids(item["workstreams"], "workstreams"):
                    work = _keys(work, {"id", "name", "owner", "parent_item", "status"})
                    _scalar(work, set(work) - {"parent_item"})
                    if "parent_item" in work and (not isinstance(work["parent_item"], (int, str)) or isinstance(work["parent_item"], bool)):
                        raise ValueError("parent_item must be an integer or string")
            if "documents" in item:
                if not isinstance(item["documents"], list):
                    raise ValueError("documents must be a list")
                for doc in item["documents"]:
                    doc = _keys(doc, {"title", "url", "holds"})
                    _scalar(doc, set(doc))
    if "queries" in data:
        for raw in _ids(data["queries"], "queries"):
            item = _keys(raw, _QUERY)
            _scalar(item, set(item))
            if item.get("engine") not in _ENGINES:
                raise ValueError("invalid engine")
            if item["engine"] in {"saved_query", "wiql"}:
                if not item.get("organization") or not item.get("project") or any(key in item for key in ("cluster", "database", "kql")):
                    raise ValueError("invalid ADO engine fields")
                if item["engine"] == "saved_query":
                    if not _guid(item.get("query_id")) or "wiql" in item:
                        raise ValueError("saved_query requires a GUID and no wiql")
                elif not item.get("wiql", "").strip() or "query_id" in item:
                    raise ValueError("wiql requires text and no query_id")
            elif not item.get("cluster") or not item.get("database") or not item.get("kql", "").strip() or item["kql"].lstrip().startswith(".") or any(key in item for key in ("organization", "project", "query_id", "wiql")):
                raise ValueError("invalid Kusto fields")
    if "m365" in data:
        for raw in _ids(data["m365"], "m365"):
            item = _keys(raw, _M365)
            _scalar(item, set(item) - {"days"})
            if "days" in item and type(item["days"]) is not int:
                raise ValueError("days must be an integer")
    if "retired" in data:
        retired = _keys(data["retired"], {"queries", "m365", "programs"})
        for key, value in retired.items():
            _strings(value, key)
            if len(value) != len(set(value)):
                raise ValueError("retired ids must be unique")


def check_draft(data: bytes, *, role: DraftRole, request: Request,
                programs: tuple[ProgramName, ...],
                replaced_by: str | None = None) -> tuple[Finding, ...]:
    findings: list[Finding] = []
    if len(data) >= 150 * 1024:
        findings.append(_finding("size", "Draft must be under 150 KB"))
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return (*findings, _finding("utf8", "Draft must be UTF-8"))
    if role == DraftRole.ROLLING and kind_rule(request.kind).rolling_name == "status.md" and len(text) > 15_000:
        findings.append(_finding("status_size", "Status must be at most 15000 characters"))
    _, body, header_findings = _header_findings(text, request)
    findings.extend(header_findings)
    if "\u2014" in text:
        findings.append(_finding("em_dash", "Draft contains an em dash"))
    if _secrets(text):
        findings.append(_finding("secret", "Draft contains a secret pattern"))
    lines = body.splitlines()
    nonempty = [line for line in lines if line.strip()]
    if not nonempty or nonempty[-1] != "END OF ANSWER":
        findings.append(_finding("end", "END OF ANSWER must be the last non-empty line"))
    if role == DraftRole.STUB:
        if not replaced_by or not re.fullmatch(r"REQ-[0-9]{8}-[0-9]{2}", replaced_by) or nonempty != [f"replaced by {replaced_by}", "END OF ANSWER"]:
            findings.append(_finding("stub", "Stub must contain only its replacement and end line"))
        return tuple(findings)
    if role == DraftRole.ANSWER:
        findings.extend(extract_facts(data, request, programs)[1])
    visible_lines = _comment_free(lines)
    ignored, fences = _fences(visible_lines)
    if len(_terminators(visible_lines, ignored)) > 1:
        findings.append(_finding("end", "Multiple visible END OF ANSWER terminators."))
    sections, duplicates = _sections(visible_lines, ignored)
    expected = [question.number for question in request.questions]
    if sorted(sections) != expected or duplicates or list(sections) != expected:
        findings.append(_finding("headings", "Headings must match the numbered questions in order"))
    if kind_rule(request.kind).check == "map_check" and role == DraftRole.ANSWER:
        yaml_fences = [fence for fence in fences if fence[2] == "yaml"]
        if len(yaml_fences) != 1 or yaml_fences[0][1] == len(lines):
            findings.append(_finding("map", "Map must contain exactly one complete yaml fence"))
        else:
            start, end, _ = yaml_fences[0]
            if any(_HEADING.match(line) for line in visible_lines[:start] if line.strip()):
                findings.append(_finding("map", "Map must precede the numbered notes"))
            try:
                _map("\n".join(lines[start + 1:end]))
            except (TypeError, ValueError, yaml.YAMLError):
                findings.append(_finding("map", "Map YAML has invalid keys or values"))
        if any(not "\n".join(sections.get(number, [])).strip() for number in expected):
            findings.append(_finding("map", "Each numbered map note must be non-empty"))
    else:
        if not programs:
            findings.append(_finding("programs", "Program configuration is missing or invalid"))
        for number in expected:
            visible = "\n".join(sections.get(number, []))
            for program in programs:
                if not program.name.strip() or not all(alias.strip() for alias in program.aliases):
                    findings.append(_finding("programs", "Program configuration is missing or invalid"))
                    continue
                if not any(re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", visible, re.IGNORECASE) for name in (program.name, *program.aliases)):
                    findings.append(_finding("programs", f"Section {number} is missing a configured program"))
    for i, line in enumerate(visible_lines):
        if i in ignored or _REF.match(line):
            continue
        visible = _REQUEST_ID.sub("", _LINK.sub("", _URL.sub("", line)))
        if _BARE_ID.search(visible):
            findings.append(_finding("ado_id", "Bare ADO ID must be a link", i + 1))
    return tuple(findings)


def load_review(path: Path) -> ReviewRecord | None:
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("sha256"), str) or not isinstance(data.get("reviewer"), str) or not isinstance(data.get("verdict"), str):
        return None
    if not re.fullmatch(r"[0-9a-fA-F]{64}", data["sha256"]) or not data["reviewer"].strip() or not data["verdict"].strip():
        return None
    return ReviewRecord(data["sha256"], data["reviewer"], data["verdict"])


def check_review(data: bytes, review: ReviewRecord | None) -> tuple[Finding, ...]:
    if review is None or review.verdict != "pass" or not review.reviewer.strip() or review.sha256.lower() != hashlib.sha256(data).hexdigest():
        return (_finding("review", "A matching passing review record is required"),)
    return ()


def build_stub(request: Request, *, replaced_by: str, updated: datetime,
               data_as_of: datetime) -> bytes:
    def offset(value: datetime) -> str:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("stub dates require an offset")
        return value.astimezone(UTC).isoformat()

    return (f"---\nid: {request.request_id}\nupdated: {offset(updated)}\ndata_as_of: {offset(data_as_of)}\n"
            f"source: vertex\n---\n\nreplaced by {replaced_by}\n\nEND OF ANSWER\n").encode()
