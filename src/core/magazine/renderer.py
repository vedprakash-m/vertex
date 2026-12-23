from __future__ import annotations

import colorsys
import hashlib
import json
import re
import uuid
from collections import defaultdict
from collections.abc import Iterable
from html import escape
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import urlsplit

from src.core.magazine import card_templates as cards
from src.core.magazine.gates import evaluate_email_safe
from src.core.magazine.models import validate_stat_capacity, validate_url
from src.core.magazine.primitives import (
    RenderBlock,
    RenderPart,
    _replace_edition_references,
    render_about,
    render_featured_single,
    render_grid_2,
    render_rows,
    render_steps,
    validate_primitive_compatibility,
)

if TYPE_CHECKING:
    from src.core.magazine.models import (
        GateResult,
        Placement,
        RenderArtifacts,
        RenderMode,
        ResolvedIssue,
        SectionConfig,
    )


_SCHEMA_VERSION = "1.0"
_BUTTON_WEB_PART_ID = "0f087d7f-520e-42b7-89c0-496aaf979d58"
_TITLE_WEB_PART_ID = "cbe7b0a9-3504-44dd-a3a3-0e5cacd07788"
_SETTINGS = {
    "isDefaultDescription": True, "isAIGeneratedDescription": False,
    "isDefaultThumbnail": True, "isSpellCheckEnabled": True,
    "globalRichTextStylingVersion": 0,
    "rtePageSettings": {"contentVersion": 5, "indentationVersion": 1},
    "isEmailReady": False,
    "webPartsPageSettings": {"isTitleHeadingLevelsEnabled": False, "isLowQualityImagePlaceholderEnabled": False},
}
_CONTROL_NAMESPACE = uuid.UUID("e1ed2a4a-0d4f-48b5-92a0-df7be4f5b0ef")
_PRIMITIVES = {
    "featured_single": render_featured_single,
    "grid_2": render_grid_2,
    "steps": render_steps,
    "rows": render_rows,
    "about": render_about,
}


def _canonical_json(value: object) -> bytes:
    return (
        json.dumps(
            value,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            separators=(",", ": "),
        )
        + "\n"
    ).encode("utf-8")


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _format_text(value: str, **values: object) -> str:
    protected = re.sub(r"\{\{(person:[^{}]+)\}\}", r"{{{{\1}}}}", value)
    return protected.format(**values)


def _topic_text(issue: ResolvedIssue) -> str:
    send_date = issue.plan.target_send_date
    months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    full = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
    topic = _format_text(issue.edition.page.topic,
        issue=issue.plan.issue,
        month=months[send_date.month - 1],
        MONTH=full[send_date.month - 1].upper(),
        year=send_date.strftime("%Y"),
    )
    return cards.resolved(issue, topic, None, escaped=False)


def _title_values(issue: ResolvedIssue) -> dict[str, str]:
    values = {
        "title": cards.resolved(issue, issue.edition.page.title, None, escaped=False),
        "topic": _topic_text(issue),
        "banner_url": issue.edition.page.banner.url,
        "banner_alt": cards.resolved(issue, issue.edition.page.banner.alt, None, escaped=False),
    }
    template = getattr(issue.edition.page, "title_web_part", None)
    if template is None:
        return values
    return {
        "title": cards.resolved(issue, _format_text(str(getattr(template, "title", "{title}")), **values), None, escaped=False),
        "topic": cards.resolved(issue, _format_text(str(getattr(template, "topic", "{topic}")), **values), None, escaped=False),
        "banner_url": _format_text(str(
            getattr(template, "banner_url", "{banner_url}")
        ), **values),
        "banner_alt": cards.resolved(issue, _format_text(str(
            getattr(template, "banner_alt", "{banner_alt}")
        ), **values), None, escaped=False),
    }


def _stable_id(*parts: object) -> str:
    key = "|".join(str(part) for part in parts)
    return str(uuid.uuid5(_CONTROL_NAMESPACE, key))


def _emphasis(section: str) -> dict[str, object]:
    if section == "soft":
        return {"zoneEmphasis": 2}
    if section == "none":
        return {}
    raise ValueError(f"Unknown SharePoint section emphasis: {section!r}.")


def _control_position(
    *,
    zone_index: int,
    zone_id: str,
    section_index: int,
    section_factor: int,
    control_index: int,
) -> dict[str, object]:
    return {
        "controlIndex": control_index,
        "layoutIndex": 1,
        "sectionFactor": section_factor,
        "sectionIndex": section_index,
        "zoneId": zone_id,
        "zoneIndex": zone_index,
    }


def _text_control(
    *,
    html: str,
    emphasis: str,
    stable_parts: tuple[object, ...],
    position: dict[str, object],
) -> dict[str, object]:
    control = {
        "controlType": 4,
        "id": _stable_id(*stable_parts, "text"),
        "innerHTML": html,
        "position": position,
        "zoneGroupMetadata": {"type": 0},
        "isFromSectionTemplate": False,
        "addedFromPersistedData": True,
        "contentVersion": 5,
    }
    value = _emphasis(emphasis)
    if value:
        control["emphasis"] = value
    return control


def _button_control(
    *,
    label: str,
    url: str,
    emphasis: str,
    stable_parts: tuple[object, ...],
    position: dict[str, object],
) -> dict[str, object]:
    _validate_https_url(url)
    instance_id = _stable_id(*stable_parts, "button")
    return {
        "controlType": 3,
        "displayMode": 2,
        "emphasis": _emphasis(emphasis),
        "id": instance_id,
        "position": position,
        "webPartData": {
            "dataVersion": "1.0",
            "description": "Add a clickable button with a custom label and link.",
            "id": _BUTTON_WEB_PART_ID,
            "instanceId": instance_id,
            "properties": {"alignment": "Left"},
            "serverProcessedContent": {
                "htmlStrings": {},
                "imageSources": {},
                "links": {"linkUrl": url},
                "searchablePlainTexts": {"label": label},
            },
            "title": "Button",
        },
        "webPartId": _BUTTON_WEB_PART_ID,
        "zoneGroupMetadata": {"type": 0},
    }


def _validate_https_url(url: str) -> None:
    validate_url(url)


def _validate_links(issue: ResolvedIssue) -> None:
    _validate_https_url(issue.edition.sharepoint.site)
    _validate_https_url(issue.edition.page.banner.url)
    _validate_https_url(_title_values(issue)["banner_url"])
    configured_section_ids = {section.id for section in issue.edition.sections}
    for resolved in issue.items:
        if (
            resolved.placement.issue != issue.plan.issue
            or resolved.placement.section_id not in configured_section_ids
        ):
            continue
        action = getattr(resolved.item, "cta", None)
        if action is not None and not getattr(action, "allow_http", False):
            _validate_https_url(action.url)
        elif action is not None:
            validate_url(action.url, allow_http=True)
        contact = getattr(resolved.item, "contact", None)
        if contact is not None and getattr(contact, "url", None):
            _validate_https_url(contact.url)
    for group in issue.edition.groups:
        if group.link is not None:
            _validate_https_url(group.link.url)
    for line in issue.edition.static_lines:
        if line.url:
            _validate_https_url(line.url)
    for resolved in issue.items:
        help_config = getattr(resolved.item, "help", None)
        for action in getattr(help_config, "links", ()):
            _validate_https_url(action.url)
    for plug in getattr(issue.plan, "article_plugs", ()):
        _validate_https_url(plug.url)
        for action in getattr(plug, "links", ()):
            _validate_https_url(action.url)
    closing = getattr(issue.plan, "closing", None)
    if closing is not None:
        _validate_https_url(closing.link.url)
    for resolved in issue.items:
        for action in getattr(resolved.item, "footer_links", ()):
            validate_url(action.url, fragment=True)
    validate_plan_content(issue)


def validate_plan_content(issue: ResolvedIssue) -> None:
    sections = {section.id: section for section in issue.edition.sections}
    headings: list[str] = []
    for edition_section in issue.edition.sections:
        if getattr(edition_section, "anchor", None) is not None and edition_section.anchor != cards.anchor_slug(edition_section.title):
            raise ValueError(f"{edition_section.id}: section.anchor must equal the generated heading slug.")
        if getattr(edition_section, "show_heading", None) is True or (
            getattr(edition_section, "show_heading", None) is None and edition_section.primitive != "featured_single"
        ):
            placed = any(item.placement.section_id == edition_section.id for item in issue.items)
            static = any(line.section == edition_section.id for line in issue.edition.static_lines)
            if placed or static or edition_section.primitive == "about":
                headings.append(edition_section.title)
    for item in issue.items:
        section = sections.get(item.placement.section_id)
        if section:
            cards.validate_stat_pair(item.item, section)
            validate_stat_capacity(section, len(getattr(item.item, "stat_pair", ()) or getattr(item.item, "headline", ())))
        title = getattr(item.item, "title", None)
        if section and section.primitive in {"featured_single", "grid_2", "steps"} and isinstance(title, str) and title:
            headings.append(title)
    if getattr(issue.plan, "tiles", ()):
        headings.append(getattr(issue.edition, "ui_labels", {}).get("at_a_glance", "At a glance"))
    closing = getattr(issue.plan, "closing", None)
    if closing is not None:
        headings.append(closing.title)
    slugs = [cards.anchor_slug(title) for title in headings if not re.search(r"[^A-Za-z0-9 ,:-]", title)]
    if len(slugs) != len(set(slugs)):
        raise ValueError("Newsletter has duplicate heading anchor slugs.")
    for tile in getattr(issue.plan, "tiles", ()):
        target = next((value for value in issue.items if value.item.id == tile.item_id), None)
        if target is None or target.placement.section_id not in sections or target.placement.section_id not in issue.plan.slots or target.item.id not in issue.plan.slots[target.placement.section_id]:
            raise ValueError(f"Newsletter tile target is not rendered or placed: {tile.item_id!r}.")
        if not any(fact.id == tile.fact_id for fact in getattr(target.item, "facts", ())):
            raise ValueError(f"Newsletter tile references unknown item or fact: {tile.item_id}.{tile.fact_id}.")
        target_section = sections[target.placement.section_id]
        if tile.anchor_to == "item":
            title = getattr(target.item, "title", None)
            if target_section.primitive not in {"featured_single", "grid_2", "steps"} or not isinstance(title, str) or not title:
                raise ValueError("Newsletter tile target has no rendered item heading; use section.")
            cards.anchor_slug(title)
        elif target_section.title not in headings:
            raise ValueError("Newsletter tile target section heading is not rendered.")


def _relative_luminance(color: str) -> float:
    normalized = color.removeprefix("#")
    if len(normalized) != 6:
        raise ValueError(f"Palette color must use #RRGGBB: {color!r}.")
    channels = [int(normalized[index:index + 2], 16) / 255 for index in (0, 2, 4)]
    linear = [
        value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
        for value in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast_ratio(first: str, second: str) -> float:
    left = _relative_luminance(first)
    right = _relative_luminance(second)
    lighter, darker = max(left, right), min(left, right)
    return (lighter + 0.05) / (darker + 0.05)


def _is_warm_color(color: str) -> bool:
    normalized = color.removeprefix("#")
    if len(normalized) != 6:
        raise ValueError(f"Palette color must use #RRGGBB: {color!r}.")
    rgb = tuple(int(normalized[index:index + 2], 16) / 255 for index in (0, 2, 4))
    hue, _, saturation = colorsys.rgb_to_hls(*rgb)
    degrees = hue * 360
    return saturation >= 0.2 and (degrees <= 70 or degrees >= 330)


def _validate_palette(issue: ResolvedIssue) -> None:
    palette = issue.edition.palette
    palette_values = {
        palette.accent,
        *palette.groups.values(),
        *(color for pair in palette.status_tones.values() for color in pair),
        *(color for color in (
            getattr(palette, "text_primary", None),
            getattr(palette, "text_secondary", None),
            getattr(palette, "surface", None),
        ) if color is not None),
    }
    for color in palette_values:
        if _is_warm_color(color):
            raise ValueError(
                f"Newsletter palette cannot use red, orange or amber: {color!r}."
            )
    for background, foreground in palette.status_tones.values():
        if _contrast_ratio(background, foreground) < 4.5:
            raise ValueError(
                f"Newsletter palette foreground/background contrast is below 4.5:1 "
                f"for {foreground!r} on {background!r}."
            )
    surface = (
        getattr(palette, "surface", None)
        or palette.status_tones["gray"][0]
    )
    primary = getattr(palette, "text_primary", None)
    secondary = (
        getattr(palette, "text_secondary", None)
        or palette.status_tones["gray"][1]
    )
    if primary is not None and _contrast_ratio(surface, primary) < 4.5:
        raise ValueError(
            "Newsletter primary text contrast is below 4.5:1."
        )
    if _contrast_ratio(surface, secondary) < 4.5:
        raise ValueError(
            "Newsletter secondary text contrast is below 4.5:1."
        )
    for color in (palette.accent, *palette.groups.values()):
        if _contrast_ratio(surface, color) < 4.5:
            raise ValueError(
                f"Newsletter palette group/accent contrast is below 4.5:1: {color!r}."
            )


def _placement(issue: ResolvedIssue, section_id: str) -> Placement:
    from src.core.magazine.models import Placement

    return Placement(section_id=section_id, issue=issue.plan.issue)


def _scope_bar_html(issue: ResolvedIssue) -> str:
    from src.core.magazine.models import PracticeItem, StoryItem

    counts: dict[str, int] = defaultdict(int)
    configured_section_ids = {section.id for section in issue.edition.sections}
    for resolved in issue.items:
        if (
            resolved.placement.issue == issue.plan.issue
            and resolved.placement.section_id in configured_section_ids
            and isinstance(resolved.item, (StoryItem, PracticeItem))
        ):
            counts[resolved.item.group] += 1
    groups: list[str] = []
    for group in issue.edition.groups:
        if not group.in_scope_bar:
            continue
        count = counts[group.id]
        if count == 0:
            detail = issue.edition.ui_labels["empty_group"]
        elif group.id in issue.plan.scope_labels:
            detail = (
                f"{count} {cards.resolved(issue, issue.plan.scope_labels[group.id], None)}"
            )
        else:
            noun = (
                issue.edition.ui_labels["story_one"]
                if count == 1
                else issue.edition.ui_labels["story_many"]
            )
            detail = f"{count} {cards.resolved(issue, noun, None)}"
        color = issue.edition.palette.groups.get(
            group.id, issue.edition.palette.accent
        )
        surface = getattr(issue.edition.palette, "surface", None) or issue.edition.palette.status_tones["gray"][0]
        ink = getattr(issue.edition.palette, "text_primary", None)
        secondary = (
            getattr(issue.edition.palette, "text_secondary", None)
            or issue.edition.palette.status_tones["gray"][1]
        )
        ink_style = (
            f'color:{escape(ink, quote=True)};'
            if ink is not None
            else ""
        )
        groups.append(
            f'<span style="background-color:{escape(surface, quote=True)};'
            f'{ink_style}'
            f'white-space:nowrap;">'
            f'<span style="color:{escape(color, quote=True)};">■</span>&nbsp;'
            f"<strong>{cards.resolved(issue, group.label, None)}</strong>&nbsp;"
            f'<span style="color:{escape(secondary, quote=True)};">· '
            f"{detail.replace(' ', '&nbsp;')}</span></span>"
        )
    return "<p>" + "&nbsp; ".join(groups) + "</p>"


def _intro_html(issue: ResolvedIssue) -> str:
    typography = getattr(issue.edition, "typography", None)
    large = escape(getattr(typography, "large", "fontSizeLarge"), quote=True)
    small = escape(getattr(typography, "caption", "fontSizeSmall"), quote=True)
    primary = getattr(issue.edition.palette, "text_primary", None)
    secondary = (
        getattr(issue.edition.palette, "text_secondary", None)
        or issue.edition.palette.status_tones["gray"][1]
    )
    if issue.edition.intro:
        primary_style = (
            f'style="color:{escape(primary, quote=True)};"'
            if primary is not None
            else ""
        )
        rendered = [
            f'<span class="{large}">'
            f"<span {primary_style}>"
                f"{cards.resolved(issue, issue.edition.intro[0], None)}</span></span>"
        ]
        for text in issue.edition.intro[1:]:
            rendered.extend(
                (
                    "<br>",
                    f'<span class="{small}">'
                    f'<span style="color:{escape(secondary, quote=True)};">'
                    f"{cards.resolved(issue, text, None)}</span></span>",
                )
            )
        intro = '<p style="margin-top:6px;">' + "".join(rendered) + "</p>"
    else:
        intro = ""
    return intro + cards.tiles(issue)


def _section_header_html(issue: ResolvedIssue, section: SectionConfig) -> str:
    return cards.heading(issue, section)


def _footer_html(issue: ResolvedIssue) -> str:
    secondary = (
        getattr(issue.edition.palette, "text_secondary", None)
        or issue.edition.palette.status_tones["gray"][1]
    )
    typography = getattr(issue.edition, "typography", None)
    small = escape(getattr(typography, "caption", "fontSizeSmall"), quote=True)
    result: list[str] = []
    for text in issue.edition.footer:
        rendered = _replace_edition_references(text, issue.registry_slice)
        for label in issue.edition.evidence_labels.values():
            rendered = rendered.replace(
                label,
                f"<strong>{escape(label, quote=True)}</strong>",
            )
        result.append(
            f'<p><span class="{small}">'
            f'<span style="color:{escape(secondary, quote=True)};">'
            f"{rendered}</span></span></p>"
        )
    return "".join(result)


def _serialize_rows(
    *,
    block: RenderBlock,
    zone_start: int,
    seed: str,
) -> tuple[list[dict[str, object]], int]:
    controls: list[dict[str, object]] = []
    rows: dict[int, list[RenderPart]] = defaultdict(list)
    for untyped_part in block.parts:
        part = cast(RenderPart, untyped_part)
        rows[part["row"]].append(part)

    zone_index = zone_start
    for row_index, row in sorted(rows.items()):
        zone_id = _stable_id(seed, block.section_id, block.primitive, row_index)
        for section_index, part in enumerate(row, start=1):
            factor = part["section_factor"]
            controls_for_part = part["controls"]
            for control_index, control in enumerate(controls_for_part, start=1):
                position = _control_position(
                    zone_index=zone_index,
                    zone_id=zone_id,
                    section_index=section_index,
                    section_factor=factor,
                    control_index=control_index,
                )
                stable_parts = (
                    seed,
                    block.section_id,
                    block.primitive,
                    row_index,
                    section_index,
                    control_index,
                )
                if control["kind"] == "text":
                    controls.append(
                        _text_control(
                            html=str(control["html"]),
                            emphasis=block.emphasis,
                            stable_parts=stable_parts,
                            position=position,
                        )
                    )
                elif control["kind"] == "button":
                    controls.append(
                        _button_control(
                            label=str(control["label"]),
                            url=str(control["url"]),
                            emphasis=block.emphasis,
                            stable_parts=stable_parts,
                            position=position,
                        )
                    )
                else:
                    raise ValueError(
                        f"Unknown primitive control kind: {control['kind']!r}."
                    )
        zone_index += 1
    return controls, zone_index


def _serialize_block(
    *,
    block: RenderBlock,
    zone_start: int,
    seed: str,
) -> tuple[list[dict[str, object]], int]:
    if not block.parts:
        return [], zone_start
    return _serialize_rows(
        block=block,
        zone_start=zone_start,
        seed=seed,
    )


def _single_html_zone(
    *,
    html: str,
    emphasis: str,
    section_id: str,
    zone_index: int,
    seed: str,
) -> dict[str, object]:
    zone_id = _stable_id(seed, section_id, "single")
    position = _control_position(
        zone_index=zone_index,
        zone_id=zone_id,
        section_index=1,
        section_factor=12,
        control_index=1,
    )
    return _text_control(
        html=html,
        emphasis=emphasis,
        stable_parts=(seed, section_id, "single"),
        position=position,
    )


def _canvas_controls(issue: ResolvedIssue, seed: str) -> list[dict[str, object]]:
    controls = [
        _title_web_part(issue, seed),
        _single_html_zone(
            html=_intro_html(issue),
            emphasis="none",
            section_id="intro",
            zone_index=2,
            seed=seed,
        )
    ]
    zone_index = 3
    for section in issue.edition.sections:
        validate_primitive_compatibility(section)
        placed = tuple(value for value in issue.items if value.placement.section_id == section.id and value.placement.issue == issue.plan.issue)
        static = any(line.section == section.id for line in issue.edition.static_lines)
        if not placed and section.primitive != "about" and not static:
            if section.min_items:
                raise ValueError(f"Section {section.id!r} requires an item.")
            continue
        if section.primitive == "featured_single":
            html = cards.featured(issue, section, placed)
        elif section.primitive == "grid_2":
            html = cards.grid(issue, section, placed)
        elif section.primitive == "steps":
            html = cards.steps(issue, section, placed)
        elif section.primitive == "rows":
            html = cards.rows(issue, section, placed)
        else:
            html = cards.about(issue, section)
        if static and section.primitive == "about":
            html += cards.rows(issue, section, ())
        elif not placed and static and section.primitive != "rows":
            html = cards.rows(issue, section, ())
        if not html:
            continue
        controls.append(_single_html_zone(html=_section_header_html(issue, section) + html,
            emphasis=section.emphasis, section_id=section.id, zone_index=zone_index, seed=seed))
        zone_index += 1
    closing = cards.closing(issue)
    if closing:
        controls.append(_single_html_zone(html=closing, emphasis="none", section_id="closing",
            zone_index=zone_index, seed=seed))
    controls.append({"controlType": 0, "pageSettingsSlice": _SETTINGS})
    return controls


def _title_web_part(issue: ResolvedIssue, stable_seed: str) -> dict[str, object]:
    instance_id = _stable_id(stable_seed, "title-web-part")
    values = _title_values(issue)
    banner = issue.edition.page.banner
    path = urlsplit(values["banner_url"])
    site = urlsplit(issue.edition.sharepoint.site)
    image = (path.path + (f"?{path.query}" if path.query else "") + (f"#{path.fragment}" if path.fragment else "")
             if path.netloc == site.netloc else values["banner_url"])
    return {
        "controlType": 3,
        "id": instance_id,
        "isFromSectionTemplate": False,
        "addedFromPersistedData": True,
        "reservedWidth": 1612,
        "reservedHeight": 228,
        "position": {
            "controlIndex": 1,
            "layoutIndex": 1,
            "sectionFactor": 0,
            "sectionIndex": 1,
            "zoneId": _stable_id(stable_seed, "title-zone"),
            "zoneIndex": 1,
        },
        "webPartData": {
            "dataVersion": "1.7",
            "id": _TITLE_WEB_PART_ID,
            "instanceId": instance_id,
            "description": "Show a banner with title and author information",
            "audiences": [],
            "hideOn": {"mobile": False},
            "containsDynamicDataSource": False,
            "properties": {
                "alternativeText": values["banner_alt"],
                "headingLevel": 1,
                "htmlTitle": (
                    '<h1 class="headingSpacingAbove headingSpacingBelow">'
                    f"{escape(values['title'], quote=True)}</h1>"
                ),
                "showTopicHeader": True,
                "title": values["title"],
                "topicHeader": values["topic"],
                "imageSourceType": 2,
                "textAlignment": "Left",
                "showPublishDate": False,
                "hasTitleBeenCommitted": True,
                "layoutType": "FullWidthImage",
                "isDecorative": True,
                "enableGradientEffect": False,
                "authors": [],
                "customContentDropSupport": "externallink",
                "authorByline": [],
                "showTimeToRead": False,
                "siteId": getattr(banner, "site_id", ""),
                "webId": getattr(banner, "web_id", ""),
                "listId": getattr(banner, "list_id", ""),
                "uniqueId": getattr(banner, "unique_id", ""),
                "translateX": 50,
                "translateY": 50,
            },
            "serverProcessedContent": {
                "htmlStrings": {},
                "imageSources": {
                    "imageSource": image,
                },
                "links": {},
                "searchablePlainTexts": {},
                "customMetadata": {"imageSource": {
                    "siteid": getattr(banner, "site_id", ""),
                    "webid": getattr(banner, "web_id", ""),
                    "listid": getattr(banner, "list_id", ""),
                    "uniqueid": getattr(banner, "unique_id", ""),
                }},
            },
            "title": "Banner",
        },
        "webPartId": _TITLE_WEB_PART_ID,
        "zoneGroupMetadata": {"type": 0},
    }


def _expected_projection(
    *,
    issue: ResolvedIssue,
    canvas: list[dict[str, object]],
) -> dict[str, object]:
    title_values = _title_values(issue)
    return {
        "banner": {
            "alt": title_values["banner_alt"],
            "url": title_values["banner_url"],
        },
        "canvas": canvas,
        "title": title_values["title"],
        "topic": title_values["topic"],
    }


def _preview_html(canvas: Iterable[dict[str, object]], issue: ResolvedIssue) -> str:
    grouped: dict[int, list[dict[str, object]]] = defaultdict(list)
    for control in canvas:
        if control.get("controlType") == 0:
            continue
        if control.get("webPartId") == _TITLE_WEB_PART_ID:
            continue
        position = cast(dict[str, object], control["position"])
        grouped[cast(int, position["zoneIndex"])].append(control)
    values = _title_values(issue)
    palette = issue.edition.palette
    typography = getattr(issue.edition, "typography", None)
    font_family = escape(
        getattr(
            typography,
            "font_family",
            "Segoe UI, -apple-system, Roboto, Helvetica, Arial, sans-serif",
        ),
        quote=True,
    )
    surface = getattr(palette, "surface", None) or palette.status_tones["gray"][0]
    primary = getattr(palette, "text_primary", None)
    secondary = (
        getattr(palette, "text_secondary", None)
        or palette.status_tones["gray"][1]
    )
    zones: list[str] = []
    for zone_index in sorted(grouped):
        controls = grouped[zone_index]
        emphasis = any(
            cast(dict[str, object], control.get("emphasis", {})).get(
                "zoneEmphasis"
            )
            == 2
            for control in controls
        )
        columns: dict[int, list[dict[str, object]]] = defaultdict(list)
        factors: dict[int, int] = {}
        for control in controls:
            position = cast(dict[str, object], control["position"])
            section_index = cast(int, position["sectionIndex"])
            columns[section_index].append(control)
            factors[section_index] = cast(int, position["sectionFactor"])
        rendered_columns: list[str] = []
        for section_index in sorted(columns):
            content: list[str] = []
            for control in sorted(
                columns[section_index],
                key=lambda item: cast(
                    int,
                    cast(dict[str, object], item["position"])["controlIndex"],
                ),
            ):
                if control["controlType"] == 4:
                    content.append(str(control["innerHTML"]))
                    continue
                web_data = cast(dict[str, Any], control["webPartData"])
                processed = cast(dict[str, Any], web_data["serverProcessedContent"])
                label = escape(
                    str(processed["searchablePlainTexts"]["label"]),
                    quote=True,
                )
                url = escape(str(processed["links"]["linkUrl"]), quote=True)
                content.append(f'<a class="button" href="{url}">{label}</a>')
            rendered_columns.append(
                f'<div class="column column-{factors[section_index]}">'
                + "".join(content)
                + "</div>"
            )
        class_name = "zone soft" if emphasis else "zone"
        zones.append(
            f'<section class="{class_name}" data-zone-index="{zone_index}">'
            '<div class="grid">'
            + "".join(rendered_columns)
            + "</div></section>"
        )
    accent = escape(palette.accent, quote=True)
    primary_css = f"color: {primary};" if primary is not None else ""
    style = f"""<style>
:root {{ {primary_css} background: #fff; font-family: {font_family}; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: #fff; }}
main {{ max-width: 1120px; margin: 0 auto; overflow-wrap: anywhere; }}
.masthead img {{ display: block; width: 100%; max-height: 320px; object-fit: cover; }}
.title {{ padding: 28px 32px 20px; }}
.title p {{ color: {secondary}; margin: 4px 0; }}
.zone {{ padding: 24px 32px; }}
.zone.soft {{ background: {surface}; }}
.grid {{ display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: 24px; }}
.column {{ min-width: 0; grid-column: span 12; }}
.column-4 {{ grid-column: span 4; }} .column-6 {{ grid-column: span 6; }}
.column-8 {{ grid-column: span 8; }}
.button {{ display: inline-block; margin-top: 8px; padding: 8px 14px;
  color: #fff; background: {accent}; text-decoration: none; border-radius: 2px; }}
h1 {{ {primary_css} font-size: 2.25rem; margin: 0; }}
h2 {{ {primary_css} font-size: 1.7rem; margin: 0 0 8px; }}
h3 {{ {primary_css} margin-top: 0; }}
p {{ line-height: 1.45; }} a {{ color: {accent}; }}
table {{ max-width: 100%; }} td {{ overflow-wrap: anywhere; }}
.fontSizeSmall {{ font-size: .82rem; }}
.fontSizeLarge {{ font-size: 1.15rem; }}
.fontSizeXLargePlus {{ font-size: 1.6rem; font-weight: 600; }}
.fontSizeXxLargePlus {{ font-size: 2rem; font-weight: 600; }}
@media (max-width: 720px) {{
  .title, .zone {{ padding-left: 18px; padding-right: 18px; }}
  .grid {{ grid-template-columns: 1fr; gap: 12px; }}
  .column-4, .column-6, .column-8 {{ grid-column: span 1; }}
}}
</style>"""
    return (
        "<!doctype html>\n<html><head><meta charset=\"utf-8\">"
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(values['title'], quote=True)}</title>{style}</head>"
        "<body><main>"
        '<header class="masthead">'
        f'<img src="{escape(values["banner_url"], quote=True)}" '
        f'alt="{escape(values["banner_alt"], quote=True)}">'
        '<div class="title">'
        f"<h1>{escape(values['title'], quote=True)}</h1>"
        f"<p>{escape(values['topic'], quote=True)}</p>"
        "</div></header>"
        + "".join(zones)
        + "</main></body></html>\n"
    )


def _artifact_values(
    issue: ResolvedIssue,
    *,
    renderer_version: str,
    render_mode: RenderMode,
) -> RenderArtifacts:
    from src.core.magazine.digest import input_digest, render_digest
    from src.core.magazine.models import RenderArtifacts, RenderManifest

    _validate_links(issue)
    _validate_palette(issue)
    digest_input = input_digest(issue)
    stable_seed = digest_input + ":" + renderer_version
    canvas = _canvas_controls(issue, stable_seed)
    safety = evaluate_email_safe(canvas)
    if not safety.passed:
        raise ValueError(f"Newsletter render is blocked by C6: {', '.join(safety.diagnostics)}")
    canvas_json = _canonical_json(canvas)
    payload = {
        "schema_version": _SCHEMA_VERSION,
        "title": _title_values(issue)["title"],
        "topic": _title_values(issue)["topic"],
        "banner": {
            "url": _title_values(issue)["banner_url"],
            "alt": _title_values(issue)["banner_alt"],
        },
        "canvas": canvas,
    }
    payload_json = _canonical_json(payload)
    expected_json = _canonical_json(
        _expected_projection(issue=issue, canvas=canvas)
    )
    preview_html = _preview_html(canvas, issue)
    revision = 1
    file_hashes = (
        ("canvas.json", _sha256(canvas_json)),
        ("expected.json", _sha256(expected_json)),
        ("payload.json", _sha256(payload_json)),
        ("preview.html", _sha256(preview_html.encode("utf-8"))),
    )
    provisional = {
        "schema_version": _SCHEMA_VERSION,
        "edition_id": issue.edition.edition_id,
        "issue": issue.plan.issue,
        "rev": revision,
        "input_digest": digest_input,
        "renderer_version": renderer_version,
        "file_hashes": file_hashes,
    }
    digest = render_digest(provisional)
    manifest = RenderManifest(
        schema_version=_SCHEMA_VERSION,
        edition_id=issue.edition.edition_id,
        issue=issue.plan.issue,
        revision=revision,
        input_digest=digest_input,
        renderer_version=renderer_version,
        file_hashes=file_hashes,
        render_digest=digest,
    )
    artifacts = RenderArtifacts(
        schema_version=_SCHEMA_VERSION,
        edition_id=issue.edition.edition_id,
        issue=issue.plan.issue,
        revision=revision,
        render_mode=render_mode,
        canvas_json=canvas_json,
        payload_json=payload_json,
        preview_html=preview_html,
        expected_json=expected_json,
        manifest=manifest,
    )
    return artifacts


def render_issue(
    issue: ResolvedIssue,
    gate_results: tuple[GateResult, ...],
    renderer_version: str,
) -> RenderArtifacts:
    """Render a normal issue after every supplied hard gate has passed."""

    from src.core.magazine.models import RenderMode

    failed = tuple(result for result in gate_results if not result.passed)
    if failed:
        gate_ids = ", ".join(result.gate_id for result in failed)
        raise ValueError(f"Newsletter render is blocked by failed gates: {gate_ids}.")
    return _artifact_values(
        issue,
        renderer_version=renderer_version,
        render_mode=RenderMode("issue"),
    )


def render_reference_fixture(
    issue: ResolvedIssue,
    renderer_version: str,
) -> RenderArtifacts:
    """Render the same canvas in comparison-only mode."""

    from src.core.magazine.models import RenderMode

    return _artifact_values(
        issue,
        renderer_version=renderer_version,
        render_mode=RenderMode("reference_comparison"),
    )


def render_payload(artifacts: RenderArtifacts) -> bytes:
    """Return the exact serialized provider payload produced by the render."""

    return artifacts.payload_json
