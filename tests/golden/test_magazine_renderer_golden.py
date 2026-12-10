from __future__ import annotations

import difflib
import hashlib
import json
import sys
import types
from pathlib import Path

import pytest

from src.core.magazine.renderer import render_issue
from tests.unit.test_magazine_renderer import (
    PracticeItem,
    StoryItem,
    UpdateItem,
    _RenderArtifacts,
    _RenderManifest,
    _RenderMode,
    _Placement,
    _issue,
)


GOLDEN_PATH = (
    Path(__file__).resolve().parent
    / "public_snapshots"
    / "magazine_acme_issue_001.golden"
)


@pytest.fixture(autouse=True)
def _install_n1_contracts(monkeypatch: pytest.MonkeyPatch) -> None:
    models = types.ModuleType("src.core.magazine.models")
    models.Placement = _Placement
    models.RenderArtifacts = _RenderArtifacts
    models.RenderManifest = _RenderManifest
    models.RenderMode = _RenderMode
    models.StoryItem = StoryItem
    models.PracticeItem = PracticeItem
    models.UpdateItem = UpdateItem
    digest = types.ModuleType("src.core.magazine.digest")
    digest.input_digest = lambda issue: "a" * 64
    digest.render_digest = lambda manifest: hashlib.sha256(
        json.dumps(
            manifest,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    monkeypatch.setitem(sys.modules, "src.core.magazine.models", models)
    monkeypatch.setitem(sys.modules, "src.core.magazine.digest", digest)


def _golden_text() -> str:
    artifacts = render_issue(_issue(), (), "1.0.0")
    payload = {
        "canvas": json.loads(artifacts.canvas_json),
        "expected": json.loads(artifacts.expected_json),
        "payload": json.loads(artifacts.payload_json),
        "preview_html": artifacts.preview_html,
    }
    return json.dumps(
        payload,
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    ) + "\n"


def test_magazine_acme_render_matches_golden(update_golden: bool) -> None:
    actual = _golden_text()
    if update_golden:
        GOLDEN_PATH.write_text(actual, encoding="utf-8")
        return

    assert GOLDEN_PATH.is_file(), (
        "Missing public golden baseline: magazine_acme_issue_001.golden; "
        "regenerate explicitly with --update-golden."
    )
    expected = GOLDEN_PATH.read_text(encoding="utf-8")
    if actual != expected:
        diff = "".join(
            difflib.unified_diff(
                expected.splitlines(keepends=True),
                actual.splitlines(keepends=True),
                fromfile=GOLDEN_PATH.name,
                tofile="actual",
            )
        )
        raise AssertionError(
            f"Magazine render does not match {GOLDEN_PATH.name}\n\n{diff}"
        )
