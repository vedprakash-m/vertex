from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, fields, is_dataclass, replace
from datetime import datetime, timezone
import json
from typing import Any
from urllib.parse import unquote, urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from src.core.magazine.models import PageIdentity, RenderArtifacts


@dataclass(frozen=True, slots=True)
class ElementProjection:
    tag: str
    classes: tuple[str, ...]
    styles: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class WebPartProjection:
    type: str
    heading_level: int | None
    bold: bool
    emphasis: bool
    text: str
    links: tuple[tuple[str, str], ...]
    styles: tuple[tuple[str, str], ...]
    buttons: tuple[tuple[str, str], ...]
    elements: tuple[ElementProjection, ...] = ()


@dataclass(frozen=True, slots=True)
class SectionProjection:
    columns: int
    zone_emphasis: str
    web_parts: tuple[WebPartProjection, ...]


@dataclass(frozen=True, slots=True)
class Projection:
    title: str
    topic: str
    description: str
    banner_url: str
    banner_alt: str
    sections: tuple[SectionProjection, ...]


@dataclass(frozen=True, slots=True)
class ComparisonResult:
    matches: bool
    differences: tuple[str, ...]

    def __bool__(self) -> bool:
        return self.matches


@dataclass(frozen=True, slots=True)
class PageObservation:
    observation_id: str
    observed_at: datetime
    page: PageIdentity
    page_version: str
    has_newer_draft: bool
    publication: Mapping[str, object]
    canvas: Projection
    analytics: Mapping[str, object]


def _text(payload: Mapping[str, object], name: str) -> str:
    value = payload.get(name)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a non-empty string.")
    return value


def _time(value: object, name: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be an ISO-8601 string.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"{name} must be an ISO-8601 string.") from error
    if parsed.tzinfo is None:
        raise ValueError(f"{name} must include a UTC offset.")
    return parsed.astimezone(timezone.utc)


def _url(value: object, site: str) -> str:
    if not isinstance(value, str) or not value:
        return ""
    parsed = urlparse(site)
    origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.netloc else site
    absolute = (
        urljoin(origin.rstrip("/") + "/", value)
        if value.startswith("/")
        else value
    )
    return unquote(absolute)


def _styles(value: object) -> tuple[tuple[str, str], ...]:
    rows: Any
    if isinstance(value, Mapping):
        rows = value.items()
    elif isinstance(value, list):
        rows = (
            pair
            for row in value
            if isinstance(row, Mapping)
            for pair in row.items()
        )
    else:
        return ()
    return tuple(sorted((str(key), str(item)) for key, item in rows))


def _style_declarations(value: str) -> tuple[tuple[str, str], ...]:
    return tuple(sorted(
        (name.strip(), style.strip())
        for declaration in value.split(";")
        if ":" in declaration
        for name, style in [declaration.split(":", 1)]
        if name.strip()
    ))


def _element_projection(raw: Mapping[str, object]) -> ElementProjection:
    tag = raw.get("tag")
    if not isinstance(tag, str) or not tag:
        raise ValueError("Canvas element tag is required.")
    classes = raw.get("classes", ())
    if not isinstance(classes, list) or not all(
        isinstance(value, str) for value in classes
    ):
        raise ValueError("Canvas element classes must be strings.")
    return ElementProjection(
        tag,
        tuple(sorted(classes)),
        _styles(raw.get("styles")),
    )


def _elements(value: object) -> tuple[ElementProjection, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ValueError("Canvas elements must be a list.")
    result: list[ElementProjection] = []
    for row in value:
        if not isinstance(row, Mapping):
            raise ValueError("Canvas elements must contain objects.")
        result.append(_element_projection(row))
    return tuple(result)


def _html_elements(fragment: BeautifulSoup) -> tuple[ElementProjection, ...]:
    result: list[ElementProjection] = []
    provider_table = bool(fragment.select(".canvasRteResponsiveTable"))
    for node in fragment.find_all(True):
        if not isinstance(node, Tag):
            continue
        if node.get("data-web-part-type") is not None:
            continue
        classes = node.get("class")
        class_names = (
            tuple(str(value) for value in classes)
            if isinstance(classes, list)
            else ()
        )
        style = node.get("style")
        styles = (
            _style_declarations(style)
            if isinstance(style, str)
            else ()
        )
        if (
            class_names
            or styles
            or (provider_table and node.name == "a")
        ):
            result.append(ElementProjection(
                str(node.name),
                tuple(sorted(class_names)),
                styles,
            ))
    return _canonicalize_sharepoint_table_elements(tuple(result))


def _canonicalize_sharepoint_table_elements(
    elements: tuple[ElementProjection, ...],
) -> tuple[ElementProjection, ...]:
    provider_table = any(
        element.tag == "figure"
        and "canvasRteResponsiveTable" in element.classes
        for element in elements
    )
    if not provider_table:
        return elements
    result: list[ElementProjection] = []
    has_row = False
    for element in elements:
        if (
            element.tag == "figure"
            and "canvasRteResponsiveTable" in element.classes
        ):
            styles = dict(element.styles)
            styles.setdefault("width", "100%")
            styles.setdefault("border-collapse", "collapse")
            styles.setdefault("border-style", "none")
            styles.setdefault("border-width", "0")
            result.append(ElementProjection(
                "table",
                (),
                tuple(sorted(styles.items())),
            ))
            continue
        if element.tag == "col":
            continue
        if element.tag == "table" and any(
            name.startswith(("ck-table-", "customCells", "simpleTable"))
            for name in element.classes
        ):
            continue
        if element.tag == "tr":
            has_row = True
            result.append(ElementProjection(
                "tr",
                (),
                element.styles,
            ))
            continue
        if element.tag == "td":
            if not has_row:
                result.append(ElementProjection(
                    "tr",
                    (),
                    (
                        ("border-style", "none"),
                        ("border-width", "0"),
                    ),
                ))
                has_row = True
            result.append(ElementProjection(
                "td",
                (),
                element.styles,
            ))
            continue
        result.append(element)
    if result:
        for index, element in enumerate(result):
            if element.tag != "a":
                continue
            styles = dict(element.styles)
            styles.setdefault("text-decoration", "none")
            result[index] = replace(element, styles=tuple(sorted(styles.items())))
        for index in range(len(result) - 1):
            if (
                result[index].tag == "a"
                and result[index + 1].tag == "span"
                and result[index + 1].classes
            ):
                result[index], result[index + 1] = (
                    result[index + 1],
                    result[index],
                )
    return tuple(result)


def _links(value: object, site: str) -> tuple[tuple[str, str], ...]:
    if not isinstance(value, list):
        return ()
    result: list[tuple[str, str]] = []
    for row in value:
        if not isinstance(row, Mapping):
            raise ValueError("Canvas links must be objects.")
        label, href = row.get("text"), row.get("href")
        if not isinstance(label, str) or not isinstance(href, str):
            raise ValueError("Canvas link text and href must be strings.")
        result.append((label, _url(href, site)))
    return tuple(result)


def _json_part(raw: object, site: str) -> WebPartProjection:
    if not isinstance(raw, Mapping):
        raise ValueError("Canvas web parts must be objects.")
    part_type = str(raw.get("type", raw.get("web_part_type", "")))
    if not part_type:
        raise ValueError("Canvas web part type is required.")
    heading = raw.get("heading_level")
    try:
        heading_level = int(heading) if heading is not None else None
    except (TypeError, ValueError) as error:
        raise ValueError("Canvas heading_level must be an integer.") from error
    label, href, text = raw.get("label", ""), raw.get("url", ""), raw.get("text", "")
    if not all(isinstance(value, str) for value in (label, href, text)):
        raise ValueError("Canvas label, url and text must be strings.")
    return WebPartProjection(
        part_type,
        heading_level,
        bool(raw.get("bold")),
        bool(raw.get("emphasis")),
        text,
        _links(raw.get("links"), site),
        _styles(raw.get("styles")),
        ((label, _url(href, site)),) if part_type == "button" else (),
        _elements(raw.get("elements")),
    )


def _direct_canvas(payload: Mapping[str, object]) -> Mapping[str, object]:
    if "canvas" not in payload:
        canvas = _merge_layout(payload, payload)
        return _merge_title_web_part(payload, canvas)
    raw_canvas = payload["canvas"]
    if isinstance(raw_canvas, str):
        raw_canvas = (
            _html_controls_canvas(payload, raw_canvas)
            if raw_canvas.lstrip().startswith("<")
            else json.loads(raw_canvas)
        )
        if isinstance(raw_canvas, Mapping):
            return _merge_title_web_part(
                payload,
                _merge_layout(payload, raw_canvas),
            )
    if isinstance(raw_canvas, Mapping):
        merged = dict(raw_canvas)
        for key in ("title", "topic", "description", "banner"):
            if key not in merged and key in payload:
                merged[key] = payload[key]
        return _merge_title_web_part(payload, _merge_layout(payload, merged))
    if isinstance(raw_canvas, list):
        return _merge_title_web_part(
            payload,
            _merge_layout(payload, _controls_canvas(payload, raw_canvas)),
        )
    raise ValueError("Unsupported canvas JSON.")


def _merge_layout(
    payload: Mapping[str, object], canvas: Mapping[str, object],
) -> Mapping[str, object]:
    raw = payload.get("layout")
    if raw is None:
        return canvas
    if isinstance(raw, str):
        if not raw.strip():
            return canvas
        raw = (
            _html_layout(raw, payload)
            if raw.lstrip().startswith("<")
            else json.loads(raw)
        )
    if isinstance(raw, list):
        layout = _controls_canvas(
            {"title": payload.get("title", "")},
            raw,
        )
    elif isinstance(raw, Mapping):
        layout = raw
    else:
        raise ValueError("Unsupported layout JSON.")
    merged = dict(canvas)
    if layout.get("title"):
        merged["title"] = layout["title"]
    if not merged.get("topic") and layout.get("topic"):
        merged["topic"] = layout["topic"]
    layout_banner = layout.get("banner")
    current_banner = merged.get("banner")
    if isinstance(layout_banner, Mapping):
        banner = dict(current_banner) if isinstance(current_banner, Mapping) else {}
        for key in ("url", "alt"):
            if not banner.get(key) and layout_banner.get(key):
                banner[key] = layout_banner[key]
        merged["banner"] = banner
    return merged


def _control_content(
    raw: Mapping[str, object],
) -> tuple[str, Mapping[str, object], Mapping[str, object]]:
    inner_html = raw.get("innerHTML")
    data = raw.get("webPartData", raw.get("data"))
    if not isinstance(data, Mapping):
        return inner_html if isinstance(inner_html, str) else "", {}, {}
    properties = data.get("properties")
    if not isinstance(properties, Mapping):
        properties = {}
    processed = data.get("serverProcessedContent")
    if not isinstance(processed, Mapping):
        processed = {}
    sources = list(properties.values())
    for name in ("htmlStrings",):
        values = data.get(name)
        if isinstance(values, Mapping):
            sources.extend(values.values())
    if isinstance(processed, Mapping) and isinstance(processed.get("htmlStrings"), Mapping):
        sources.extend(processed["htmlStrings"].values())
    html = inner_html if isinstance(inner_html, str) else next(
        (value for value in sources if isinstance(value, str) and "<" in value),
        "",
    )
    return html, properties, processed


def _html_styles(fragment: BeautifulSoup) -> tuple[tuple[str, str], ...]:
    styles: list[tuple[str, str]] = []
    for node in fragment.select("[style]"):
        style = node.get("style")
        if not isinstance(style, str):
            continue
        for declaration in style.split(";"):
            if ":" not in declaration:
                continue
            name, value = declaration.split(":", 1)
            if name.strip():
                styles.append((name.strip(), value.strip()))
    if (
        fragment.select(".canvasRteResponsiveTable")
        and all(name != "border-collapse" for name, _ in styles)
    ):
        styles.append(("border-collapse", "collapse"))
    if (
        fragment.select(".canvasRteResponsiveTable a[style]")
        and all(name != "text-decoration" for name, _ in styles)
    ):
        styles.append(("text-decoration", "none"))
    return tuple(sorted(set(styles)))


def _processed_value(
    processed: Mapping[str, object],
    group: str,
    key: str,
) -> object:
    values = processed.get(group)
    return values.get(key) if isinstance(values, Mapping) else None


def _merge_title_web_part(
    payload: Mapping[str, object],
    canvas: Mapping[str, object],
) -> Mapping[str, object]:
    raw = payload.get("title_web_part")
    if not isinstance(raw, Mapping):
        return canvas
    data = raw.get("webPartData")
    if not isinstance(data, Mapping):
        return canvas
    properties = data.get("properties")
    processed = data.get("serverProcessedContent")
    properties = properties if isinstance(properties, Mapping) else {}
    processed = processed if isinstance(processed, Mapping) else {}
    merged = dict(canvas)
    title = properties.get("title")
    topic = properties.get("topicHeader")
    banner_url = properties.get("imageSource") or _processed_value(
        processed, "imageSources", "imageSource",
    )
    banner_alt = properties.get("alternativeText")
    if isinstance(title, str) and title:
        merged["title"] = title
    if isinstance(topic, str) and topic:
        merged["topic"] = topic
    current_banner = merged.get("banner")
    banner = dict(current_banner) if isinstance(current_banner, Mapping) else {}
    if isinstance(banner_url, str) and banner_url:
        banner["url"] = banner_url
    if isinstance(banner_alt, str) and banner_alt:
        banner["alt"] = banner_alt
    merged["banner"] = banner
    return merged


def _json_data_attribute(node: Tag, name: str) -> Mapping[str, object] | None:
    value = node.get(name)
    if not isinstance(value, str):
        return None
    try:
        decoded = json.loads(value)
    except json.JSONDecodeError as error:
        raise ValueError(f"{name} must contain valid JSON.") from error
    return decoded if isinstance(decoded, Mapping) else None


def _html_controls_canvas(
    payload: Mapping[str, object],
    html: str,
) -> Mapping[str, object]:
    controls: list[Mapping[str, object]] = []
    soup = BeautifulSoup(html, "html.parser")
    for node in soup.select("[data-sp-canvascontrol][data-sp-controldata]"):
        metadata = _json_data_attribute(node, "data-sp-controldata")
        if metadata is None or metadata.get("controlType") == 0:
            continue
        control = dict(metadata)
        webpart_node = (
            node
            if node.get("data-sp-webpartdata") is not None
            else node.select_one("[data-sp-webpartdata]")
        )
        if isinstance(webpart_node, Tag):
            webpart_data = _json_data_attribute(
                webpart_node, "data-sp-webpartdata",
            )
            if webpart_data is not None:
                control["webPartData"] = dict(webpart_data)
        if control.get("controlType") == 4:
            rte = node.select_one("[data-sp-rte]")
            control["innerHTML"] = (
                rte.decode_contents() if isinstance(rte, Tag)
                else node.decode_contents()
            )
        elif control.get("controlType") == 3:
            label_node = node.select_one('[data-sp-prop-name="label"]')
            link_node = node.select_one('[data-sp-prop-name="linkUrl"]')
            label = (
                label_node.get_text(" ", strip=True)
                if isinstance(label_node, Tag)
                else ""
            )
            link = link_node.get("href") if isinstance(link_node, Tag) else None
            if label or isinstance(link, str):
                data = control.get("webPartData")
                webpart_data = dict(data) if isinstance(data, Mapping) else {}
                processed = webpart_data.get("serverProcessedContent")
                processed_values = (
                    dict(processed) if isinstance(processed, Mapping) else {}
                )
                processed_values["searchablePlainTexts"] = {"label": label}
                processed_values["links"] = {
                    "linkUrl": link if isinstance(link, str) else "",
                }
                webpart_data["serverProcessedContent"] = processed_values
                control["webPartData"] = webpart_data
        controls.append(control)
    return _controls_canvas(payload, controls)


def _html_layout(
    html: str,
    payload: Mapping[str, object],
) -> Mapping[str, object]:
    result: Mapping[str, object] = {
        "title": payload.get("title", ""),
        "topic": payload.get("topic", ""),
        "description": payload.get("description", ""),
        "banner": payload.get("banner", {}),
        "sections": [],
    }
    soup = BeautifulSoup(html, "html.parser")
    candidates = list(soup.select("[data-sp-webpartdata]"))
    candidates.extend(soup.select("[data-sp-controldata]"))
    for node in candidates:
        data = _json_data_attribute(node, "data-sp-webpartdata")
        if data is None:
            data = _json_data_attribute(node, "data-sp-controldata")
        if data is not None:
            result = _merge_title_web_part(
                {"title_web_part": {"webPartData": data}},
                result,
            )
    return result


def _controls_canvas(
    payload: Mapping[str, object], controls: Sequence[object],
) -> Mapping[str, object]:
    grouped: dict[tuple[int, int], list[tuple[int, Mapping[str, object]]]] = {}
    for raw in controls:
        if not isinstance(raw, Mapping):
            raise ValueError("SharePoint canvas control position is required.")
        if raw.get("controlType") == 0 and "position" not in raw:
            continue
        if not isinstance(raw.get("position"), Mapping):
            raise ValueError("SharePoint canvas control position is required.")
        position = raw["position"]
        key = (int(position.get("zoneIndex", 0)), int(position.get("sectionIndex", 0)))
        grouped.setdefault(key, []).append((int(position.get("controlIndex", 0)), raw))
    banner = payload.get("banner")
    banner_values: Mapping[str, object] = banner if isinstance(banner, Mapping) else {}
    topic = str(payload.get("topic", ""))
    page_title = str(payload.get("title", ""))
    sections: list[dict[str, object]] = []
    for key in sorted(grouped):
        ordered = sorted(grouped[key], key=lambda item: item[0])
        factors: list[int] = []
        for _, row in ordered:
            position = row["position"]
            if not isinstance(position, Mapping):
                raise ValueError("SharePoint canvas control position is required.")
            factors.append(int(position.get("sectionFactor", 12)))
        parts: list[dict[str, object]] = []
        emphasis = "none"
        for _, raw in ordered:
            html, properties, processed = _control_content(raw)
            title = str(properties.get("type", ""))
            part_data = raw.get("webPartData")
            if isinstance(part_data, Mapping):
                title = str(part_data.get("title", title))
            is_title_web_part = (
                title.lower() == "title"
                or "topicHeader" in properties
                or "showTopicHeader" in properties
            )
            if is_title_web_part and isinstance(properties.get("title"), str):
                page_title = str(properties["title"])
            topic = str(properties.get("topic", properties.get("topicHeader", topic)))
            image_source = properties.get("imageSource") or _processed_value(
                processed, "imageSources", "imageSource",
            )
            if image_source:
                banner_values = {
                    "url": str(image_source),
                    "alt": str(properties.get("alternativeText", banner_values.get("alt", ""))),
                }
            raw_emphasis = raw.get("emphasis")
            emphasis_value = (
                raw_emphasis.get("zoneEmphasis")
                if isinstance(raw_emphasis, Mapping)
                else properties.get("zoneEmphasis")
            )
            if emphasis_value is not None:
                emphasis = str(emphasis_value)
            button_label = _processed_value(
                processed, "searchablePlainTexts", "label",
            )
            button_url = _processed_value(processed, "links", "linkUrl")
            if (
                "button" in title.lower()
                or properties.get("buttonLink")
                or button_label is not None
                or button_url is not None
            ):
                parts.append({
                    "type": "button",
                    "label": str(button_label or properties.get(
                        "buttonText", properties.get("label", ""),
                    )),
                    "url": str(button_url or properties.get(
                        "buttonLink", properties.get("url", ""),
                    )),
                })
                continue
            fragment = BeautifulSoup(html, "html.parser")
            styles = dict(_html_styles(fragment))
            links = [
                {"text": node.get_text(" ", strip=True), "href": node.get("href", "")}
                for node in fragment.select("a")
            ]
            elements = _html_elements(fragment)
            for node in fragment.select("a"):
                node.extract()
            heading = fragment.find(["h1", "h2", "h3", "h4", "h5", "h6"])
            parts.append({
                "type": "text",
                "heading_level": int(heading.name[1]) if isinstance(heading, Tag) else None,
                "bold": fragment.find(["strong", "b"]) is not None,
                "emphasis": fragment.find(["em", "i"]) is not None,
                "text": fragment.get_text(" ", strip=True),
                "links": links,
                "styles": styles,
                "elements": [
                    {
                        "tag": element.tag,
                        "classes": list(element.classes),
                        "styles": [
                            {name: value} for name, value in element.styles
                        ],
                    }
                    for element in elements
                ],
            })
            banner_values = {
                "url": str(properties.get("bannerImageUrl", banner_values.get("url", ""))),
                "alt": str(properties.get("bannerAltText", banner_values.get("alt", ""))),
            }
        sections.append({
            "columns": max((12 // value for value in factors if value > 0), default=1),
            "zone_emphasis": emphasis,
            "web_parts": parts,
        })
    return {
        "title": page_title,
        "topic": topic,
        "description": payload.get("description", ""),
        "banner": banner_values,
        "sections": sections,
    }


def normalize_canvas_json(payload: Mapping[str, object], site: str) -> Projection:
    if not isinstance(payload, Mapping):
        raise ValueError("Canvas JSON must be an object.")
    payload = _direct_canvas(payload)
    sections, banner = payload.get("sections"), payload.get("banner")
    if not isinstance(sections, list) or not isinstance(banner, Mapping):
        raise ValueError("Unsupported canvas JSON.")
    result: list[SectionProjection] = []
    for row in sections:
        if not isinstance(row, Mapping) or not isinstance(row.get("web_parts"), list):
            raise ValueError("Canvas sections must contain web_parts.")
        try:
            columns = int(row.get("columns", 1))
        except (TypeError, ValueError) as error:
            raise ValueError("Canvas section columns must be an integer.") from error
        result.append(SectionProjection(
            columns, str(row.get("zone_emphasis", "none")),
            tuple(_json_part(part, site) for part in row["web_parts"]),
        ))
    return Projection(
        _text(payload, "title"), str(payload.get("topic", "")),
        str(payload.get("description", "")), _url(banner.get("url"), site),
        str(banner.get("alt", "")), tuple(result),
    )


def _html_part(raw: Tag, site: str) -> WebPartProjection:
    part_type = str(raw.get("data-web-part-type", "text"))
    anchors = list(raw.select("a"))
    links: list[tuple[str, str]] = []
    for anchor in anchors:
        href = anchor.get("href")
        if isinstance(href, str) and part_type != "button":
            links.append((anchor.get_text(" ", strip=True), _url(href, site)))
    buttons: tuple[tuple[str, str], ...] = ()
    clone = BeautifulSoup(str(raw), "html.parser")
    if part_type == "button":
        button_anchor = anchors[0] if anchors and isinstance(anchors[0].get("href"), str) else None
        if button_anchor is None:
            raise ValueError("Button web part requires an anchor.")
        buttons = ((button_anchor.get_text(" ", strip=True), _url(button_anchor["href"], site)),)
        text = ""
    else:
        for anchor in clone.select("a"):
            anchor.extract()
        text = clone.get_text(" ", strip=True)
    heading = raw.get("data-heading-level")
    heading_tag = raw.find(["h1", "h2", "h3", "h4", "h5", "h6"])
    if heading is None and isinstance(heading_tag, Tag):
        heading = heading_tag.name[1]
    style = raw.get("style")
    styles: tuple[tuple[str, str], ...] = ()
    if isinstance(style, str):
        styles = tuple(sorted(
            (name.strip(), value.strip())
            for declaration in style.split(";")
            if ":" in declaration
            for name, value in [declaration.split(":", 1)]
            if name.strip()
        ))
    return WebPartProjection(
        part_type, int(str(heading)) if heading is not None else None,
        str(raw.get("data-bold", "false")).lower() == "true" or raw.find(["strong", "b"]) is not None,
        str(raw.get("data-emphasis", "false")).lower() == "true" or raw.find(["em", "i"]) is not None,
        text, tuple(links), styles, buttons,
        _html_elements(clone),
    )


def normalize_canvas_html(html: str, site: str) -> Projection:
    root = BeautifulSoup(html, "html.parser").select_one("[data-title]")
    if not isinstance(root, Tag):
        raise ValueError("Unsupported canvas HTML.")
    sections = root.select("section[data-columns]")
    if not sections:
        raise ValueError("Unsupported canvas HTML.")
    return Projection(
        str(root.get("data-title", "")), str(root.get("data-topic", "")),
        str(root.get("data-description", "")), _url(root.get("data-banner-url"), site),
        str(root.get("data-banner-alt", "")),
        tuple(SectionProjection(
            int(str(row.get("data-columns", "1"))),
            str(row.get("data-zone-emphasis", "none")),
            tuple(_html_part(part, site) for part in row.select("[data-web-part-type]")),
        ) for row in sections),
    )


def normalize_observation(observation: Mapping[str, object]) -> PageObservation:
    required = (
        "schema_version", "observation_id", "observed_at", "page",
        "page_version", "has_newer_draft", "publication", "checkout",
        "payload", "analytics",
    )
    if not isinstance(observation, Mapping) or any(key not in observation for key in required):
        raise ValueError("Observation is missing fields.")
    if observation["schema_version"] != "1.0":
        raise ValueError("Unsupported observation schema version.")
    page = observation["page"]
    if not isinstance(page, Mapping):
        raise ValueError("Observation page must be an object.")
    identity = PageIdentity(**{
        key: _text(page, key)
        for key in ("site", "list_id", "item_id", "file_name")
    })
    publication, analytics, payload = (
        observation["publication"], observation["analytics"], observation["payload"],
    )
    if not isinstance(publication, Mapping) or not isinstance(analytics, Mapping):
        raise ValueError("Observation publication and analytics must be objects.")
    if not isinstance(payload, (Mapping, str)):
        raise ValueError("Observation payload must be JSON or HTML.")
    if not isinstance(observation["page_version"], str) or not isinstance(observation["has_newer_draft"], bool):
        raise ValueError("Observation version fields are invalid.")
    canvas = normalize_canvas_html(payload, identity.site) if isinstance(payload, str) else normalize_canvas_json(payload, identity.site)
    provider = dict(publication)
    if observation.get("render_digest") is not None:
        provider["render_digest"] = observation["render_digest"]
    return PageObservation(
        _text(observation, "observation_id"), _time(observation["observed_at"], "observed_at"),
        identity, observation["page_version"], observation["has_newer_draft"],
        provider, canvas, dict(analytics),
    )


def project_expected(artifacts: RenderArtifacts, site: str | None = None) -> Projection:
    raw = getattr(artifacts, "payload_json", None)
    if raw is None:
        raw = getattr(artifacts, "expected_json", None)
    if raw is None:
        raise ValueError("Render artifacts contain no expected payload.")
    artifact_site = site or ""
    if isinstance(raw, bytes):
        raw = json.loads(raw.decode("utf-8"))
    elif isinstance(raw, str):
        raw = json.loads(raw)
    if not isinstance(raw, Mapping):
        raise ValueError("Render payload must be a JSON object.")
    return normalize_canvas_json(raw, artifact_site)


def _diff(expected: object, observed: object, prefix: str = "") -> list[str]:
    if expected == observed:
        return []
    if is_dataclass(expected) and is_dataclass(observed):
        result: list[str] = []
        for item in fields(expected):
            name = f"{prefix}.{item.name}" if prefix else item.name
            result.extend(_diff(getattr(expected, item.name), getattr(observed, item.name), name))
        return result
    if isinstance(expected, tuple) and isinstance(observed, tuple):
        if len(expected) != len(observed):
            return [f"{prefix}.length: expected {len(expected)}, observed {len(observed)}"]
        result = []
        for index, pair in enumerate(zip(expected, observed)):
            result.extend(_diff(*pair, f"{prefix}[{index}]"))
        return result
    return [f"{prefix}: expected {expected!r}, observed {observed!r}"]


def compare_projection(expected: Projection, observed: Projection) -> ComparisonResult:
    differences = tuple(_diff(expected, observed))
    return ComparisonResult(not differences, differences)
