from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from src.core.magazine import card_templates as cards
from src.core.magazine.models import ActionLink, ArticlePlug, ClosingConfig, GateResult, TileConfig
from src.core.magazine.renderer import render_issue
from src.core.magazine.store import load_edition, load_plan, resolve_issue


ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "magazine" / "acme"


def _artifacts():
    edition = load_edition(ROOT, "acme_wins")
    plan = load_plan(ROOT, "acme_wins", 1)
    return render_issue(resolve_issue(ROOT, edition, plan), (), "1.0.0")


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
        TileConfig("itm-featured", "first-pass-time", "A useful result.", "section"),
        TileConfig("itm-featured", "first-pass-time", "Another useful result."),
        TileConfig("itm-featured", "first-pass-time", "A third result."),
    ), article_plugs=(
        ArticlePlug("Read more", "https://acme.invalid/guide", "A useful guide.", (ActionLink("Guide", "https://acme.invalid/extra"),)),
        ArticlePlug("A second guide", "https://acme.invalid/second", "Read Guide.", (ActionLink("Guide", "https://acme.invalid/extra"),)),
    ), closing=ClosingConfig("Next edition", "Share a win", ActionLink("Contact", "https://acme.invalid/contact"), "Forward it"))
    issue = resolve_issue(ROOT, edition, plan)
    artifacts = render_issue(issue, (), "1.0.0")
    html = "".join(x.get("innerHTML", "") for x in json.loads(artifacts.canvas_json))
    assert 'href="#featured"' in html
    assert 'href="#a-faster-first-pass"' in html
    assert html.count("90-130 sec") >= 4
    assert "A third result." in html
    assert "A second guide" in html
    assert "Next edition" in html
    assert "Forward it" in html


def test_card_helpers_cover_optional_values() -> None:
    edition = load_edition(ROOT, "acme_wins")
    plan = load_plan(ROOT, "acme_wins", 1)
    issue = resolve_issue(ROOT, edition, plan)
    assert cards.color(issue, "missing", "#FFFFFF") == "#FFFFFF"
    assert 'href="#x"' in cards.link(issue, "Jump", "#x")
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
