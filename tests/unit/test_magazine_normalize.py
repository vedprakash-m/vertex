from __future__ import annotations

import json
from pathlib import Path
from html import escape

import pytest

from src.core.magazine.normalize import (
    ComparisonResult,
    compare_projection,
    normalize_canvas_html,
    normalize_canvas_json,
    normalize_observation,
    project_expected,
)


SITE = "https://acme.invalid/sites/wins"
PAGE = {
    "site": SITE,
    "list_id": "pages-list",
    "item_id": "12",
    "file_name": "issue.aspx",
}


def _canvas_json() -> dict[str, object]:
    return {
        "title": "Synthetic wins",
        "topic": "Edition 1",
        "description": "Synthetic description",
        "banner": {"url": "/sites/wins/banner.png", "alt": "Synthetic banner"},
        "sections": [
            {
                "columns": 2,
                "zone_emphasis": "soft",
                "web_parts": [
                    {
                        "type": "text",
                        "heading_level": 2,
                        "bold": True,
                        "emphasis": True,
                        "text": "A useful result",
                        "links": [{"href": "/sites/wins/guide", "text": "Read guide"}],
                        "styles": [{"color": "#123456"}],
                    },
                    {
                        "type": "button",
                        "label": "Open guide",
                        "url": "/sites/wins/action",
                    },
                ],
            }
        ],
    }


def _canvas_html() -> str:
    return """
    <main data-title="Synthetic wins" data-topic="Edition 1"
          data-description="Synthetic description"
          data-banner-url="/sites/wins/banner.png"
          data-banner-alt="Synthetic banner">
      <section data-columns="2" data-zone-emphasis="soft">
        <div data-web-part-type="text" data-heading-level="2"
             data-bold="true" data-emphasis="true"
             style="color: #123456">
          <p>A useful result</p>
          <a href="/sites/wins/guide">Read guide</a>
        </div>
        <div data-web-part-type="button">
          <a href="/sites/wins/action">Open guide</a>
        </div>
      </section>
    </main>
    """


def test_json_and_html_normalize_to_same_projection_with_absolute_urls() -> None:
    json_projection = normalize_canvas_json(_canvas_json(), SITE)
    html_projection = normalize_canvas_html(_canvas_html(), SITE)

    assert json_projection == html_projection
    assert json_projection.banner_url == f"{SITE}/banner.png"
    assert json_projection.sections[0].web_parts[0].links == (
        ("Read guide", f"{SITE}/guide"),
    )


def test_html_semantics_do_not_depend_on_projection_data_attributes() -> None:
    html = """
    <main data-title="Synthetic wins" data-topic="Edition 1"
          data-description="Synthetic description"
          data-banner-url="/sites/wins/banner.png"
          data-banner-alt="Synthetic banner">
      <section data-columns="1" data-zone-emphasis="none">
        <div data-web-part-type="text" style="color: #123456">
          <h2><strong>A useful</strong> <em>result</em></h2>
          <a href="/sites/wins/guide">Read guide</a>
        </div>
      </section>
    </main>
    """

    part = normalize_canvas_html(html, SITE).sections[0].web_parts[0]
    assert part.heading_level == 2
    assert part.bold is True
    assert part.emphasis is True
    assert part.text == "A useful result"


def test_pages_api_canvas_json_normalizes_sharepoint_controls() -> None:
    projection = normalize_canvas_json(
        {
            "title": "Synthetic wins",
            "description": "Synthetic description",
            "canvas": [
                {
                    "position": {
                        "zoneIndex": 1,
                        "sectionIndex": 1,
                        "controlIndex": 1,
                        "sectionFactor": 12,
                    },
                    "webPartData": {
                        "title": "Text",
                        "properties": {
                            "topic": "Edition 1",
                            "bannerImageUrl": "/sites/wins/banner.png",
                            "bannerAltText": "Synthetic banner",
                            "zoneEmphasis": "none",
                            "innerHTML": (
                                '<h2><strong>A useful</strong> result</h2>'
                                '<a href="/sites/wins/guide">Read guide</a>'
                            ),
                        },
                    },
                }
            ],
        },
        SITE,
    )

    assert projection.title == "Synthetic wins"
    assert projection.topic == "Edition 1"
    assert projection.banner_url == f"{SITE}/banner.png"
    assert projection.sections[0].web_parts[0].text == "A useful result"
    assert projection.sections[0].web_parts[0].links == (
        ("Read guide", f"{SITE}/guide"),
    )


def test_pages_api_button_and_wrapped_canvas_normalize() -> None:
    direct = _canvas_json()
    projection = normalize_canvas_json(
        {
            "title": direct["title"],
            "description": direct["description"],
            "topic": direct["topic"],
            "banner": direct["banner"],
            "canvas": json.dumps(direct),
        },
        SITE,
    )
    assert projection == normalize_canvas_json(direct, SITE)

    button = normalize_canvas_json(
        {
            "title": "Synthetic wins",
            "description": "Synthetic description",
            "canvas": [
                {
                    "position": {"zoneIndex": 1, "sectionIndex": 1},
                    "webPartData": {
                        "title": "Button",
                        "properties": {
                            "buttonText": "Open guide",
                            "buttonLink": "/sites/wins/action",
                        },
                    },
                }
            ],
        },
        SITE,
    )
    assert button.sections[0].web_parts[0].buttons == (
        ("Open guide", f"{SITE}/action"),
    )


def test_n3_canvas_controls_preserve_text_links_styles_and_buttons() -> None:
    projection = normalize_canvas_json(
        {
            "title": "Synthetic wins",
            "description": "Synthetic description",
            "canvas": [
                {
                    "controlType": 4,
                    "innerHTML": (
                        '<h2><strong>A useful</strong> result</h2>'
                        '<p class="fontSizeSmall" '
                        'style="color: #123456; padding: 4px">'
                        '<a href="/sites/wins/guide">Read guide</a></p>'
                    ),
                    "position": {
                        "zoneIndex": 1,
                        "sectionIndex": 1,
                        "controlIndex": 1,
                        "sectionFactor": 12,
                    },
                },
                {
                    "controlType": 3,
                    "emphasis": {"zoneEmphasis": 2},
                    "position": {
                        "zoneIndex": 1,
                        "sectionIndex": 1,
                        "controlIndex": 2,
                        "sectionFactor": 12,
                    },
                    "webPartData": {
                        "title": "Button",
                        "properties": {"alignment": "Left"},
                        "serverProcessedContent": {
                            "htmlStrings": {},
                            "imageSources": {},
                            "links": {"linkUrl": "/sites/wins/action"},
                            "searchablePlainTexts": {"label": "Open guide"},
                        },
                    },
                },
            ],
        },
        SITE,
    )

    text, button = projection.sections[0].web_parts
    assert text.heading_level == 2
    assert text.bold is True
    assert text.text == "A useful result"
    assert text.links == (("Read guide", f"{SITE}/guide"),)
    assert text.styles == (("color", "#123456"), ("padding", "4px"))
    assert button.buttons == (("Open guide", f"{SITE}/action"),)
    assert projection.sections[0].zone_emphasis == "2"
    assert (
        "p",
        ("fontSizeSmall",),
        (("color", "#123456"), ("padding", "4px")),
    ) in [
        (element.tag, element.classes, element.styles)
        for element in text.elements
    ]


def test_n3_title_web_part_supplies_title_topic_and_banner() -> None:
    payload = {
        "title": "List item title",
        "description": "Synthetic description",
        "canvas": [],
        "title_web_part": {
            "controlType": 3,
            "webPartData": {
                "title": "Title",
                "properties": {
                    "title": "Web part title",
                    "topicHeader": "Edition 1",
                    "imageSource": "/sites/wins/banner.png",
                    "alternativeText": "Synthetic banner",
                },
            },
        },
    }
    projection = normalize_canvas_json(payload, SITE)

    assert projection.title == "Web part title"
    assert projection.topic == "Edition 1"
    assert projection.banner_url == f"{SITE}/banner.png"
    assert projection.banner_alt == "Synthetic banner"

    class Artifacts:
        payload_json = json.dumps(payload).encode()

    assert project_expected(Artifacts(), SITE) == projection


def test_normalizer_records_classes_and_styles_per_element() -> None:
    projection = normalize_canvas_json(
        {
            "title": "Synthetic wins",
            "description": "Synthetic description",
            "canvas": [
                {
                    "controlType": 4,
                    "innerHTML": (
                        '<p class="fontSizeSmall">Caption '
                        '<span class="accent" style="color:#123456">text</span>'
                        "</p>"
                    ),
                    "position": {
                        "zoneIndex": 1,
                        "sectionIndex": 1,
                        "controlIndex": 1,
                        "sectionFactor": 12,
                    },
                }
            ],
        },
        SITE,
    )

    elements = projection.sections[0].web_parts[0].elements
    assert [element.tag for element in elements] == ["p", "span"]
    assert elements[0].classes == ("fontSizeSmall",)
    assert elements[1].classes == ("accent",)
    assert elements[1].styles == (("color", "#123456"),)


@pytest.mark.parametrize(
    "elements",
    [
        {},
        [None],
        [{"classes": []}],
        [{"tag": "p", "classes": "fontSizeSmall"}],
    ],
)
def test_normalizer_rejects_invalid_elements(elements: object) -> None:
    with pytest.raises(ValueError, match="element"):
        normalize_canvas_json(
            {
                **_canvas_json(),
                "sections": [
                    {
                        "columns": 1,
                        "zone_emphasis": "none",
                        "web_parts": [
                            {
                                "type": "text",
                                "text": "Synthetic",
                                "elements": elements,
                            }
                        ],
                    }
                ],
            },
            SITE,
        )


def test_normalizer_canonicalizes_sharepoint_table_wrappers() -> None:
    table_style = (
        "width:100%;border-collapse:collapse;"
        "border-style:none;border-width:0"
    )
    payload = {
        "title": "Synthetic wins",
        "description": "Synthetic description",
        "canvas": [
            {
                "controlType": 4,
                "position": {
                    "zoneIndex": 1,
                    "sectionIndex": 1,
                    "controlIndex": 1,
                    "sectionFactor": 12,
                },
                "innerHTML": (
                    f'<table style="{table_style}"><tr '
                    'style="border-style:none;border-width:0">'
                    '<td style="padding:8px">Card'
                    '<span class="fontSizeSmall">'
                    '<a href="/sites/wins/guide" '
                    'style="color:#123456;text-decoration:none">Guide</a>'
                    "</span>"
                    "</td></tr></table>"
                ),
            }
        ],
    }
    provider = {
        **payload,
        "canvas": [
            {
                **payload["canvas"][0],
                "innerHTML": (
                    '<figure class="canvasRteResponsiveTable table" '
                    'style="width:100%">'
                    '<table class="ck-table-resized customCells '
                    'simpleTableStyleNeutral"><col>'
                    '<td class="lightBackground" style="padding:8px">'
                    'Card<a href="/sites/wins/guide" '
                    'style="color:#123456">'
                    '<span class="fontSizeSmall">Guide</span></a>'
                    "</td></table></figure>"
                ),
            }
        ],
    }

    expected = normalize_canvas_json(payload, SITE)
    observed = normalize_canvas_json(provider, SITE)

    assert expected.sections[0].web_parts[0].elements == (
        observed.sections[0].web_parts[0].elements
    )


def test_layout_title_control_supplies_title_metadata() -> None:
    projection = normalize_canvas_json(
        {
            "title": "List item title",
            "description": "Synthetic description",
            "canvas": [
                {
                    "controlType": 4,
                    "innerHTML": "<p>Synthetic content</p>",
                    "position": {"zoneIndex": 1, "sectionIndex": 1},
                }
            ],
            "layout": json.dumps([
                {
                    "controlType": 3,
                    "webPartData": {
                        "title": "Title",
                        "properties": {
                            "title": "Title web part",
                            "topicHeader": "Edition 1",
                            "imageSource": "/sites/wins/banner.png",
                            "alternativeText": "Synthetic banner",
                        },
                    },
                    "position": {"zoneIndex": 0, "sectionIndex": 0},
                }
            ]),
        },
        SITE,
    )
    assert projection.title == "Title web part"
    assert projection.topic == "Edition 1"
    assert projection.banner_url == f"{SITE}/banner.png"


def test_sharepoint_server_html_preserves_controls_and_layout_metadata() -> None:
    text_data = {
        "controlType": 4,
        "position": {
            "zoneIndex": 1,
            "sectionIndex": 1,
            "controlIndex": 1,
            "sectionFactor": 12,
        },
    }
    button_data = {
        "controlType": 3,
        "emphasis": {"zoneEmphasis": 2},
        "position": {
            "zoneIndex": 1,
            "sectionIndex": 1,
            "controlIndex": 2,
            "sectionFactor": 12,
        },
    }
    title_data = {
        "properties": {
            "title": "Title web part",
            "topicHeader": "Edition 1",
            "alternativeText": "Synthetic banner",
        },
        "serverProcessedContent": {
            "imageSources": {"imageSource": "/sites/wins/banner.png"},
        },
    }
    canvas = (
        '<div data-sp-canvascontrol="true" '
        f'data-sp-controldata="{escape(json.dumps({"controlType": 3, "position": {"zoneIndex": 0, "sectionIndex": 0}}), quote=True)}">'
        f'<div data-sp-webpartdata="{escape(json.dumps(title_data), quote=True)}"></div>'
        "</div>"
        f'<div data-sp-canvascontrol="true" '
        f'data-sp-controldata="{escape(json.dumps(text_data), quote=True)}">'
        '<div data-sp-rte="true"><h2><strong>A useful</strong> result</h2>'
        '<a href="/sites/wins/guide">Read guide</a></div></div>'
        f'<div data-sp-canvascontrol="true" '
        f'data-sp-controldata="{escape(json.dumps(button_data), quote=True)}">'
        '<a data-sp-prop-name="linkUrl" href="/sites/wins/action">'
        '<span data-sp-prop-name="label">Open guide</span></a></div>'
    )
    layout = (
        '<div data-sp-canvascontrol="true" '
        f'data-sp-controldata="{escape(json.dumps(title_data), quote=True)}"></div>'
    )

    projection = normalize_canvas_json(
        {
            "title": "List item title",
            "description": "Synthetic description",
            "canvas": canvas,
            "layout": layout,
        },
        SITE,
    )

    text, button = projection.sections[1].web_parts
    assert text.text == "A useful result"
    assert text.links == (("Read guide", f"{SITE}/guide"),)
    assert button.buttons == (("Open guide", f"{SITE}/action"),)
    assert projection.sections[1].zone_emphasis == "2"
    assert projection.title == "Title web part"
    assert projection.topic == "Edition 1"
    assert projection.banner_url == f"{SITE}/banner.png"


def test_layout_webparts_supply_topic_and_banner_metadata() -> None:
    payload = _canvas_json()
    payload.pop("topic")
    payload.pop("banner")
    payload["layout"] = json.dumps(
        [
            {
                "position": {"zoneIndex": 1, "sectionIndex": 1},
                "webPartData": {
                    "title": "Title",
                    "properties": {
                        "topicHeader": "Edition 1",
                        "bannerImageUrl": "/sites/wins/banner.png",
                        "bannerAltText": "Synthetic banner",
                    },
                },
            }
        ]
    )

    projection = normalize_canvas_json(payload, SITE)
    assert projection.topic == "Edition 1"
    assert projection.banner_url == f"{SITE}/banner.png"
    assert projection.banner_alt == "Synthetic banner"


def test_empty_layout_keeps_canvas_metadata() -> None:
    payload = _canvas_json()
    payload["layout"] = "  "
    assert normalize_canvas_json(payload, SITE) == normalize_canvas_json(
        _canvas_json(), SITE,
    )


def test_layout_metadata_fills_empty_values_from_controls_canvas() -> None:
    canvas_control = {
        "position": {"zoneIndex": 1, "sectionIndex": 1},
        "webPartData": {
            "title": "Text",
            "properties": {"innerHTML": "<p>Synthetic content</p>"},
        },
    }
    layout_control = {
        "position": {"zoneIndex": 1, "sectionIndex": 1},
        "webPartData": {
            "title": "Title",
            "properties": {
                "topicHeader": "Edition 1",
                "bannerImageUrl": "/sites/wins/banner.png",
                "bannerAltText": "Synthetic banner",
            },
        },
    }
    projection = normalize_canvas_json(
        {
            "title": "Synthetic wins",
            "description": "Synthetic description",
            "canvas": [canvas_control],
            "layout": json.dumps([layout_control]),
        },
        SITE,
    )

    assert projection.topic == "Edition 1"
    assert projection.banner_url == f"{SITE}/banner.png"
    assert projection.banner_alt == "Synthetic banner"


def test_positionless_page_settings_do_not_change_projection() -> None:
    payload = {"title": "Synthetic", "canvas": [{"controlType": 4, "position": {"zoneIndex": 1},
                           "innerHTML": "<p>Synthetic content</p>"}]}
    baseline = normalize_canvas_json(payload, SITE)
    settings = {"controlType": 0, "pageSettingsSlice": {
        "isDefaultDescription": True, "isDefaultThumbnail": True, "isEmailReady": False,
    }}
    payload["canvas"] = [*payload["canvas"], settings]
    assert normalize_canvas_json(payload, SITE) == baseline
    with pytest.raises(ValueError, match="position"):
        normalize_canvas_json({**payload, "canvas": [{"controlType": 4}]}, SITE)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("title",), "Different title"),
        (("topic",), "Different topic"),
        (("description",), "Different description"),
        (("banner", "url"), "/different.png"),
        (("banner", "alt"), "Different alt"),
    ],
)
def test_comparison_reports_metadata_changes(path: tuple[str, ...], value: object) -> None:
    payload = _canvas_json()
    target: dict[str, object] = payload
    for part in path[:-1]:
        target = target[part]  # type: ignore[index,assignment]
    target[path[-1]] = value

    expected = normalize_canvas_json(_canvas_json(), SITE)
    observed = normalize_canvas_json(payload, SITE)

    result = compare_projection(expected, observed)
    assert isinstance(result, ComparisonResult)
    assert not result.matches
    assert path[-1] in result.differences[0]


def test_normalizer_rejects_unknown_canvas_forms() -> None:
    with pytest.raises(ValueError, match="Unsupported canvas"):
        normalize_canvas_json({"unexpected": True}, SITE)
    with pytest.raises(ValueError, match="Unsupported canvas"):
        normalize_canvas_html("<div>unmarked</div>", SITE)


def test_normalize_observation_validates_provider_identity_and_dates() -> None:
    observation = normalize_observation(
        {
            "schema_version": "1.0",
            "observation_id": "obs-1",
            "observed_at": "2027-01-19T18:30:00Z",
            "page": {
                "site": SITE,
                "list_id": "pages-list",
                "item_id": "12",
                "file_name": "issue.aspx",
            },
            "page_version": "2.0",
            "has_newer_draft": False,
            "publication": {
                "published_version": "2.0",
                "published_at": "2027-01-19T18:00:00Z",
                "approved": True,
            },
            "checkout": None,
            "payload": _canvas_json(),
            "analytics": {},
        }
    )

    assert observation.observation_id == "obs-1"
    assert observation.page.item_id == "12"
    assert observation.canvas.banner_alt == "Synthetic banner"


def test_project_expected_reads_payload_json_or_expected_json() -> None:
    class Artifacts:
        payload_json = (
            '{"title":"Synthetic wins","topic":"Edition 1","description":"Synthetic description",'
            '"banner":{"url":"https://acme.invalid/banner.png","alt":"Synthetic banner"},'
            '"sections":[{"columns":1,"zone_emphasis":"none","web_parts":[]}]}'
        ).encode()

    projection = project_expected(Artifacts(), SITE)
    assert projection.title == "Synthetic wins"


def test_read_template_is_read_only_and_has_the_v3_summary_shape(
    tmp_path: Path,
) -> None:
    del tmp_path
    template = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "core"
        / "magazine"
        / "templates"
        / "read_core.js"
    ).read_text(encoding="utf-8")

    for field in (
        "schema_version",
        "read_id",
        "purpose",
        "pin_epoch",
        "observed_at",
        "runner",
        "calls",
        "page",
        "signed_in",
        "hashes",
        "summary_digest",
    ):
        assert field in template
    assert "LayoutWebpartsContent" in template
    assert "fetch(" not in template
    assert "method: 'POST'" not in template
    assert 'method: "POST"' not in template


@pytest.mark.parametrize(
    "payload",
    [
        {"unexpected": True},
        {**_canvas_json(), "sections": {}},
        {**_canvas_json(), "banner": None},
        {
            **_canvas_json(),
            "sections": [{"columns": "many", "web_parts": []}],
        },
        {
            **_canvas_json(),
            "sections": [{"columns": 1, "web_parts": [{}]}],
        },
        {
            **_canvas_json(),
            "sections": [
                {
                    "columns": 1,
                    "web_parts": [
                        {"type": "text", "text": "x", "links": ["bad"]}
                    ],
                }
            ],
        },
        {
            **_canvas_json(),
            "sections": [
                {
                    "columns": 1,
                    "web_parts": [
                        {"type": "text", "text": 1, "links": []}
                    ],
                }
            ],
        },
    ],
)
def test_json_normalization_rejects_invalid_projection_shapes(
    payload: dict[str, object],
) -> None:
    with pytest.raises(ValueError):
        normalize_canvas_json(payload, SITE)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", "2.0"),
        ("observation_id", ""),
        ("observed_at", "not-a-date"),
        ("observed_at", "2027-01-19T18:00:00"),
        ("page", []),
        ("page_version", 2),
        ("has_newer_draft", 1),
        ("publication", []),
        ("analytics", []),
        ("payload", 42),
    ],
)
def test_observation_rejects_invalid_fields(field: str, value: object) -> None:
    observation = {
        "schema_version": "1.0",
        "observation_id": "obs-1",
        "observed_at": "2027-01-19T18:00:00Z",
        "page": PAGE,
        "page_version": "2.0",
        "has_newer_draft": False,
        "publication": {},
        "checkout": None,
        "payload": _canvas_json(),
        "analytics": {},
    }
    observation[field] = value
    with pytest.raises(ValueError):
        normalize_observation(observation)


def test_observation_requires_all_frozen_fields() -> None:
    with pytest.raises(ValueError, match="missing fields"):
        normalize_observation({})


@pytest.mark.parametrize(
    "payload",
    [
        "null",
        '{"not":"canvas"}',
        b"null",
        None,
    ],
)
def test_expected_projection_rejects_invalid_artifacts(payload: object) -> None:
    class Artifacts:
        site = SITE
        payload_json = payload

    with pytest.raises(ValueError):
        project_expected(Artifacts())


def test_expected_projection_accepts_object_and_expected_json() -> None:
    class ObjectArtifacts:
        site = SITE
        payload_json = _canvas_json()

    class BytesArtifacts:
        site = SITE
        expected_json = json.dumps(_canvas_json()).encode()

    assert project_expected(ObjectArtifacts()).title == "Synthetic wins"
    assert project_expected(BytesArtifacts()).title == "Synthetic wins"


def test_comparison_reports_order_and_count_changes() -> None:
    payload = _canvas_json()
    sections = payload["sections"]
    assert isinstance(sections, list)
    changed = dict(payload)
    changed["sections"] = list(sections) + [dict(sections[0])]

    result = compare_projection(
        normalize_canvas_json(payload, SITE),
        normalize_canvas_json(changed, SITE),
    )
    assert not result.matches
    assert "length" in result.differences[0]


def test_comparison_reports_nested_web_part_order_changes() -> None:
    payload = _canvas_json()
    original_sections = payload["sections"]
    assert isinstance(original_sections, list)
    original_section = original_sections[0]
    assert isinstance(original_section, dict)
    original_parts = original_section["web_parts"]
    assert isinstance(original_parts, list)
    changed_parts = list(original_parts)
    changed_parts[0] = dict(changed_parts[0], text="Changed")
    changed = {
        **payload,
        "sections": [
            {
                **original_section,
                "web_parts": changed_parts,
            }
        ],
    }
    result = compare_projection(
        normalize_canvas_json(payload, SITE),
        normalize_canvas_json(changed, SITE),
    )
    assert not result
    assert "text" in result.differences[0]


def test_html_rejects_missing_button_target() -> None:
    html = """
    <main data-title="Synthetic wins">
      <section data-columns="1">
        <div data-web-part-type="button"><span>No link</span></div>
      </section>
    </main>
    """
    with pytest.raises(ValueError, match="anchor"):
        normalize_canvas_html(html, SITE)


def test_invalid_nested_projection_values_are_rejected() -> None:
    invalid_cases = [
        {**_canvas_json(), "sections": [None]},
        {
            **_canvas_json(),
            "sections": [{
                "columns": 1,
                "web_parts": [{
                    "type": "text",
                    "heading_level": "bad",
                    "text": "x",
                }],
            }],
        },
        {
            **_canvas_json(),
            "sections": [{
                "columns": 1,
                "web_parts": [None],
            }],
        },
        {
            **_canvas_json(),
            "sections": [{
                "columns": 1,
                "web_parts": [{
                    "type": "text",
                    "text": "x",
                    "links": [{"text": 1, "href": "/x"}],
                }],
            }],
        },
    ]
    for payload in invalid_cases:
        with pytest.raises(ValueError):
            normalize_canvas_json(payload, SITE)


def test_expected_projection_requires_site() -> None:
    class Artifacts:
        payload_json = _canvas_json()

    assert project_expected(Artifacts()).title == "Synthetic wins"
