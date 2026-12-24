from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any

from src.core.eml_writer import write_eml_atomic
from src.core.exceptions import ConfigError, StateError
from src.core.exchange.checks import (
    DraftRole,
    Fact,
    Finding,
    ProgramName,
    answer_structure,
    build_stub,
    check_draft,
    check_review,
    compare_answer,
    extract_facts,
    load_review,
)
from src.core.exchange.facts import MARKER, Citation, FactAnswer, FactRecord, apply, next_numbers, read_index, save as save_index, validate
from src.core.exchange.publish import (
    LockBusy,
    PublishItem,
    PublishStatus,
    RootRefused,
    exchange_lock,
    guard_path,
    guard_work_map,
    load_config,
    publish,
    resolve_root,
)
from src.core.exchange.requests import (
    Problem,
    Question,
    Request,
    _header,
    is_complete_answer,
    kind_rule,
    open_names,
    read_inbox,
    replacements,
)
from src.core.yaml_utils import load_yaml_mapping


class Outcome(str, Enum):
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"
    DISABLED = "disabled"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class RefreshPaths:
    state_dir: Path
    home: Path


@dataclass(frozen=True, slots=True)
class WorkOrder:
    request_id: str
    request_sha256: str
    kind: str
    questions: tuple[Question, ...]
    staging_dir: Path
    files_to_stage: tuple[str, ...]
    replaced_by: str | None
    work_map_path: Path | None
    since: str = ""
    since_default: bool = False
    previous_path: Path | None = None
    previous_sha256: str | None = None
    fact_numbers: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True, slots=True)
class OpenItem:
    request_id: str
    reason: str
    attempts: int
    last_failure: str | None


@dataclass(frozen=True, slots=True)
class RefreshReport:
    outcome: Outcome
    message: str
    work_orders: tuple[WorkOrder, ...] = ()
    answered: tuple[str, ...] = ()
    open_items: tuple[OpenItem, ...] = ()
    later: tuple[str, ...] = ()
    malformed: tuple[Problem, ...] = ()
    conflicts: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class DraftResult:
    request_id: str
    file_name: str
    findings: tuple[Finding, ...]


@dataclass(frozen=True, slots=True)
class CheckReport:
    outcome: Outcome
    message: str
    drafts: tuple[DraftResult, ...] = ()


@dataclass(frozen=True, slots=True)
class FactsReport:
    outcome: Outcome
    message: str
    facts: tuple[FactRecord, ...] = ()
    citations: tuple[Citation, ...] = ()
    empty_files: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Notice:
    open_count: int
    oldest_days: int | None
    unfinished: bool


def _utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _private_path(path: Path) -> None:
    original = path if path.is_absolute() else Path.cwd() / path
    for current in (*reversed(original.parents), original):
        try:
            metadata = current.lstat()
        except FileNotFoundError:
            continue
        reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        if stat.S_ISLNK(metadata.st_mode) or (getattr(metadata, "st_file_attributes", 0) & reparse
                and getattr(metadata, "st_reparse_tag", 0) not in (0x9000001A, 0x9000001B)):
            raise RootRefused("Exchange private state cannot traverse links or reparse points.")


def _guard_state(paths: RefreshPaths, root: Path | None = None) -> None:
    _private_path(paths.state_dir)
    for name in ("config.yaml", "exchange.lock", "receipt.json", "staging", "staging-generation", "facts.json"):
        _private_path(paths.state_dir / name)
    if root is not None:
        state = Path(os.path.abspath(paths.state_dir))
        shared = Path(os.path.abspath(root))
        if state == shared or state in shared.parents or shared in state.parents:
            raise RootRefused("Exchange private state overlaps the shared root.")
        for left, right in ((state, shared), *((state, parent) for parent in shared.parents),
                            *((parent, shared) for parent in state.parents)):
            try:
                if os.path.samefile(left, right):
                    raise RootRefused("Exchange private state overlaps the shared root.")
            except (FileNotFoundError, NotADirectoryError):
                continue


def _guard_staging(paths: RefreshPaths, root: Path, path: Path) -> None:
    _guard_state(paths, root)
    _private_path(path)
    for shared in (root, *root.parents):
        try:
            if os.path.samefile(path, shared):
                raise RootRefused("Exchange staging directory overlaps the shared root.")
        except (FileNotFoundError, NotADirectoryError):
            continue


@contextmanager
def _locked(paths: RefreshPaths, root: Path) -> Iterator[None]:
    _guard_state(paths, root)
    with exchange_lock(paths.state_dir):
        _guard_state(paths, root)
        yield


def _root(paths: RefreshPaths) -> Path | None:
    _guard_state(paths)
    config = load_config(paths.state_dir / "config.yaml")
    if not config.sync or config.root is None:
        return None
    root = resolve_root(config.root, home=paths.home)
    _guard_state(paths, root)
    return root


def _receipt_path(paths: RefreshPaths) -> Path:
    return paths.state_dir / "receipt.json"


def _read(paths: RefreshPaths, root: Path) -> dict[str, Any]:
    try:
        data = json.loads(_receipt_path(paths).read_text(encoding="utf-8"))
        if not _unicode(data):
            return _invalid(root)
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return _invalid(root)
    if isinstance(data, dict) and isinstance(data.get("root"), str) and data["root"] and data["root"] != str(root):
        return {}
    if (not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1 or data.get("root") != str(root)
            or not isinstance(data.get("entries"), dict) or not isinstance(data.get("edges"), dict)
            or not all(_request_id(key) and _request_id(value) for key, value in data["edges"].items())
            or not all(isinstance(data.get(key, default), kind)
                       for key, kind, default in (("frozen", bool, False), ("completed", bool, False),
                                                   ("verified", list, []), ("audit", list, []),
                                                   ("invalid", bool, False), ("closed_by_drop", bool, False)))
            or not all(isinstance(value, str) for value in data.get("verified", []))
            or not all(isinstance(value, dict) and isinstance(value.get("id"), str)
                       and isinstance(value.get("action"), str) for value in data.get("audit", []))
            or ("staging_generation" in data and not _generation(data["staging_generation"]))
            or not all(_valid_entry(key, entry) for key, entry in data["entries"].items())):
        return _invalid(root)
    data.setdefault("verified", [])
    return data


def _invalid(root: Path) -> dict[str, Any]:
    return {"version": 1, "root": str(root), "entries": {}, "edges": {}, "frozen": True,
            "completed": False, "invalid": True}


def _unicode(value: Any) -> bool:
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            return False
        return True
    if isinstance(value, dict):
        return all(_unicode(key) and _unicode(item) for key, item in value.items())
    if isinstance(value, list):
        return all(_unicode(item) for item in value)
    return True


def _valid_entry(key: str, entry: Any) -> bool:
    return (_request_id(key)
            and isinstance(entry, dict) and isinstance(entry.get("id"), str) and entry["id"] == key
            and isinstance(entry.get("kind"), str)
            and isinstance(entry.get("hash"), str) and re.fullmatch(r"[0-9a-f]{64}", entry["hash"]) is not None
            and type(entry.get("attempts")) is int and entry["attempts"] >= 0 and isinstance(entry.get("targets"), dict)
            and isinstance(entry.get("planned"), dict)
            and all(_target_name(name) and isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
                    for name, value in entry["targets"].items())
            and all(_target_name(name) and isinstance(value, str) for name, value in entry["planned"].items())
            and all(entry.get(name) is None or isinstance(entry[name], str) for name in ("failure", "void"))
            and ("external" not in entry or isinstance(entry["external"], bool))
            and all(isinstance(entry.get(name, []), list) and all(isinstance(value, str) for value in entry.get(name, []))
                    for name in ("verified", "remaining"))
            and all(_target_name(name) for name in entry.get("remaining", []))
            and isinstance(entry.get("staged", {}), dict)
            and isinstance(entry.get("known", {}), dict)
            and all(_target_name(name) and isinstance(values, list)
                    and all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) for value in values)
                    for name, values in entry.get("known", {}).items())
            and ("staging" not in entry or isinstance(entry["staging"], str)
                 and re.fullmatch(rf"{re.escape(key)}-[0-9a-f]{{12}}(?:-{_GENERATION})?(?:-reissued-REQ-[0-9]{{8}}-[0-9]{{2}})?",
                                  entry["staging"]) is not None)
            and ("previous" not in entry or isinstance(entry["previous"], dict)
                 and _request_id(entry["previous"].get("request_id"))
                 and isinstance(entry["previous"].get("sha256"), str)
                 and re.fullmatch(r"[0-9a-f]{64}", entry["previous"]["sha256"]) is not None))


def _request_id(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"REQ-[0-9]{8}-[0-9]{2}", value) is not None


def _target_name(value: Any) -> bool:
    return isinstance(value, str) and (value in {"status.md", "profile.md"} or
                                       (value.endswith(".md") and _request_id(value[:-3])))


_GENERATION = r"(?:[0-9]{8}T[0-9]{12}Z|g-[0-9a-f]{32})"


def _generation(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(_GENERATION, value) is not None


def _save(paths: RefreshPaths, receipt: dict[str, Any]) -> None:
    _guard_state(paths, Path(receipt["root"]))
    write_eml_atomic(_receipt_path(paths), eml_bytes=json.dumps(receipt, sort_keys=True, indent=2).encode())


def _entry(request: Request, generation: str | None = None) -> dict[str, Any]:
    entry = {"id": request.request_id, "kind": request.kind, "hash": request.sha256, "attempts": 0,
             "failure": None, "void": None, "verified": [], "targets": {}, "planned": {}, "staged": {}}
    if generation:
        entry["staging"] = f"{request.request_id}-{request.sha256[:12]}-{generation}"
    return entry


def _staging(paths: RefreshPaths, entry: dict[str, Any]) -> Path:
    path = paths.state_dir / "staging" / entry.get("staging", f"{entry['id']}-{entry['hash'][:12]}")
    root = _root(paths)
    if root is not None:
        _guard_staging(paths, root, path)
    return path


def _review(path: Path) -> Any:
    return load_review(path.with_name(path.stem + ".review.json"))


def _programs(paths: RefreshPaths) -> tuple[ProgramName, ...] | None:
    try:
        document = load_yaml_mapping(paths.state_dir / "programs.yaml")
    except (ConfigError, OSError, ValueError):
        return None
    source = document.get("programs", document.get("top_level_programs", document))
    if isinstance(source, dict):
        values = [(key, value) for key, value in source.items()]
    elif isinstance(source, list):
        values = [(None, value) for value in source]
    else:
        return None
    result = []
    candidates = _program_ids(paths)
    for key, value in values:
        name: str | None
        aliases: list[str]
        if isinstance(value, str):
            name, aliases = value, []
        elif isinstance(value, dict):
            name = value.get("name", value.get("full_name", key))
            aliases = value.get("aliases", [])
        else:
            return None
        if not isinstance(name, str) or not name or not isinstance(aliases, list) or not all(isinstance(alias, str) and alias for alias in aliases):
            return None
        matches = [ident for ident in candidates if ident in {_program_key(value) for value in (name, *aliases)}]
        result.append(ProgramName(name, tuple(aliases), matches[0] if len(matches) == 1 else None))
    for program in result:
        if program.id and sum(item.id == program.id for item in result) > 1:
            result = [ProgramName(item.name, item.aliases) if item.id == program.id else item for item in result]
    return tuple(result) if result else None


def _program_key(value: str) -> str:
    return "".join(character for character in value.casefold() if character.isalnum())


def _program_ids(paths: RefreshPaths) -> tuple[str, ...]:
    result = []
    for folder in paths.state_dir.parent.iterdir() if paths.state_dir.parent.exists() else ():
        path = folder / "program.yaml"
        if not folder.is_dir() or not path.is_file():
            continue
        try:
            document = load_yaml_mapping(path)
        except (ConfigError, OSError, ValueError):
            continue
        ident = document.get("id", folder.name)
        if isinstance(ident, str) and re.fullmatch(r"[A-Za-z0-9]+", ident):
            result.append(ident.casefold())
    return tuple(sorted(set(result)))


def _targets(request: Request) -> tuple[str, ...]:
    rolling = kind_rule(request.kind).rolling_name
    return ((rolling,) if rolling else ()) + (f"{request.request_id}.md",)


def _guard(root: Path) -> Any:
    return lambda base, path, **kwargs: guard_path(base, path, **kwargs)


def _inbox(root: Path) -> Any:
    try:
        return read_inbox(root, guard=_guard(root))
    except RootRefused:
        if not root.exists() or not (root / "questions").exists() and not (root / "questions").is_symlink():
            raise OSError("The questions folder cannot be read.") from None
        raise


def _publish_name(target: str) -> str:
    return f"answers/{target}" if target.startswith("REQ-") else target


def _work_order(paths: RefreshPaths, root: Path, request: Request, edge: str | None,
                entry: dict[str, Any] | None = None) -> WorkOrder:
    entry = entry or _entry(request)
    since = request.since if request.since is not None else (request.asked - timedelta(days=30)).isoformat()
    previous = entry.get("previous", {})
    return WorkOrder(request.request_id, request.sha256, request.kind, request.questions,
                     _staging(paths, entry), () if edge else tuple(entry.get("remaining", _targets(request))), edge,
                     root.parent / "work-map.yaml" if request.kind == "map_check" else None, since, request.since is None,
                     _staging(paths, entry) / "previous.md" if previous else None, previous.get("sha256"))


def _orders(paths: RefreshPaths, root: Path, requests: tuple[Request, ...], receipt: dict[str, Any]) -> tuple[WorkOrder, ...]:
    return tuple(_work_order(paths, root, request, receipt.get("edges", {}).get(request.request_id),
                             receipt.get("entries", {}).get(request.request_id))
                 for request in requests if request.request_id not in set(receipt.get("verified", []))
                 and not receipt.get("entries", {}).get(request.request_id, {}).get("void"))


def _same_questions(left: Request, right: Request) -> bool:
    return left.kind == right.kind and tuple((q.number, " ".join(q.text.split()).casefold()) for q in left.questions) == tuple(
        (q.number, " ".join(q.text.split()).casefold()) for q in right.questions)


def _previous(paths: RefreshPaths, root: Path, request: Request, inbox: Any, entry: dict[str, Any]) -> None:
    if entry.get("previous"):
        if entry["previous"]["request_id"] in inbox.answered:
            return
        entry.pop("previous")
    for earlier in sorted(inbox.requests, key=lambda value: value.request_id, reverse=True):
        if earlier.request_id >= request.request_id or earlier.request_id not in inbox.answered or not _same_questions(earlier, request):
            continue
        data = _read_target(root, f"{earlier.request_id}.md")
        if data is None or answer_structure(data, earlier, full=True) is None:
            continue
        path = _staging(paths, entry) / "previous.md"
        _guard_staging(paths, root, path.parent)
        write_eml_atomic(path, eml_bytes=data)
        entry["previous"] = {"request_id": earlier.request_id, "sha256": _sha(data)}
        return


def _fact_index(paths: RefreshPaths, root: Path) -> dict:
    return read_index(paths.state_dir / "facts.json", root)


def _checked_facts(root: Path, program: str, index: dict[str, FactRecord]) -> dict[str, Fact]:
    known = {program, *(record.fact.program for record in index.values())}
    programs = tuple(ProgramName(ident, (), ident) for ident in known)
    checked = {}
    for ident, record in index.items():
        if record.fact.program != program or record.root != str(root):
            continue
        data = _read_target(root, f"{record.request_id}.md")
        if data is None or _sha(data) != record.answer_sha256:
            continue
        request = Request(record.request_id, "", datetime.min.replace(tzinfo=UTC), None, (), record.answer_sha256)
        parsed, errors = extract_facts(data, request, programs, strict=False)
        if not errors and any(item.id == ident and (item.date, item.label, item.claim, item.source) ==
                              (record.fact.date, record.fact.label, record.fact.claim, record.fact.source) for item in parsed):
            checked[ident] = record.fact
    return checked


def _citation_text(lines: list[str], position: int) -> str:
    def prose(line: str) -> str:
        return MARKER.sub("", line).strip()

    if prose(lines[position]):
        return prose(lines[position])
    for step in (-1, 1):
        current = position + step
        while 0 <= current < len(lines) and not lines[current].strip():
            current += step
        if 0 <= current < len(lines) and prose(lines[current]):
            first = last = current
            while first > 0 and lines[first - 1].strip():
                first -= 1
            while last + 1 < len(lines) and lines[last + 1].strip():
                last += 1
            return " ".join(text for line in lines[first:last + 1] if (text := prose(line)))
    return ""


def _draft_path(paths: RefreshPaths, path: Path) -> Path:
    message = "Draft path refused: only regular .md files under the programs root or exchange staging are allowed."
    original = path if path.is_absolute() else Path.cwd() / path
    try:
        if path.suffix.casefold() != ".md":
            raise RootRefused(message)
        for current in (*reversed(original.parents), original):
            metadata = current.lstat()
            reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
            if stat.S_ISLNK(metadata.st_mode) or (getattr(metadata, "st_file_attributes", 0) & reparse
                    and getattr(metadata, "st_reparse_tag", 0) not in (0x9000001A, 0x9000001B)):
                raise RootRefused(message)
        if not stat.S_ISREG(metadata.st_mode):
            raise RootRefused(message)
        resolved = original.resolve(strict=True)
        allowed = (paths.state_dir.parent, paths.state_dir / "staging")
        if not any(resolved.is_relative_to(base.resolve()) for base in allowed):
            raise RootRefused(message)
        return resolved
    except (OSError, RuntimeError) as error:
        raise RootRefused(message) from error


def facts(paths: RefreshPaths, program: str, *, files: tuple[Path, ...] = ()) -> FactsReport:
    if re.fullmatch(r"[A-Za-z0-9]+", program) is None:
        return FactsReport(Outcome.INCOMPLETE, "Invalid program ID.")
    program = program.casefold()
    try:
        root = _root(paths)
        if root is None:
            return FactsReport(Outcome.DISABLED, "Exchange disabled.")
        index = _fact_index(paths, root)
        checked = _checked_facts(root, program, index)
        records = tuple(record for ident, record in sorted(index.items()) if ident in checked)
        if not files:
            return FactsReport(Outcome.COMPLETE, "Checked facts.", records)
        citations = []
        empty = []
        for path in files:
            try:
                lines = _draft_path(paths, path).read_text(encoding="utf-8").splitlines()
            except (OSError, UnicodeError):
                return FactsReport(Outcome.INCOMPLETE, f"Draft cannot be read: {path}", records)
            accepted = False
            for position, line in enumerate(lines):
                for match in MARKER.finditer(line):
                    ident = match.group(1).casefold()
                    fact = checked.get(ident)
                    reason = None
                    if ident.rsplit("-", 1)[0] != program:
                        reason = "wrong program"
                    elif ident not in index:
                        reason = "missing fact"
                    elif fact is None:
                        reason = "published answer changed"
                    else:
                        accepted = True
                    citations.append(Citation(str(path), position + 1, ident, _citation_text(lines, position), fact, reason))
            if not accepted:
                empty.append(str(path))
        if any(item.reason for item in citations):
            message = "Some citations were refused."
            if not any(item.fact is not None for item in citations):
                message += " no checked citations found"
            return FactsReport(Outcome.INCOMPLETE, message, records, tuple(citations), tuple(empty))
        return FactsReport(Outcome.COMPLETE, "Checked citations." if citations else "no checked citations found",
                           records, tuple(citations), tuple(empty))
    except RootRefused as error:
        return FactsReport(Outcome.INCOMPLETE, str(error))
    except ValueError as error:
        return FactsReport(Outcome.INCOMPLETE, str(error))
    except OSError:
        return FactsReport(Outcome.UNAVAILABLE, "The fact index cannot be read.")


def _fact_numbers(paths: RefreshPaths, root: Path) -> tuple[tuple[str, int], ...]:
    programs = _programs(paths) or ()
    return tuple(sorted(next_numbers(tuple(program.id for program in programs if program.id), _fact_index(paths, root)).items()))


def _rebuild_facts(paths: RefreshPaths, root: Path, receipt: dict[str, Any]) -> dict:
    programs = _programs(paths) or ()
    answers_dir = guard_path(root, root / "answers", allow_missing_leaf=True)
    if not answers_dir.exists():
        return {}
    answers = []
    external = {ident for ident, entry in receipt.get("entries", {}).items() if entry.get("external")}
    for path in sorted(answers_dir.iterdir(), key=lambda item: item.name):
        if re.fullmatch(r"REQ-[0-9]{8}-[0-9]{2}\.md", path.name) is None:
            continue
        try:
            guarded = guard_path(root, path)
            data = guarded.read_bytes()
            fields, _ = _header(data.decode("utf-8"))
            ident = path.stem
            if fields.get("id") != ident:
                raise ValueError("id does not match the filename")
        except (OSError, UnicodeError, ValueError, RootRefused) as error:
            raise ValueError(f"Cannot read or parse answer {path.name}: {error}") from error
        if ident in external or not is_complete_answer(path.name, data):
            continue
        if b"[F:" not in data:
            continue
        request = Request(ident, "", datetime.min.replace(tzinfo=UTC), None, (), _sha(data))
        facts, findings = extract_facts(data, request, programs, strict=False)
        if findings:
            raise ValueError(f"Cannot parse answer {path.name}: " + " ".join(item.message for item in findings))
        answers.append(FactAnswer(ident, data, facts))
    errors = validate({}, tuple(answers))
    if errors:
        raise ValueError("Fact index replay failed: " + " ".join(errors))
    return apply({}, tuple(answers), root)


def _repair_index(paths: RefreshPaths, root: Path, receipt: dict[str, Any], now: datetime) -> None:
    index = paths.state_dir / "facts.json"
    damaged = index.read_bytes() if index.exists() else None
    records = _rebuild_facts(paths, root, receipt)
    temp = paths.state_dir / f"facts.repair-{uuid.uuid4().hex}.json"
    _guard_state(paths, root)
    try:
        save_index(temp, root, records)
        if read_index(temp, root) != records:
            raise ValueError("The verified fact index replacement did not match.")
        if damaged is not None:
            stamp = _utc(now)
            archive = index.with_name(f"facts.damaged-{stamp.strftime('%Y%m%dT%H%M%S%fZ')}.json")
            while archive.exists() or archive.is_symlink():
                stamp += timedelta(microseconds=1)
                archive = index.with_name(f"facts.damaged-{stamp.strftime('%Y%m%dT%H%M%S%fZ')}.json")
            _guard_state(paths, root)
            write_eml_atomic(archive, eml_bytes=damaged)
            if archive.read_bytes() != damaged:
                raise ValueError("The damaged fact index could not be archived.")
        _guard_state(paths, root)
        os.replace(temp, index)
    except (OSError, StateError) as error:
        raise ValueError(f"Fact index replay failed: {error}") from error
    finally:
        if temp.exists():
            temp.unlink()


def _fact_answers(paths: RefreshPaths, root: Path, receipt: dict[str, Any], requests: tuple[Request, ...],
                  programs: tuple[ProgramName, ...] | None, *, planned: bool = False, verified: bool = False) -> tuple[FactAnswer, ...]:
    answers = []
    by_id = {request.request_id: request for request in requests}
    if verified:
        requests = tuple(by_id.get(ident, Request(ident, entry["kind"], datetime.min.replace(tzinfo=UTC), None, (), entry["hash"]))
                         for ident, entry in receipt["entries"].items())
    for request in requests:
        entry = receipt["entries"].get(request.request_id)
        if entry is None or entry.get("external") or (not verified and entry.get("void")) or receipt.get("edges", {}).get(request.request_id):
            continue
        target = f"{request.request_id}.md"
        if verified:
            data = _read_target(root, target)
            if data is None or _sha(data) != entry.get("targets", {}).get(target):
                continue
        elif planned:
            value = entry.get("planned", {}).get(target)
            data = value.encode("utf-8") if isinstance(value, str) else None
        else:
            try:
                data = (_staging(paths, entry) / target).read_bytes()
            except OSError:
                data = None
        if data is not None:
            facts, findings = extract_facts(data, request, programs or (), strict=not verified)
            if findings:
                if verified and b"[F:" not in data:
                    continue
                raise ValueError(f"Fact index replay failed for {request.request_id}: " + " ".join(f.message for f in findings))
            answers.append(FactAnswer(request.request_id, data, facts))
    return tuple(answers)


def _sync_facts(paths: RefreshPaths, root: Path, receipt: dict[str, Any], requests: tuple[Request, ...],
                programs: tuple[ProgramName, ...] | None, *, force: bool = False) -> None:
    index = _fact_index(paths, root)
    answers = _fact_answers(paths, root, receipt, requests, programs, verified=True)
    errors = validate(index, answers)
    if errors:
        raise ValueError("Fact index replay failed: " + " ".join(errors))
    merged = apply(index, answers, root)
    if force or merged != index:
        _guard_state(paths, root)
        try:
            save_index(paths.state_dir / "facts.json", root, merged)
        except (OSError, StateError) as error:
            raise ValueError(f"Fact index replay failed: {error}") from error


def _report(outcome: Outcome, message: str, **kwargs: Any) -> RefreshReport:
    return RefreshReport(outcome, message, **kwargs)


def _blocking(findings: tuple[Finding, ...]) -> bool:
    return any(finding.code not in {"header_changed", "section_changed", "section_unchanged", "rolling_baseline"} for finding in findings)


def _open_items(requests: tuple[Request, ...], receipt: dict[str, Any]) -> tuple[OpenItem, ...]:
    return tuple(OpenItem(request.request_id, receipt.get("entries", {}).get(request.request_id, {}).get("failure")
                          or "answer not verified", receipt.get("entries", {}).get(request.request_id, {}).get("attempts", 0),
                          receipt.get("entries", {}).get(request.request_id, {}).get("failure"))
                 for request in requests)


def _failure(entry: dict[str, Any], reason: str) -> None:
    entry["failure"] = reason


def _void(entry: dict[str, Any], reason: str) -> None:
    entry["void"] = reason
    entry["failure"] = reason


def _refresh_entries(receipt: dict[str, Any], requests: tuple[Request, ...]) -> None:
    by_id = {request.request_id: request for request in requests}
    for ident, entry in list(receipt["entries"].items()):
        if ident not in by_id:
            continue
        request = by_id[ident]
        if entry["hash"] != request.sha256:
            entry.pop("previous", None)
            if receipt.get("frozen"):
                _void(entry, "request changed")
                if ident in receipt.get("verified", []):
                    receipt["verified"].remove(ident)
            else:
                receipt["entries"][ident] = _entry(request, receipt.get("staging_generation"))
        elif entry.get("void") == "request changed":
            entry["void"] = None
            entry["failure"] = None


def _admit(receipt: dict[str, Any], requests: tuple[Request, ...]) -> None:
    if receipt.get("frozen"):
        return
    for request in requests:
        if request.request_id not in receipt["entries"]:
            receipt["entries"][request.request_id] = _entry(request, receipt.get("staging_generation"))
    receipt["edges"] = dict(replacements(requests))


def _unfinished(receipt: dict[str, Any]) -> bool:
    return bool(receipt) and not bool(receipt.get("completed")) and (bool(receipt.get("entries")) or bool(receipt.get("invalid")))


def _damaged_message() -> str:
    return "The refresh receipt is damaged; run vertex context refresh repair."


def _malformed_message(inbox: Any) -> str:
    return "Malformed requests: " + ", ".join(problem.name for problem in inbox.malformed) + "; ask the author to correct them."


def _missing_message(root: Path, receipt: dict[str, Any]) -> str:
    missing = _missing_requests(root, receipt)
    return " Missing requests: " + ", ".join(missing) + ". For intended deletions only: " + "; ".join(
        f"vertex context refresh drop {ident}" for ident in missing) + "." if missing else ""


def _missing_requests(root: Path, receipt: dict[str, Any]) -> tuple[str, ...]:
    result = []
    for ident in receipt.get("entries", {}):
        path = guard_path(root, root / "questions" / f"{ident}.md", allow_missing_leaf=True)
        if not path.exists() and not path.is_symlink():
            result.append(ident)
    return tuple(sorted(result))


def _closed_by_drop(receipt: dict[str, Any]) -> bool:
    return bool(receipt.get("closed_by_drop")) and not receipt["entries"]


def _new(root: Path) -> dict[str, Any]:
    return {"version": 1, "root": str(root), "entries": {}, "edges": {}, "frozen": False, "completed": False, "verified": []}


def _new_generation(paths: RefreshPaths) -> str | None:
    value = _marker_generation(paths)
    if value == "":
        raise RootRefused("Exchange staging generation is damaged; run vertex context refresh repair.")
    if value is not None:
        return value
    names = (path.name for path in paths.state_dir.glob("receipt.damaged-*.json")
             if _generation(path.name[len("receipt.damaged-"):-len(".json")]))
    return max((name[len("receipt.damaged-"):-len(".json")] for name in names), default=None)


def _marker_generation(paths: RefreshPaths) -> str | None:
    marker = paths.state_dir / "staging-generation"
    try:
        value = marker.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    except UnicodeDecodeError:
        return ""
    return value if _generation(value) else ""


def _write_generation(paths: RefreshPaths, root: Path) -> None:
    _guard_state(paths, root)
    generation = f"g-{uuid.uuid4().hex}"
    write_eml_atomic(paths.state_dir / "staging-generation", eml_bytes=generation.encode())


def _read_target(root: Path, target: str) -> bytes | None:
    try:
        path = root / "answers" / target if target.startswith("REQ-") else root / target
        return guard_path(root, path).read_bytes()
    except (OSError, RootRefused):
        return None


def _map(root: Path) -> bool:
    try:
        guard_work_map(root).read_bytes()
        return True
    except (OSError, RootRefused):
        return False


def _drafts(paths: RefreshPaths, root: Path, request: Request, entry: dict[str, Any], edge: str | None,
            programs: tuple[ProgramName, ...] | None, now: datetime,
            captured: dict[str, bytes] | None = None) -> tuple[DraftResult, ...]:
    if edge:
        return ()
    if not _staging(paths, entry).is_dir():
        return tuple(DraftResult(request.request_id, name, (Finding("missing_draft", "Draft is missing.", None),))
                     for name in _targets(request))
    results = []
    for name in entry.get("remaining", _targets(request)):
        path = _staging(paths, entry) / name
        try:
            data = path.read_bytes()
        except OSError:
            data = None
        findings = []
        if data is None:
            findings.append(Finding("missing_draft", "Draft is missing.", None))
        else:
            if captured is not None:
                captured[name] = data
            if programs is None:
                findings.append(Finding("programs", "Program configuration is missing or invalid.", None))
            findings.extend(check_draft(data, role=DraftRole.ROLLING if name in {"status.md", "profile.md"} else DraftRole.ANSWER,
                                        request=request, programs=programs or ()))
            findings.extend(check_review(data, _review(path)))
            if name in {"status.md", "profile.md"}:
                findings.append(Finding("rolling_baseline", "Rolling drafts have no reviewed baseline.", None))
            elif entry.get("previous"):
                previous_path = _staging(paths, entry) / "previous.md"
                try:
                    previous = previous_path.read_bytes()
                except OSError:
                    previous = None
                if previous is None or _sha(previous) != entry["previous"]["sha256"]:
                    findings.append(Finding("previous", "Pinned previous answer is missing or changed.", None))
                else:
                    findings.extend(compare_answer(data, previous, request))
        if request.kind == "map_check" and not _map(root):
            findings.append(Finding("work_map", "The work map cannot be read.", None))
        results.append(DraftResult(request.request_id, name, tuple(findings)))
    return tuple(results)


def _stage(paths: RefreshPaths, root: Path, request: Request, entry: dict[str, Any], edge: str | None,
           programs: tuple[ProgramName, ...] | None, now: datetime) -> tuple[DraftResult, ...]:
    captured: dict[str, bytes] = {}
    drafts = _drafts(paths, root, request, entry, edge, programs, now, captured)
    if edge or any(_blocking(result.findings) for result in drafts):
        if entry.get("targets") and any(finding.code == "missing_draft" for result in drafts for finding in result.findings):
            _void(entry, "staged bytes lost")
        return drafts
    for draft in drafts:
        if draft.file_name not in entry.get("targets", {}):
            data = captured[draft.file_name]
            entry["targets"][draft.file_name] = _sha(data)
            entry["planned"][draft.file_name] = data.decode("utf-8")
    for draft in drafts:
        data = captured[draft.file_name]
        if entry["targets"].get(draft.file_name) != _sha(data):
            _void(entry, "staged bytes changed")
            return drafts + (DraftResult(request.request_id, draft.file_name, (Finding("staged_changed", "Staged bytes changed.", None),)),)
    return drafts


def _verify(root: Path, request: Request, entry: dict[str, Any]) -> bool:
    if entry.get("external"):
        return _fresh_target(root, f"{request.request_id}.md", entry)
    for target in _targets(request):
        expected = entry.get("targets", {}).get(target)
        data = _read_target(root, target)
        if expected is None or data is None or _sha(data) != expected:
            return False
    return True


def _stub_paths(root: Path, ident: str) -> str:
    return f"{ident}.md"


def _stub(request: Request, edge: str, now: datetime) -> bytes:
    return build_stub(request, replaced_by=edge, updated=_utc(now), data_as_of=_utc(now))


def _stage_stub(paths: RefreshPaths, request: Request, entry: dict[str, Any], edge: str, now: datetime) -> None:
    target = _stub_paths(Path(), request.request_id)
    path = _staging(paths, entry) / target
    root = _root(paths)
    if root is not None:
        _guard_staging(paths, root, path.parent)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not entry.get("targets"):
        data = _stub(request, edge, now)
        if root is not None:
            _guard_staging(paths, root, path.parent)
        write_eml_atomic(path, eml_bytes=data)
        entry["targets"][target] = _sha(data)
        entry["planned"][target] = data.decode("utf-8")


def _verify_stub(root: Path, ident: str, entry: dict[str, Any]) -> bool:
    expected = entry.get("targets", {}).get(_stub_paths(root, ident))
    data = _read_target(root, _stub_paths(root, ident))
    return expected is not None and data is not None and _sha(data) == expected


def _complete(root: Path, receipt: dict[str, Any]) -> bool:
    if not receipt["entries"]:
        return False
    for ident, entry in receipt["entries"].items():
        if entry.get("void") or ident not in receipt.get("verified", []):
            return False
        edge = receipt.get("edges", {}).get(ident)
        if edge:
            newer = receipt["entries"].get(edge, {})
            if newer.get("void") or not _fresh_target(root, f"{edge}.md", newer):
                return False
        if not entry.get("targets") or not all(_fresh_target(root, target, entry) for target in entry["targets"]):
            return False
    return True


def _fresh_target(root: Path, target: str, entry: dict[str, Any]) -> bool:
    expected = entry.get("targets", {}).get(target)
    data = _read_target(root, target)
    return expected is not None and data is not None and _sha(data) == expected


def _membership(receipt: dict[str, Any], inbox: Any) -> bool:
    requests = {request.request_id: request.sha256 for request in inbox.requests}
    return all(requests.get(ident) == entry.get("hash") for ident, entry in receipt["entries"].items())


def _members(receipt: dict[str, Any], inbox: Any) -> tuple[Request, ...]:
    if receipt.get("frozen"):
        return tuple(request for request in inbox.requests if request.request_id in receipt["entries"])
    return tuple(request for request in inbox.requests if request.request_id in receipt["entries"]
                 or request.request_id in {item.request_id for item in inbox.open})


def _check_frozen(paths: RefreshPaths, root: Path, receipt: dict[str, Any], inbox: Any) -> None:
    if not receipt.get("frozen"):
        return
    requests = {request.request_id: request for request in inbox.requests}
    for ident, entry in receipt["entries"].items():
        request = requests.get(ident)
        if request is None:
            _void(entry, "request is missing")
        elif request.sha256 != entry["hash"]:
            _void(entry, "request changed")
        elif not entry.get("external") and not entry.get("void"):
            for target, value in entry.get("planned", {}).items():
                if _fresh_target(root, target, entry):
                    continue
                try:
                    staged = (_staging(paths, entry) / target).read_bytes()
                except OSError:
                    staged = None
                if staged is None or _sha(staged) != entry["targets"].get(target) or _sha(value.encode("utf-8")) != entry["targets"].get(target):
                    _void(entry, "staged bytes lost")
                    break


def _blocked_answer(root: Path, request: Request, entry: dict[str, Any]) -> bool:
    target = f"{request.request_id}.md"
    data = _read_target(root, target)
    if data is None or is_complete_answer(target, data):
        return False
    digest = _sha(data)
    return digest not in entry.get("targets", {}).values() and digest not in entry.get("known", {}).get(target, [])


def _adopt(root: Path, receipt: dict[str, Any], inbox: Any) -> None:
    for request in inbox.requests:
        entry = receipt["entries"].get(request.request_id)
        if (entry is not None and not entry.get("void") and _external(root, request, entry, inbox)
                and request.request_id not in receipt.get("verified", [])):
            receipt["verified"].append(request.request_id)


def _external(root: Path, request: Request, entry: dict[str, Any], inbox: Any) -> bool:
    target = f"{request.request_id}.md"
    if request.request_id not in inbox.answered or entry.get("targets"):
        return bool(entry.get("external")) and _fresh_target(root, target, entry)
    data = _read_target(root, target)
    if data is None or not is_complete_answer(target, data):
        return False
    entry["targets"][target] = _sha(data)
    entry["external"] = True
    return True


def _newer_current(paths: RefreshPaths, root: Path, receipt: dict[str, Any], edge: str) -> bool:
    entry = receipt["entries"].get(edge)
    if not entry or entry.get("void"):
        return False
    target = f"{edge}.md"
    data = _read_target(root, target)
    expected = entry.get("targets", {}).get(target)
    if data is None or expected is None or _sha(data) != expected:
        return False
    return _recheck(paths, root, entry, PublishItem(edge, entry["kind"], entry["hash"],
                                                    _publish_name(target), data, expected))


def _item_recheck(paths: RefreshPaths, root: Path, receipt: dict[str, Any], item: PublishItem) -> bool:
    entry = receipt["entries"][item.request_id]
    if not _recheck(paths, root, entry, item):
        return False
    edge = receipt["edges"].get(item.request_id)
    return not edge or _newer_current(paths, root, receipt, edge)


def begin(paths: RefreshPaths, *, now: datetime) -> RefreshReport:
    try:
        root = _root(paths)
        if root is None:
            return _report(Outcome.DISABLED, "Exchange disabled.")
        with _locked(paths, root):
            inbox = _inbox(root)
            receipt = _read(paths, root) or _new(root)
            if receipt.get("invalid"):
                return _report(Outcome.INCOMPLETE, _damaged_message())
            try:
                if receipt["entries"]:
                    _sync_facts(paths, root, receipt, inbox.requests, _programs(paths))
                fact_numbers = _fact_numbers(paths, root)
            except ValueError as error:
                return _report(Outcome.INCOMPLETE, str(error))
            if not receipt["entries"] and not receipt.get("completed"):
                generation = _new_generation(paths)
                if generation:
                    receipt["staging_generation"] = generation
            if receipt.get("completed") and inbox.open:
                prior = receipt
                receipt = _new(root)
                if prior.get("audit"):
                    receipt["audit"] = prior["audit"]
                generation = _new_generation(paths)
                if generation:
                    receipt["staging_generation"] = generation
            _refresh_entries(receipt, inbox.requests)
            _check_frozen(paths, root, receipt, inbox)
            if not inbox.open and not _unfinished(receipt):
                if inbox.malformed:
                    return _report(Outcome.INCOMPLETE, _malformed_message(inbox) + _missing_message(root, receipt), answered=inbox.answered,
                                   malformed=inbox.malformed, conflicts=inbox.conflicts)
                if _missing_requests(root, receipt):
                    return _report(Outcome.INCOMPLETE, "Refresh incomplete." + _missing_message(root, receipt),
                                   answered=inbox.answered, malformed=inbox.malformed, conflicts=inbox.conflicts)
                if _closed_by_drop(receipt):
                    return _report(Outcome.COMPLETE, "Refresh closed by drop.", malformed=inbox.malformed, conflicts=inbox.conflicts)
                return _report(Outcome.COMPLETE, "Nothing open.", answered=inbox.answered, malformed=inbox.malformed, conflicts=inbox.conflicts)
            if _unfinished(receipt):
                frozen_ids = set(receipt["entries"])
                for request in inbox.open:
                    if request.request_id not in frozen_ids:
                        continue
                required = tuple(request for request in inbox.requests if request.request_id in frozen_ids)
                _admit(receipt, required)
                for ident, entry in receipt["entries"].items():
                    if ident not in {request.request_id for request in inbox.requests}:
                        continue
                    request = next(request for request in inbox.requests if request.request_id == ident)
                    if entry.get("void") == "request changed":
                        entry["hash"] = request.sha256
                        entry.pop("previous", None)
                        entry["void"] = None
                        entry["failure"] = None
                        entry["targets"] = {}
                        entry["planned"] = {}
                        entry["staged"] = {}
                        entry["verified"] = []
                        if ident in receipt.get("verified", []):
                            receipt["verified"].remove(ident)
                    elif entry.get("void") == "staged bytes lost":
                        targets = entry.get("targets", {})
                        placed = {target: value for target, value in targets.items() if _fresh_target(root, target, entry)}
                        entry["targets"] = placed
                        entry["planned"] = {target: value for target, value in entry.get("planned", {}).items() if target in placed}
                        entry["remaining"] = [target for target in _targets(request) if target not in placed]
                        entry["void"] = None
                        entry["failure"] = None
                        if ident in receipt.get("verified", []):
                            receipt["verified"].remove(ident)
                for ident, entry in receipt["entries"].items():
                    edge = receipt["edges"].get(ident)
                    if edge and entry.get("void") == "replacement unavailable" and not receipt["entries"].get(edge, {}).get("void"):
                        entry["void"] = None
                        entry["failure"] = None
                orders = _orders(paths, root, required, receipt)
                later = tuple(request.request_id for request in inbox.open if request.request_id not in frozen_ids)
                if not receipt.get("frozen"):
                    for request in inbox.open:
                        if request.request_id not in receipt["entries"]:
                            receipt["entries"][request.request_id] = _entry(request, receipt.get("staging_generation"))
                    _admit(receipt, tuple(request for request in inbox.open if request.request_id in receipt["entries"]))
                    orders = _orders(paths, root, inbox.open, receipt)
                    later = ()
            else:
                _admit(receipt, inbox.open)
                orders = _orders(paths, root, inbox.open, receipt)
                later = ()
            updated = []
            for order in orders:
                entry = receipt["entries"][order.request_id]
                if not order.replaced_by:
                    request = next(value for value in inbox.requests if value.request_id == order.request_id)
                    _previous(paths, root, request, inbox, entry)
                    previous = entry.get("previous", {})
                    order = replace(order, previous_path=_staging(paths, entry) / "previous.md" if previous else None,
                                    previous_sha256=previous.get("sha256"))
                updated.append(replace(order, fact_numbers=fact_numbers))
            orders = tuple(updated)
            _save(paths, receipt)
            for order in orders:
                _guard_staging(paths, root, order.staging_dir)
                order.staging_dir.mkdir(parents=True, exist_ok=True)
            return _report(Outcome.INCOMPLETE, "Refresh incomplete; work orders are available." + _missing_message(root, receipt), work_orders=orders,
                           answered=inbox.answered, open_items=_open_items(inbox.open, receipt), later=later,
                           malformed=inbox.malformed, conflicts=inbox.conflicts)
    except RootRefused as error:
        return _report(Outcome.INCOMPLETE, str(error))
    except LockBusy as error:
        return _report(Outcome.INCOMPLETE, str(error))
    except OSError:
        return _report(Outcome.UNAVAILABLE, "The questions folder cannot be read.")


def _existing(paths: RefreshPaths, root: Path, receipt: dict[str, Any]) -> bool:
    return bool(receipt) and _receipt_path(paths).is_file()


def check(paths: RefreshPaths, *, now: datetime) -> CheckReport:
    try:
        root = _root(paths)
        if root is None:
            return CheckReport(Outcome.DISABLED, "Exchange disabled.")
        with _locked(paths, root):
            return _check(paths, now=now)
    except (RootRefused, LockBusy) as error:
        return CheckReport(Outcome.INCOMPLETE, str(error))
    except OSError:
        return CheckReport(Outcome.UNAVAILABLE, "The questions folder cannot be read.")


def _check(paths: RefreshPaths, *, now: datetime) -> CheckReport:
    try:
        root = _root(paths)
        if root is None:
            return CheckReport(Outcome.DISABLED, "Exchange disabled.")
        inbox = _inbox(root)
        receipt = _read(paths, root)
        if receipt.get("invalid"):
            return CheckReport(Outcome.INCOMPLETE, _damaged_message())
        try:
            _fact_index(paths, root)
        except ValueError as error:
            return CheckReport(Outcome.INCOMPLETE, str(error))
        if not inbox.open and not _unfinished(receipt) and inbox.malformed:
            return CheckReport(Outcome.INCOMPLETE, _malformed_message(inbox) + _missing_message(root, receipt))
        if not inbox.open and not _unfinished(receipt):
            if _missing_requests(root, receipt):
                return CheckReport(Outcome.INCOMPLETE, "Refresh incomplete." + _missing_message(root, receipt))
            return CheckReport(Outcome.COMPLETE, "Nothing open.")
        readable = _existing(paths, root, receipt)
        if not readable:
            receipt = _new(root)
            _admit(receipt, inbox.open)
        _refresh_entries(receipt, inbox.requests)
        if not receipt.get("frozen"):
            _admit(receipt, inbox.open)
        _check_frozen(paths, root, receipt, inbox)
        programs = _programs(paths)
        drafts: list[DraftResult] = []
        edges = receipt.get("edges", {}) if receipt.get("frozen") else dict(replacements(inbox.open))
        members = _members(receipt, inbox)
        later = tuple(request.request_id for request in inbox.open if request.request_id not in receipt["entries"])
        for ident, entry in receipt["entries"].items():
            if ident not in {request.request_id for request in inbox.requests}:
                missing = _missing_message(root, {"entries": {ident: entry}})
                drafts.append(DraftResult(ident, "", (Finding("missing_request", "Request is missing." + missing, None),)))
            elif entry.get("void"):
                drafts.append(DraftResult(ident, "", (Finding("void", entry["void"], None),)))
        for request in members:
            entry = receipt["entries"].get(request.request_id)
            if entry is None:
                continue
            if entry.get("void") or request.request_id in receipt.get("verified", []):
                continue
            if _external(root, request, entry, inbox):
                continue
            drafts.extend(_drafts(paths, root, request, entry, edges.get(request.request_id), programs, now))
        try:
            index = _fact_index(paths, root)
            errors = validate(index, _fact_answers(paths, root, receipt, members, programs))
        except ValueError as error:
            errors = (str(error),)
        if errors:
            drafts.append(DraftResult("", "facts.json", tuple(Finding("fact", error, None) for error in errors)))
        if not readable:
            return CheckReport(Outcome.INCOMPLETE, "No readable receipt; run begin.", tuple(drafts))
        if programs is None:
            return CheckReport(Outcome.INCOMPLETE, "Program configuration is missing or invalid.", tuple(drafts))
        if any(_blocking(draft.findings) for draft in drafts):
            return CheckReport(Outcome.INCOMPLETE, "Draft checks failed.", tuple(drafts))
        message = "Draft checks passed."
        if later:
            message += " Later: " + ", ".join(later)
        return CheckReport(Outcome.COMPLETE, message, tuple(drafts))
    except RootRefused as error:
        return CheckReport(Outcome.INCOMPLETE, str(error))
    except OSError:
        return CheckReport(Outcome.UNAVAILABLE, "The questions folder cannot be read.")


def _recheck(paths: RefreshPaths, root: Path, entry: dict[str, Any], item: PublishItem) -> bool:
    try:
        if _root(paths) != root:
            return False
        inbox = _inbox(root)
        for request in inbox.requests:
            if request.request_id == item.request_id:
                return request.sha256 == item.request_sha256 == entry["hash"]
    except (OSError, RootRefused):
        return False
    return False


def finish(paths: RefreshPaths, *, now: datetime) -> RefreshReport:
    try:
        root = _root(paths)
        if root is None:
            return _report(Outcome.DISABLED, "Exchange disabled.")
        with _locked(paths, root):
            receipt = _read(paths, root)
            if receipt.get("invalid"):
                return _report(Outcome.INCOMPLETE, _damaged_message())
            try:
                _fact_index(paths, root)
            except ValueError as error:
                return _report(Outcome.INCOMPLETE, str(error))
            if receipt.get("completed"):
                inbox = _inbox(root)
                if not inbox.open and inbox.malformed:
                    return _report(Outcome.INCOMPLETE, _malformed_message(inbox) + _missing_message(root, receipt), answered=inbox.answered,
                                   malformed=inbox.malformed, conflicts=inbox.conflicts)
                if _closed_by_drop(receipt):
                    return _report(Outcome.COMPLETE, "Refresh closed by drop.", later=tuple(request.request_id for request in inbox.open),
                                   malformed=inbox.malformed, conflicts=inbox.conflicts)
                missing = _missing_message(root, receipt)
                if not _membership(receipt, inbox) or not _completed_verified(paths, root, receipt):
                    return _report(Outcome.INCOMPLETE, "Completed targets could not be verified." + missing,
                                   later=tuple(request.request_id for request in inbox.open))
                inbox = _inbox(root)
                if not _membership(receipt, inbox) or not set(receipt["entries"]) <= set(inbox.answered):
                    return _report(Outcome.INCOMPLETE, "A frozen request is missing, changed or unanswered." + _missing_message(root, receipt),
                                   later=tuple(request.request_id for request in inbox.open))
                try:
                    _sync_facts(paths, root, receipt, inbox.requests, _programs(paths))
                except ValueError as error:
                    return _report(Outcome.INCOMPLETE, str(error))
                return _report(Outcome.COMPLETE, "Refresh complete.", answered=tuple(receipt["entries"]),
                               later=tuple(request.request_id for request in inbox.open))
            inbox = _inbox(root)
            if not receipt:
                if not inbox.open and not inbox.malformed:
                    return _report(Outcome.COMPLETE, "Nothing open.", answered=inbox.answered)
                if not inbox.open and inbox.malformed:
                    return _report(Outcome.INCOMPLETE, _malformed_message(inbox), malformed=inbox.malformed, conflicts=inbox.conflicts)
                return _report(Outcome.INCOMPLETE, "No readable receipt; run begin.", open_items=_open_items(inbox.open, {}))
            if not inbox.open and not _unfinished(receipt):
                if inbox.malformed:
                    return _report(Outcome.INCOMPLETE, _malformed_message(inbox) + _missing_message(root, receipt), answered=inbox.answered,
                                   malformed=inbox.malformed, conflicts=inbox.conflicts)
                return _report(Outcome.COMPLETE, "Nothing open.", answered=inbox.answered)
            _refresh_entries(receipt, inbox.requests)
            if not receipt.get("frozen"):
                _admit(receipt, inbox.open)
                receipt["frozen"] = True
            frozen = set(receipt["entries"])
            later = tuple(request.request_id for request in inbox.open if request.request_id not in frozen)
            _check_frozen(paths, root, receipt, inbox)
            for ident, entry in receipt["entries"].items():
                entry["attempts"] += 1
                if entry.get("void"):
                    continue
                request = next((request for request in inbox.requests if request.request_id == ident), None)
                if request is None:
                    _void(entry, "request is missing")
                elif request.sha256 != entry["hash"]:
                    _void(entry, "request changed")
                elif _external(root, request, entry, inbox) and ident not in receipt["verified"]:
                    receipt["verified"].append(ident)
            for ident, entry in receipt["entries"].items():
                edge = receipt["edges"].get(ident)
                if edge and receipt["entries"].get(edge, {}).get("void") and not _verify_stub(root, ident, entry):
                    _void(entry, "replacement unavailable")
            programs = _programs(paths)
            drafts: list[DraftResult] = []
            for request in inbox.requests:
                entry = receipt["entries"].get(request.request_id)
                if entry is None or entry.get("void"):
                    continue
                edge = receipt["edges"].get(request.request_id)
                if not edge and not entry.get("external") and (not entry.get("targets") or request.request_id not in receipt["verified"]):
                    drafts.extend(_stage(paths, root, request, entry, edge, programs, now))
                if not edge and entry.get("targets") and _verify(root, request, entry) and request.request_id not in receipt["verified"]:
                    receipt["verified"].append(request.request_id)
            for ident, entry in receipt["entries"].items():
                if entry.get("void"):
                    continue
                edge = receipt["edges"].get(ident)
                if edge and edge not in receipt["verified"]:
                    continue
                if not edge:
                    continue
                request = next((request for request in inbox.requests if request.request_id == ident), None)
                if request is None:
                    continue
                if not entry.get("targets"):
                    newer = receipt["entries"].get(edge, {})
                    if newer.get("void"):
                        _void(entry, "replacement unavailable")
                        continue
                    _stage_stub(paths, request, entry, edge, now)
                if _verify_stub(root, ident, entry) and ident not in receipt["verified"]:
                    receipt["verified"].append(ident)
            if drafts and any(_blocking(draft.findings) for draft in drafts):
                for draft in drafts:
                    if _blocking(draft.findings):
                        _failure(receipt["entries"][draft.request_id], next(f.message for f in draft.findings if f.code not in
                                  {"header_changed", "section_changed", "section_unchanged", "rolling_baseline"}))
            invalid = {draft.request_id for draft in drafts if _blocking(draft.findings)}
            for request in inbox.requests:
                entry = receipt["entries"].get(request.request_id)
                if entry is not None and not entry.get("void") and not entry.get("external") and _blocked_answer(root, request, entry):
                    invalid.add(request.request_id)
                    _failure(entry, "an unfinished answer that Vertex did not write is in the way")
            for request in inbox.requests:
                entry = receipt["entries"].get(request.request_id)
                edge = receipt["edges"].get(request.request_id)
                if entry is None or entry.get("void") or not edge or edge in invalid:
                    continue
                newer = receipt["entries"].get(edge, {})
                if newer.get("targets") and not newer.get("void") and not entry.get("targets"):
                    _stage_stub(paths, request, entry, edge, now)
            _save(paths, receipt)
            try:
                index = _fact_index(paths, root)
                fact_errors = validate(index, _fact_answers(paths, root, receipt, inbox.requests, programs, planned=True))
            except ValueError as error:
                fact_errors = (str(error),)
            if fact_errors:
                return _report(Outcome.INCOMPLETE, " ".join(fact_errors), open_items=_open_items(inbox.open, receipt),
                               later=later, malformed=inbox.malformed, conflicts=inbox.conflicts)
            ordered = _publish_items(paths, root, receipt, inbox.requests, invalid)
            known = {_publish_name(target): frozenset((value, *entry.get("known", {}).get(target, [])))
                     for entry in receipt["entries"].values() if not entry.get("external")
                     for target, value in entry.get("targets", {}).items()}
            if ordered:
                results = publish(root, ordered, known_hashes=known,
                                  recheck=lambda item: _item_recheck(paths, root, receipt, item))
                for result in results:
                    if result.status in {PublishStatus.REFUSED, PublishStatus.FAILED}:
                        ident = next(item.request_id for item in ordered if item.target_name == result.target_name)
                        _failure(receipt["entries"][ident], result.detail)
                        inbox = _inbox(root)
                        _adopt(root, receipt, inbox)
                        _save(paths, receipt)
                        later = tuple(request.request_id for request in inbox.open if request.request_id not in frozen)
                        return _report(Outcome.INCOMPLETE, "Refresh incomplete: " + result.detail, later=later,
                                       open_items=_open_items(inbox.open, receipt), malformed=inbox.malformed, conflicts=inbox.conflicts)
            inbox = _inbox(root)
            later = tuple(request.request_id for request in inbox.open if request.request_id not in frozen)
            if not _membership(receipt, inbox):
                _save(paths, receipt)
                return _report(Outcome.INCOMPLETE, "A frozen request is missing or changed." + _missing_message(root, receipt), later=later,
                               malformed=inbox.malformed, conflicts=inbox.conflicts)
            _adopt(root, receipt, inbox)
            for request in inbox.requests:
                entry = receipt["entries"].get(request.request_id)
                if entry is None or entry.get("void"):
                    continue
                edge = receipt["edges"].get(request.request_id)
                if not edge and _verify(root, request, entry) and request.request_id not in receipt["verified"]:
                    receipt["verified"].append(request.request_id)
                if edge and edge in receipt["verified"] and _verify_stub(root, request.request_id, entry) and request.request_id not in receipt["verified"]:
                    receipt["verified"].append(request.request_id)
            for request in inbox.requests:
                entry = receipt["entries"].get(request.request_id)
                edge = receipt["edges"].get(request.request_id)
                if entry is None or entry.get("void") or not edge or edge in invalid or edge not in receipt["verified"] or request.request_id in receipt["verified"]:
                    continue
                if not _newer_current(paths, root, receipt, edge):
                    if edge in receipt["verified"]:
                        receipt["verified"].remove(edge)
                    continue
                if not entry.get("targets"):
                    _stage_stub(paths, request, entry, edge, now)
                item = _publish_items(paths, root, receipt, (request,), invalid)
                if item:
                    result = publish(root, item, known_hashes=known,
                                     recheck=lambda value: _item_recheck(paths, root, receipt, value))[0]
                    if result.status in {PublishStatus.REFUSED, PublishStatus.FAILED}:
                        _failure(entry, result.detail)
                    elif _verify_stub(root, request.request_id, entry):
                        receipt["verified"].append(request.request_id)
            inbox = _inbox(root)
            later = tuple(request.request_id for request in inbox.open if request.request_id not in frozen)
            _adopt(root, receipt, inbox)
            if _membership(receipt, inbox) and set(receipt["entries"]) <= set(inbox.answered) and _complete(root, receipt):
                try:
                    _sync_facts(paths, root, receipt, inbox.requests, programs)
                except ValueError as error:
                    return _report(Outcome.INCOMPLETE, str(error))
                receipt["completed"] = True
                _save(paths, receipt)
                return _report(Outcome.COMPLETE, "Refresh complete.", answered=tuple(receipt["entries"]), later=later,
                               malformed=inbox.malformed, conflicts=inbox.conflicts)
            _save(paths, receipt)
            failed = next((receipt["entries"][ident]["failure"] for ident in sorted(invalid)
                           if receipt["entries"][ident].get("failure") == "an unfinished answer that Vertex did not write is in the way"),
                          next((finding.message for draft in drafts for finding in draft.findings if finding.code not in
                                {"header_changed", "section_changed", "section_unchanged", "rolling_baseline"}), "answers are not verified"))
            return _report(Outcome.INCOMPLETE, "Refresh incomplete: " + failed + _missing_message(root, receipt),
                           open_items=_open_items(inbox.open, receipt), later=later, malformed=inbox.malformed, conflicts=inbox.conflicts)
    except RootRefused as error:
        return _report(Outcome.INCOMPLETE, str(error))
    except LockBusy as error:
        return _report(Outcome.INCOMPLETE, str(error))
    except OSError:
        return _report(Outcome.UNAVAILABLE, "The questions folder cannot be read.")


def _publish_items(paths: RefreshPaths, root: Path, receipt: dict[str, Any], requests: tuple[Request, ...],
                   blocked: set[str] | None = None) -> tuple[PublishItem, ...]:
    items = []
    for request in requests:
        entry = receipt["entries"].get(request.request_id)
        if entry is None or entry.get("void") or entry.get("external") or request.request_id in (blocked or set()) or request.request_id in receipt.get("verified", []):
            continue
        edge = receipt["edges"].get(request.request_id)
        if edge and (edge in (blocked or set()) or edge not in receipt.get("verified", [])):
            continue
        for target in (entry.get("targets", {}) if edge else _targets(request)):
            data = entry.get("planned", {}).get(target)
            if not isinstance(data, str):
                continue
            raw = data.encode("utf-8")
            items.append(PublishItem(request.request_id, request.kind, entry["hash"], _publish_name(target), raw, _sha(raw)))
    return tuple(items)


def _completed_verified(paths: RefreshPaths, root: Path, receipt: dict[str, Any]) -> bool:
    for ident, entry in receipt["entries"].items():
        if entry.get("void") or not entry.get("targets"):
            return False
        for target, expected in entry.get("targets", {}).items():
            data = _read_target(root, target)
            if data is None or _sha(data) != expected:
                return False
            if not _recheck(paths, root, entry, PublishItem(ident, entry["kind"], entry["hash"],
                                                             _publish_name(target), data, expected)):
                return False
    return bool(receipt["entries"])


def status(paths: RefreshPaths, *, now: datetime) -> RefreshReport:
    try:
        root = _root(paths)
        if root is None:
            return _report(Outcome.DISABLED, "Exchange disabled.")
        inbox = _inbox(root)
        receipt = _read(paths, root)
        if receipt.get("invalid"):
            return _report(Outcome.INCOMPLETE, _damaged_message(), malformed=inbox.malformed, conflicts=inbox.conflicts)
        if not inbox.open and not _unfinished(receipt):
            if inbox.malformed:
                return _report(Outcome.INCOMPLETE, _malformed_message(inbox) + _missing_message(root, receipt), answered=inbox.answered,
                               malformed=inbox.malformed, conflicts=inbox.conflicts)
            if _missing_requests(root, receipt):
                return _report(Outcome.INCOMPLETE, "Refresh incomplete." + _missing_message(root, receipt),
                               answered=inbox.answered, malformed=inbox.malformed, conflicts=inbox.conflicts)
            if _closed_by_drop(receipt):
                return _report(Outcome.COMPLETE, "Refresh closed by drop.", malformed=inbox.malformed, conflicts=inbox.conflicts)
            return _report(Outcome.COMPLETE, "Nothing open.", answered=inbox.answered, malformed=inbox.malformed, conflicts=inbox.conflicts)
        return _report(Outcome.INCOMPLETE, "Refresh incomplete." + _missing_message(root, receipt), open_items=_open_items(inbox.open, receipt),
                       answered=inbox.answered, malformed=inbox.malformed, conflicts=inbox.conflicts)
    except RootRefused as error:
        return _report(Outcome.INCOMPLETE, str(error))
    except OSError:
        return _report(Outcome.UNAVAILABLE, "The questions folder cannot be read.")


def repair(paths: RefreshPaths, *, now: datetime) -> RefreshReport:
    try:
        root = _root(paths)
        if root is None:
            return _report(Outcome.DISABLED, "Exchange disabled.")
        with _locked(paths, root):
            receipt = _read(paths, root)
            index = paths.state_dir / "facts.json"
            damaged_index = False
            if index.exists():
                try:
                    _fact_index(paths, root)
                except ValueError:
                    damaged_index = True
            if damaged_index or (not index.exists() and any(paths.state_dir.glob("facts.damaged-*.json"))):
                try:
                    _repair_index(paths, root, receipt, now)
                except ValueError as error:
                    return _report(Outcome.INCOMPLETE, str(error))
                if not receipt.get("invalid"):
                    return _report(Outcome.COMPLETE, "Fact index rebuilt from complete published answers.")
            if not receipt.get("invalid"):
                if _marker_generation(paths) == "":
                    _write_generation(paths, root)
                    return _report(Outcome.COMPLETE, "Staging generation repaired; receipt unchanged.")
                return _report(Outcome.COMPLETE, "Nothing to repair.")
            source = _receipt_path(paths)
            stamp = _utc(now)
            target = source.with_name(f"receipt.damaged-{stamp.strftime('%Y%m%dT%H%M%S%fZ')}.json")
            while target.exists() or target.is_symlink():
                stamp += timedelta(microseconds=1)
                target = source.with_name(f"receipt.damaged-{stamp.strftime('%Y%m%dT%H%M%S%fZ')}.json")
            _write_generation(paths, root)
            _guard_state(paths, root)
            source.rename(target)
            return _report(Outcome.COMPLETE, "Damaged receipt archived; run begin for a new plan.")
    except RootRefused as error:
        return _report(Outcome.INCOMPLETE, str(error))
    except LockBusy as error:
        return _report(Outcome.INCOMPLETE, str(error))
    except OSError:
        return _report(Outcome.UNAVAILABLE, "The refresh receipt cannot be repaired.")


def drop(paths: RefreshPaths, ident: str, *, now: datetime) -> RefreshReport:
    try:
        root = _root(paths)
        if root is None:
            return _report(Outcome.DISABLED, "Exchange disabled.")
        if re.fullmatch(r"REQ-[0-9]{8}-[0-9]{2}", ident) is None:
            return _report(Outcome.INCOMPLETE, "Invalid request ID.")
        with _locked(paths, root):
            receipt = _read(paths, root)
            if receipt.get("invalid"):
                return _report(Outcome.INCOMPLETE, _damaged_message())
            if ident not in receipt.get("entries", {}):
                if any(item.get("id") == ident and item.get("action") == "dropped" for item in receipt.get("audit", [])):
                    path = guard_path(root, root / "questions" / f"{ident}.md", allow_missing_leaf=True)
                    if path.exists() or path.is_symlink():
                        return _report(Outcome.INCOMPLETE, f"{ident} is still present; only a missing request can be dropped.")
                    if _closed_by_drop(receipt):
                        return _report(Outcome.COMPLETE, "Refresh closed by drop.")
                    return _report(Outcome.INCOMPLETE, f"{ident} already dropped; refresh incomplete.")
                return _report(Outcome.INCOMPLETE, f"{ident} is not in the refresh receipt.")
            path = guard_path(root, root / "questions" / f"{ident}.md", allow_missing_leaf=True)
            if path.exists() or path.is_symlink():
                return _report(Outcome.INCOMPLETE, f"{ident} is still present; only a missing request can be dropped.")
            try:
                _sync_facts(paths, root, receipt, _inbox(root).requests, _programs(paths))
            except ValueError as error:
                return _report(Outcome.INCOMPLETE, str(error))
            del receipt["entries"][ident]
            receipt["verified"] = [value for value in receipt.get("verified", []) if value != ident]
            predecessors = [key for key, value in receipt.get("edges", {}).items() if value == ident]
            receipt["edges"] = {key: value for key, value in receipt.get("edges", {}).items() if key != ident and value != ident}
            for key in predecessors:
                entry = receipt["entries"].get(key)
                if entry is not None and (entry.get("void") == "replacement unavailable" or
                        (not entry.get("void") and entry.get("targets", {}).get(f"{key}.md")
                         and not _verify_stub(root, key, entry))):
                    receipt["completed"] = False
                    entry["void"] = None
                    entry["failure"] = None
                    entry["targets"] = {}
                    entry["planned"] = {}
                    entry["staged"] = {}
                    entry["verified"] = []
                    entry.pop("remaining", None)
                    base = entry.get("staging", f"{key}-{entry['hash'][:12]}")
                    entry["staging"] = f"{base}-reissued-{ident}"
                    if key in receipt.get("verified", []):
                        receipt["verified"].remove(key)
            receipt.setdefault("audit", []).append({"action": "dropped", "id": ident, "at": _utc(now).isoformat()})
            if not receipt["entries"]:
                receipt["completed"] = True
                receipt["closed_by_drop"] = True
                _save(paths, receipt)
                return _report(Outcome.COMPLETE, "Refresh closed by drop.")
            _save(paths, receipt)
            inbox = _inbox(root)
            if (receipt.get("completed") and _membership(receipt, inbox)
                    and set(receipt["entries"]) <= set(inbox.answered) and _complete(root, receipt)):
                return _report(Outcome.COMPLETE, "Refresh complete.", answered=tuple(receipt["entries"]))
            return _report(Outcome.INCOMPLETE, f"{ident} dropped; refresh incomplete." + _missing_message(root, receipt))
    except RootRefused as error:
        return _report(Outcome.INCOMPLETE, str(error))
    except LockBusy as error:
        return _report(Outcome.INCOMPLETE, str(error))
    except OSError:
        return _report(Outcome.UNAVAILABLE, "The questions folder cannot be read.")


def quick_notice(paths: RefreshPaths, *, today: date) -> Notice | None:
    root = _root(paths)
    if root is None:
        return None
    try:
        names = open_names(root, guard=_guard(root))
    except RootRefused:
        if not root.exists() or not (root / "questions").exists() and not (root / "questions").is_symlink():
            raise OSError("The questions folder cannot be read.") from None
        raise
    receipt = _read(paths, root)
    days = []
    for name in names:
        try:
            days.append((today - date.fromisoformat(name[4:12])).days)
        except ValueError:
            continue
    return Notice(len(names), max(days) if days else None, _unfinished(receipt))
