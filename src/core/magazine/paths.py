from __future__ import annotations

from collections.abc import Mapping
import json
from pathlib import Path
import re


_PROGRAM_ID = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
_EDITION_ID = _PROGRAM_ID
_RESERVED = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"com{number}" for number in range(1, 10)),
    *(f"lpt{number}" for number in range(1, 10)),
}


def _validate_id(value: object, pattern: re.Pattern[str], name: str) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise ValueError(f"{name} has invalid format: {value!r}.")
    normalized = value.casefold()
    if normalized in _RESERVED or normalized.split("-", 1)[0] in _RESERVED:
        raise ValueError(f"{name} uses a Windows-reserved name: {value!r}.")
    return value


def _contained(root: Path, target: Path, *, name: str) -> Path:
    resolved_root = root.resolve()
    resolved_target = target.resolve()
    if not resolved_target.is_relative_to(resolved_root):
        raise ValueError(f"{name} escapes the resolved root {resolved_root}.")
    return resolved_target


def resolve_program_root(programs_root: Path, program_id: str) -> Path:
    """Resolve a validated program root below the programs directory."""
    identifier = _validate_id(program_id, _PROGRAM_ID, "program id")
    return _contained(
        programs_root,
        programs_root / identifier,
        name="program path",
    )


def resolve_magazine_root(programs_root: Path, program_id: str) -> Path:
    """Resolve a validated magazine root below one program."""
    program_root = resolve_program_root(programs_root, program_id)
    return _contained(program_root, program_root / "magazine", name="magazine path")


def resolve_magazine_path(
    programs_root: Path,
    program_id: str,
    *parts: str,
) -> Path:
    """Resolve and contain a magazine path after links and junctions."""
    magazine_root = resolve_magazine_root(programs_root, program_id)
    relative_parts: list[str] = []
    for value in parts:
        if not isinstance(value, str) or not value or value in {".", ".."}:
            raise ValueError("magazine path parts must be non-empty relative names.")
        parsed = Path(value)
        if parsed.is_absolute() or parsed.drive or len(parsed.parts) != 1:
            raise ValueError("magazine path parts must be relative single names.")
        relative_parts.append(value)
    return _contained(
        magazine_root,
        magazine_root.joinpath(*relative_parts),
        name="magazine path",
    )


def resolve_edition_root(
    programs_root: Path,
    program_id: str,
    edition_id: str,
) -> Path:
    """Resolve a validated newsletter edition root."""
    identifier = _validate_id(edition_id, _EDITION_ID, "edition id")
    return resolve_magazine_path(
        programs_root,
        program_id,
        "editions",
        identifier,
    )


def resolve_issue_root(
    programs_root: Path,
    program_id: str,
    edition_id: str,
    issue: int,
) -> Path:
    """Resolve a validated newsletter issue root."""
    if isinstance(issue, bool) or not isinstance(issue, int) or issue < 1:
        raise ValueError("issue must be a positive integer.")
    return resolve_magazine_path(
        programs_root,
        program_id,
        "editions",
        _validate_id(edition_id, _EDITION_ID, "edition id"),
        "issues",
        f"issue_{issue:03d}",
    )


def resolve_ingress_file(
    source: Path,
    *,
    maximum_bytes: int,
    allowed_root: Path | None = None,
) -> Path:
    """Validate one operator-selected ingress file and return its resolved path."""
    if (
        isinstance(maximum_bytes, bool)
        or not isinstance(maximum_bytes, int)
        or maximum_bytes < 1
    ):
        raise ValueError("maximum_bytes must be a positive integer.")
    if allowed_root is not None:
        resolved_root = allowed_root.resolve()
        resolved = source.resolve()
        if not resolved.is_relative_to(resolved_root):
            raise ValueError(
                f"Ingress path escapes the resolved root {resolved_root}."
            )
    else:
        resolved = source.resolve()
    if not resolved.is_file():
        raise ValueError("Ingress path must name an existing file.")
    if resolved.stat().st_size > maximum_bytes:
        raise ValueError(f"Ingress file exceeds the maximum size of {maximum_bytes} bytes.")
    if resolved.suffix.casefold() == ".json":
        try:
            payload = json.loads(resolved.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise ValueError("Ingress JSON is malformed.") from error
        if not isinstance(payload, Mapping):
            raise ValueError("Ingress JSON must contain one object.")
    return resolved


__all__ = [
    "resolve_edition_root",
    "resolve_ingress_file",
    "resolve_issue_root",
    "resolve_magazine_path",
    "resolve_magazine_root",
    "resolve_program_root",
]
