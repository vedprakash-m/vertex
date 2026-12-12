from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from src.core.magazine.primitives import (
    render_about,
    render_featured_single,
    render_grid_2,
    render_rows,
    render_steps,
    validate_primitive_compatibility,
)


def _section(
    *,
    primitive: str,
    kinds: tuple[str, ...] = (),
    requires: tuple[str, ...] = (),
) -> SimpleNamespace:
    return SimpleNamespace(
        id="example",
        primitive=primitive,
        emphasis="none",
        kinds=kinds,
        requires=requires,
    )


@pytest.mark.parametrize(
    ("primitive", "kinds"),
    (
        ("featured_single", ("story",)),
        ("grid_2", ("story",)),
        ("steps", ("practice",)),
        ("rows", ("update",)),
    ),
)
def test_validate_primitive_compatibility_accepts_declared_pairs(
    primitive: str,
    kinds: tuple[str, ...],
) -> None:
    validate_primitive_compatibility(
        _section(primitive=primitive, kinds=kinds)
    )


def test_validate_primitive_compatibility_accepts_about_without_kinds() -> None:
    validate_primitive_compatibility(_section(primitive="about"))


@pytest.mark.parametrize(
    "section",
    (
        _section(primitive="featured_single", kinds=("practice",)),
        _section(primitive="grid_2", kinds=("update",)),
        _section(primitive="steps", kinds=("story",)),
        _section(primitive="rows", kinds=("practice",)),
        _section(primitive="about", kinds=("story",)),
    ),
)
def test_validate_primitive_compatibility_rejects_incompatible_kind(
    section: SimpleNamespace,
) -> None:
    with pytest.raises(ValueError, match="primitive"):
        validate_primitive_compatibility(section)


def test_validate_primitive_compatibility_rejects_unknown_primitive() -> None:
    with pytest.raises(ValueError, match="Unknown"):
        validate_primitive_compatibility(
            _section(primitive="cards", kinds=("story",))
        )


@pytest.mark.parametrize(
    ("primitive", "requires"),
    (
        ("featured_single", ("steps",)),
        ("grid_2", ("before",)),
        ("steps", ("row_label",)),
        ("rows", ("summary", "unknown")),
        ("about", ("summary",)),
    ),
)
def test_validate_primitive_compatibility_rejects_unsupported_required_fields(
    primitive: str,
    requires: tuple[str, ...],
) -> None:
    kinds = {
        "featured_single": ("story",),
        "grid_2": ("story",),
        "steps": ("practice",),
        "rows": ("update",),
        "about": (),
    }[primitive]
    with pytest.raises(ValueError, match="requires"):
        validate_primitive_compatibility(
            _section(primitive=primitive, kinds=kinds, requires=requires)
        )


def _resolved_item(
    item: SimpleNamespace,
    *,
    section_id: str,
    issue: int = 1,
    owner: str = "Person A",
    contact: str | None = None,
    help_contact: str | None = None,
    references: dict[str, str] | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        item=item,
        placement=SimpleNamespace(section_id=section_id, issue=issue),
        owner=SimpleNamespace(entity_id="person:person_a", display_name=owner),
        contact=(
            SimpleNamespace(entity_id="person:person_b", display_name=contact)
            if contact is not None
            else None
        ),
        help_contact=(
            SimpleNamespace(
                entity_id="person:person_b",
                display_name=help_contact,
            )
            if help_contact is not None
            else None
        ),
        references=references or {},
    )


def _edition() -> SimpleNamespace:
    return SimpleNamespace(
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
        groups=(
            SimpleNamespace(
                id="team-a",
                label="Team A",
                members_label="Review and automation",
                public_goal="Make useful changes repeatable.",
                people=(("person:person_a", "person:person_b"),),
                link=SimpleNamespace(
                    label="Program page",
                    url="https://example.invalid/program",
                    text_decoration="none",
                ),
            ),
        ),
        static_lines=(
            SimpleNamespace(
                section="adoption",
                label="Share a win",
                text="Send the next useful change.",
                url="https://example.invalid/share",
            ),
        ),
        about_intro="An example program.",
        about_closing="Contact {{person:person_a}} for help.",
    )


def _story_item() -> SimpleNamespace:
    fact = SimpleNamespace(
        id="time",
        display="90-130 sec",
        caption="per review",
        label=SimpleNamespace(value="reported"),
        label_date=None,
    )
    return SimpleNamespace(
        id="itm-featured",
        title="A faster <first> pass",
        summary="A compact summary.",
        group="team-a",
        team="Review",
        status=SimpleNamespace(
            text="Prototype",
            tone="gray",
            note=None,
        ),
        headline=("time",),
        cta=SimpleNamespace(
            label="Read the note",
            url="https://example.invalid/note",
        ),
        contact=SimpleNamespace(label=None, person="person:person_b"),
        facts=(fact,),
        kind_fields={
            "before": "The first step was repeated.",
            "after": "The checks arrive together.",
            "how_it_works": "The workflow groups evidence.",
        },
    )


def test_featured_single_preserves_primitive_field_order() -> None:
    item = _story_item()
    section = SimpleNamespace(
        id="featured",
        primitive="featured_single",
        emphasis="soft",
        kinds=("story",),
        requires=("before", "after", "how_it_works"),
        min_items=1,
    )
    resolved = _resolved_item(item, section_id="featured", contact="Person B")
    issue = SimpleNamespace(edition=_edition(), items=(resolved,))

    block = render_featured_single(
        issue,
        section,
        SimpleNamespace(section_id="featured", issue=1),
    )

    assert [part["section_factor"] for part in block.parts] == [4, 8]
    left = block.parts[0]["controls"][0]["html"]
    right = block.parts[1]["controls"][0]["html"]
    assert left.index("90-130 sec") < left.index("Prototype")
    assert right.index("A faster &lt;first&gt; pass") < right.index("Team A") < right.index("Before.") < right.index("After.") < right.index("How it works.")
    assert block.parts[0]["controls"][1] == {
        "kind": "button",
        "label": "Read the note",
        "url": "https://example.invalid/note",
    }
    assert 'class="fontSizeXxLargePlus"' in left
    assert 'class="fontSizeSmall"' in left
    assert "color:#42464D" in left
    assert "color:#2457A6" in right
    assert "color:#5F6368" in right


def test_grid_two_renders_one_item_full_width() -> None:
    item = _story_item()
    section = SimpleNamespace(
        id="local",
        primitive="grid_2",
        emphasis="none",
        kinds=("story",),
        requires=("summary",),
    )
    resolved = _resolved_item(item, section_id="local", contact="Person B")
    issue = SimpleNamespace(edition=_edition(), items=(resolved,))

    block = render_grid_2(
        issue,
        section,
        SimpleNamespace(section_id="local", issue=1),
    )

    assert len(block.parts) == 1
    assert block.parts[0]["section_factor"] == 12
    html = block.parts[0]["controls"][0]["html"]
    assert html.index("A faster") < html.index("Team A") < html.index("90-130 sec")
    assert "A compact summary." in html
    assert "Person B" in html
    assert len(block.parts[0]["controls"]) == 2
    assert 'class="fontSizeXLargePlus"' in html
    assert 'class="fontSizeSmall"' in html
    assert "color:#2457A6" in html
    assert "color:#42464D" in html


def test_story_fact_placeholders_resolve_in_rendered_fields() -> None:
    item = _story_item()
    item.summary = "Summary {{fact:time}}"
    item.status.text = "Status {{fact:time}}"
    item.status.note = "Note {{fact:time}}"
    item.kind_fields["before"] = "Before {{fact:time}}"
    item.facts[0].caption = "caption {{fact:time}}"
    item.cta.label = "Open {{fact:time}}"
    section = SimpleNamespace(
        id="local",
        primitive="grid_2",
        emphasis="none",
        kinds=("story",),
        requires=("summary",),
    )
    issue = SimpleNamespace(
        edition=_edition(),
        items=(_resolved_item(item, section_id="local", contact="Person B"),),
    )

    block = render_grid_2(
        issue,
        section,
        SimpleNamespace(section_id="local", issue=1),
    )

    html = block.parts[0]["controls"][0]["html"]
    assert "Summary 90-130 sec (reported)" in html
    assert "Status 90-130 sec (reported)" in html
    assert "Note 90-130 sec (reported)" in html
    assert "caption 90-130 sec (reported)" in html
    assert block.parts[0]["controls"][1]["label"] == (
        "Open 90-130 sec (reported)"
    )
    assert "{{fact:" not in html


def test_story_required_kind_fields_resolve_fact_placeholders() -> None:
    item = _story_item()
    item.kind_fields["before"] = "Before {{fact:time}}"
    section = SimpleNamespace(
        id="featured",
        primitive="featured_single",
        emphasis="soft",
        kinds=("story",),
        requires=("before",),
        min_items=1,
    )
    issue = SimpleNamespace(
        edition=_edition(),
        items=(_resolved_item(item, section_id="featured"),),
    )

    block = render_featured_single(
        issue,
        section,
        SimpleNamespace(section_id="featured", issue=1),
    )

    assert "Before 90-130 sec (reported)" in (
        block.parts[1]["controls"][0]["html"]
    )


def test_story_unknown_fact_placeholder_fails_render() -> None:
    item = _story_item()
    item.summary = "Summary {{fact:missing}}"
    section = SimpleNamespace(
        id="local",
        primitive="grid_2",
        emphasis="none",
        kinds=("story",),
        requires=("summary",),
    )
    issue = SimpleNamespace(
        edition=_edition(),
        items=(_resolved_item(item, section_id="local", contact="Person B"),),
    )

    with pytest.raises(ValueError, match="missing"):
        render_grid_2(
            issue,
            section,
            SimpleNamespace(section_id="local", issue=1),
        )


def test_grid_two_deduplicates_contact_action_button() -> None:
    first = _story_item()
    first.cta = SimpleNamespace(
        label="Contact the team",
        url="https://example.invalid/contact",
    )
    second = _story_item()
    second.cta = SimpleNamespace(
        label="Read the guide",
        url="https://example.invalid/guide",
    )
    section = SimpleNamespace(
        id="local",
        primitive="grid_2",
        emphasis="none",
        kinds=("story",),
        requires=("summary",),
    )
    issue = SimpleNamespace(
        edition=_edition(),
        items=(
            _resolved_item(first, section_id="local", contact="Person B"),
            _resolved_item(second, section_id="local", contact="Person B"),
        ),
    )

    block = render_grid_2(
        issue,
        section,
        SimpleNamespace(section_id="local", issue=1),
    )

    assert [len(part["controls"]) for part in block.parts] == [1, 2]
    assert block.parts[1]["controls"][1] == {
        "kind": "button",
        "label": "Read the guide",
        "url": "https://example.invalid/guide",
    }


def test_steps_preserves_steps_help_and_cta_order() -> None:
    fact = SimpleNamespace(
        id="checks",
        display="three checks",
        label=SimpleNamespace(value="reported"),
        label_date=None,
    )
    item = SimpleNamespace(
        title="Run a bounded loop",
        summary="Run {{fact:checks}} before review.",
        group="team-a",
        steps=("Choose {{fact:checks}}.", "Collect evidence.", "Record a next step."),
        help=SimpleNamespace(text="Bring a small workflow.", contact="person:person_b"),
        cta=SimpleNamespace(
            label="Open {{fact:checks}} guide",
            url="https://example.invalid/guide",
        ),
        facts=(fact,),
    )
    section = SimpleNamespace(
        id="practices",
        primitive="steps",
        emphasis="none",
        kinds=("practice",),
        requires=(),
    )
    resolved = _resolved_item(
        item,
        section_id="practices",
        help_contact="Person B",
    )
    issue = SimpleNamespace(edition=_edition(), items=(resolved,))

    block = render_steps(
        issue,
        section,
        SimpleNamespace(section_id="practices", issue=1),
    )

    assert [part["section_factor"] for part in block.parts] == [8, 4]
    main_html = block.parts[0]["controls"][0]["html"]
    assert "<ol>" not in main_html
    assert [f"<strong>{index}</strong>" in main_html for index in range(1, 4)] == [True, True, True]
    assert "three checks (reported)" in main_html
    assert "Person B" in block.parts[1]["controls"][0]["html"]
    assert block.parts[1]["controls"][1]["kind"] == "button"
    assert block.parts[1]["controls"][1]["label"] == "Open three checks (reported) guide"
    assert "border-collapse:collapse" in block.parts[1]["controls"][0]["html"]


def test_steps_resolves_fact_placeholders_in_text_and_action() -> None:
    fact = SimpleNamespace(
        id="duration",
        display="20 minutes",
        label=SimpleNamespace(value="measured"),
        label_date=None,
    )
    item = SimpleNamespace(
        title="Run a bounded loop",
        summary="Save {{fact:duration}}.",
        group="team-a",
        steps=("Spend {{fact:duration}} first.",),
        help=SimpleNamespace(
            text="Bring {{fact:duration}} of context.",
            contact="person:person_b",
        ),
        cta=SimpleNamespace(
            label="Try {{fact:duration}}",
            url="https://example.invalid/guide",
        ),
        facts=(fact,),
    )
    section = SimpleNamespace(
        id="practices",
        primitive="steps",
        emphasis="none",
        kinds=("practice",),
        requires=(),
    )
    issue = SimpleNamespace(
        edition=_edition(),
        items=(
            _resolved_item(
                item,
                section_id="practices",
                help_contact="Person B",
            ),
        ),
    )

    block = render_steps(
        issue,
        section,
        SimpleNamespace(section_id="practices", issue=1),
    )

    main_html = block.parts[0]["controls"][0]["html"]
    help_html = block.parts[1]["controls"][0]["html"]
    assert "Save 20 minutes (measured)." in main_html
    assert "Spend 20 minutes (measured) first." in main_html
    assert "Bring 20 minutes (measured) of context." in help_html
    assert block.parts[1]["controls"][1]["label"] == (
        "Try 20 minutes (measured)"
    )


def test_rows_include_update_and_static_lines() -> None:
    item = SimpleNamespace(
        summary="The loop was reused.",
        row_label="Reused",
        cta=SimpleNamespace(
            label="See the note",
            url="https://example.invalid/adoption",
        ),
    )
    section = SimpleNamespace(
        id="adoption",
        title="Adoption",
        subtitle="Where the change is spreading",
        primitive="rows",
        emphasis="soft",
        kinds=("update",),
        requires=("row_label",),
    )
    resolved = _resolved_item(item, section_id="adoption")
    edition = _edition()
    edition.static_lines = (
        SimpleNamespace(
            section="adoption",
            label="Share a win",
            text="Send the next useful change to {{person:person_a}}.",
            url="https://example.invalid/share",
        ),
    )
    issue = SimpleNamespace(
        edition=edition,
        items=(resolved,),
        registry_slice={
            "person:person_a": SimpleNamespace(display_name="Person A"),
        },
    )

    block = render_rows(
        issue,
        section,
        SimpleNamespace(section_id="adoption", issue=1),
    )

    html = block.parts[0]["controls"][0]["html"]
    assert html.index("Reused") < html.index("Share a win")
    assert 'href="https://example.invalid/adoption"' in html
    assert 'href="https://example.invalid/share"' in html
    assert "to Person A." in html
    assert "<p><strong>Reused</strong>" in html
    assert "<br><strong>Share a win</strong>" in html
    assert "color:#2457A6" in html
    assert "text-decoration:none" in html
    assert "&nbsp;›" in html


def test_rows_render_operator_only_update_fact_inline() -> None:
    item = SimpleNamespace(
        summary=(
            "The loop reached {{fact:adoption-count}} and "
            "{{fact:dated-adoption-count}}."
        ),
        row_label="Reused",
        cta=None,
        facts=(
            SimpleNamespace(
                id="adoption-count",
                display="2 workflows",
                label=SimpleNamespace(value="reported"),
                label_date=None,
            ),
            SimpleNamespace(
                id="dated-adoption-count",
                display="3 workflows",
                label=SimpleNamespace(value="reported"),
                label_date=date(2026, 10, 15),
            ),
        ),
    )
    section = SimpleNamespace(
        id="adoption",
        title="Adoption",
        subtitle="Where the change is spreading",
        primitive="rows",
        emphasis="soft",
        kinds=("update",),
        requires=("row_label",),
    )
    issue = SimpleNamespace(
        edition=_edition(),
        items=(_resolved_item(item, section_id="adoption"),),
    )

    block = render_rows(
        issue,
        section,
        SimpleNamespace(section_id="adoption", issue=1),
    )

    html = block.parts[0]["controls"][0]["html"]
    assert "2 workflows (reported)" in html
    assert "3 workflows (reported, Oct 15)" in html
    assert "{{fact:" not in html


def test_about_resolves_people_closing_and_latest() -> None:
    item = _story_item()
    resolved = _resolved_item(item, section_id="featured")
    edition = _edition()
    section = SimpleNamespace(
        id="about",
        title="About",
        subtitle="Goals and people",
        primitive="about",
        emphasis="none",
        kinds=(),
        requires=(),
        about_fields=("members_label", "goal", "people", "latest", "link"),
    )
    issue = SimpleNamespace(
        edition=edition,
        items=(resolved,),
        plan=SimpleNamespace(about_latest={"team-a": "itm-featured"}),
        registry_slice={
            "person:person_a": SimpleNamespace(display_name="Person A"),
            "person:person_b": SimpleNamespace(display_name="Person B"),
        },
    )

    block = render_about(
        issue,
        section,
        SimpleNamespace(section_id="about", issue=1),
    )

    group_html = block.parts[1]["controls"][0]["html"]
    closing_html = block.parts[-1]["controls"][0]["html"]
    assert "Person A, Person B" in group_html
    assert "<h3>" not in group_html
    assert group_html.count("<table") == 1
    assert "A faster &lt;first&gt; pass" in group_html
    assert "Person A" in closing_html
    assert "{{person:" not in closing_html


def test_about_latest_resolves_update_facts_inline() -> None:
    item = SimpleNamespace(
        id="itm-update",
        summary="The build takes {{fact:build-time}}.",
        facts=(
            SimpleNamespace(
                id="build-time",
                display="2 minutes",
                label=SimpleNamespace(value="reported"),
                label_date=None,
            ),
        ),
    )
    resolved = _resolved_item(item, section_id="about:team-a")
    section = SimpleNamespace(
        id="about",
        title="About",
        subtitle="Goals and people",
        primitive="about",
        emphasis="none",
        kinds=(),
        requires=(),
        about_fields=("latest",),
    )

    block = render_about(
        SimpleNamespace(
            edition=_edition(),
            items=(resolved,),
            plan=SimpleNamespace(about_latest={"team-a": "itm-update"}),
            registry_slice={},
        ),
        section,
        SimpleNamespace(section_id="about", issue=1),
    )

    group_html = block.parts[1]["controls"][0]["html"]
    assert "The build takes 2 minutes (reported)." in group_html
    assert "{{fact:" not in group_html


def test_about_omits_link_decoration_when_configured() -> None:
    item = _story_item()
    resolved = _resolved_item(item, section_id="featured")
    edition = _edition()
    edition.groups[0].link.text_decoration = None
    section = SimpleNamespace(
        id="about",
        title="About",
        subtitle="Goals and people",
        primitive="about",
        emphasis="none",
        kinds=(),
        requires=(),
        about_fields=("link",),
    )

    block = render_about(
        SimpleNamespace(
            edition=edition,
            items=(resolved,),
            plan=SimpleNamespace(about_latest={}),
            registry_slice={},
        ),
        section,
        SimpleNamespace(section_id="about", issue=1),
    )

    group_html = block.parts[1]["controls"][0]["html"]
    assert 'href="https://example.invalid/program"' in group_html
    assert "text-decoration:none" not in group_html


def test_optional_primitives_omit_absent_controls_and_content() -> None:
    featured = SimpleNamespace(
        id="featured",
        primitive="featured_single",
        emphasis="none",
        kinds=("story",),
        requires=(),
        min_items=0,
    )
    placement = SimpleNamespace(section_id="featured", issue=1)
    issue = SimpleNamespace(
        edition=_edition(),
        items=(),
    )

    assert render_featured_single(issue, featured, placement).parts == ()

    featured.min_items = 1
    with pytest.raises(ValueError, match="requires"):
        render_featured_single(issue, featured, placement)

    story = _story_item()
    story.status = None
    story.contact = None
    story.cta = None
    story.headline = ("missing-fact",)
    grid = SimpleNamespace(
        id="grid",
        primitive="grid_2",
        emphasis="none",
        kinds=("story",),
        requires=("summary",),
    )
    resolved = _resolved_item(story, section_id="grid")
    grid_issue = SimpleNamespace(edition=_edition(), items=(resolved,))
    block = render_grid_2(
        grid_issue,
        grid,
        SimpleNamespace(section_id="grid", issue=1),
    )
    assert len(block.parts[0]["controls"]) == 1
    assert "Prototype" not in block.parts[0]["controls"][0]["html"]

    practice = SimpleNamespace(
        title="A short practice",
        summary=None,
        group="team-a",
        steps=("One step.",),
        help=None,
        cta=None,
    )
    practice_section = SimpleNamespace(
        id="practice",
        primitive="steps",
        emphasis="none",
        kinds=("practice",),
        requires=(),
    )
    practice_block = render_steps(
        SimpleNamespace(
            edition=_edition(),
            items=(_resolved_item(practice, section_id="practice"),),
        ),
        practice_section,
        SimpleNamespace(section_id="practice", issue=1),
    )
    assert practice_block.parts[1]["controls"] == ()


def test_status_note_custom_contact_and_label_date_are_resolved() -> None:
    item = _story_item()
    item.status.note = "{{person:person_b}}, owner team"
    item.contact.label = "Ask:"
    item.facts[0].label_date = date(2026, 10, 1)
    section = SimpleNamespace(
        id="local",
        primitive="grid_2",
        emphasis="none",
        kinds=("story",),
        requires=("summary",),
    )
    resolved = _resolved_item(
        item,
        section_id="local",
        contact="Person B",
        references={"{{person:person_b}}": "Person B"},
    )

    block = render_grid_2(
        SimpleNamespace(edition=_edition(), items=(resolved,)),
        section,
        SimpleNamespace(section_id="local", issue=1),
    )

    html = block.parts[0]["controls"][0]["html"]
    assert "Person B, owner team" in html
    assert "reported Oct 1" in html
    assert "Ask:</strong> Person B" in html
