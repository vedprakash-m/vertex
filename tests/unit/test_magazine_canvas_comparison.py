from __future__ import annotations

import hashlib
import json
import subprocess
from copy import deepcopy
from pathlib import Path

import pytest

from src.commands import magazine_reads
from src.core.magazine import canvas

SITE = "https://example.test/sites/demo"
BANNER = SITE + "/SiteAssets/banner.png"
TEMPLATE = (
    Path(__file__).resolve().parents[2] / "src" / "core" / "magazine" / "templates"
)


def _controls() -> list[dict[str, object]]:
    return [
        {
            "controlType": 3,
            "id": "title",
            "position": {"zoneIndex": 1, "controlIndex": 1},
            "webPartData": {
                "id": "cbe7b0a9-3504-44dd-a3a3-0e5cacd07788",
                "properties": {"title": "Title", "imageSource": BANNER},
                "serverProcessedContent": {
                    "htmlStrings": {},
                    "imageSources": {"imageSource": BANNER},
                    "links": {},
                    "searchablePlainTexts": {},
                },
            },
        },
        {
            "controlType": 4,
            "id": "body",
            "innerHTML": "<p>Text &amp; café</p>",
            "position": {"zoneIndex": 2, "controlIndex": 1},
        },
    ]


def _provider(controls: list[dict[str, object]]) -> list[dict[str, object]]:
    result = deepcopy(controls)
    title = result[0]
    title["webPartData"] = title.pop("webPartData")
    data = title["webPartData"]
    processed = data["serverProcessedContent"]
    data["serverProcessedContent"] = {
        "htmlStrings": processed["htmlStrings"],
        "searchablePlainTexts": processed["searchablePlainTexts"],
        "imageSources": {"imageSource": "/sites/demo/SiteAssets/banner.png"},
        "links": processed["links"],
    }
    body = result[1]
    body["innerHTML"] = body.pop("innerHTML")
    return result


def _encode(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _js(value: str) -> dict[str, str]:
    script = r"""
const fs = require("fs");
const vm = require("vm");
const root = process.argv[1], input = process.argv[2], site = process.argv[3];
const saveSource = fs.readFileSync(root + "/save.js", "utf8");
const start = saveSource.indexOf("const predictedCanvasText =");
const end = saveSource.indexOf("\nconst decodeNestedEntities", start);
const save = {input, site, URL};
vm.runInNewContext(saveSource.slice(start, end) +
  "\nglobalThis.result = predictedCanvasText(input, site);",
  save);
const crypto = require("crypto");
const hash = value => crypto.createHash("sha256").update(value).digest("hex");
process.stdout.write(JSON.stringify({save: hash(save.result)}));
"""
    result = subprocess.run(
        ["node", "-e", script, str(TEMPLATE), value, SITE],
        check=False, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_safe_canvas_comparison_preserves_raw_hashes_and_js_parity() -> None:
    approved = _controls()
    live = _provider(approved)
    assert _encode(approved) != _encode(live)
    assert canvas.predicted_canvas_hash(_encode(approved), SITE) == (
        hashlib.sha256(_encode(live).encode()).hexdigest()
    )
    for value in (_encode(approved), _encode(live), "[]", "<div>raw</div>"):
        expected = canvas.predicted_canvas_hash(value, SITE)
        assert _js(value) == {"save": expected}


@pytest.mark.parametrize(
    "change",
    [
        lambda rows: rows.reverse(),
        lambda rows: rows[1].__setitem__("innerHTML", "<p>Changed</p>"),
        lambda rows: rows[0]["webPartData"]["properties"].__setitem__("title", "Changed"),
        lambda rows: rows[0]["webPartData"]["properties"].__setitem__("imageSource", "/changed"),
        lambda rows: rows[0]["webPartData"]["serverProcessedContent"]["imageSources"].__setitem__(
            "imageSource", "https://elsewhere.test/sites/demo/SiteAssets/banner.png"
        ),
        lambda rows: rows[0]["webPartData"]["serverProcessedContent"]["links"].__setitem__(
            "link", "https://example.test/changed"
        ),
        lambda rows: rows[0]["webPartData"]["serverProcessedContent"].__setitem__("newKey", 1),
        lambda rows: rows[0]["position"].__setitem__("zoneIndex", 3),
        lambda rows: rows[0].__setitem__("id", "other"),
        lambda rows: rows[0]["webPartData"]["serverProcessedContent"]["imageSources"].__setitem__(
            "other", "/sites/demo/SiteAssets/banner.png"
        ),
        lambda rows: rows.append({"controlType": 0, "position": {"zoneIndex": 3}}),
    ],
)
def test_canvas_comparison_rejects_content_and_non_banner_changes(change) -> None:
    approved = _encode(_controls())
    live = _provider(_controls())
    change(live)
    changed = _encode(live)
    expected = canvas.predicted_canvas_hash(changed, SITE)
    assert expected != canvas.predicted_canvas_hash(approved, SITE)
    assert _js(changed) == {"save": expected}


def test_non_title_and_non_same_origin_banner_are_strict() -> None:
    approved = _controls()
    live = _provider(approved)
    live[0]["webPartData"]["id"] = "not-title"
    approved[0]["webPartData"]["id"] = "not-title"
    assert canvas.predicted_canvas_hash(_encode(live), SITE) != (
        canvas.predicted_canvas_hash(_encode(approved), SITE)
    )
    assert canvas.predicted_canvas_hash("not-json", SITE) == hashlib.sha256(b"not-json").hexdigest()


def test_expected_canvas_hash_uses_latest_render_and_target_site(tmp_path: Path) -> None:
    assert magazine_reads._expected_canvas_hashes(None, {"target": {"site": SITE}}) == ()
    assert magazine_reads._expected_canvas_hashes({}, {}) == ()
    assert magazine_reads._expected_canvas_hashes({"CanvasContent1": "[]"}, {}) == ()
    for revision in (1, 2):
        root = tmp_path / "render" / f"rev_{revision}"
        root.mkdir(parents=True)
        root.joinpath("payload.json").write_text(json.dumps({
            "Title": "Title", "BannerImageUrl": BANNER, "CanvasContent1": _encode(_controls()),
            "LayoutWebpartsContent": "",
        }), encoding="utf-8")
    root.joinpath("payload.json").write_text(json.dumps({
        "Title": "Title", "BannerImageUrl": BANNER, "CanvasContent1": _encode(_provider(_controls())),
        "LayoutWebpartsContent": "",
    }), encoding="utf-8")
    payload = magazine_reads._approved_save_payload(tmp_path, None)
    assert magazine_reads._expected_canvas_hashes(payload, {"target": {"site": SITE}}) == (
        hashlib.sha256(canvas.with_description_settings(_encode(_provider(_controls()))).encode()).hexdigest(),
    )


def test_approved_bundle_bindings_and_revision_fingerprints_are_required(tmp_path: Path) -> None:
    script = tmp_path / "render" / "bundle" / "save.js"
    script.parent.mkdir(parents=True)
    intent = {"intent_id": "intent-1", "render_digest": "d" * 64, "payload_fingerprint": "f" * 64}
    for content, message in (
        ("const PAYLOAD = {};\nconst PAYLOAD = {};\n", "duplicate"),
        ("const PAYLOAD = broken;\n", "malformed"),
        ("const PAYLOAD = {};\n", "missing payload or intent"),
    ):
        script.write_text(content, encoding="utf-8")
        with pytest.raises(Exception, match=message):
            magazine_reads._approved_save_payload(tmp_path, intent)
    script.unlink()
    root = tmp_path / "render" / "rev_1"
    root.mkdir()
    root.joinpath("payload.json").write_text(json.dumps({
        "Title": "Title", "BannerImageUrl": BANNER, "CanvasContent1": "[]", "LayoutWebpartsContent": "",
    }), encoding="utf-8")
    root.joinpath("manifest.json").write_text(json.dumps({"render_digest": "d" * 64}), encoding="utf-8")
    with pytest.raises(Exception, match="payload does not match"):
        magazine_reads._approved_save_payload(tmp_path, intent)
    with pytest.raises(Exception, match="digest does not match"):
        magazine_reads._expected_save_fields(tmp_path, {**intent, "render_digest": "e" * 64},
                                             payload={"Title": "Title"})


def test_canvas_comparison_raw_fallbacks_and_url_boundaries() -> None:
    for value in (None, {}, [1], [[], {}], "{}", "[1]", '[{"value":1.5}]'):
        raw = value if isinstance(value, str) else (
            "" if value is None else json.dumps(value, sort_keys=True, separators=(",", ":"))
        )
        assert canvas.predicted_canvas_hash(value, SITE) == hashlib.sha256(raw.encode()).hexdigest()
        assert _js(raw) == {"save": hashlib.sha256(raw.encode()).hexdigest()}
    for url in (
        "/relative", "https://user@example.test/path", "https://example.test:bad/path",
        "https://example.test/a/../path", "https://example.test\\path",
    ):
        assert canvas._server_relative(url, SITE) == url
    assert canvas._server_relative("https://example.test:443/a?x=1#part", SITE) == "/a?x=1#part"
    assert canvas._server_relative("https://example.test", SITE) == "/"
    assert canvas._server_relative("https://example.test/a", "invalid") == "https://example.test/a"
    assert canvas._server_relative("https://example.test/a", "https://user@example.test") == "https://example.test/a"
    assert canvas.predicted_canvas_hash(_encode([
        {"controlType": 3, "webPartId": "cbe7b0a9-3504-44dd-a3a3-0e5cacd07788",
         "webPartData": {"serverProcessedContent": {"imageSources": {}}}},
        {"controlType": 4, "webPartData": []},
        {"controlType": 4, "webPartData": {}},
    ]), SITE)
    numeric = [{"z": {"10": 1, "2": 2, "01": 3, "4294967295": 4}}]
    value = _encode(numeric)
    assert _js(value) == {"save": canvas.predicted_canvas_hash(value, SITE)}


def test_read_hashes_keep_layout_title_and_topic() -> None:
    script = r"""
const fs = require("fs"), vm = require("vm"), root = process.argv[1];
const sandbox = {URL};
vm.runInNewContext(fs.readFileSync(root + "/read_core.js", "utf8"), sandbox);
const response = (key, body) => ({url_key:key,outcome:"ok",body});
const plan = {read_id:"read",pin_epoch:1,runner:"agent",target:{site:"https://example.test"}};
const summary = sandbox.VERTEX_READ_CORE.summarize("check",plan,[
  response("item",{Title:"list title",LayoutWebpartsContent:JSON.stringify([
    {webPartData:{properties:{title:"layout title",topicHeader:"layout topic"}}}
  ])}),
  response("site-page",{Title:"site title",TopicHeader:"site topic"}),
  response("file-state",{CheckOutType:2}),
  response("versions",{value:[]}),
  response("current-user",{Id:1,LoginName:"user"})
],"2026-12-12T20:00:00Z");
process.stdout.write(JSON.stringify(summary.hashes));
"""
    completed = subprocess.run(
        ["node", "-e", script, str(TEMPLATE)],
        check=False, capture_output=True, text=True,
    )
    assert completed.returncode == 0, completed.stderr
    hashes = json.loads(completed.stdout)
    assert hashes["title"] == hashlib.sha256(b"layout title").hexdigest()
    assert hashes["topic"] == hashlib.sha256(b"layout topic").hexdigest()


def test_description_settings_are_exact_and_never_duplicated() -> None:
    raw = '[{"controlType":4,"id":"body"}]'
    configured = canvas.with_description_settings(raw)
    assert configured.startswith(raw[:-1] + ",")
    assert json.loads(configured)[-1] == {
        "controlType": 0, "htmlAttributes": ["modifiedDescription"],
        "pageSettingsSlice": {"isDefaultDescription": False},
    }
    assert canvas.with_description_settings(configured) == configured
    settings = json.loads(configured)[-1]
    for rows in (
        [settings, {"controlType": 4}],
        [settings, settings],
        [{"controlType": 4}, {**settings, "pageSettingsSlice": {"isDefaultDescription": True}}],
        [{"controlType": 4}, {**settings, "htmlAttributes": []}],
    ):
        with pytest.raises(ValueError, match="description settings"):
            canvas.with_description_settings(_encode(rows))
    assert canvas.with_description_settings([]) == _encode([settings])
    assert canvas.predicted_canvas_hash(raw, SITE) != canvas.predicted_canvas_hash(configured, SITE)


def test_approved_canvas_hashes_reject_missing_or_duplicate_settings() -> None:
    raw = _encode(_controls())
    configured = canvas.with_description_settings(raw)
    hashes = magazine_reads._expected_canvas_hashes(
        {"CanvasContent1": raw}, {"target": {"site": SITE}},
    )
    assert hashlib.sha256(configured.encode()).hexdigest() in hashes
    assert hashlib.sha256(raw.encode()).hexdigest() not in hashes
    rows = json.loads(configured)
    rows.append(rows[-1])
    assert hashlib.sha256(_encode(rows).encode()).hexdigest() not in hashes
