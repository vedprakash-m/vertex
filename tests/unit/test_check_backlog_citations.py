"""Unit tests for scripts/check_backlog_citations.py (retired backlog paths).

PRD and CHANGELOG current-work citations may no longer use retired private
backlog/plan paths. Historical references in other documentation remain the
responsibility of the owning spec lane.
KNOWN_FUTURE_PATHS separately lets a handful of documented
not-built-yet/no-longer-exists paths pass without disabling the checker
for every real backlog reference.
"""

from __future__ import annotations

import pytest

from scripts.check_backlog_citations import KNOWN_FUTURE_PATHS, VALIDATED_PREFIXES, _validate_path


@pytest.mark.parametrize("path", ["specs/backlog.md", "specs/bklg.md", "specs/plan.md"])
def test_retired_backlog_authority_paths_are_flagged(path: str) -> None:
    assert not any(prefix.startswith("specs/backlog.md") for prefix in VALIDATED_PREFIXES)
    assert _validate_path(path) == path


def test_known_future_paths_never_flagged() -> None:
    for path in KNOWN_FUTURE_PATHS:
        assert _validate_path(path) is None, f"{path} should be exempted via KNOWN_FUTURE_PATHS"


def test_an_unknown_missing_src_path_is_still_flagged() -> None:
    """The exception list must not become a blanket bypass -- a genuinely
    missing, non-exempted path under a validated prefix must still fail."""
    result = _validate_path("src/this_file_does_not_exist_anywhere.py")
    assert result == "src/this_file_does_not_exist_anywhere.py"


def test_a_real_existing_path_is_not_flagged() -> None:
    assert _validate_path("scripts/check_backlog_citations.py") is None
