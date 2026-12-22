from __future__ import annotations

import difflib
import hashlib
import json
import sys
import types
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from src.core.magazine.renderer import render_issue
from src.core.magazine.normalize import project_expected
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
ROBUSTNESS_GOLDEN_PATH = (
    Path(__file__).resolve().parent
    / "public_snapshots"
    / "magazine_acme_robustness.golden"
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


def _robustness_golden_text() -> str:
    odd_grid = _issue(local_items=3)

    no_featured_stat = _issue()
    no_featured_stat.items[0].item.headline = ()

    long_title = _issue()
    long_title.items[0].item.title = "A deliberately long title " * 12

    empty_optional = _issue()
    empty_optional.items = tuple(
        resolved
        for resolved in empty_optional.items
        if resolved.placement.section_id not in {"local", "practice"}
    )
    for section in empty_optional.edition.sections:
        if section.id in {"local", "practice"}:
            section.min_items = 0

    empty_group = _issue()
    empty_group.edition.groups = (
        *empty_group.edition.groups,
        types.SimpleNamespace(
            id="team-b",
            label="Team B",
            members_label="New work",
            public_goal="A group with no current story.",
            people=(),
            link=None,
            in_scope_bar=True,
        ),
    )
    empty_group.edition.palette.groups["team-b"] = "#0F6CBD"

    fact_placeholders = _issue()
    story = fact_placeholders.items[0].item
    story.title = "A result for {{fact:result}}"
    story.summary = "Summary {{fact:result}}."
    story.status.text = "Status {{fact:result}}"
    story.status.note = "Note {{fact:result}}"
    story.kind_fields["before"] = "Before {{fact:result}}."
    story.kind_fields["after"] = "After {{fact:result}}."
    story.kind_fields["how_it_works"] = "How {{fact:result}} works."
    story.facts[0].caption = "Caption {{fact:result}}"
    story.cta.label = "Open {{fact:result}}"
    practice = fact_placeholders.items[2].item
    practice.facts = (
        types.SimpleNamespace(
            id="duration",
            display="20 minutes",
            caption="per review",
            label=types.SimpleNamespace(value="measured"),
            label_date=None,
        ),
    )
    practice.title = "Practice {{fact:duration}}"
    practice.summary = "Save {{fact:duration}}."
    practice.steps = ("First {{fact:duration}}.",)
    practice.help.text = "Bring {{fact:duration}}."
    practice.cta.label = "Try {{fact:duration}}"
    update = fact_placeholders.items[3].item
    update.facts = (
        types.SimpleNamespace(
            id="adoptions",
            display="3 workflows",
            caption="adopted the format",
            label=types.SimpleNamespace(value="reported"),
            label_date=None,
        ),
    )
    update.summary = "Reached {{fact:adoptions}}."
    update.cta.label = "See {{fact:adoptions}}"

    cases = {
        "empty_optional_section": empty_optional,
        "fact_placeholders": fact_placeholders,
        "featured_without_stats": no_featured_stat,
        "group_without_stories": empty_group,
        "long_titles": long_title,
        "odd_grid": odd_grid,
    }
    projections: dict[str, object] = {}
    for name, issue in cases.items():
        artifacts = render_issue(issue, (), "1.0.0")
        payload = json.loads(artifacts.payload_json)
        payload["canvas"] = [control for control in payload["canvas"] if control.get("position") is not None]
        projection = project_expected(
            replace(artifacts, payload_json=json.dumps(payload).encode("utf-8")),
            "https://acme.invalid/teams/example",
        )
        payload = json.dumps(
            asdict(projection),
            ensure_ascii=False,
            sort_keys=True,
        ).encode("utf-8")
        element_signatures = sorted({
            f"{element.tag}|{','.join(element.classes)}|"
            f"{','.join(f'{key}={value}' for key, value in element.styles)}"
            for section in projection.sections
            for part in section.web_parts
            for element in part.elements
        })
        projections[name] = {
            "element_signatures": element_signatures,
            "preview_sha256": hashlib.sha256(
                artifacts.preview_html.encode("utf-8")
            ).hexdigest(),
            "projection_sha256": hashlib.sha256(payload).hexdigest(),
            "sections": [
                (
                    f"{section.columns}|{section.zone_emphasis}|"
                    + ",".join(
                        f"{part.type}:{part.heading_level or 0}:"
                        f"{len(part.elements)}"
                        for part in section.web_parts
                    )
                )
                for section in projection.sections
            ],
        }
    return json.dumps(
        projections,
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    ) + "\n"


def test_magazine_acme_robustness_matches_golden(update_golden: bool) -> None:
    actual = _robustness_golden_text()
    if update_golden:
        ROBUSTNESS_GOLDEN_PATH.write_text(actual, encoding="utf-8")
        return

    assert ROBUSTNESS_GOLDEN_PATH.is_file(), (
        "Missing robustness golden baseline; regenerate with --update-golden."
    )
    expected = ROBUSTNESS_GOLDEN_PATH.read_text(encoding="utf-8")
    if actual != expected:
        diff = "".join(
            difflib.unified_diff(
                expected.splitlines(keepends=True),
                actual.splitlines(keepends=True),
                fromfile=ROBUSTNESS_GOLDEN_PATH.name,
                tofile="actual",
            )
        )
        raise AssertionError(
            f"Magazine robustness does not match "
            f"{ROBUSTNESS_GOLDEN_PATH.name}\n\n{diff}"
        )
