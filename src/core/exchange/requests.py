from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path


@dataclass(frozen=True, slots=True)
class KindRule:
    kind: str
    rolling_name: str | None
    check: str


@dataclass(frozen=True, slots=True)
class Question:
    number: int
    text: str


@dataclass(frozen=True, slots=True)
class Request:
    request_id: str
    kind: str
    asked: datetime
    since: str | None
    questions: tuple[Question, ...]
    sha256: str


@dataclass(frozen=True, slots=True)
class Problem:
    name: str
    reason: str


@dataclass(frozen=True, slots=True)
class Inbox:
    requests: tuple[Request, ...]
    open: tuple[Request, ...]
    answered: tuple[str, ...]
    malformed: tuple[Problem, ...]
    conflicts: tuple[str, ...]


class RequestFormatError(ValueError):
    pass


_REQUEST_NAME = re.compile(r"REQ-[0-9]{8}-[0-9]{2}\.md\Z")
_QUESTION = re.compile(r"^([0-9]+)[.)]\s*(.*)$")
_KEY = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):\s*(.*)$")


def kind_rule(kind: str) -> KindRule:
    if kind == "status_update":
        return KindRule(kind, "status.md", "full")
    if kind == "profile_update":
        return KindRule(kind, "profile.md", "full")
    if kind == "map_check":
        return KindRule(kind, None, "map_check")
    return KindRule(kind, None, "full")


def _header(text: str) -> tuple[dict[str, str], str]:
    lines = text.splitlines()
    if not lines or lines[0] != "---":
        raise RequestFormatError("missing header")
    try:
        end = lines.index("---", 1)
    except ValueError as error:
        raise RequestFormatError("unterminated header") from error
    fields: dict[str, str] = {}
    for line in lines[1:end]:
        if not line.strip():
            continue
        match = _KEY.fullmatch(line)
        if not match:
            raise RequestFormatError("invalid header line")
        key, value = match.groups()
        if key in fields:
            raise RequestFormatError("duplicate header key")
        if value.startswith(("'", '"')):
            if len(value) < 2 or value[-1] != value[0]:
                raise RequestFormatError("invalid quoted header value")
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        fields[key] = value
    return fields, "\n".join(lines[end + 1:])


def _utc(value: str) -> datetime:
    if not re.search(r"(?:Z|[+-][0-9]{2}:[0-9]{2})$", value):
        raise RequestFormatError("date requires an offset")
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("offset missing")
        return parsed.astimezone(UTC)
    except (ValueError, OverflowError) as error:
        raise RequestFormatError("invalid date") from error


def parse_request(name: str, data: bytes) -> Request:
    if not _REQUEST_NAME.fullmatch(name):
        raise RequestFormatError("invalid request name")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise RequestFormatError("invalid UTF-8") from error
    fields, body = _header(text)
    if fields.get("id") != name[:-3]:
        raise RequestFormatError("id does not match the name")
    if not fields.get("kind") or not fields.get("asked"):
        raise RequestFormatError("missing kind or asked")
    if not set(fields) <= {"id", "kind", "asked", "since", "from"}:
        raise RequestFormatError("unknown header key")
    if "since" in fields and not fields["since"]:
        raise RequestFormatError("empty since")
    if "from" in fields and not fields["from"]:
        raise RequestFormatError("empty from")
    if not fields["kind"].strip():
        raise RequestFormatError("empty kind")
    asked = _utc(fields["asked"])
    questions: list[Question] = []
    parts: list[str] = []

    for line in body.splitlines():
        match = _QUESTION.match(line)
        if match:
            if parts:
                while parts and not parts[-1].strip():
                    parts.pop()
                questions.append(Question(len(questions) + 1, "\n".join(parts)))
            try:
                number = int(match.group(1))
            except ValueError as error:
                raise RequestFormatError("question number is invalid") from error
            if number != len(questions) + 1:
                raise RequestFormatError("question numbers must start at 1 and have no gaps or duplicates")
            parts = [match.group(2)]
        elif parts:
            parts.append(line)
    if not parts:
        raise RequestFormatError("missing questions")
    while parts and not parts[-1].strip():
        parts.pop()
    questions.append(Question(len(questions) + 1, "\n".join(parts)))
    if not all(question.text.strip() for question in questions):
        raise RequestFormatError("empty question")
    return Request(fields["id"], fields["kind"], asked, fields.get("since"), tuple(questions),
                   hashlib.sha256(data).hexdigest())


def is_complete_answer(name: str, data: bytes) -> bool:
    if not _REQUEST_NAME.fullmatch(name):
        return False
    try:
        fields, body = _header(data.decode("utf-8"))
    except (UnicodeDecodeError, RequestFormatError):
        return False
    lines = [line for line in body.splitlines() if line.strip()]
    return fields.get("id") == name[:-3] and bool(lines) and lines[-1] == "END OF ANSWER"


def _conflict(name: str) -> bool:
    return bool(re.search(r"(?:conflict|conflicted copy|copy of)", name, re.IGNORECASE))


def read_inbox(root: Path, *, guard: Callable[..., Path]) -> Inbox:
    questions = guard(root, root / "questions")
    answers = guard(root, root / "answers", allow_missing_leaf=True)
    requests: list[Request] = []
    malformed: list[Problem] = []
    conflicts: list[str] = []
    for path in sorted(questions.iterdir(), key=lambda item: item.name):
        path = guard(root, path)
        if _conflict(path.name):
            conflicts.append(path.name)
            continue
        if not path.is_file() or not _REQUEST_NAME.fullmatch(path.name):
            if path.is_file() and path.name.startswith("REQ-"):
                malformed.append(Problem(path.name, "invalid request name"))
            continue
        try:
            requests.append(parse_request(path.name, path.read_bytes()))
        except (RequestFormatError, UnicodeDecodeError) as error:
            malformed.append(Problem(path.name, str(error)))
    opened: list[Request] = []
    answered: list[str] = []
    if answers.exists():
        for path in sorted(answers.iterdir(), key=lambda item: item.name):
            path = guard(root, path)
            if _conflict(path.name):
                conflicts.append(path.name)
    for request in requests:
        path = answers / f"{request.request_id}.md"
        try:
            complete = is_complete_answer(path.name, guard(root, path, allow_missing_leaf=True).read_bytes())
        except FileNotFoundError:
            complete = False
        if complete:
            answered.append(request.request_id)
        else:
            opened.append(request)
    return Inbox(tuple(requests), tuple(opened), tuple(answered), tuple(malformed), tuple(sorted(set(conflicts))))


def open_names(root: Path, *, guard: Callable[..., Path]) -> tuple[str, ...]:
    questions = guard(root, root / "questions")
    answers = guard(root, root / "answers", allow_missing_leaf=True)
    names = {item.name for item in questions.iterdir() if _REQUEST_NAME.fullmatch(item.name) and not _conflict(item.name)}
    if answers.exists():
        names -= {item.name for item in answers.iterdir() if _REQUEST_NAME.fullmatch(item.name) and not _conflict(item.name)}
    return tuple(sorted(names))


def replacements(requests: tuple[Request, ...]) -> Mapping[str, str]:
    newest: dict[tuple[str, tuple[tuple[int, str], ...]], str] = {}
    edges: dict[str, str] = {}
    for request in sorted(requests, key=lambda item: item.request_id, reverse=True):
        key = (request.kind, tuple((question.number, " ".join(question.text.split()).casefold()) for question in request.questions))
        if key not in newest:
            newest[key] = request.request_id
        else:
            edges[request.request_id] = newest[key]
    return dict(sorted(edges.items()))
