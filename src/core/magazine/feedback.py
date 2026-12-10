from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum
import os
from pathlib import Path
import tempfile
from typing import Iterable


_HEADER = "| Date | From | Request | Disposition | Notes |"
_SEPARATOR = "|---|---|---|---|---|"


class FeedbackDisposition(str, Enum):
    CONFIGURATION_CHANGE = "Configuration change"
    DESIGN_CHANGE = "Design change"
    CONTENT_CORRECTION = "Content correction"
    DECLINED = "Declined"


@dataclass(frozen=True, slots=True)
class FeedbackRecord:
    feedback_date: date
    source: str
    request: str
    disposition: FeedbackDisposition
    note: str

    def __post_init__(self) -> None:
        if not isinstance(self.feedback_date, date):
            raise ValueError("feedback_date must be a date.")
        if not isinstance(self.source, str) or not self.source.strip():
            raise ValueError("source must be non-empty text.")
        if not isinstance(self.request, str) or not self.request.strip():
            raise ValueError("request must be non-empty text.")
        if not isinstance(self.disposition, FeedbackDisposition):
            raise ValueError("disposition must be a FeedbackDisposition.")
        if not isinstance(self.note, str):
            raise ValueError("note must be text.")
        if self.disposition is FeedbackDisposition.DECLINED and not self.note.strip():
            raise ValueError("Declined feedback requires a note.")


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("|", r"\|").replace("\n", " ")


def _split_row(line: str) -> tuple[str, ...]:
    if not line.startswith("|") or not line.endswith("|"):
        raise ValueError("Feedback rows must start and end with '|'.")
    cells: list[str] = []
    current: list[str] = []
    escaped = False
    for char in line[1:-1]:
        if escaped:
            current.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == "|":
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    if escaped:
        raise ValueError("Feedback row ends with an incomplete escape.")
    cells.append("".join(current).strip())
    return tuple(cells)


def _row(record: FeedbackRecord) -> str:
    return (
        f"| {record.feedback_date.isoformat()} "
        f"| {_escape(record.source)} "
        f"| {_escape(record.request)} "
        f"| {record.disposition.value} "
        f"| {_escape(record.note)} |"
    )


def render_feedback(records: Iterable[FeedbackRecord]) -> str:
    rows = tuple(records)
    if not all(isinstance(record, FeedbackRecord) for record in rows):
        raise ValueError("records must contain FeedbackRecord values.")
    return "\n".join((_HEADER, _SEPARATOR, *(_row(record) for record in rows))) + "\n"


def load_feedback(path: Path) -> tuple[FeedbackRecord, ...]:
    if not path.exists():
        return ()
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        return ()
    lines = text.splitlines()
    if len(lines) < 2 or lines[0] != _HEADER or lines[1] != _SEPARATOR:
        raise ValueError("Feedback file has an unsupported table header.")
    records: list[FeedbackRecord] = []
    for line in lines[2:]:
        if not line.strip():
            continue
        cells = _split_row(line)
        if len(cells) != 5:
            raise ValueError("Feedback row must have five columns.")
        try:
            feedback_date = date.fromisoformat(cells[0])
            disposition = FeedbackDisposition(cells[3])
        except ValueError as error:
            raise ValueError("Feedback row has an invalid date or disposition.") from error
        records.append(
            FeedbackRecord(
                feedback_date=feedback_date,
                source=cells[1],
                request=cells[2],
                disposition=disposition,
                note=cells[4],
            )
        )
    return tuple(records)


def append_feedback(path: Path, record: FeedbackRecord) -> bool:
    records = load_feedback(path)
    if record in records:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    content = render_feedback((*records, record))
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return True
