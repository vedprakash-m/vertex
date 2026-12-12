from __future__ import annotations

import os
from pathlib import Path

import pytest

from src.core.magazine.paths import (
    resolve_ingress_file,
    resolve_issue_root,
    resolve_magazine_path,
    resolve_program_root,
)


def test_program_and_issue_resolvers_reject_untrusted_ids(tmp_path: Path) -> None:
    programs_root = tmp_path / "programs"
    (programs_root / "acme").mkdir(parents=True)

    assert resolve_program_root(programs_root, "acme") == (
        programs_root / "acme"
    ).resolve()
    assert resolve_issue_root(programs_root, "acme", "acme_wins", 1).name == (
        "issue_001"
    )

    with pytest.raises(ValueError, match="program id"):
        resolve_program_root(programs_root, "../outside")
    with pytest.raises(ValueError, match="Windows-reserved"):
        resolve_program_root(programs_root, "con")
    with pytest.raises(ValueError, match="edition id"):
        resolve_issue_root(programs_root, "acme", "../outside", 1)
    with pytest.raises(ValueError, match="issue"):
        resolve_issue_root(programs_root, "acme", "acme_wins", 0)


def test_magazine_path_rejects_absolute_parent_and_link_escape(tmp_path: Path) -> None:
    programs_root = tmp_path / "programs"
    magazine_root = programs_root / "acme" / "magazine"
    outside = tmp_path / "outside"
    magazine_root.mkdir(parents=True)
    outside.mkdir()

    with pytest.raises(ValueError, match="escapes|relative"):
        resolve_magazine_path(programs_root, "acme", "..", "outside")
    with pytest.raises(ValueError, match="escapes|relative"):
        resolve_magazine_path(programs_root, "acme", str(outside))
    with pytest.raises(ValueError, match="relative names"):
        resolve_magazine_path(programs_root, "acme", ".")

    link = magazine_root / "linked"
    try:
        os.symlink(outside, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Directory symlinks are unavailable on this host.")
    with pytest.raises(ValueError, match="escapes"):
        resolve_magazine_path(programs_root, "acme", "linked", "escape.yaml")


def test_ingress_rejects_non_file_and_oversized_input(tmp_path: Path) -> None:
    missing = tmp_path / "missing.json"
    with pytest.raises(ValueError, match="file"):
        resolve_ingress_file(missing, maximum_bytes=32)

    source = tmp_path / "readback.json"
    source.write_text("x" * 33, encoding="utf-8")
    with pytest.raises(ValueError, match="maximum size"):
        resolve_ingress_file(source, maximum_bytes=32)
    with pytest.raises(ValueError, match="positive integer"):
        resolve_ingress_file(source, maximum_bytes=0)

    source.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="malformed"):
        resolve_ingress_file(source, maximum_bytes=32)

    source.write_text('{"ok":true}', encoding="utf-8")
    assert resolve_ingress_file(source, maximum_bytes=32) == source.resolve()
