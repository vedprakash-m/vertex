from __future__ import annotations

import shutil
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from src.core.config_loader import EditorialRules, VerbositySettings
from src.core.magazine.digest import input_digest, packet_digest, render_digest
from src.core.magazine.gates import GateContext, evaluate_mg1, evaluate_mg6
from src.core.magazine.models import (
    ActionLink,
    ArticlePlug,
    ClosingConfig,
    EvidenceLabel,
    PageIdentity,
    PagePin,
    Placement,
    PracticeItem,
    RenderMode,
    ResolvedPerson,
    StoryItem,
    TextOrigin,
    TileConfig,
    UpdateItem,
)
from src.core.magazine.store import (
    item_from_payload,
    item_to_payload,
    load_edition,
    load_item,
    load_plan,
    resolve_issue,
    resolved_item_from_payload,
    resolved_item_to_payload,
    write_item,
)
from src.core.magazine.traversal import iter_text_spans

FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "magazine"


@pytest.fixture
def program_root(tmp_path: Path) -> Path:
    root = tmp_path / "acme"
    shutil.copytree(FIXTURE_ROOT / "acme", root)
    return root


def _load_issue(program_root: Path):
    edition = load_edition(program_root, "acme_wins")
    plan = load_plan(program_root, "acme_wins", 1)
    return edition, plan, resolve_issue(program_root, edition, plan)


def test_plan_content_round_trips_and_edition_rejects_monthly_content(program_root: Path) -> None:
    path = program_root / "magazine" / "editions" / "acme_wins" / "issues" / "issue_001" / "plan.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["tiles"] = [{"item_id": "itm-featured", "fact_id": "first-pass-time", "caption": "A useful result."}]
    raw["article_plugs"] = [{"label": "A guide", "url": "https://acme.invalid", "description": "A useful guide."}]
    raw["closing"] = {"title": "Next", "text": "Share", "link": {"label": "Team", "url": "https://acme.invalid"}, "forward": "Forward"}
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    plan = load_plan(program_root, "acme_wins", 1)
    assert plan.tiles[0].item_id == "itm-featured"
    assert plan.tiles[0].fact_id == "first-pass-time"
    assert plan.article_plugs[0].description == "A useful guide."
    assert plan.closing.title == "Next"
    edition_path = program_root / "magazine" / "editions" / "acme_wins" / "edition.yaml"
    edition = yaml.safe_load(edition_path.read_text(encoding="utf-8"))
    edition["tiles"] = raw["tiles"]
    edition_path.write_text(yaml.safe_dump(edition), encoding="utf-8")
    with pytest.raises(ValueError, match="plan.yaml"):
        load_edition(program_root, "acme_wins")


def test_plan_tile_unknown_fact_and_fact_without_source_fail(program_root: Path) -> None:
    edition, plan, _ = _load_issue(program_root)
    rules = EditorialRules("1.0", 14, 30, (), (), VerbositySettings(None, None, None, None, None))
    plan = replace(plan, tiles=(TileConfig("itm-featured", "unknown", "A result."),))
    issue = resolve_issue(program_root, edition, plan)
    assert not evaluate_mg1(GateContext(issue, (), (), rules, "render")).passed
    plan = replace(plan, tiles=(TileConfig("itm-featured", "first-pass-time", "A result."),))
    issue = resolve_issue(program_root, edition, plan)
    item = issue.items[0].item
    fact = replace(item.facts[0], sources=())
    item = replace(item, facts=(fact,))
    issue = replace(issue, items=(replace(issue.items[0], item=item), *issue.items[1:]))
    assert any("source" in value for value in evaluate_mg1(GateContext(issue, (), (), rules, "render")).diagnostics)


def test_plan_plug_description_is_gated_authored_text(program_root: Path) -> None:
    edition, plan, _ = _load_issue(program_root)
    edition = replace(edition, groups=(replace(edition.groups[0], story_label="Stories", people_display="People"), *edition.groups[1:]))
    plan = replace(plan, article_plugs=(ArticlePlug("Guide", "https://acme.invalid", "Sponsors:", (ActionLink("Link", "https://acme.invalid/link"),)),),
                    closing=ClosingConfig("Next", "Share", ActionLink("Contact", "https://acme.invalid/contact"), "Forward"))
    issue = resolve_issue(program_root, edition, plan)
    assert any(span.path == "plan.article_plugs.0.description" and span.text == "Sponsors:"
               and span.origin == TextOrigin.AUTHORED for span in iter_text_spans(issue))
    rules = EditorialRules("1.0", 14, 30, (), (), VerbositySettings(None, None, None, None, None))
    assert evaluate_mg1(GateContext(issue, (), (), rules, "render")).passed
    assert any("style literal" in text for text in evaluate_mg6(GateContext(issue, (), (), rules, "render")).diagnostics)


def test_stat_pair_rejects_unknown_duplicate_and_wrong_count(program_root: Path) -> None:
    _, _, issue = _load_issue(program_root)
    item = issue.items[0].item
    for ids in (("missing",), ("first-pass-time", "first-pass-time"), ("first-pass-time", "other", "third")):
        changed = replace(issue.items[0], item=replace(item, stat_pair=ids))
        with pytest.raises(ValueError, match="stat_pair|stat pair"):
            from src.core.magazine.renderer import render_issue
            render_issue(replace(issue, items=(changed, *issue.items[1:])), (), "1.0.0")
    payload = item_to_payload(item)
    payload["stat_pair"] = ["unknown"]
    with pytest.raises(ValueError, match="stat_pair"):
        item_from_payload(payload)
    payload["stat_pair"] = []
    payload["contact"] = {"person": "person:person_a", "url": "https://acme.invalid/contact"}
    assert item_from_payload(payload).contact.url == "https://acme.invalid/contact"
    payload["contact"]["url"] = "bad url"
    with pytest.raises(ValueError, match="URL"):
        item_from_payload(payload)


def test_stat_type_role_rejects_known_small_class(program_root: Path) -> None:
    from src.core.magazine.store import _typography
    with pytest.raises(ValueError, match="large type class"):
        _typography({"featured_stat": "fontSizeLarge"})
    with pytest.raises(ValueError, match="large type class"):
        _typography({"grid_stat": "fontSizeLarge"})
    path = program_root / "magazine" / "items" / "itm-featured.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["stat_size"] = "fontSizeLarge"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="large type class"):
        load_item(program_root, "itm-featured")


def test_loads_synthetic_edition_and_all_item_kinds(program_root: Path) -> None:
    edition = load_edition(program_root, "acme_wins")
    assert edition.program_id == "acme"
    assert edition.page.title == "Acme Productivity Wins"
    assert tuple(section.id for section in edition.sections) == (
        "featured",
        "local",
        "practices",
        "adoption",
        "about",
    )
    assert isinstance(load_item(program_root, "itm-featured"), StoryItem)
    practice = load_item(program_root, "itm-practice")
    assert isinstance(practice, PracticeItem)
    assert practice.facts == ()
    update = load_item(program_root, "itm-update")
    assert isinstance(update, UpdateItem)
    assert update.facts == ()
    assert edition.palette.text_primary == "#1D1D1F"
    assert edition.palette.text_secondary == "#5F6368"
    assert edition.palette.surface == "#F5F6F8"
    assert not hasattr(edition.page, "description_policy")
    assert edition.page.file_name == "Acme-Productivity-Wins-{issue:03d}.aspx"
    assert edition.page.title_web_part.banner_url == "{banner_url}"
    assert edition.typography.featured_stat == "fontSizeXxLargePlus"
    assert edition.packet_email["subject"].startswith("Review requested:")
    assert edition.downloads_dir is None


def test_practice_item_loads_and_round_trips_facts(program_root: Path) -> None:
    path = (
        program_root / "magazine" / "items" / "itm-practice.yaml"
    )
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["facts"] = [
        {
            "id": "duration",
            "display": "20 minutes",
            "caption": "per review",
            "label": "reported",
            "label_date": None,
            "period": {"from": "2026-11-01", "to": "2026-11-30"},
            "sources": [
                {
                    "ref_type": "operator_assertion",
                    "asserted_by": "person_a",
                    "asserted_at": "2026-11-30T00:00:00Z",
                    "context": "Owner confirmed the duration.",
                }
            ],
            "locator": "Owner confirmation",
            "cite_url": None,
        }
    ]
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    item = load_item(program_root, "itm-practice")

    assert isinstance(item, PracticeItem)
    assert item.facts[0].display == "20 minutes"
    assert item_from_payload(item_to_payload(item)) == item
    _, _, issue = _load_issue(program_root)
    assert any(
        span.origin is TextOrigin.FACT
        and span.path == "items.itm-practice.facts.duration.display"
        and span.text == "20 minutes"
        for span in iter_text_spans(issue)
    )


def test_load_edition_defaults_new_presentation_fields(program_root: Path) -> None:
    path = program_root / "magazine" / "editions" / "acme_wins" / "edition.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    for key in ("file_name", "title_web_part"):
        payload["page"].pop(key)
    payload.pop("typography")
    payload.pop("packet_email")
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    edition = load_edition(program_root, "acme_wins")

    assert edition.page.file_name == "issue-{issue:03d}.aspx"
    assert edition.page.title_web_part.title == "{title}"
    assert edition.typography.grid_stat == "fontSizeXLargePlus"
    assert edition.packet_email == {}
    assert edition.downloads_dir is None


@pytest.mark.parametrize(
    ("page_update", "message"),
    [
        ({"description_policy": "generated-later"}, "description_policy"),
        ({"description": "old page description"}, "description"),
        ({"file_name": "../Issue-{issue}.aspx"}, "file_name"),
        ({"file_name": "Issue-{unknown}.aspx"}, "file_name"),
        ({"file_name": "Issue-{issue.aspx"}, "file_name"),
        ({"file_name": "Issue-{issue}.html"}, "file_name"),
        ({"title_web_part": {"title": "{title}", "unknown": "x"}}, "unknown field"),
    ],
)
def test_load_edition_rejects_invalid_new_page_fields(
    program_root: Path,
    page_update: dict[str, object],
    message: str,
) -> None:
    path = program_root / "magazine" / "editions" / "acme_wins" / "edition.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["page"].update(page_update)
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        load_edition(program_root, "acme_wins")


def test_banner_identity_and_card_config_round_trip(program_root: Path) -> None:
    edition = load_edition(program_root, "acme_wins")
    assert edition.page.banner.site_id == "00000000-0000-0000-0000-000000000002"
    assert edition.page.banner.web_id == "00000000-0000-0000-0000-000000000003"
    assert edition.page.banner.list_id == "00000000-0000-0000-0000-000000000004"
    assert edition.page.banner.unique_id == "00000000-0000-0000-0000-000000000005"
    plan = load_plan(program_root, "acme_wins", 1)
    assert plan.tiles == ()
    assert plan.article_plugs == ()
    assert plan.closing is None


@pytest.mark.parametrize("key", ["site_id", "web_id", "list_id", "unique_id"])
def test_banner_identity_requires_each_guid(program_root: Path, key: str) -> None:
    path = program_root / "magazine" / "editions" / "acme_wins" / "edition.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    del payload["page"]["banner"][key]
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    with pytest.raises(ValueError, match=key):
        load_edition(program_root, "acme_wins")
    payload["page"]["banner"][key] = "not-a-guid"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    with pytest.raises(ValueError, match=key):
        load_edition(program_root, "acme_wins")


def test_story_card_fields_round_trip(program_root: Path) -> None:
    path = program_root / "magazine" / "items" / "itm-featured.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload.update({
        "eyebrow": "FEATURED WIN",
        "stat_pair": ["first-pass-time"],
        "status_line": "Live",
        "started_as": "A small trial.",
        "today": "A shared practice.",
        "how_it_works": "It groups evidence.",
        "try_it": "Start with one case.",
        "footer_links": [{"label": "Guide", "url": "https://acme.invalid/guide"}],
    })
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    item = load_item(program_root, "itm-featured")
    assert item.eyebrow == "FEATURED WIN"
    assert item.stat_pair == ("first-pass-time",)
    assert item.status_line == "Live"
    assert item.started_as == "A small trial."
    assert item.today == "A shared practice."
    assert item.how_it_works == "It groups evidence."
    assert item.try_it == "Start with one case."
    assert item.footer_links[0].label == "Guide"
    assert item_from_payload(item_to_payload(item)) == item


def test_unknown_type_classes_are_refused_at_load(program_root: Path) -> None:
    edition_path = program_root / "magazine/editions/acme_wins/edition.yaml"
    raw = yaml.safe_load(edition_path.read_text(encoding="utf-8"))
    raw["typography"] = {"featured_stat": "fontSizeInvented"}
    edition_path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="type class|fontSize"):
        load_edition(program_root, "acme_wins")
    raw.pop("typography")
    raw["sections"][0]["anchor"] = "wrong"
    edition_path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="anchor"):
        load_edition(program_root, "acme_wins")
    path = program_root / "magazine/items/itm-featured.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["stat_size"] = "fontSizeInvented"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="type class|fontSize"):
        load_item(program_root, "itm-featured")


def test_load_edition_rejects_empty_packet_email_template(
    program_root: Path,
) -> None:
    path = program_root / "magazine" / "editions" / "acme_wins" / "edition.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["packet_email"]["subject"] = ""
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match="packet_email"):
        load_edition(program_root, "acme_wins")


def test_second_program_configuration_loads_without_code_changes() -> None:
    edition = load_edition(FIXTURE_ROOT / "program_b", "program_b_notes")

    assert edition.program_id == "program_b"
    assert {section.primitive for section in edition.sections} >= {
        "grid_2",
        "steps",
        "rows",
        "about",
    }
    assert edition.evidence_labels["measured"] == "observed"
    assert edition.palette.accent != "#2457A6"


def test_public_models_are_frozen_and_slotted(program_root: Path) -> None:
    edition, _plan, issue = _load_issue(program_root)
    assert hasattr(edition, "__slots__")
    assert hasattr(issue.items[0].item, "__slots__")
    with pytest.raises(FrozenInstanceError):
        edition.program_id = "other"  # type: ignore[misc]


def test_page_identity_and_pin_are_frozen_value_objects() -> None:
    page = PageIdentity(
        site="https://acme.invalid/teams/example",
        list_id="00000000-0000-0000-0000-000000000001",
        item_id="42",
        file_name="Example.aspx",
    )
    pin = PagePin(identity=page)

    assert pin.identity == page
    with pytest.raises(FrozenInstanceError):
        pin.identity = PageIdentity("", "", "", "")  # type: ignore[misc]


@pytest.mark.parametrize("bad_id", ["con", "../acme_wins", "a/b", r"a\b", "a:b"])
def test_load_edition_rejects_reserved_or_unsafe_ids(program_root: Path, bad_id: str) -> None:
    with pytest.raises(ValueError):
        load_edition(program_root, bad_id)


def test_load_rejects_unknown_kind(program_root: Path) -> None:
    path = program_root / "magazine" / "items" / "itm-featured.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["kind"] = "announcement"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match="kind"):
        load_item(program_root, "itm-featured")


def test_load_rejects_unknown_major_schema(program_root: Path) -> None:
    path = program_root / "magazine" / "items" / "itm-featured.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["schema_version"] = "2.0"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match="schema_version"):
        load_item(program_root, "itm-featured")


def test_load_edition_rejects_requires_not_available_to_kind(program_root: Path) -> None:
    path = program_root / "magazine" / "editions" / "acme_wins" / "edition.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["sections"][0]["requires"] = ["summary", "not_a_story_field"]
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match="not_a_story_field"):
        load_edition(program_root, "acme_wins")


def test_load_item_rejects_ado_fact_without_revision(program_root: Path) -> None:
    path = program_root / "magazine" / "items" / "itm-local.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    del payload["facts"][0]["sources"][0]["revision"]
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match="revision"):
        load_item(program_root, "itm-local")


def test_resolves_people_and_preserves_issue_placement(program_root: Path) -> None:
    _edition, plan, issue = _load_issue(program_root)
    by_id = {resolved.item.id: resolved for resolved in issue.items}

    assert by_id["itm-featured"].owner.display_name == "Person A"
    assert by_id["itm-featured"].placement == Placement("featured", 1)
    assert plan.slots["featured"] == ("itm-featured",)
    assert by_id["itm-featured"].references["{{person:person_a}}"] == "Person A"


def test_resolve_rejects_unresolved_person(program_root: Path) -> None:
    path = program_root / "magazine" / "items" / "itm-featured.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["owner"] = "person:missing"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    edition = load_edition(program_root, "acme_wins")
    plan = load_plan(program_root, "acme_wins", 1)
    with pytest.raises(ValueError, match="missing"):
        resolve_issue(program_root, edition, plan)


def test_traversal_tags_reader_visible_text_origins(program_root: Path) -> None:
    edition, plan, issue = _load_issue(program_root)
    spans = tuple(iter_text_spans(edition, plan, issue.items))
    origins = {span.origin for span in spans}

    assert origins == {
        TextOrigin.AUTHORED,
        TextOrigin.FACT,
        TextOrigin.REFERENCE,
        TextOrigin.GENERATED,
    }
    assert any(span.text == "90-130 sec" and span.origin is TextOrigin.FACT for span in spans)
    assert any(span.text == "Person A" and span.origin is TextOrigin.REFERENCE for span in spans)
    assert any(span.path.endswith(".step_number") for span in spans)
    assert any(span.text == "engineering stories" for span in spans)
    assert any(span.text == "Program page" for span in spans)
    assert any(span.text == "Get help" for span in spans)
    assert len([span for span in spans if span.path == "items.itm-featured.owner"]) == 1


def test_update_fact_round_trips_and_traverses_as_fact_span(
    program_root: Path,
) -> None:
    path = program_root / "magazine" / "items" / "itm-update.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["summary"] = "The loop reached {{fact:adoption-count}} workflows."
    payload["facts"] = [
        {
            "id": "adoption-count",
            "display": "2",
            "caption": "workflows",
            "label": "reported",
            "label_date": None,
            "period": {"from": "2026-10-01", "to": "2026-10-15"},
            "sources": [
                {
                    "ref_type": "operator_assertion",
                    "asserted_by": "person_b",
                    "asserted_at": "2026-10-15T12:00:00Z",
                    "context": "Owner confirmed the adoption count.",
                }
            ],
            "locator": "Owner confirmation",
            "cite_url": None,
        }
    ]
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    item = load_item(program_root, "itm-update")
    _edition, _plan, issue = _load_issue(program_root)
    spans = tuple(iter_text_spans(issue))

    assert isinstance(item, UpdateItem)
    assert item_from_payload(item_to_payload(item)) == item
    assert any(
        span.path == "items.itm-update.facts.adoption-count.display"
        and span.origin is TextOrigin.FACT
        and span.text == "2"
        for span in spans
    )


def test_resolved_person_strips_trailing_qualifier(program_root: Path) -> None:
    path = program_root / "people_directory.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["people"][0]["display_name"] = "Person A (Synthetic)"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    _edition, _plan, issue = _load_issue(program_root)

    assert issue.items[0].owner.display_name == "Person A"
    assert issue.registry_slice["person:person_a"].display_name == "Person A"


def test_load_edition_accepts_missing_group_and_static_line_urls(
    program_root: Path,
) -> None:
    path = program_root / "magazine" / "editions" / "acme_wins" / "edition.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["groups"][0]["link"] = None
    payload["static_lines"][0]["url"] = None
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    edition = load_edition(program_root, "acme_wins")

    assert edition.groups[0].link is None
    assert edition.static_lines[0].url is None
    plan = load_plan(program_root, "acme_wins", 1)
    spans = tuple(
        iter_text_spans(
            edition,
            plan,
            resolve_issue(program_root, edition, plan).items,
        )
    )
    assert not any(span.path == "groups.team-a.link.label" for span in spans)


def test_resolve_issue_keeps_surface_item_for_about_latest(
    program_root: Path,
) -> None:
    path = program_root / "magazine" / "editions" / "acme_wins" / "issues" / "issue_001" / "plan.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["about_latest"]["team-a"] = "itm-update"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    issue = resolve_issue(
        program_root,
        load_edition(program_root, "acme_wins"),
        load_plan(program_root, "acme_wins", 1),
    )
    matching = tuple(
        resolved for resolved in issue.items if resolved.item.id == "itm-update"
    )

    assert len(matching) == 1
    assert matching[0].placement.section_id == "adoption"


def test_resolve_issue_admits_about_only_update_without_surface_placement(
    program_root: Path,
) -> None:
    path = program_root / "magazine" / "editions" / "acme_wins" / "issues" / "issue_001" / "plan.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["slots"]["adoption"] = []
    payload["about_latest"]["team-a"] = "itm-update"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    issue = resolve_issue(
        program_root,
        load_edition(program_root, "acme_wins"),
        load_plan(program_root, "acme_wins", 1),
    )
    latest = next(
        resolved for resolved in issue.items if resolved.item.id == "itm-update"
    )

    assert latest.placement.section_id == "about:team-a"
    assert latest.item.group == "team-a"


def test_resolve_issue_rejects_about_only_story(program_root: Path) -> None:
    path = program_root / "magazine" / "editions" / "acme_wins" / "issues" / "issue_001" / "plan.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["slots"]["featured"] = []
    payload["about_latest"]["team-a"] = "itm-featured"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match="must be an update"):
        resolve_issue(
            program_root,
            load_edition(program_root, "acme_wins"),
            load_plan(program_root, "acme_wins", 1),
        )


def test_load_edition_accepts_about_link_without_text_decoration(
    program_root: Path,
) -> None:
    path = program_root / "magazine" / "editions" / "acme_wins" / "edition.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["groups"][0]["link"]["text_decoration"] = None
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    edition = load_edition(program_root, "acme_wins")

    assert edition.groups[0].link is not None
    assert edition.groups[0].link.text_decoration is None


def test_three_argument_traversal_preserves_group_only_people(program_root: Path) -> None:
    for item_id in ("itm-local", "itm-update"):
        path = program_root / "magazine" / "items" / f"{item_id}.yaml"
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
        payload["owner"] = "person:person_a"
        path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    practice_path = program_root / "magazine" / "items" / "itm-practice.yaml"
    practice = yaml.safe_load(practice_path.read_text(encoding="utf-8"))
    practice["help"]["contact"] = "person:person_a"
    practice_path.write_text(yaml.safe_dump(practice, sort_keys=False), encoding="utf-8")
    edition, plan, issue = _load_issue(program_root)

    spans = tuple(iter_text_spans(edition, plan, issue.items))

    assert any(
        span.origin is TextOrigin.REFERENCE and span.text == "Person B"
        for span in spans
    )


def test_packet_digest_excludes_section_local_order(program_root: Path) -> None:
    _edition, _plan, issue = _load_issue(program_root)
    local = next(item for item in issue.items if item.item.id == "itm-local")

    assert packet_digest(local, local.placement, tiles=()) == packet_digest(
        local, Placement(local.placement.section_id, local.placement.issue), tiles=()
    )
    assert packet_digest(local, local.placement, tiles=()) != packet_digest(
        local, Placement("featured", local.placement.issue), tiles=()
    )


@pytest.mark.parametrize("section_id", ["about:", "about:Bad Id", "other:x"])
def test_placement_rejects_invalid_about_forms(section_id: str) -> None:
    with pytest.raises(ValueError, match="section id"):
        Placement(section_id, 1)


def test_placement_accepts_about_group_and_preserves_digest_identity(
    program_root: Path,
) -> None:
    edition, plan, _issue = _load_issue(program_root)
    plan = replace(
        plan,
        slots={**plan.slots, "adoption": ()},
        about_latest={"team-a": "itm-update"},
    )
    about_issue = resolve_issue(program_root, edition, plan)
    resolved = next(
        item for item in about_issue.items if item.item.id == "itm-update"
    )

    assert resolved.placement == Placement("about:team-a", 1)
    assert len(packet_digest(resolved, resolved.placement, tiles=())) == 64


def test_packet_digest_independently_rejects_invalid_placement(
    program_root: Path,
) -> None:
    _edition, _plan, issue = _load_issue(program_root)
    invalid = SimpleNamespace(section_id="other:x")

    with pytest.raises(ValueError, match="section id"):
        packet_digest(issue.items[0], invalid, tiles=())  # type: ignore[arg-type]


def test_item_and_resolved_item_wire_round_trip(program_root: Path) -> None:
    item = load_item(program_root, "itm-featured")
    assert item_from_payload(item_to_payload(item)) == item

    _edition, _plan, issue = _load_issue(program_root)
    resolved = issue.items[0]
    assert resolved_item_from_payload(resolved_item_to_payload(resolved)) == resolved


def test_packet_digest_changes_for_item_and_resolved_owner_changes(program_root: Path) -> None:
    _edition, _plan, issue = _load_issue(program_root)
    featured = next(item for item in issue.items if item.item.id == "itm-featured")
    original = packet_digest(featured, featured.placement, tiles=())

    changed_fact = replace(
        featured,
        item=replace(
            featured.item,
            facts=(
                replace(featured.item.facts[0], display="91-131 sec"),
                *featured.item.facts[1:],
            ),
        ),
    )
    changed_owner = replace(
        featured,
        owner=replace(featured.owner, display_name="Person A Revised"),
    )
    changed_issue_reference = replace(
        featured,
        issue_references={
            "person:group_only": ResolvedPerson("group_only", "Group Person")
        },
    )

    assert packet_digest(changed_fact, changed_fact.placement, tiles=()) != original
    assert packet_digest(changed_owner, changed_owner.placement, tiles=()) != original
    assert packet_digest(changed_issue_reference, changed_issue_reference.placement, tiles=()) == original


def test_packet_digest_changes_when_update_fact_changes(program_root: Path) -> None:
    _edition, _plan, issue = _load_issue(program_root)
    update = next(item for item in issue.items if item.item.id == "itm-update")
    featured = next(item for item in issue.items if item.item.id == "itm-featured")
    original_fact = replace(
        featured.item.facts[0],
        id="adoption-count",
        display="2",
        caption="workflows",
    )
    with_fact = replace(update, item=replace(update.item, facts=(original_fact,)))
    original = packet_digest(with_fact, with_fact.placement, tiles=())
    changed = replace(
        with_fact,
        item=replace(
            with_fact.item,
            facts=(replace(original_fact, display="3"),),
        ),
    )

    assert packet_digest(changed, changed.placement, tiles=()) != original


def test_input_and_render_digests_are_stable_sha256(program_root: Path) -> None:
    _edition, _plan, issue = _load_issue(program_root)
    first = input_digest(issue)
    second = input_digest(issue)

    assert first == second
    assert len(first) == 64
    assert set(first) <= set("0123456789abcdef")

    manifest_payload = {
        "schema_version": "1.0",
        "edition_id": issue.edition.edition_id,
        "issue": issue.plan.issue,
        "rev": 1,
        "input_digest": first,
        "renderer_version": "1.0.0",
        "file_hashes": {"canvas.json": "a" * 64},
    }
    assert render_digest(manifest_payload) == render_digest(manifest_payload)


def test_input_digest_uses_edition_section_order(program_root: Path) -> None:
    edition, plan, issue = _load_issue(program_root)
    reversed_plan = replace(plan, slots=dict(reversed(tuple(plan.slots.items()))))
    reversed_issue = resolve_issue(program_root, edition, reversed_plan)

    assert [item.placement.section_id for item in issue.items] == [
        item.placement.section_id for item in reversed_issue.items
    ]
    assert input_digest(issue) == input_digest(reversed_issue)


def test_reference_mode_and_operator_only_fact_contract(program_root: Path) -> None:
    item = load_item(program_root, "itm-featured")
    assert item.facts[0].label is EvidenceLabel.REPORTED
    assert {RenderMode.ISSUE.value, RenderMode.REFERENCE_COMPARISON.value} == {
        "issue",
        "reference_comparison",
    }
    assert all(source.ref_type == "operator_assertion" for source in item.facts[0].sources)


def test_write_item_increments_revision_atomically(program_root: Path) -> None:
    item = load_item(program_root, "itm-featured")
    written = write_item(program_root, item)
    reloaded = load_item(program_root, "itm-featured")

    assert written == program_root / "magazine" / "items" / "itm-featured.yaml"
    assert reloaded.revision == item.revision + 1
    assert not written.with_suffix(".yaml.tmp").exists()


def test_write_item_validates_before_replacing_existing_file(program_root: Path) -> None:
    item = load_item(program_root, "itm-featured")
    invalid = replace(item, cta=ActionLink(label="Unsafe", url="http://acme.invalid/x"))

    with pytest.raises(ValueError, match="https"):
        write_item(program_root, invalid)

    assert load_item(program_root, "itm-featured").revision == item.revision
