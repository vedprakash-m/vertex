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


def test_intent_routes_include_merged_health_and_outbound_commands() -> None:
    commands = build_intent_route_catalog()["commands"]
    assert commands["health"]["subcommands"]["explain"]["value_options"] == ["--edition", "--format", "--issue", "--program"]
    assert commands["health"]["subcommands"]["explain"]["flags"] == ["--surfaces"]
    assert commands["actuate"]["subcommands"]["reconcile-outbound"]["value_options"] == ["--evidence"]


def test_intent_routes_include_saved_sources_explanation() -> None:
    command = build_intent_route_catalog()["commands"]["sources"]["subcommands"]["explain"]
    assert command["value_options"] == ["--format", "--program", "--run"]
