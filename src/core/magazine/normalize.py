from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass
from datetime import datetime, timezone
import json
from typing import Any
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from src.core.magazine.models import PageIdentity, RenderArtifacts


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
    return urljoin(origin.rstrip("/") + "/", value) if value.startswith("/") else value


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
    )


def _direct_canvas(payload: Mapping[str, object]) -> Mapping[str, object]:
    if "canvas" not in payload:
        return _merge_layout(payload, payload)
    canvas = payload["canvas"]
    if isinstance(canvas, str):
        canvas = json.loads(canvas)
    if isinstance(canvas, Mapping):
        merged = dict(canvas)
        for key in ("title", "topic", "description", "banner"):
            if key not in merged and key in payload:
                merged[key] = payload[key]
        return _merge_layout(payload, merged)
    if isinstance(canvas, list):
        return _merge_layout(payload, _controls_canvas(payload, canvas))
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
        raw = json.loads(raw)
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


def _html_fragment(raw: Mapping[str, object]) -> tuple[str, Mapping[str, object]]:
    data = raw.get("webPartData", raw.get("data"))
    if not isinstance(data, Mapping):
        return "", {}
    properties = data.get("properties")
    if not isinstance(properties, Mapping):
        properties = {}
    sources = list(properties.values())
    for name in ("htmlStrings",):
        values = data.get(name)
        if isinstance(values, Mapping):
            sources.extend(values.values())
    processed = data.get("serverProcessedContent")
    if isinstance(processed, Mapping) and isinstance(processed.get("htmlStrings"), Mapping):
        sources.extend(processed["htmlStrings"].values())
    return next((value for value in sources if isinstance(value, str) and "<" in value), ""), properties


def _controls_canvas(
    payload: Mapping[str, object], controls: list[object],
) -> Mapping[str, object]:
    grouped: dict[tuple[int, int], list[tuple[int, Mapping[str, object]]]] = {}
    for raw in controls:
        if not isinstance(raw, Mapping) or not isinstance(raw.get("position"), Mapping):
            raise ValueError("SharePoint canvas control position is required.")
        position = raw["position"]
        key = (int(position.get("zoneIndex", 0)), int(position.get("sectionIndex", 0)))
        grouped.setdefault(key, []).append((int(position.get("controlIndex", 0)), raw))
    banner = payload.get("banner")
    banner_values: Mapping[str, object] = banner if isinstance(banner, Mapping) else {}
    topic = str(payload.get("topic", ""))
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
            html, properties = _html_fragment(raw)
            title = str(properties.get("type", ""))
            part_data = raw.get("webPartData")
            if isinstance(part_data, Mapping):
                title = str(part_data.get("title", title))
            if "button" in title.lower() or properties.get("buttonLink"):
                parts.append({
                    "type": "button",
                    "label": str(properties.get("buttonText", properties.get("label", ""))),
                    "url": str(properties.get("buttonLink", properties.get("url", ""))),
                })
                continue
            fragment = BeautifulSoup(html, "html.parser")
            links = [
                {"text": node.get_text(" ", strip=True), "href": node.get("href", "")}
                for node in fragment.select("a")
            ]
            for node in fragment.select("a"):
                node.extract()
            heading = fragment.find(["h1", "h2", "h3", "h4", "h5", "h6"])
            parts.append({
                "type": "text",
                "heading_level": int(heading.name[1]) if isinstance(heading, Tag) else None,
                "bold": heading is not None and heading.find(["strong", "b"]) is not None,
                "emphasis": heading is not None and heading.find(["em", "i"]) is not None,
                "text": fragment.get_text(" ", strip=True),
                "links": links,
                "styles": {},
            })
            emphasis = str(properties.get("zoneEmphasis", emphasis))
            topic = str(properties.get("topic", properties.get("topicHeader", topic)))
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
        "title": payload.get("title", ""),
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
