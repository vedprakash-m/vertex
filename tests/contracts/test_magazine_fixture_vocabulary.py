from __future__ import annotations

from pathlib import Path

import yaml


FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "magazine"
FORBIDDEN_LITERALS = ("\u2014", "[TBD]", "Sponsors:", "TODO", "http://")
ALLOWED_PROGRAMS = {"acme", "program_b"}
ALLOWED_EDITIONS = {"acme_wins", "program_b_notes"}


def _fixture_files() -> list[Path]:
    return sorted(path for path in FIXTURE_ROOT.rglob("*") if path.is_file())


def test_magazine_fixtures_contain_no_forbidden_literals() -> None:
    violations = [
        (path.relative_to(FIXTURE_ROOT).as_posix(), literal)
        for path in _fixture_files()
        for literal in FORBIDDEN_LITERALS
        if literal in path.read_text(encoding="utf-8")
    ]

    assert violations == []


def test_magazine_fixture_yaml_uses_only_synthetic_namespaces() -> None:
    programs: set[str] = set()
    editions: set[str] = set()
    for path in _fixture_files():
        if path.suffix != ".yaml":
            continue
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            continue
        if "program_id" in payload:
            programs.add(payload["program_id"])
        if "edition_id" in payload:
            editions.add(payload["edition_id"])

    assert programs
    assert editions
    assert programs <= ALLOWED_PROGRAMS
    assert editions <= ALLOWED_EDITIONS
