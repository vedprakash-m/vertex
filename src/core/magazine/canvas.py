"""Predict SharePoint canvas serialization from an approved payload."""
from __future__ import annotations

import hashlib
import json
import re

_CONTROL_LAST = ("innerHTML", "webPartData")
_PROCESSED = ("htmlStrings", "searchablePlainTexts", "imageSources", "links")
_SITE_HOST = r"^https://([A-Za-z0-9.-]+(?::[0-9]+)?)(?:/|$)"
_SAME_LINK = r"^https://([A-Za-z0-9.-]+(?::[0-9]+)?)/([A-Za-z0-9._~:?@!$&()*+,;=%-][A-Za-z0-9._~:/?@!$&()*+,;=%#-]*)$"
_UNSAFE_LINK = r"%2e|&(?:#(?:x[0-9a-f]+|[0-9]+)|[a-z][a-z0-9]+);|(?:^|/)\.\.?(?:/|$)"
_TEAMS_LINK = r"^https://teams\.microsoft\.com/l/chat/0/0\?users=[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+(?:,[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+)*$"
_HTML_TAG = r"""(<(?:[^>"']|"[^"]*"|'[^']*')*>)"""
_HREF = r"""([\x09\x0a\x0c\x0d\x20]href[\x09\x0a\x0c\x0d\x20]*=[\x09\x0a\x0c\x0d\x20]*)(["'])([A-Za-z0-9:/?#\[\]@!$&()*+,;=%._~-]+)\2(?=[\x09\x0a\x0c\x0d\x20]|/?>|$)"""


def predicted_canvas_hash(value: object, site: str) -> str:
    """Hash the provider serialization predicted from approved canvas text."""
    return hashlib.sha256(normalize_saved_canvas(value, site).encode("utf-8")).hexdigest()


def normalize_saved_canvas(value: object, site: str = "") -> str:
    """Apply only SharePoint's five save rewrites and its existing key ordering."""
    if not isinstance(value, str):
        value = json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        ) if value is not None else ""
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return value
    if (
        not isinstance(parsed, list)
        or not all(isinstance(row, dict) for row in parsed)
        or _has_float(parsed)
    ):
        return value
    if not site:
        for row in parsed:
            data = row.get("webPartData")
            if isinstance(data, dict):
                processed = data.get("serverProcessedContent")
                if isinstance(processed, dict):
                    images = processed.get("imageSources")
                    if isinstance(images, dict):
                        image = images.get("imageSource")
                        if isinstance(image, str) and re.match(_SITE_HOST, image):
                            site = image
                            break
    for index, row in enumerate(parsed):
        if isinstance(row.get("innerHTML"), str):
            row["innerHTML"] = _html(row["innerHTML"], site)
        data = row.get("webPartData")
        if isinstance(data, dict):
            processed = data.get("serverProcessedContent")
            if isinstance(processed, dict):
                _processed(processed, site)
                data["serverProcessedContent"] = _order(processed, _PROCESSED, slots=True)
        parsed[index] = _order(row, _CONTROL_LAST)
    normalized = _js_keys(parsed)
    return json.dumps(normalized, ensure_ascii=False, separators=(",", ":"))


def _html(value: str, site: str) -> str:
    def link(match: re.Match[str]) -> str:
        attribute, quote, url = match.groups()
        if not url:
            return match.group()
        rewritten = _teams_users(_server_relative(url, site))
        return match.group() if rewritten == url else f"{attribute}{quote}{rewritten}{quote}"
    return "".join(
        re.sub(_HREF, link, re.sub(
            r"(<strong\b[^>]*?)[\x09\x0a\x0c\x0d\x20]+style=(['\"])[\x09\x0a\x0c\x0d\x20]*(?:\2|(?=>))", r"\1", part,
            flags=re.IGNORECASE,
        ), flags=re.IGNORECASE) if part.startswith("<") else part.replace("&#39;", "'")
        for part in re.split(_HTML_TAG, value)
    )


def _processed(processed: dict[str, object], site: str) -> None:
    html = processed.get("htmlStrings")
    if isinstance(html, dict):
        for key, value in html.items():
            if isinstance(value, str):
                html[key] = _html(value, site)
    for key in ("imageSources", "links"):
        values = processed.get(key)
        if isinstance(values, dict):
            for name, value in values.items():
                if isinstance(value, str):
                    values[name] = _server_relative(value, site)
    metadata = processed.get("customMetadata")
    if isinstance(metadata, dict):
        source = metadata.get("imageSource")
        if isinstance(source, dict):
            metadata["imageSource"] = {
                key.lower() if key in {"siteId", "webId", "listId", "uniqueId"} else key: value
                for key, value in source.items()
            }


def _order(
    value: dict[str, object], preferred: tuple[str, ...], *, slots: bool = False,
) -> dict[str, object]:
    ordered = [key for key in preferred if key in value]
    if not slots:
        return {key: value[key] for key in [*filter(lambda key: key not in preferred, value), *ordered]}
    iterator = iter(ordered)
    return {key: value[key] for key in (
        next(iterator) if key in preferred else key for key in value
    )}


def _server_relative(value: str, site: str) -> str:
    host = re.match(_SITE_HOST, site)
    link = re.fullmatch(_SAME_LINK, value)
    if not host or not link or host.group(1) != link.group(1) or re.search(_UNSAFE_LINK, value, re.IGNORECASE):
        return value
    return "/" + link.group(2)


def _teams_users(value: str) -> str:
    return value.replace("@", "%40") if re.fullmatch(_TEAMS_LINK, value) else value


def _js_keys(value: object) -> object:
    if isinstance(value, list):
        return [_js_keys(item) for item in value]
    if not isinstance(value, dict):
        return value
    def index(key: str) -> int | None:
        if len(key) > 10 or not key.isascii() or not key.isdecimal() or str(int(key)) != key:
            return None
        number = int(key)
        return number if number < 2**32 - 1 else None
    keys = sorted(value, key=lambda key: (index(key) is None, index(key) or 0))
    return {key: _js_keys(value[key]) for key in keys}


def _has_float(value: object) -> bool:
    if isinstance(value, float):
        return True
    if isinstance(value, list):
        return any(_has_float(item) for item in value)
    if isinstance(value, dict):
        return any(_has_float(item) for item in value.values())
    return False
