from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from src.core.magazine import card_templates as cards
from src.core.magazine.models import ActionLink, ArticlePlug, ClosingConfig, TileConfig
from src.core.magazine.renderer import render_issue, validate_plan_content
from src.core.magazine.store import load_edition, load_plan, resolve_issue

ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "magazine" / "acme"


def _artifacts():
    edition = load_edition(ROOT, "acme_wins")
    plan = load_plan(ROOT, "acme_wins", 1)
    return render_issue(resolve_issue(ROOT, edition, plan), (), "1.0.0")


def test_optional_closing_and_titleless_update_are_safe() -> None:
    edition = load_edition(ROOT, "acme_wins")
    plan = load_plan(ROOT, "acme_wins", 1)
    issue = resolve_issue(ROOT, edition, plan)
    assert getattr(plan, "closing", None) is None
    assert any(not hasattr(row.item, "title") for row in issue.items)
    validate_plan_content(issue)


def test_banner_full_property_set_and_default_settings() -> None:
    canvas = json.loads(_artifacts().canvas_json)
    banner = canvas[0]
    assert banner["reservedWidth"] == 1612
    assert banner["reservedHeight"] == 228
    properties = banner["webPartData"]["properties"]
    assert properties["layoutType"] == "FullWidthImage"
    assert properties["imageSourceType"] == 2
    assert properties["siteId"] == "00000000-0000-0000-0000-000000000002"
    assert properties["uniqueId"] == "00000000-0000-0000-0000-000000000005"
    assert "imageSource" not in properties
    assert banner["webPartData"]["serverProcessedContent"]["customMetadata"]["imageSource"]["siteid"] == properties["siteId"]
    assert canvas[-1]["pageSettingsSlice"]["isDefaultDescription"] is True
    assert canvas[-1]["pageSettingsSlice"]["isEmailReady"] is False
    assert canvas[-1]["pageSettingsSlice"]["rtePageSettings"] == {"contentVersion": 5, "indentationVersion": 1}


def test_cards_are_single_text_zones_without_buttons_or_evidence_labels() -> None:
    canvas = json.loads(_artifacts().canvas_json)
    assert len(canvas) == 8
    assert all(x["controlType"] == 4 for x in canvas[1:-1])
    assert all("emphasis" not in x or x["emphasis"] for x in canvas)
    html = "".join(x.get("innerHTML", "") for x in canvas)
    assert 'class="table canvasRteResponsiveTable"' in html
    assert "<h4>" in html
    assert "evidence label" not in html
    assert "story" not in html
    assert "measured" not in html


def test_default_description_is_not_in_payload_or_expected() -> None:
    artifacts = _artifacts()
    assert "description" not in json.loads(artifacts.payload_json)
    assert "description" not in json.loads(artifacts.expected_json)


def test_monthly_tiles_plugs_and_closing_render_from_plan() -> None:
    edition = load_edition(ROOT, "acme_wins")
    plan = load_plan(ROOT, "acme_wins", 1)
    plan = replace(plan, tiles=(
        TileConfig("itm-local", "handoff-reuse", "A useful result.", "section"),
        TileConfig("itm-featured", "first-pass-time", "Another useful result."),
        TileConfig("itm-featured", "first-pass-time", "A third result."),
    ), article_plugs=(
        ArticlePlug("Read more", "https://acme.invalid/guide", "A useful guide.", (ActionLink("Guide", "https://acme.invalid/extra"),)),
        ArticlePlug("A second guide", "https://acme.invalid/second", "Read Guide.", (ActionLink("Guide", "https://acme.invalid/extra"),)),
    ), closing=ClosingConfig("Next edition", "Share a win", ActionLink("Contact", "https://acme.invalid/contact"), "Forward it"))
    issue = resolve_issue(ROOT, edition, plan)
    artifacts = render_issue(issue, (), "1.0.0")
    html = "".join(x.get("innerHTML", "") for x in json.loads(artifacts.canvas_json))
    assert 'href="#local-innovations"' in html
    assert 'href="#a-faster-first-pass"' in html
    assert html.count("90-130 sec") == 3
    assert "A third result." in html
    assert "A second guide" in html
    assert "Next edition" in html
    assert "Forward it" in html


def test_card_helpers_cover_optional_values() -> None:
    edition = load_edition(ROOT, "acme_wins")
    plan = load_plan(ROOT, "acme_wins", 1)
    issue = resolve_issue(ROOT, edition, plan)
    assert cards.color(issue, "missing", "#FFFFFF") == "#FFFFFF"
    assert 'href="#x"' in cards.link(issue, "Jump", "#x", fragment=True)
    assert 'height:1px;' in cards.edge(issue, h=1)
    assert cards.resolved(issue, None, None) == ""
    assert cards.resolved(issue, "Plain", None) == "Plain"
    assert cards.action(issue, issue.items[0], None) == ""
    assert cards.inline_links(issue, "Plain", (ActionLink("Guide", "https://acme.invalid"),)) == "Plain"
    assert cards.featured(issue, edition.sections[0], ()) == ""
    assert cards.grid(issue, edition.sections[1], ()) == ""
    assert cards.steps(issue, edition.sections[2], ()) == ""
    assert "SHARE A WIN" in cards.rows(issue, edition.sections[3], ())
    assert cards.closing(issue) == ""


def test_card_attributes_escape_and_urls_are_contextual() -> None:
    edition = load_edition(ROOT, "acme_wins")
    plan = load_plan(ROOT, "acme_wins", 1)
    issue = resolve_issue(ROOT, edition, plan)
    assert 'style="color:&quot;x&quot;;"' in cards.span("x", css='color:"x";')
    assert 'href="https://acme.invalid/?a=1&amp;b=2"' in cards.link(issue, "Guide", "https://acme.invalid/?a=1&b=2")
    with pytest.raises(ValueError, match="https"):
        cards.link(issue, "Unsafe", "javascript:alert(1)")
    assert 'href="#section"' in cards.link(issue, "Jump", "#section", fragment=True)
    for char in ("\t", "\r", "\u2028", "\u0085", "\u200b", "\x7f"):
        with pytest.raises(ValueError, match="URL"):
            cards.link(issue, "Unsafe", "https://acme.invalid/a" + char + "b")


def test_sharepoint_anchor_rules_duplicate_and_unrendered_targets() -> None:
    assert cards.anchor_slug("Fast: start") == "fast-start"
    assert cards.anchor_slug("Rebalance, built with X") == "rebalance,-built-with-x"
    with pytest.raises(ValueError, match="section"):
        cards.anchor_slug("Odd / heading")
    edition = load_edition(ROOT, "acme_wins")
    plan = load_plan(ROOT, "acme_wins", 1)
    plan = replace(plan, tiles=(TileConfig("itm-featured", "first-pass-time", "A result."),))
    issue = resolve_issue(ROOT, edition, plan)
    duplicate = replace(edition, sections=(replace(edition.sections[0], title="A faster first pass", show_heading=True), *edition.sections[1:]))
    with pytest.raises(ValueError, match="duplicate"):
        render_issue(replace(issue, edition=duplicate), (), "1.0.0")
    with pytest.raises(ValueError, match="rendered"):
        render_issue(replace(issue, items=()), (), "1.0.0")


def test_static_lines_render_with_links_without_items() -> None:
    edition = load_edition(ROOT, "acme_wins")
    plan = load_plan(ROOT, "acme_wins", 1)
    line = replace(edition.static_lines[0], url="https://acme.invalid/static")
    edition = replace(edition, static_lines=(line,))
    plan = replace(plan, slots={**plan.slots, "adoption": ()})
    issue = resolve_issue(ROOT, edition, plan)
    html = "".join(x.get("innerHTML", "") for x in json.loads(render_issue(issue, (), "1.0.0").canvas_json))
    assert "https://acme.invalid/static" in html
    from src.core.magazine.models import StaticLine
    edition = replace(edition, static_lines=(StaticLine("practices", "Static", "Standalone", None), StaticLine("about", "About line", "About static", None)))
    plan = replace(plan, slots={**plan.slots, "practices": ()})
    issue = resolve_issue(ROOT, edition, plan)
    html = "".join(x.get("innerHTML", "") for x in json.loads(render_issue(issue, (), "1.0.0").canvas_json))
    assert "Standalone" in html and "About static" in html


def test_topic_month_names_are_fixed_english() -> None:
    from datetime import date
    edition = load_edition(ROOT, "acme_wins")
    plan = replace(load_plan(ROOT, "acme_wins", 1), target_send_date=date(2026, 1, 15))
    edition = replace(edition, page=replace(edition.page, topic="{month} {MONTH}"))
    banner = json.loads(render_issue(resolve_issue(ROOT, edition, plan), (), "1.0.0").canvas_json)[0]
    assert banner["webPartData"]["properties"]["topicHeader"] == "Jan JANUARY"


def test_effective_banner_url_and_section_anchor_are_validated() -> None:
    from src.core.magazine.models import TitleWebPartTemplate
    edition = load_edition(ROOT, "acme_wins")
    plan = load_plan(ROOT, "acme_wins", 1)
    page = replace(edition.page, title_web_part=TitleWebPartTemplate(banner_url="http://acme.invalid/banner"))
    with pytest.raises(ValueError, match="https"):
        render_issue(resolve_issue(ROOT, replace(edition, page=page), plan), (), "1.0.0")
    page = replace(edition.page, title_web_part=TitleWebPartTemplate(banner_url="https://acme.invalid:bad/banner"))
    with pytest.raises(ValueError, match="port"):
        render_issue(resolve_issue(ROOT, replace(edition, page=page), plan), (), "1.0.0")
    section = replace(edition.sections[1], anchor="wrong")
    with pytest.raises(ValueError, match="anchor"):
        render_issue(resolve_issue(ROOT, replace(edition, sections=(edition.sections[0], section, *edition.sections[2:])), plan), (), "1.0.0")


def test_stat_capacity_is_never_silently_truncated() -> None:
    edition = load_edition(ROOT, "acme_wins")
    plan = load_plan(ROOT, "acme_wins", 1)
    issue = resolve_issue(ROOT, edition, plan)
    item = issue.items[0].item
    fact = item.facts[0]
    facts = (fact, replace(fact, id="second"), replace(fact, id="third"))
    changed = replace(issue.items[0], item=replace(item, facts=facts, stat_pair=("first-pass-time", "second", "third")))
    section = replace(edition.sections[0], headline_max=3)
    with pytest.raises(ValueError, match="stat_pair|capacity"):
        render_issue(replace(issue, edition=replace(edition, sections=(section, *edition.sections[1:])), items=(changed, *issue.items[1:])), (), "1.0.0")


def test_about_static_line_keeps_about_table() -> None:
    from src.core.magazine.models import StaticLine
    edition = load_edition(ROOT, "acme_wins")
    plan = load_plan(ROOT, "acme_wins", 1)
    edition = replace(edition, static_lines=(StaticLine("about", "Static", "Standalone", None),))
    html = "".join(x.get("innerHTML", "") for x in json.loads(render_issue(resolve_issue(ROOT, edition, plan), (), "1.0.0").canvas_json))
    assert "Standalone" in html and "Area" in html and "People" in html and "Latest" in html


def test_anchor_targets_require_visible_headings() -> None:
    edition = load_edition(ROOT, "acme_wins")
    plan = load_plan(ROOT, "acme_wins", 1)
    plan = replace(plan, tiles=(TileConfig("itm-featured", "first-pass-time", "A result.", "section"),))
    with pytest.raises(ValueError, match="section heading"):
        render_issue(resolve_issue(ROOT, edition, plan), (), "1.0.0")
    plan = replace(plan, tiles=(TileConfig("itm-update", "first-pass-time", "A result."),))
    issue = resolve_issue(ROOT, edition, plan)
    fact = next(value.item.facts[0] for value in issue.items if value.item.id == "itm-featured")
    issue = replace(issue, items=tuple(replace(value, item=replace(value.item, facts=(fact,))) if value.item.id == "itm-update" else value for value in issue.items))
    with pytest.raises(ValueError, match="item heading"):
        render_issue(issue, (), "1.0.0")


def test_url_contexts_and_stat_pair_validation() -> None:
    from src.core.magazine.models import ContactLine, HelpConfig
    from src.core.magazine.renderer import _validate_links
    edition = load_edition(ROOT, "acme_wins")
    plan = load_plan(ROOT, "acme_wins", 1)
    issue = resolve_issue(ROOT, edition, plan)
    item = issue.items[0].item
    cards.validate_stat_pair(item, edition.sections[0])
    for ids in (("unknown",), ("first-pass-time", "first-pass-time"), ("first-pass-time",)):
        with pytest.raises(ValueError, match="stat_pair"):
            cards.validate_stat_pair(replace(item, stat_pair=ids), edition.sections[0])
    items = []
    for resolved in issue.items:
        if resolved.item.id == "itm-featured":
            value = replace(resolved.item, cta=ActionLink("Guide", "https://acme.invalid/guide", allow_http=True), contact=ContactLine("Contact", "person:person_a", "https://acme.invalid/contact"), footer_links=(ActionLink("Jump", "#section"),))
        elif resolved.item.id == "itm-practice":
            value = replace(resolved.item, help=HelpConfig("Help", "person:person_a", (ActionLink("Guide", "https://acme.invalid/help"),)))
        elif resolved.item.id == "itm-local":
            value = replace(resolved.item, stat_size="fontSizeXLargePlus")
        else:
            value = resolved.item
        items.append(replace(resolved, item=value))
    issue = replace(issue, items=tuple(items))
    _validate_links(issue)
    featured = issue.items[0]
    assert "https://acme.invalid/contact" in cards.contact(issue, featured)
    assert "fontSizeXLargePlus" in render_issue(issue, (), "1.0.0").preview_html
    teams = replace(featured.item, contact=ContactLine("Contact", "person:person_a", None), cta=ActionLink("Guide", "https://teams.microsoft.com/l/chat"))
    assert "teams.microsoft.com" in cards.contact(issue, replace(featured, item=teams))
