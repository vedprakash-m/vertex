"""Predict SharePoint canvas serialization from an approved payload."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from urllib.parse import SplitResult, urlsplit

_TITLE_ID = "cbe7b0a9-3504-44dd-a3a3-0e5cacd07788"
_CONTROL_LAST = ("innerHTML", "webPartData")
_PROCESSED = ("htmlStrings", "searchablePlainTexts", "imageSources", "links")
_DESCRIPTION_SETTINGS = {
    "controlType": 0,
    "htmlAttributes": ["modifiedDescription"],
    "pageSettingsSlice": {"isDefaultDescription": False},
}


def with_description_settings(value: object) -> str:
    """Append the exact custom-description settings control once."""
    if isinstance(value, str):
        try:
            rows = json.loads(value)
        except json.JSONDecodeError as error:
            raise ValueError("approved canvas is not valid JSON") from error
    else:
        rows = value
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("approved canvas must contain control objects")
    marked = [
        index for index, row in enumerate(rows)
        if (isinstance(row.get("htmlAttributes"), list)
            and "modifiedDescription" in row["htmlAttributes"])
        or (row.get("controlType") == 0 and isinstance(row.get("pageSettingsSlice"), dict)
            and "isDefaultDescription" in row["pageSettingsSlice"])
    ]
    if marked:
        if len(marked) != 1 or marked[0] != len(rows) - 1 or (
            rows[-1].get("controlType") != 0
            or rows[-1] != _DESCRIPTION_SETTINGS
        ):
            raise ValueError("invalid description settings control")
        return value if isinstance(value, str) else json.dumps(
            rows, ensure_ascii=False, separators=(",", ":"),
        )
    encoded = json.dumps(_DESCRIPTION_SETTINGS, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, str):
        closing = value.rfind("]")
        return value[:closing] + ("," if rows else "") + encoded + value[closing:]
    return json.dumps([*rows, _DESCRIPTION_SETTINGS], ensure_ascii=False, separators=(",", ":"))


def predicted_canvas_hash(value: object, site: str) -> str:
    """Hash the provider serialization predicted from approved canvas text."""
    if not isinstance(value, str):
        value = json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        ) if value is not None else ""
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()
    if (
        not isinstance(parsed, list)
        or not all(isinstance(row, dict) for row in parsed)
        or _has_float(parsed)
    ):
        return hashlib.sha256(value.encode("utf-8")).hexdigest()
    for index, row in enumerate(parsed):
        data = row.get("webPartData")
        if isinstance(data, dict):
            processed = data.get("serverProcessedContent")
            if isinstance(processed, dict):
                if _title(row, data):
                    images = processed.get("imageSources")
                    if isinstance(images, dict) and isinstance(images.get("imageSource"), str):
                        images["imageSource"] = _server_relative(images["imageSource"], site)
                data["serverProcessedContent"] = _order(processed, _PROCESSED, slots=True)
        parsed[index] = _order(row, _CONTROL_LAST)
    normalized = _js_keys(parsed)
    return hashlib.sha256(
        json.dumps(normalized, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _title(row: Mapping[str, object], data: Mapping[str, object]) -> bool:
    identifier = data.get("id") if data.get("id") is not None else row.get("webPartId")
    return row.get("controlType") == 3 and isinstance(identifier, str) and (
        identifier.lower() == _TITLE_ID
    )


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
    try:
        target, origin = urlsplit(value), urlsplit(site)
        if (
            not target.scheme or not target.netloc or not origin.scheme or not origin.netloc
            or target.username is not None or target.password is not None
            or origin.username is not None or origin.password is not None
            or "\\" in value or any(part in {".", ".."} for part in target.path.split("/"))
        ):
            return value
        def key(parts: SplitResult) -> tuple[str, str | None, int | None]:
            return (
                parts.scheme.lower(), parts.hostname,
                parts.port if parts.port is not None else (
                    443 if parts.scheme.lower() == "https" else 80
                    if parts.scheme.lower() == "http" else None
                ),
            )
        if key(target) != key(origin):
            return value
        return (target.path or "/") + (f"?{target.query}" if target.query else "") + (
            f"#{target.fragment}" if target.fragment else ""
        )
    except ValueError:
        return value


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
