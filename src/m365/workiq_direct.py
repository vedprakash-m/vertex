"""Bounded, read-only WorkIQ fetch session and Graph envelope boundary."""
from __future__ import annotations

from collections import deque
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
import json
from queue import Empty, Queue
import re
import subprocess
import threading
from time import monotonic
from typing import Any, Callable
from urllib.parse import parse_qsl, quote, unquote, unquote_plus, urlsplit, urlunsplit

from src.ai.safety.ai_trace_sanitizer import sanitize_ai_io
from src.m365.agency_bridge import AgencyBridge
from src.m365.workiq_process_tree import WorkIQProcessTree
from src.m365.workiq_retriever import WorkIQRunBudget


class DirectFetchError(RuntimeError):
    def __init__(self, reason: str, *, status: int | None = None, code: str | None = None) -> None:
        super().__init__(reason)
        self.reason, self.status, self.code = reason, status, code


_ID = re.compile(r"^[A-Za-z0-9_+-]{1,512}={0,2}$")
_TERM = re.compile(r"^[A-Za-z0-9 _.,:+@-]{1,120}$")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_BOUND = " AND received>="
_SEARCH_OPERATOR = re.compile(r"\b(?:AND|OR|NOT|NEAR|ONEAR|XRANK|WORDS)\b")
_ENCRYPTION_FLAGS = {"encryptionEnabled", "isEncrypted", "encrypted", "encryption"}
_OPTIONS = {"$select", "$filter", "$search", "$top", "startDateTime", "endDateTime"}
_EVENT = "/me/events/{id}/instances"
_FIELDS = {
    "calendar": "id,seriesMasterId,start,end,subject,organizer,webLink,bodyPreview",
    "mail": "id,conversationId,receivedDateTime,subject,sender,webLink,bodyPreview",
}
_ABSENT = object()
_MAX_LINE = 256 * 1024
_MAX_BUFFER = 2 * 1024 * 1024
_MAX_QUEUE = 64
_FETCH_REQUEST = object()
_LABEL_RESOURCE_KEYS = {"resourcePath", "resolution"}
_LABEL_VALUE_PATH = re.compile(r"/value/(0|[1-9][0-9]{0,8})")


def validate_identity(value: object) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise DirectFetchError("invalid_identity")
    return value


def _id(value: str) -> str:
    return quote(validate_identity(value), safe="")


def _term(value: str) -> str:
    if not isinstance(value, str) or not _TERM.fullmatch(value):
        raise DirectFetchError("invalid_term")
    return value


def _search_text(value: str) -> str:
    # Search ignores this punctuation, so names that contain it stay searchable under the strict character list.
    if not isinstance(value, str):
        return _term(value)
    plain = re.sub(r" *[\[\]()/&:][\[\]()/&: ]*", " ", value).strip(" ")
    return _term(_SEARCH_OPERATOR.sub(lambda match: match.group().lower(), plain))


def _received_since(value: object) -> str:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.isoformat()
    if not isinstance(value, str) or not _DATE.fullmatch(value):
        raise DirectFetchError("invalid_search")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise DirectFetchError("invalid_search") from None


def _mail_search(value: str) -> str:
    if not isinstance(value, str) or not value.startswith('"') or not value.endswith('"'):
        raise DirectFetchError("invalid_search")
    term, separator, since = value[1:-1].partition(_BOUND)
    if not separator or not _term(term) or _received_since(since) != since:
        raise DirectFetchError("invalid_search")
    if _search_text(term) != term:
        raise DirectFetchError("invalid_search")
    return term


def _time(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, TypeError, AttributeError):
        raise DirectFetchError("invalid_window") from None
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise DirectFetchError("invalid_window")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _window(start: str, end: str) -> tuple[str, str]:
    first, last = _time(start), _time(end)
    if datetime.fromisoformat(first.replace("Z", "+00:00")) >= datetime.fromisoformat(last.replace("Z", "+00:00")):
        raise DirectFetchError("invalid_window")
    return first, last


def _query(options: dict[str, str]) -> str:
    return "&".join(f"{quote(key, safe='$')}={quote(value, safe='')}" for key, value in options.items())


# The mail search service returns at most 25 records and writes that size into its next link.
MAIL_PAGE_SIZE = 25


class FetchRequest(str):
    """An allowlisted fetch path built by a route or continuation factory."""

    def __new__(cls, path: str, *, authority: object) -> FetchRequest:
        if authority is not _FETCH_REQUEST:
            raise DirectFetchError("invalid_path")
        return super().__new__(cls, path)


def instances_path(identity: str, start: str, end: str, limit: int = 10) -> FetchRequest:
    start, end = _window(start, end)
    if not 1 <= limit <= 50:
        raise DirectFetchError("invalid_limit")
    return FetchRequest(_EVENT.format(id=_id(identity)) + "?" + _query({
        "startDateTime": start, "endDateTime": end, "$select": _FIELDS["calendar"], "$top": str(limit),
    }), authority=_FETCH_REQUEST)


def calendar_path(start: str, end: str, limit: int = 10) -> FetchRequest:
    start, end = _window(start, end)
    if not 1 <= limit <= 50:
        raise DirectFetchError("invalid_limit")
    return FetchRequest("/me/calendarView?" + _query({
        "startDateTime": start, "endDateTime": end, "$select": _FIELDS["calendar"], "$top": str(limit),
    }), authority=_FETCH_REQUEST)


def mail_path(term: str, received_since: date | str, limit: int = MAIL_PAGE_SIZE) -> FetchRequest:
    if not 1 <= limit <= MAIL_PAGE_SIZE:
        raise DirectFetchError("invalid_limit")
    return FetchRequest("/me/messages?" + _query({"$search": f'"{_search_text(term)}{_BOUND}{_received_since(received_since)}"', "$select": _FIELDS["mail"], "$top": str(limit)}),
                        authority=_FETCH_REQUEST)


def _options(path: str) -> tuple[str, dict[str, str]]:
    if (not isinstance(path, str) or len(path) > 8192 or not path.isascii()
            or not path.startswith("/") or path.startswith("//") or any(ord(ch) < 32 or ord(ch) == 127 or ch in "#\\" for ch in path)):
        raise DirectFetchError("invalid_path")
    parsed = urlsplit(path)
    if parsed.scheme or parsed.netloc or parsed.fragment or any(ch.isspace() for ch in path):
        raise DirectFetchError("invalid_path")
    if parsed.path != "/me/messages" and parsed.path != "/me/calendarView" and not re.fullmatch(r"/me/events/(?:[A-Za-z0-9_-]|%[0-9A-F]{2}){1,514}/instances", parsed.path):
        raise DirectFetchError("invalid_path")
    if parsed.path.startswith("/me/events/"):
        _id(unquote(parsed.path.split("/")[3]))
    options: dict[str, str] = {}
    for key, value in parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True):
        if key in options or key not in _OPTIONS | {"$skiptoken", "$skip"}:
            raise DirectFetchError("invalid_option")
        options[key] = value
    if options.get("$select") != _FIELDS["mail" if parsed.path == "/me/messages" else "calendar"]:
        raise DirectFetchError("invalid_select")
    if options.get("$top") not in {str(i) for i in range(1, 51)}:
        raise DirectFetchError("invalid_limit")
    if parsed.path == "/me/messages":
        _mail_search(options.get("$search", ""))
        if int(options["$top"]) > MAIL_PAGE_SIZE:
            raise DirectFetchError("invalid_limit")
        if "$filter" in options or "startDateTime" in options or "endDateTime" in options:
            raise DirectFetchError("invalid_option")
    else:
        if "$search" in options or "$filter" in options or "startDateTime" not in options or "endDateTime" not in options:
            raise DirectFetchError("invalid_option")
        _window(options["startDateTime"], options["endDateTime"])
    return parsed.path, options


def next_path(request: FetchRequest, continuation: object) -> FetchRequest:
    if not isinstance(request, FetchRequest) or not isinstance(continuation, str) or not continuation:
        raise DirectFetchError("invalid_cursor")
    try:
        resource, original = _options(request)
        next_resource, options = _options(continuation)
    except (DirectFetchError, ValueError):
        raise DirectFetchError("invalid_cursor") from None
    if resource != next_resource or ("$skip" in options) == ("$skiptoken" in options):
        raise DirectFetchError("invalid_cursor")
    if any(options.get(key) != value for key, value in original.items() if key not in {"$skip", "$skiptoken", "$top"}):
        raise DirectFetchError("invalid_cursor")
    if int(options["$top"]) > int(original["$top"]):
        raise DirectFetchError("invalid_cursor")
    if set(options) - set(original) - {"$skip", "$skiptoken"}:
        raise DirectFetchError("invalid_cursor")
    if not options.get("$skiptoken") and (not options.get("$skip") or not options["$skip"].isdigit()):
        raise DirectFetchError("invalid_cursor")
    if cursor_identity(request) == cursor_identity(continuation):
        raise DirectFetchError("invalid_cursor")
    return FetchRequest(continuation, authority=_FETCH_REQUEST)


def cursor_identity(path: str) -> tuple[str, tuple[tuple[str, str], ...]]:
    resource, options = _options(path)
    return resource, tuple(sorted((key, value) for key, value in options.items() if key in {"$skip", "$skiptoken"}))


def page_limit(result_limit: int | None) -> int:
    return max(1, min(50, result_limit if isinstance(result_limit, int) and not isinstance(result_limit, bool) else 50))


@dataclass(frozen=True, slots=True)
class FetchPage:
    records: list[dict[str, Any]]
    next_link: str | None = None
    status: int = 200


def _sender(value: Any) -> str | None:
    if isinstance(value, dict):
        value = value.get("emailAddress", value)
        if not isinstance(value, dict):
            return None
        address = value.get("address")
        if isinstance(address, str) and "@" in address and (alias := address.partition("@")[0].strip()):
            return _scrub(alias)
        return next((_scrub(value[key]) for key in ("name", "displayName")
                     if isinstance(value.get(key), str) and value[key].strip()), None)
    return _scrub(value.partition("@")[0].strip()) if isinstance(value, str) and value.strip() else None


def _label_state(labels: Any, *, nested: bool = False) -> str | None:
    if labels is _ABSENT:
        return None
    names = {"name", "displayName"}
    bare_wrapper = isinstance(labels, dict)
    if bare_wrapper:
        labels = [labels]
    if not isinstance(labels, list):
        return "unknown_label"
    unknown = False
    for label in labels:
        if not isinstance(label, dict):
            unknown = True
            continue
        values = [label[key] for key in names & label.keys()]
        encryption = [label[key] for key in _ENCRYPTION_FLAGS & label.keys()]
        if any(flag is True for flag in encryption) or any(
            isinstance(name, str) and "highly confidential" in name.casefold() for name in values
        ):
            return "restricted_label"
        if any(not isinstance(flag, bool) for flag in encryption):
            unknown = True
        if "labels" in label:
            if nested or not isinstance(label["labels"], list):
                unknown = True
                continue
            state = _label_state(label["labels"], nested=True)
            if state == "restricted_label":
                return state
            if (state is not None or label.keys() - _ENCRYPTION_FLAGS - _LABEL_RESOURCE_KEYS - {"labels"}
                    or ((not bare_wrapper or _LABEL_RESOURCE_KEYS & label.keys()) and not (
                        isinstance(label.get("resourcePath"), str) and label["resourcePath"]
                        and label.get("resolution") == "resolved"
                    ))):
                unknown = True
        elif (_LABEL_RESOURCE_KEYS & label.keys() or not values
              or any(not isinstance(name, str) or not name.strip() for name in values)):
            unknown = True
    return "unknown_label" if unknown else None


def _restriction(*values: str | None) -> str | None:
    return "restricted_label" if "restricted_label" in values else "unknown_label" if "unknown_label" in values else None


def _record_label_states(labels: Any, count: int) -> list[str | None]:
    entries = labels if isinstance(labels, list) else [labels]
    if not any(isinstance(entry, dict) and _LABEL_RESOURCE_KEYS & entry.keys() for entry in entries):
        return [_label_state(labels)] * count
    by_index: dict[int, str | None] = {}
    page_state = None
    for entry in entries:
        state = _label_state([entry])
        path = entry.get("resourcePath") if isinstance(entry, dict) else None
        match = _LABEL_VALUE_PATH.fullmatch(path) if isinstance(path, str) else None
        if match is not None and (index := int(match[1])) < count:
            by_index[index] = _restriction(by_index.get(index), state)
        else:
            page_state = _restriction(page_state, state)
    return [_restriction(page_state, by_index.get(index, "unknown_label")) for index in range(count)]


def _scrub(value: str) -> str:
    return sanitize_ai_io(value.encode("utf-8", errors="replace").decode(), max_excerpt_bytes=500).text


def _link(value: str) -> str | None:
    try:
        parts = urlsplit(value)
        if parts.scheme != "https" or not parts.hostname or parts.username is not None or any(ord(ch) < 32 for ch in value):
            return None
        query = unquote_plus(parts.query)
        scrubbed = _scrub(query)
        fragment = unquote(parts.fragment)
        safe_fragment = _scrub(fragment)
        prefix = urlsplit(_scrub(urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))))
        return urlunsplit((prefix.scheme, prefix.netloc, prefix.path,
                           parts.query if scrubbed == query else quote(scrubbed, safe="&="),
                           parts.fragment if safe_fragment == fragment else quote(safe_fragment)))
    except ValueError:
        return None


def project_record(record: dict[str, Any], *, calendar: bool) -> dict[str, Any]:
    mapped: dict[str, Any] = {key: _scrub(record[key]) for key in ("subject", "bodyPreview") if isinstance(record.get(key), str)}
    for key in ("id", "seriesMasterId" if calendar else "conversationId"):
        value = record.get(key)
        if isinstance(value, str) and _ID.fullmatch(value):
            mapped[key] = value
    for key in ("start", "end") if calendar else ("receivedDateTime",):
        value = record.get(key)
        nested = value if calendar and isinstance(value, dict) else None
        timestamp = nested.get("dateTime") if nested is not None else value
        if not isinstance(timestamp, str):
            continue
        try:
            timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).isoformat().replace("+00:00", "Z")
        except ValueError:
            continue
        if nested is not None:
            zone = nested.get("timeZone")
            mapped[key] = {"dateTime": timestamp}
            if isinstance(zone, str):
                mapped[key]["timeZone"] = _scrub(zone)
        else:
            mapped[key] = timestamp
    for src, dst in (("organizer", "sender"),) if calendar else (("sender", "sender"), ("from", "from")):
        sender = _sender(record.get(src))
        if sender is not None:
            mapped[dst] = sender
    link = record.get("webLink", record.get("webUrl"))
    if isinstance(link, str) and (safe_link := _link(link)) is not None:
        mapped["webUrl"] = safe_link
    if calendar and "id" in mapped:
        mapped["occurrenceId"] = mapped["id"]
    return mapped


def unwrap_fetch(payload: Any, *, calendar: bool | None = None) -> FetchPage:
    if not isinstance(payload, dict):
        raise DirectFetchError("invalid_envelope")
    if type(payload.get("isError")) is not bool:
        raise DirectFetchError("invalid_envelope")
    envelope = payload.get("structuredContent")
    if not isinstance(envelope, dict):
        raise DirectFetchError("invalid_envelope")
    if payload.get("isError") is True:
        status, code = None, None
        rows = envelope.get("results") if isinstance(envelope, dict) else None
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise DirectFetchError("invalid_envelope")
        status = rows[0].get("statusCode") if type(rows[0].get("statusCode")) is int else None
        if type(rows[0].get("statusCode")) is not int:
            raise DirectFetchError("invalid_envelope")
        error = rows[0].get("error")
        inner = error.get("error") if isinstance(error, dict) else None
        code = inner.get("code") if isinstance(inner, dict) and isinstance(inner.get("code"), str) else None
        if code is None and isinstance(error, dict) and isinstance(error.get("code"), str):
            code = error["code"]
        raise DirectFetchError("provider_error", status=status, code=code)
    rows = envelope.get("results") if isinstance(envelope, dict) else None
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        raise DirectFetchError("invalid_envelope")
    row = rows[0]
    if type(row.get("statusCode")) is not int:
        raise DirectFetchError("invalid_envelope")
    if row.get("statusCode") != 200:
        error = row.get("error")
        inner = error.get("error") if isinstance(error, dict) else None
        code = inner.get("code") if isinstance(inner, dict) and isinstance(inner.get("code"), str) else error.get("code") if isinstance(error, dict) and isinstance(error.get("code"), str) else None
        raise DirectFetchError("provider_error", status=row.get("statusCode"), code=code)
    data = row.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("value"), list):
        raise DirectFetchError("invalid_data")
    if any(not isinstance(record, dict) for record in data["value"]):
        raise DirectFetchError("invalid_data")
    if "@odata.nextLink" in data and (not isinstance(data["@odata.nextLink"], str) or not data["@odata.nextLink"]):
        raise DirectFetchError("invalid_cursor")
    label_states = _record_label_states(row.get("sensitivityLabels", _ABSENT), len(data["value"]))
    records = []
    for record, label in zip(data["value"], label_states, strict=True):
        is_calendar = calendar if calendar is not None else any(key in record for key in ("seriesMasterId", "organizer", "start", "end", "occurrenceId"))
        mapped = project_record(record, calendar=is_calendar)
        restriction = _restriction(label, _label_state(record.get("sensitivityLabels", _ABSENT)))
        if any(record.get(key) is True for key in _ENCRYPTION_FLAGS):
            restriction = "restricted_label"
        if restriction == "unknown_label" and not is_calendar:
            mapped["labelUnverified"] = True
        elif restriction:
            mapped["_direct_discard"] = restriction
        elif not is_calendar and "sensitivityLabels" not in row and "sensitivityLabels" not in record:
            mapped["labelUnverified"] = True
        records.append(mapped)
    return FetchPage(records, data.get("@odata.nextLink"))


def fetch_pages(session: Any, requests: Sequence[tuple[str, FetchRequest]], *,
                budget: WorkIQRunBudget | None, page_limit: int) -> Iterator[tuple[str, FetchPage]]:
    """Read pages in turn, bounded by pages and time. The call limit is for questions, not for these reads."""
    pending: deque[tuple[str, FetchRequest, str | None, set[tuple[str, tuple[tuple[str, str], ...]]]]] = deque(
        (term, path, None, set()) for term, path in requests
    )
    pages = 0
    while pending:
        if pages >= page_limit or (budget is not None and budget.past_deadline()):
            raise DirectFetchError("stopped_by_limit")
        term, path, continuation, seen = pending.popleft()
        if continuation is not None:
            path = next_path(path, continuation)
            identity = cursor_identity(path)
            if identity in seen:
                raise DirectFetchError("invalid_cursor")
            seen.add(identity)
        try:
            page = session.fetch(path, deadline=budget.absolute_deadline() if budget is not None else None)
        except DirectFetchError:
            if budget is not None:
                budget.past_deadline()
            raise
        pages += 1
        yield term, page
        if page.next_link is not None:
            pending.append((term, path, page.next_link, seen))


def discovery_fetch(session: Any, path: FetchRequest | Sequence[tuple[str, FetchRequest]], bridge: Any,
                    counts: dict[str, int] | None, *,
                    page_limit: int | None = None) -> tuple[list[dict[str, Any]], str | None]:
    budget = getattr(bridge, "budget", None)
    requests = (("", path),) if isinstance(path, FetchRequest) else path
    records: list[dict[str, Any]] = []
    try:
        for _, page in fetch_pages(session, requests, budget=budget if isinstance(budget, WorkIQRunBudget) else None,
                                   page_limit=50 if page_limit is None else page_limit):
            if counts is not None:
                counts["received"] = counts.get("received", 0) + len(page.records)
                counts["pages"] = counts.get("pages", 0) + 1
            for record in page.records:
                reason = record.get("_direct_discard")
                if reason:
                    if counts is not None:
                        counts[f"reason:{reason}"] = counts.get(f"reason:{reason}", 0) + 1
                else:
                    records.append(record)
    except DirectFetchError as error:
        return records, "death_mid_run" if getattr(session, "death", False) else error.reason
    return records, None


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise DirectFetchError("protocol_error")
        result[key] = value
    return result


class WorkIQDirectSession:
    def __init__(self, *, start_timeout: float = 60,
                 call_timeout: float = 120, clock: Callable[[], float] = monotonic,
                 max_line_bytes: int = _MAX_LINE, max_buffer_bytes: int = _MAX_BUFFER,
                 max_queue: int = _MAX_QUEUE) -> None:
        self.start_timeout, self.call_timeout, self.clock = start_timeout, call_timeout, clock
        self.max_line_bytes, self.max_buffer_bytes, self.max_queue = max_line_bytes, max_buffer_bytes, max_queue
        self.process: subprocess.Popen[bytes] | None = None
        self._lock = threading.Lock()
        self._tree: WorkIQProcessTree | None = None
        self._queue: Queue[Any] = Queue()
        self._buffered = [0]
        self._buffer_lock = threading.Lock()
        self._id = 1
        self._restarts = 0
        self._started = False
        self._failed = False
        self.phase_deadline: float | None = None
        self.start_failure = False
        self.death = False

    def _discard(self, deadline: float | None = None) -> None:
        process, self.process = self.process, None
        tree, self._tree = self._tree, None
        self._started = False
        end = min(value for value in (self.clock() + 1, self.phase_deadline, deadline) if value is not None)
        if tree is not None:
            tree.stop()
        if process is None:
            return
        try:
            if self.clock() < end:
                AgencyBridge._stop_process_bounded(process, end, clock=self.clock)
        except (OSError, subprocess.TimeoutExpired):
            pass
        finally:
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    AgencyBridge._close_stream_bounded(stream, timeout=max(0.0, min(.05, end - self.clock())))

    @property
    def available(self) -> bool:
        return not self._failed

    def close(self, deadline: float | None = None) -> None:
        self._discard(deadline)

    def _write(self, value: dict[str, Any], deadline: float) -> None:
        if self.process is None or self.process.stdin is None:
            raise DirectFetchError("session_unavailable")
        remaining = deadline - self.clock()
        if remaining <= 0 or not AgencyBridge._write_stream_bounded(
            self.process.stdin, (json.dumps(value) + "\n").encode(), timeout=remaining
        ):
            raise DirectFetchError("timeout")

    def _read(self, identity: int, deadline: float) -> dict[str, Any]:
        while self.clock() < deadline:
            try:
                value = self._queue.get(timeout=max(0.0, deadline - self.clock()))
            except Empty:
                break
            if isinstance(value, tuple):
                size, value = value
                with self._buffer_lock:
                    self._buffered[0] -= size
            if self.clock() >= deadline:
                break
            if isinstance(value, DirectFetchError):
                raise value
            if value is None:
                self.death = self._started
                raise DirectFetchError("session_unavailable")
            if not isinstance(value, dict) or value.get("jsonrpc") != "2.0":
                continue
            if not self._valid_id(value.get("id")) or value.get("id") != identity:
                continue
            if "error" in value:
                raise DirectFetchError("protocol_error")
            if not isinstance(value.get("result"), dict):
                raise DirectFetchError("invalid_response")
            return value["result"]
        raise DirectFetchError("timeout")

    @staticmethod
    def _valid_id(value: object) -> bool:
        return type(value) is int

    @staticmethod
    def _launch(**options: Any) -> subprocess.Popen[bytes]:
        return subprocess.Popen(["agency", "mcp", "workiq", "--transport", "stdio"], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **options)

    def _start(self, deadline: float) -> None:
        if self._started:
            return
        if self._failed:
            raise DirectFetchError("session_unavailable")
        end = min(deadline, self.clock() + self.start_timeout)
        if self.clock() >= end:
            raise DirectFetchError("timeout")
        queue: Queue[Any] = Queue()
        self._queue = queue
        self._buffered = buffered = [0]
        self._buffer_lock = buffer_lock = threading.Lock()
        self._id, self.death = 1, False
        try:
            self._tree = tree = WorkIQProcessTree()
            if self.clock() >= end:
                raise DirectFetchError("timeout")
            self.process = process = self._launch(**tree.launch_options())
            tree.attach(process)
        except OSError:
            self._failed = True
            raise DirectFetchError("session_unavailable") from None
        stream = process.stdout

        def read() -> None:
            try:
                if stream is not None:
                    while True:
                        line = stream.readline(self.max_line_bytes + 1)
                        if not line:
                            break
                        if len(line) > self.max_line_bytes or not line.endswith(b"\n"):
                            queue.put(DirectFetchError("reply_too_large"))
                            return
                        with buffer_lock:
                            if queue.qsize() >= self.max_queue or buffered[0] + len(line) > self.max_buffer_bytes:
                                if queue.qsize() >= self.max_queue:
                                    try:
                                        dropped = queue.get_nowait()
                                        if isinstance(dropped, tuple):
                                            buffered[0] -= dropped[0]
                                    except Empty:
                                        pass
                                queue.put(DirectFetchError("reply_too_large"))
                                return
                            buffered[0] += len(line)
                        try:
                            queue.put((len(line), json.loads(line, object_pairs_hook=_unique_object)))
                        except DirectFetchError as error:
                            queue.put((len(line), error))
                            return
                        except (ValueError, RecursionError):
                            queue.put((len(line), {}))
            except (OSError, ValueError):
                pass
            queue.put(None)
        threading.Thread(target=read, daemon=True).start()
        self._write({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "vertex", "version": "1.0"},
        }}, end)
        self._read(1, end)
        self._write({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}, end)
        self._started = True

    def fetch(self, path: FetchRequest, *, tool: str = "fetch", deadline: float | None = None,
              budget: WorkIQRunBudget | None = None) -> FetchPage:
        if tool != "fetch":
            raise DirectFetchError("refused_tool")
        if not isinstance(path, FetchRequest):
            raise DirectFetchError("invalid_path")
        try:
            _options(path)
        except ValueError:
            raise DirectFetchError("invalid_path") from None
        end = deadline if deadline is not None else self.clock() + 120
        if self.phase_deadline is not None:
            end = min(end, self.phase_deadline)
        if budget is not None:
            end = min(end, budget.absolute_deadline())
        if not self._lock.acquire(timeout=max(0.0, end - self.clock())):
            raise DirectFetchError("timeout")
        try:
            if self._failed:
                raise DirectFetchError("session_unavailable")
            try:
                self._start(end)
            except DirectFetchError:
                self._discard(end)
                if self._restarts >= 1 or self.clock() >= end:
                    self._failed = True
                    self.start_failure = True
                    raise
                self._restarts += 1
                try:
                    self._start(end)
                except DirectFetchError:
                    self._failed = True
                    self.start_failure = True
                    raise
            return self._fetch(path, end, budget)
        except DirectFetchError as error:
            if error.reason in {"provider_error", "invalid_cursor", "invalid_data", "invalid_envelope", "stopped_by_limit"}:
                raise
            self._discard(end)
            if self._restarts >= 1:
                self._failed = True
            elif error.reason in {"timeout", "session_unavailable", "invalid_response", "protocol_error", "reply_too_large"}:
                self._restarts += 1
            raise
        finally:
            self._lock.release()

    def _fetch(self, path: FetchRequest, end: float, budget: WorkIQRunBudget | None) -> FetchPage:
        now = self.clock()
        if now >= end:
            raise DirectFetchError("timeout")
        if budget is not None and budget.past_deadline():
            raise DirectFetchError("stopped_by_limit")
        self._id += 1
        end = min(end, now + self.call_timeout)
        self._write({"jsonrpc": "2.0", "id": self._id, "method": "tools/call",
                     "params": {"name": "fetch", "arguments": {"entityUrls": [path]}}}, end)
        return unwrap_fetch(self._read(self._id, end),
                            calendar=path.startswith("/me/events/") or path.startswith("/me/calendarView"))
