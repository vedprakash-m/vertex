from __future__ import annotations

import hashlib
import json
import re
import sys
import time
import types
from dataclasses import dataclass
from datetime import date
from enum import Enum
from types import SimpleNamespace
from typing import Any

import pytest

from src.core.magazine.renderer import (
    render_issue,
    render_payload,
    render_reference_fixture,
)


@dataclass(frozen=True, slots=True)
class _Placement:
    section_id: str
    issue: int


@dataclass(frozen=True, slots=True)
class _RenderManifest:
    schema_version: str
    edition_id: str
    issue: int
    revision: int
    input_digest: str
    renderer_version: str
    file_hashes: tuple[tuple[str, str], ...]
    render_digest: str


@dataclass(frozen=True, slots=True)
class _RenderArtifacts:
    schema_version: str
    edition_id: str
    issue: int
    revision: int
    render_mode: object
    canvas_json: bytes
    payload_json: bytes
    preview_html: str
    expected_json: bytes
    manifest: _RenderManifest


class _RenderMode(str, Enum):
    ISSUE = "issue"
    REFERENCE_COMPARISON = "reference_comparison"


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


def _person(display_name: str) -> SimpleNamespace:
    return SimpleNamespace(display_name=display_name)


def _resolved(
    item: SimpleNamespace,
    *,
    section_id: str,
    issue: int = 1,
    contact: str | None = None,
    help_contact: str | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        item=item,
        placement=_Placement(section_id, issue),
        owner=_person("Person A"),
        contact=_person(contact) if contact else None,
        help_contact=_person(help_contact) if help_contact else None,
        references={
            "{{person:person_a}}": "Person A",
            "{{person:person_b}}": "Person B",
        },
    )


def _story(
    item_id: str,
    *,
    group: str = "team-a",
    url: str = "https://acme.invalid/note",
) -> SimpleNamespace:
    fact = SimpleNamespace(
        id="result",
        display="42 of 48",
        caption="checks used the shared format",
        label=SimpleNamespace(value="measured"),
        label_date=None,
    )
    return SimpleNamespace(
        id=item_id,
        title=f"A clear result {item_id}",
        summary="A compact handoff carries useful context.",
        group=group,
        team="Example",
        status=SimpleNamespace(text="Running", tone="green", note=None),
        headline=("result",),
        cta=SimpleNamespace(label="Read the note", url=url),
        contact=SimpleNamespace(label=None, person="person:person_b"),
        facts=(fact,),
        kind_fields={
            "before": "The context was repeated.",
            "after": "The checks arrive together.",
            "how_it_works": "The workflow groups evidence.",
        },
    )


class StoryItem:
    pass


class PracticeItem:
    pass


class UpdateItem:
    pass


def _as_kind(item: SimpleNamespace, kind: type[Any]) -> Any:
    typed = kind()
    typed.__dict__.update(vars(item))
    return typed


def _section(
    section_id: str,
    primitive: str,
    *,
    kinds: tuple[str, ...],
    title: str | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=section_id,
        title=title or section_id.title(),
        subtitle=f"{section_id} subtitle",
        emphasis="soft" if section_id in {"featured", "adoption"} else "none",
        kinds=kinds,
        min_items=1 if section_id == "featured" else 0,
        max_items=8,
        primitive=primitive,
        requires=(
            ("before", "after", "how_it_works")
            if primitive == "featured_single"
            else ("summary",)
            if primitive == "grid_2"
            else ("row_label",)
            if primitive == "rows"
            else ()
        ),
        headline_max=2,
        about_fields=(
            ("members_label", "goal", "people", "latest", "link")
            if primitive == "about"
            else ()
        ),
    )


def _issue(*, local_items: int = 1, retained_items: int = 0) -> SimpleNamespace:
    sections = (
        _section("featured", "featured_single", kinds=("story",)),
        _section("local", "grid_2", kinds=("story",)),
        _section("practice", "steps", kinds=("practice",)),
        _section("adoption", "rows", kinds=("update",)),
        _section("about", "about", kinds=()),
    )
    featured = _resolved(
        _as_kind(_story("itm-featured"), StoryItem),
        section_id="featured",
        contact="Person B",
    )
    local = tuple(
        _resolved(
            _as_kind(_story(f"itm-local-{index}"), StoryItem),
            section_id="local",
            contact="Person B",
        )
        for index in range(local_items)
    )
    practice_item = SimpleNamespace(
        id="itm-practice",
        title="Run a bounded review",
        summary="Separate evidence checks from editorial review.",
        group="team-a",
        steps=("Choose a workflow.", "Collect evidence.", "Record one next step."),
        help=SimpleNamespace(
            text="Bring a small workflow.",
            contact="person:person_b",
        ),
        cta=SimpleNamespace(
            label="Open the guide",
            url="https://acme.invalid/guide",
        ),
    )
    practice = _resolved(
        _as_kind(practice_item, PracticeItem),
        section_id="practice",
        help_contact="Person B",
    )
    update_item = SimpleNamespace(
        id="itm-update",
        summary="The loop was reused.",
        group="team-a",
        row_label="Reused",
        cta=SimpleNamespace(
            label="See the note",
            url="https://acme.invalid/adoption",
        ),
    )
    update = _resolved(
        _as_kind(update_item, UpdateItem),
        section_id="adoption",
    )
    retained = tuple(
        _resolved(
            _as_kind(_story(f"itm-retained-{index}"), StoryItem),
            section_id="retained",
            contact="Person B",
        )
        for index in range(retained_items)
    )
    people = {
        "person:person_a": SimpleNamespace(display_name="Person A"),
        "person_a": SimpleNamespace(display_name="Person A"),
        "person:person_b": SimpleNamespace(display_name="Person B"),
        "person_b": SimpleNamespace(display_name="Person B"),
    }
    edition = SimpleNamespace(
        edition_id="acme_wins",
        program_id="acme",
        sharepoint=SimpleNamespace(
            site="https://acme.invalid/teams/example",
            list_id="00000000-0000-0000-0000-000000000001",
        ),
        page=SimpleNamespace(
            title="Acme Productivity Wins",
            topic="Edition {issue}, {month} {year}",
            description="A monthly record of repeatable improvements.",
            banner=SimpleNamespace(
                url="https://acme.invalid/banner.png",
                alt="Abstract blocks",
            ),
        ),
        intro=("What changed this month and what readers can reuse.",),
        scope_bar=True,
        sections=sections,
        static_lines=(
            SimpleNamespace(
                section="adoption",
                label="Share a win",
                text="Send the next improvement.",
                url="https://acme.invalid/share",
            ),
        ),
        about_intro="This example program improves engineering practice.",
        groups=(
            SimpleNamespace(
                id="team-a",
                label="Team A",
                members_label="Review and automation",
                public_goal="Make useful changes repeatable.",
                people=(("person:person_a", "person:person_b"),),
                link=SimpleNamespace(
                    label="Program page",
                    url="https://acme.invalid/program",
                ),
                in_scope_bar=True,
            ),
        ),
        about_closing="For help, contact {{person:person_a}}, Acme TPM.",
        footer=("Numbers are shown with their evidence label.",),
        ui_labels={
            "before": "Before.",
            "after": "After.",
            "how_it_works": "How it works.",
            "get_help": "Get help",
            "contact": "Contact:",
            "contact_inline": "contact",
            "goal": "Goal",
            "people": "People",
            "latest": "Latest",
            "story_one": "story",
            "story_many": "stories",
            "empty_group": "see About",
        },
        evidence_labels={
            "measured": "measured",
            "reported": "reported",
            "estimated": "estimated",
        },
        palette=SimpleNamespace(
            accent="#2457A6",
            text_primary="#1D1D1F",
            text_secondary="#5F6368",
            surface="#F5F6F8",
            groups={"team-a": "#2457A6"},
            status_tones={
                "green": ("#EAF4EF", "#17633D"),
                "blue": ("#EAF2FB", "#2457A6"),
                "gray": ("#F2F3F5", "#42464D"),
            },
        ),
    )
    plan = SimpleNamespace(
        issue=1,
        target_send_date=date(2026, 11, 17),
        scope_labels={"team-a": "engineering stories"},
        about_latest={"team-a": "itm-featured"},
    )
    return SimpleNamespace(
        edition=edition,
        plan=plan,
        items=(featured, *local, practice, update, *retained),
        registry_slice=people,
    )


def test_render_issue_is_byte_deterministic() -> None:
    first = render_issue(_issue(), (), "1.0.0")
    second = render_issue(_issue(), (), "1.0.0")

    assert first.canvas_json == second.canvas_json
    assert first.payload_json == second.payload_json
    assert first.expected_json == second.expected_json
    assert first.preview_html == second.preview_html
    assert first.manifest.render_digest == second.manifest.render_digest
    assert render_payload(first) == first.payload_json


def test_render_issue_fails_closed_on_gate_failure() -> None:
    gate_results = (
        SimpleNamespace(gate_id="MG-2", passed=False, diagnostics=("no",)),
    )

    with pytest.raises(ValueError, match="MG-2"):
        render_issue(_issue(), gate_results, "1.0.0")


def test_reference_fixture_uses_non_publishable_mode() -> None:
    artifacts = render_reference_fixture(_issue(), "1.0.0")

    assert artifacts.render_mode.value == "reference_comparison"


def test_render_resolves_person_references_in_footer() -> None:
    issue = _issue()
    issue.edition.footer = (
        "Corrections or a win to share: "
        "contact {{person:person_a}}.",
    )

    html = "".join(
        control["innerHTML"]
        for control in json.loads(render_issue(issue, (), "1.0.0").canvas_json)
        if control.get("controlType") == 4
    )

    assert "contact Person A." in html
    assert "{{person:person_a}}" not in html


def test_canvas_contract_and_button_web_part_are_sharepoint_safe() -> None:
    artifacts = render_issue(_issue(), (), "1.0.0")
    canvas = json.loads(artifacts.canvas_json)
    controls = json.dumps(canvas)

    assert canvas[0]["position"]["zoneIndex"] == 1
    assert all(control["position"]["zoneIndex"] >= 2 for control in canvas[1:])
    assert _BUTTON_WEB_PART_ID in controls
    assert "fontColor" not in controls
    assert "highlightColor" not in controls
    for html in (
        control["innerHTML"]
        for control in canvas
        if control.get("controlType") == 4
    ):
        assert html.count("<table") <= 1
    assert any(control.get("emphasis", {}).get("zoneEmphasis") == 2 for control in canvas)
    assert '"webPartId": "' + _BUTTON_WEB_PART_ID + '"' in json.dumps(canvas)
    local_controls = [
        control
        for control in canvas
        if control.get("webPartData", {})
        .get("serverProcessedContent", {})
        .get("searchablePlainTexts", {})
        .get("label")
        == "Read the note"
    ]
    assert local_controls

    for html in (
        control["innerHTML"]
        for control in canvas
        if control.get("controlType") == 4
    ):
        for style in re.findall(r"style=\"([^\"]*)\"", html):
            properties = {
                declaration.split(":", 1)[0]
                for declaration in style.split(";")
                if ":" in declaration
            }
            assert properties <= {
                "color",
                "background-color",
                "border-collapse",
                "padding",
                "text-decoration",
                "border-style",
                "border-width",
                "width",
                "vertical-align",
                "white-space",
            }


def test_title_web_part_is_first_canvas_control_only() -> None:
    artifacts = render_issue(_issue(), (), "1.0.0")
    canvas = json.loads(artifacts.canvas_json)
    payload = json.loads(artifacts.payload_json)

    assert "title_web_part" not in payload
    assert canvas[0]["position"]["zoneIndex"] == 1
    assert canvas[0]["webPartId"] == (
        "cbe7b0a9-3504-44dd-a3a3-0e5cacd07788"
    )
    assert all(
        control.get("webPartId")
        != "cbe7b0a9-3504-44dd-a3a3-0e5cacd07788"
        for control in canvas[1:]
    )
    title = canvas[0]["webPartData"]
    assert title["properties"]["headingLevel"] == 1
    assert "<h1" in title["properties"]["htmlTitle"]


def test_title_web_part_uses_bounded_edition_templates() -> None:
    issue = _issue()
    issue.edition.page.title_web_part = SimpleNamespace(
        title="{title} title",
        topic="Topic: {topic}",
        banner_url="{banner_url}?width=1200",
        banner_alt="{banner_alt} preview",
    )

    title = json.loads(render_issue(issue, (), "1.0.0").canvas_json)[0][
        "webPartData"
    ]

    assert title["properties"]["title"] == "Acme Productivity Wins title"
    assert title["properties"]["topicHeader"] == "Topic: Edition 1, Nov 2026"
    assert title["properties"]["imageSource"].endswith("?width=1200")
    assert title["properties"]["alternativeText"] == "Abstract blocks preview"


def test_generated_description_policy_omits_custom_description_from_payload() -> None:
    issue = _issue()
    issue.edition.page.description_policy = "generated"

    payload = json.loads(render_issue(issue, (), "1.0.0").payload_json)

    assert "description" not in payload


def test_unknown_description_policy_fails_render() -> None:
    issue = _issue()
    issue.edition.page.description_policy = "unsupported"

    with pytest.raises(ValueError, match="description policy"):
        render_issue(issue, (), "1.0.0")


def test_rows_heading_and_content_share_one_zone() -> None:
    artifacts = render_issue(_issue(), (), "1.0.0")
    canvas = json.loads(artifacts.canvas_json)
    adoption_controls = [
        control
        for control in canvas
        if "<h2>Adoption</h2>" in control.get("innerHTML", "")
    ]
    row_controls = [
        control
        for control in canvas
        if "<strong>Reused</strong>" in control.get("innerHTML", "")
    ]

    assert len(adoption_controls) == 1
    assert adoption_controls[0]["position"]["zoneIndex"] == row_controls[0][
        "position"
    ]["zoneIndex"]


def test_about_heading_and_intro_share_one_zone() -> None:
    artifacts = render_issue(_issue(), (), "1.0.0")
    canvas = json.loads(artifacts.canvas_json)
    about_controls = [
        control
        for control in canvas
        if "<h2>About</h2>" in control.get("innerHTML", "")
    ]
    intro_controls = [
        control
        for control in canvas
        if "This example program improves engineering practice." in control.get(
            "innerHTML", ""
        )
    ]

    assert len(about_controls) == 1
    assert about_controls[0]["position"]["zoneIndex"] == intro_controls[0][
        "position"
    ]["zoneIndex"]


def test_featured_button_groups_with_stats_column() -> None:
    artifacts = render_issue(_issue(), (), "1.0.0")
    canvas = json.loads(artifacts.canvas_json)
    featured_buttons = [
        control
        for control in canvas
        if control.get("webPartId") == _BUTTON_WEB_PART_ID
        and control.get("webPartData", {})
        .get("serverProcessedContent", {})
        .get("searchablePlainTexts", {})
        .get("label")
        == "Read the note"
        and control["position"]["zoneIndex"] == 4
    ]

    assert len(featured_buttons) == 1
    assert featured_buttons[0]["position"]["sectionIndex"] == 1
    assert featured_buttons[0]["position"]["sectionFactor"] == 4
    assert featured_buttons[0]["position"]["controlIndex"] == 2


def test_grid_contact_action_does_not_add_second_web_part() -> None:
    issue = _issue(local_items=2)
    first = issue.items[1].item
    first.cta.label = "Contact the team"

    canvas = json.loads(render_issue(issue, (), "1.0.0").canvas_json)
    local_zone = next(
        control["position"]["zoneIndex"]
        for control in canvas
        if "A clear result itm-local-0" in control.get("innerHTML", "")
    )
    by_section: dict[int, list[dict[str, object]]] = {1: [], 2: []}
    for control in canvas:
        position = control["position"]
        if position["zoneIndex"] == local_zone:
            by_section[position["sectionIndex"]].append(control)

    assert [control["controlType"] for control in by_section[1]] == [4]
    assert [control["controlType"] for control in by_section[2]] == [4, 3]


def test_single_item_grid_has_factor_twelve() -> None:
    artifacts = render_issue(_issue(local_items=1), (), "1.0.0")
    canvas = json.loads(artifacts.canvas_json)
    factors = {
        control["position"]["sectionFactor"]
        for control in canvas
        if "A clear result itm-local-0" in control.get("innerHTML", "")
    }

    assert factors == {12}


def test_odd_grid_uses_full_width_for_last_item() -> None:
    artifacts = render_issue(_issue(local_items=3), (), "1.0.0")
    canvas = json.loads(artifacts.canvas_json)
    local_controls = [
        control
        for control in canvas
        if "A clear result itm-local-" in control.get("innerHTML", "")
    ]
    by_item = {
        next(
            name
            for name in ("itm-local-0", "itm-local-1", "itm-local-2")
            if name in control["innerHTML"]
        ): control["position"]["sectionFactor"]
        for control in local_controls
    }

    assert by_item == {
        "itm-local-0": 6,
        "itm-local-1": 6,
        "itm-local-2": 12,
    }


def test_featured_without_headline_stats_still_renders_content() -> None:
    issue = _issue()
    issue.items[0].item.headline = ()

    controls = json.loads(render_issue(issue, (), "1.0.0").canvas_json)
    featured_zone = next(
        control["position"]["zoneIndex"]
        for control in controls
        if "A clear result itm-featured" in control.get("innerHTML", "")
    )
    featured_html = "".join(
        control.get("innerHTML", "")
        for control in controls
        if control["position"]["zoneIndex"] == featured_zone
    )

    assert "42 of 48" not in featured_html
    assert "A clear result itm-featured" in featured_html
    assert "Running" in featured_html


def test_long_titles_wrap_without_changing_canvas_structure() -> None:
    issue = _issue()
    issue.items[0].item.title = "A deliberately long title " * 12

    controls = json.loads(render_issue(issue, (), "1.0.0").canvas_json)

    assert any(
        "A deliberately long title" in control.get("innerHTML", "")
        for control in controls
    )
    assert any("<h3>" in control.get("innerHTML", "") for control in controls)


def test_group_without_stories_stays_visible_in_scope_and_about() -> None:
    issue = _issue()
    issue.edition.groups = (
        *issue.edition.groups,
        SimpleNamespace(
            id="team-b",
            label="Team B",
            members_label="New work",
            public_goal="A group with no current story.",
            people=(),
            link=None,
            in_scope_bar=True,
        ),
    )
    issue.edition.palette.groups["team-b"] = "#0F6CBD"
    issue.edition.ui_labels["empty_group"] = "see About"

    canvas_html = "".join(
        control.get("innerHTML", "")
        for control in json.loads(render_issue(issue, (), "1.0.0").canvas_json)
    )

    assert "Team B" in canvas_html
    assert "see&nbsp;About" in canvas_html
    assert "A group with no current story." in canvas_html


def test_empty_optional_sections_emit_no_heading_controls() -> None:
    issue = _issue()
    empty_section_ids = {"featured", "local", "practice"}
    issue.items = tuple(
        resolved
        for resolved in issue.items
        if resolved.placement.section_id not in empty_section_ids
    )
    for section in issue.edition.sections:
        if section.id in empty_section_ids:
            section.min_items = 0

    artifacts = render_issue(issue, (), "1.0.0")
    canvas_html = "".join(
        str(control.get("innerHTML", ""))
        for control in json.loads(artifacts.canvas_json)
    )

    assert "<h2>Featured</h2>" not in canvas_html
    assert "<h2>Local</h2>" not in canvas_html
    assert "<h2>Practice</h2>" not in canvas_html


def test_non_https_authored_link_fails_render() -> None:
    issue = _issue()
    featured = issue.items[0].item
    featured.cta.url = "http://acme.invalid/note"

    with pytest.raises(ValueError, match="https"):
        render_issue(issue, (), "1.0.0")


def test_low_contrast_palette_fails_render() -> None:
    issue = _issue()
    issue.edition.palette.status_tones["gray"] = ("#FFFFFF", "#FFFFFF")

    with pytest.raises(ValueError, match="contrast"):
        render_issue(issue, (), "1.0.0")

    low_primary = _issue()
    low_primary.edition.palette.text_primary = "#FFFFFF"
    with pytest.raises(ValueError, match="primary text contrast"):
        render_issue(low_primary, (), "1.0.0")


def test_warm_or_malformed_palette_values_fail_render() -> None:
    warm = _issue()
    warm.edition.palette.groups["team-a"] = "#C2410C"
    with pytest.raises(ValueError, match="red, orange or amber"):
        render_issue(warm, (), "1.0.0")

    crimson = _issue()
    crimson.edition.palette.groups["team-a"] = "#BE123C"
    with pytest.raises(ValueError, match="red, orange or amber"):
        render_issue(crimson, (), "1.0.0")

    malformed = _issue()
    malformed.edition.palette.accent = "blue"
    with pytest.raises(ValueError, match="#RRGGBB"):
        render_issue(malformed, (), "1.0.0")


def test_topic_limit_and_unknown_emphasis_fail_render() -> None:
    long_topic = _issue()
    long_topic.edition.page.topic = "A topic that is much too long for the header"
    with pytest.raises(ValueError, match="24 characters"):
        render_issue(long_topic, (), "1.0.0")

    unknown_emphasis = _issue()
    unknown_emphasis.edition.sections[0].emphasis = "strong"
    with pytest.raises(ValueError, match="emphasis"):
        render_issue(unknown_emphasis, (), "1.0.0")


def test_scope_bar_uses_empty_and_generated_count_labels() -> None:
    issue = _issue(local_items=2)
    second_group = SimpleNamespace(
        id="team-b",
        label="Team B",
        members_label="Other work",
        public_goal="Another useful goal.",
        people=(("person:person_a",),),
        link=None,
        in_scope_bar=True,
    )
    issue.edition.groups = (*issue.edition.groups, second_group)
    issue.edition.palette.groups["team-b"] = "#2457A6"
    issue.plan.scope_labels = {}

    artifacts = render_issue(issue, (), "1.0.0")
    intro = next(
        control["innerHTML"]
        for control in json.loads(artifacts.canvas_json)
        if "What changed this month" in control.get("innerHTML", "")
    )

    assert "4&nbsp;stories" in intro
    assert "Team B" in intro
    assert "see&nbsp;About" in intro
    assert "background-color:#F5F6F8" in intro
    assert "color:#5F6368" in intro
    assert "padding:" not in intro
    assert "· 4&nbsp;stories" in intro


def test_preview_is_styled_responsive_and_includes_page_title_and_banner() -> None:
    artifacts = render_issue(_issue(), (), "1.0.0")

    assert "<style>" in artifacts.preview_html
    assert "Segoe UI, -apple-system" in artifacts.preview_html
    assert "@media (max-width: 720px)" in artifacts.preview_html
    assert "<h1>Acme Productivity Wins</h1>" in artifacts.preview_html
    assert 'src="https://acme.invalid/banner.png"' in artifacts.preview_html
    assert 'class="button"' in artifacts.preview_html


def test_manifest_hashes_cover_all_rendered_files() -> None:
    artifacts = render_issue(_issue(), (), "1.0.0")

    assert {name for name, _ in artifacts.manifest.file_hashes} == {
        "canvas.json",
        "payload.json",
        "preview.html",
        "expected.json",
    }
    for name, digest in artifacts.manifest.file_hashes:
        payload = {
            "canvas.json": artifacts.canvas_json,
            "payload.json": artifacts.payload_json,
            "preview.html": artifacts.preview_html.encode("utf-8"),
            "expected.json": artifacts.expected_json,
        }[name]
        assert digest == hashlib.sha256(payload).hexdigest()


def test_warm_render_with_30_placed_and_300_retained_is_under_five_seconds() -> None:
    issue = _issue(local_items=30, retained_items=300)
    render_issue(issue, (), "1.0.0")

    started = time.perf_counter()
    render_issue(issue, (), "1.0.0")
    elapsed = time.perf_counter() - started

    assert elapsed < 5


_BUTTON_WEB_PART_ID = "0f087d7f-520e-42b7-89c0-496aaf979d58"
