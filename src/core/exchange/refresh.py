from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import Enum
from pathlib import Path
from typing import Any

from src.core.eml_writer import write_eml_atomic
from src.core.exceptions import ConfigError
from src.core.exchange.checks import (
    DraftRole,
    Finding,
    ProgramName,
    build_stub,
    check_draft,
    check_review,
    load_review,
)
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
class Notice:
    open_count: int
    oldest_days: int | None
    unfinished: bool


def _utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _root(paths: RefreshPaths) -> Path | None:
    config = load_config(paths.state_dir / "config.yaml")
    if not config.sync or config.root is None:
        return None
    return resolve_root(config.root, home=paths.home)


def _receipt_path(paths: RefreshPaths) -> Path:
    return paths.state_dir / "receipt.json"


def _read(paths: RefreshPaths, root: Path) -> dict[str, Any]:
    try:
        data = json.loads(_receipt_path(paths).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("version") != 1 or data.get("root") != str(root):
        return {}
    if not isinstance(data.get("entries"), dict) or not isinstance(data.get("edges"), dict):
        return {}
    if not all(isinstance(entry, dict) and isinstance(entry.get("id"), str) and isinstance(entry.get("hash"), str)
               and len(entry["hash"]) == 64 and isinstance(entry.get("attempts"), int)
               and isinstance(entry.get("targets"), dict) and isinstance(entry.get("planned"), dict)
               for entry in data["entries"].values()):
        return {"version": 1, "root": str(root), "entries": {}, "edges": {}, "frozen": True, "completed": False, "invalid": True}
    return data


def _save(paths: RefreshPaths, receipt: dict[str, Any]) -> None:
    write_eml_atomic(_receipt_path(paths), eml_bytes=json.dumps(receipt, sort_keys=True, indent=2).encode())


def _entry(request: Request) -> dict[str, Any]:
    return {"id": request.request_id, "kind": request.kind, "hash": request.sha256, "attempts": 0,
            "failure": None, "void": None, "verified": [], "targets": {}, "planned": {}, "staged": {}}


def _staging(paths: RefreshPaths, entry: dict[str, Any]) -> Path:
    return paths.state_dir / "staging" / f"{entry['id']}-{entry['hash'][:12]}"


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
        result.append(ProgramName(name, tuple(aliases)))
    return tuple(result) if result else None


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
    return WorkOrder(request.request_id, request.sha256, request.kind, request.questions,
                     _staging(paths, entry), () if edge else tuple(entry.get("remaining", _targets(request))), edge,
                     root.parent / "work-map.yaml" if request.kind == "map_check" else None)


def _orders(paths: RefreshPaths, root: Path, requests: tuple[Request, ...], receipt: dict[str, Any]) -> tuple[WorkOrder, ...]:
    return tuple(_work_order(paths, root, request, receipt.get("edges", {}).get(request.request_id),
                             receipt.get("entries", {}).get(request.request_id))
                 for request in requests if request.request_id not in set(receipt.get("verified", []))
                 and not receipt.get("entries", {}).get(request.request_id, {}).get("void"))


def _report(outcome: Outcome, message: str, **kwargs: Any) -> RefreshReport:
    return RefreshReport(outcome, message, **kwargs)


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
            if receipt.get("frozen"):
                _void(entry, "request changed")
                if ident in receipt.get("verified", []):
                    receipt["verified"].remove(ident)
            else:
                receipt["entries"][ident] = _entry(request)
        elif entry.get("void") == "request changed":
            entry["void"] = None
            entry["failure"] = None


def _admit(receipt: dict[str, Any], requests: tuple[Request, ...]) -> None:
    if receipt.get("frozen"):
        return
    for request in requests:
        if request.request_id not in receipt["entries"]:
            receipt["entries"][request.request_id] = _entry(request)
    receipt["edges"] = dict(replacements(requests))


def _unfinished(receipt: dict[str, Any]) -> bool:
    return bool(receipt) and not bool(receipt.get("completed")) and (bool(receipt.get("entries")) or bool(receipt.get("invalid")))


def _new(root: Path) -> dict[str, Any]:
    return {"version": 1, "root": str(root), "entries": {}, "edges": {}, "frozen": False, "completed": False, "verified": []}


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
        if request.kind == "map_check" and not _map(root):
            findings.append(Finding("work_map", "The work map cannot be read.", None))
        results.append(DraftResult(request.request_id, name, tuple(findings)))
    return tuple(results)


def _stage(paths: RefreshPaths, root: Path, request: Request, entry: dict[str, Any], edge: str | None,
           programs: tuple[ProgramName, ...] | None, now: datetime) -> tuple[DraftResult, ...]:
    captured: dict[str, bytes] = {}
    drafts = _drafts(paths, root, request, entry, edge, programs, now, captured)
    if edge or any(result.findings for result in drafts):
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
    path.parent.mkdir(parents=True, exist_ok=True)
    if not entry.get("targets"):
        data = _stub(request, edge, now)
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
        with exchange_lock(paths.state_dir):
            inbox = _inbox(root)
            receipt = _read(paths, root) or _new(root)
            if receipt.get("completed") and inbox.open:
                receipt = _new(root)
            _refresh_entries(receipt, inbox.requests)
            _check_frozen(paths, root, receipt, inbox)
            if not inbox.open and not _unfinished(receipt):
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
                            receipt["entries"][request.request_id] = _entry(request)
                    _admit(receipt, tuple(request for request in inbox.open if request.request_id in receipt["entries"]))
                    orders = _orders(paths, root, inbox.open, receipt)
                    later = ()
            else:
                _admit(receipt, inbox.open)
                orders = _orders(paths, root, inbox.open, receipt)
                later = ()
            _save(paths, receipt)
            for order in orders:
                order.staging_dir.mkdir(parents=True, exist_ok=True)
            return _report(Outcome.INCOMPLETE, "Refresh incomplete; work orders are available.", work_orders=orders,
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
        inbox = _inbox(root)
        receipt = _read(paths, root)
        if not inbox.open and not _unfinished(receipt):
            return CheckReport(Outcome.COMPLETE, "Nothing open.")
        if receipt.get("invalid"):
            return CheckReport(Outcome.INCOMPLETE, "The refresh receipt contains malformed entries.")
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
                drafts.append(DraftResult(ident, "", (Finding("missing_request", "Request is missing.", None),)))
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
        if not readable:
            return CheckReport(Outcome.INCOMPLETE, "No readable receipt; run begin.", tuple(drafts))
        if programs is None:
            return CheckReport(Outcome.INCOMPLETE, "Program configuration is missing or invalid.", tuple(drafts))
        if any(draft.findings for draft in drafts):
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
        with exchange_lock(paths.state_dir):
            receipt = _read(paths, root)
            if receipt.get("invalid"):
                return _report(Outcome.INCOMPLETE, "The refresh receipt contains malformed entries.")
            if receipt.get("completed"):
                inbox = _inbox(root)
                if not _membership(receipt, inbox) or not _completed_verified(paths, root, receipt):
                    return _report(Outcome.INCOMPLETE, "Completed targets could not be verified.", later=tuple(request.request_id for request in inbox.open))
                inbox = _inbox(root)
                if not _membership(receipt, inbox) or not set(receipt["entries"]) <= set(inbox.answered):
                    return _report(Outcome.INCOMPLETE, "A frozen request is missing, changed or unanswered.", later=tuple(request.request_id for request in inbox.open))
                return _report(Outcome.COMPLETE, "Refresh complete.", answered=tuple(receipt["entries"]),
                               later=tuple(request.request_id for request in inbox.open))
            inbox = _inbox(root)
            if not receipt:
                if not inbox.open and not inbox.malformed:
                    return _report(Outcome.COMPLETE, "Nothing open.", answered=inbox.answered)
                return _report(Outcome.INCOMPLETE, "No readable receipt; run begin.", open_items=_open_items(inbox.open, {}))
            if not inbox.open and not _unfinished(receipt):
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
            if drafts and any(draft.findings for draft in drafts):
                for draft in drafts:
                    if draft.findings:
                        _failure(receipt["entries"][draft.request_id], draft.findings[0].message)
            invalid = {draft.request_id for draft in drafts if draft.findings}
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
                return _report(Outcome.INCOMPLETE, "A frozen request is missing or changed.", later=later,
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
                receipt["completed"] = True
                _save(paths, receipt)
                return _report(Outcome.COMPLETE, "Refresh complete.", answered=tuple(receipt["entries"]), later=later,
                               malformed=inbox.malformed, conflicts=inbox.conflicts)
            _save(paths, receipt)
            failed = next((receipt["entries"][ident]["failure"] for ident in sorted(invalid)
                           if receipt["entries"][ident].get("failure") == "an unfinished answer that Vertex did not write is in the way"),
                          next((draft.findings[0].message for draft in drafts if draft.findings), "answers are not verified"))
            return _report(Outcome.INCOMPLETE, "Refresh incomplete: " + failed,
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
        if not inbox.open and not _unfinished(receipt):
            return _report(Outcome.COMPLETE, "Nothing open.", answered=inbox.answered, malformed=inbox.malformed, conflicts=inbox.conflicts)
        return _report(Outcome.INCOMPLETE, "Refresh incomplete.", open_items=_open_items(inbox.open, receipt),
                       answered=inbox.answered, malformed=inbox.malformed, conflicts=inbox.conflicts)
    except RootRefused as error:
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
