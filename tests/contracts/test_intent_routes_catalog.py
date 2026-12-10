from __future__ import annotations

from scripts.generate_intent_routes import OUTPUT_PATH, build_intent_route_catalog, render_intent_route_catalog


def test_intent_routes_catalog_is_current() -> None:
    expected = render_intent_route_catalog(build_intent_route_catalog())
    actual = OUTPUT_PATH.read_text(encoding="utf-8")
    assert actual == expected


def test_intent_routes_exclude_nested_magazine_groups() -> None:
    catalog = build_intent_route_catalog()
    magazine = catalog["commands"]["magazine"]

    assert "item" not in magazine["subcommands"]
    assert "feedback" not in magazine["subcommands"]
