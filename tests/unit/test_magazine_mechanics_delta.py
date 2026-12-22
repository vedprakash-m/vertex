from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.commands.magazine_reads import _expected_canvas_hashes
from src.core.ledger.source_refs import OperatorAssertionRef
from src.core.magazine import canvas
from src.core.magazine.approval import _expected_save_receipt
from src.core.magazine.bundle import _sharepoint_payload
from src.core.magazine.models import PageIdentity
from src.core.magazine.reads import (
    ReadPlan,
    ReadSummary,
    _page_read_record,
    _validate_purpose_fields,
)
from src.core.magazine.receipts import Receipt

ROOT = Path(__file__).resolve().parents[2]
SITE = "https://example.test/sites/demo"
GUIDS = {
    "siteId": "11111111-1111-1111-1111-111111111111",
    "webId": "22222222-2222-2222-2222-222222222222",
    "listId": "33333333-3333-3333-3333-333333333333",
    "uniqueId": "44444444-4444-4444-4444-444444444444",
}


def _controls() -> list[dict[str, object]]:
    return [
        {
            "controlType": 3,
            "id": "title",
            "webPartData": {
                "id": "cbe7b0a9-3504-44dd-a3a3-0e5cacd07788",
                "properties": {"title": "Title", **GUIDS},
                "serverProcessedContent": {
                    "imageSources": {"imageSource": SITE + "/SiteAssets/banner.png"},
                    "customMetadata": {"imageSource": GUIDS},
                },
            },
        },
        {
            "controlType": 4,
            "id": "body",
            "innerHTML": '<p><strong style="">It&#39;s</strong> '
            '<a href="https://example.test/sites/demo/Page.aspx">page</a> '
            '<a href="https://teams.test/l/chat/0/0?users=user@invalid">chat</a></p>',
        },
    ]


def _encoded(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _js(source: str, *args: str) -> str:
    result = subprocess.run(
        ["node", "--input-type=module", "-e", source, *args],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_payload_is_exactly_three_fields_and_retains_canvas_settings() -> None:
    controls = _encoded(_controls())
    payload = _sharepoint_payload({
        "title": "Title", "banner": {"url": SITE + "/banner.png", 
            "site_id": GUIDS["siteId"], "web_id": GUIDS["webId"],
            "list_id": GUIDS["listId"], "unique_id": GUIDS["uniqueId"]
        }, "topic": "legacy", "description": "legacy", "canvas": controls, "layout": "legacy",
    })
    assert set(payload) == {"Title", "CanvasContent1", "LayoutWebpartsContent"}
    assert payload["LayoutWebpartsContent"] == "[]"
    assert payload["CanvasContent1"] == controls
    assert _expected_canvas_hashes({"CanvasContent1": []}, {"target": {"site": SITE}}) == (_hash("[]"),)


def test_five_normalizations_match_python_javascript_and_reject_sixth() -> None:
    initial = _controls()
    rewritten = _controls()
    data = rewritten[0]["webPartData"]
    data["serverProcessedContent"]["imageSources"]["imageSource"] = "/sites/demo/SiteAssets/banner.png"
    data["serverProcessedContent"]["customMetadata"]["imageSource"] = {
        key.lower(): value for key, value in GUIDS.items()
    }
    rewritten[1]["innerHTML"] = rewritten[1]["innerHTML"].replace(
        "&#39;", "'"
    ).replace(' style=""', "").replace("https://example.test", "").replace("@", "%40")
    assert canvas.normalize_saved_canvas(_encoded(initial)) == canvas.normalize_saved_canvas(
        _encoded(rewritten)
    )
    assert canvas.predicted_canvas_hash(_encoded(initial), SITE) == (
        canvas.predicted_canvas_hash(_encoded(rewritten), SITE)
    )
    script = r"""
import fs from "node:fs"; import vm from "node:vm"; import crypto from "node:crypto";
const source = fs.readFileSync(process.argv[1], "utf8");
const start = source.indexOf("const predictedCanvasText =");
const end = source.indexOf("\nconst decodeNestedEntities", start);
const context = {URL, process};
vm.runInNewContext(source.slice(start, end) +
  "\nglobalThis.result = predictedCanvasText(process.argv[2], process.argv[3]);",
  context);
process.stdout.write(crypto.createHash("sha256").update(context.result).digest("hex"));
"""
    assert _js(script, str(ROOT / "src/core/magazine/templates/save.js"), _encoded(initial), SITE) == (
        canvas.predicted_canvas_hash(_encoded(rewritten), SITE)
    )
    rewritten[1]["innerHTML"] = rewritten[1]["innerHTML"].replace("page</a>", "changed</a>")
    assert canvas.normalize_saved_canvas(_encoded(initial)) != canvas.normalize_saved_canvas(
        _encoded(rewritten)
    )


@pytest.mark.parametrize("purpose", ["check", "publish"])
def test_article_layout_is_a_separate_read_gate(purpose: str) -> None:
    now = datetime.now(UTC)
    plan = ReadPlan("read", purpose, 1, now, now, "agent", (), "acme", "wins", 1, {}, ())
    hashes = {key: "0" * 64 for key in ("title", "topic", "banner", "description", "canvas", "layout")}
    summary = ReadSummary("read", purpose, 1, now, "agent", (), {
        "page": {}, "hashes": hashes, "signed_in": {}, "checked_out": False,
        "version": "8.0", "page_layout_type": "Home",
    }, "")
    reference = ({"kind": "draft", "outcome": "match", "field_hashes": hashes},)
    record = _page_read_record(plan, summary, {}, reference)
    assert record["result"] == "mismatch"
    assert record["reasons"] == ["page layout type is not Article"]
    assert record["page_layout_type"] == "Home"
    assert "page_layout_type" not in record["field_hashes"]
    assert _page_read_record(plan, replace(summary, fields={
        **summary.fields, "page_layout_type": "Article",
    }), {}, reference)["result"] == "match"


def test_normalization_bounds_and_invalid_layout_type() -> None:
    rows = [{"webPartData": {"serverProcessedContent": {
        "htmlStrings": {"empty": '<a href="">empty</a>', "bad": '<a href="https://[invalid">bad</a>'},
    }}}]
    normalized = canvas.normalize_saved_canvas(_encoded(rows), SITE)
    html = json.loads(normalized)[0]["webPartData"]["serverProcessedContent"]["htmlStrings"]
    assert 'href=""' in html["empty"] and 'href="https://[invalid"' in html["bad"]
    assert _js(r"""
import fs from "node:fs"; import vm from "node:vm"; import crypto from "node:crypto";
const source=fs.readFileSync(process.argv[1],"utf8");
const start=source.indexOf("const predictedCanvasText ="), end=source.indexOf("\nconst decodeNestedEntities",start);
const context={URL,input:process.argv[2],site:process.argv[3]}; vm.runInNewContext(source.slice(start,end)+"\nglobalThis.result=predictedCanvasText(input,site);",context);
process.stdout.write(crypto.createHash("sha256").update(context.result).digest("hex"));
""", str(ROOT / "src/core/magazine/templates/save.js"), _encoded(rows), SITE) == _hash(normalized)
    now = datetime.now(UTC)
    hashes = {key: "0" * 64 for key in ("title", "topic", "banner", "description", "canvas", "layout")}
    summary = ReadSummary("read", "check", 1, now, "agent", (), {
        "page": {"item_id": "1"}, "version": "1.0", "versions": [], "latest_published_version": None,
        "published_at": None, "promoted_state": 0, "moderation": None, "checked_out": False,
        "checkout_user_id": None, "signed_in": {"id": "1", "login": "a", "email": ""},
        "hashes": hashes, "page_layout_type": 1,
    }, "")
    with pytest.raises(ValueError, match="page_layout_type"):
        _validate_purpose_fields(summary)


@pytest.mark.parametrize(("url", "expected"), [
    ("https://example.test//other/x", "https://example.test//other/x"),
    ("https://example.test/path?a=x&#38;b=y", "/path?a=x&#38;b=y"),
    ("https://teams.microsoft.com/l/chat/0/0?users=a@invalid&other=b@invalid",
     "https://teams.microsoft.com/l/chat/0/0?users=a%40invalid&other=b@invalid"),
    ("https://teams.microsoft.com/l/chat/0/0?other=b@invalid&amp;users=a@invalid",
     "https://teams.microsoft.com/l/chat/0/0?other=b@invalid&amp;users=a%40invalid"),
    ("https://teams.microsoft.com/l/chat/a@invalid?users=b@invalid",
     "https://teams.microsoft.com/l/chat/a@invalid?users=b%40invalid"),
    ("https://teams.microsoft.com/other?users=a@invalid",
     "https://teams.microsoft.com/other?users=a@invalid"),
])
def test_url_rewrites_are_safe_and_identical_in_both_runtimes(url: str, expected: str) -> None:
    rows = [{"innerHTML": f'<a href="{url}">link</a>'}]
    encoded = _encoded(rows)
    normalized = canvas.normalize_saved_canvas(encoded, SITE)
    assert json.loads(normalized)[0]["innerHTML"] == f'<a href="{expected}">link</a>'
    script = r"""
import fs from "node:fs"; import vm from "node:vm"; import crypto from "node:crypto";
const source=fs.readFileSync(process.argv[1],"utf8");
const start=source.indexOf("const predictedCanvasText ="), end=source.indexOf("\nconst decodeNestedEntities",start);
const context={URL,input:process.argv[2],site:process.argv[3]}; vm.runInNewContext(source.slice(start,end)+"\nglobalThis.result=predictedCanvasText(input,site);",context);
process.stdout.write(crypto.createHash("sha256").update(context.result).digest("hex"));
"""
    assert _js(script, str(ROOT / "src/core/magazine/templates/save.js"), encoded, SITE) == _hash(normalized)


def test_committed_failed_draft_refuses_stale_pin_retry() -> None:
    now = datetime.now(UTC)
    page = PageIdentity(SITE, GUIDS["listId"], "1", "Issue-1.aspx")
    recorded = OperatorAssertionRef("operator", now)
    pin = Receipt("pin", "pin", now, page, "1.0", "match", None, None, None, None, None, recorded,
                  pin_epoch=1, layout_fingerprint="e" * 64)
    failed = replace(pin, mode="draft", observation_id="draft", intent_id="intent",
                     result="failed", layout_fingerprint="0" * 64, draft_committed=True)
    with pytest.raises(ValueError, match="stop and re-pin"):
        _expected_save_receipt((pin, failed))
    assert _expected_save_receipt((pin, replace(failed, draft_committed=False))) == pin


@pytest.mark.parametrize(("layout", "identity", "expected", "scenario"), [
    ("Home", True, "saved", ""), ("Article", True, "saved", ""), ("Home", False, "failed", ""),
    ("Home", True, "failed", "drift"), ("Home", True, "failed", "locked"),
    ("Home", True, "failed", "field-error"), ("Home", True, "failed", "http-error"),
])
def test_save_mock_sets_article_only_when_needed_and_checks_banner_before_checkout(
    layout: str, identity: bool, expected: str, scenario: str,
) -> None:
    controls = _controls()
    controls.append({"controlType": 0, "pageSettingsSlice": {
        "isDefaultDescription": True, "isDefaultThumbnail": True, "isEmailReady": False,
    }})
    script = r"""
import fs from "node:fs"; import vm from "node:vm"; import crypto from "node:crypto";
import {pathToFileURL} from "node:url";
const root = process.argv[1], layout = process.argv[2], valid = process.argv[3] === "True";
const scenario = process.argv[5];
const {SharePointMock} = await import(pathToFileURL(root + "/tests/scripts/sharepoint_mock.mjs").href);
const mock = new SharePointMock(null);
const source = fs.readFileSync(root + "/src/core/magazine/templates/save.js", "utf8");
const pin = {site:"https://example.test/sites/demo",list_id:"00000000-0000-0000-0000-000000000001",item_id:"7",file_name:"Issue-7.aspx"};
const controls = JSON.parse(process.argv[4]);
mock.capture.page.site = pin.site; mock.capture.page.itemId = pin.item_id;
mock.capture.page.fileName = pin.file_name; mock.capture.page.listId = pin.list_id;
mock.pageState.version = "1.0"; mock.pageState.layoutType = layout;
mock.pageState.fields = {Title:"Title",LayoutWebpartsContent:"old layout",CanvasContent1:JSON.stringify(controls)};
mock.bannerIdentity = {...controls[0].webPartData.properties};
mock.scenario = scenario;
if (!valid) mock.bannerIdentity.uniqueId = "55555555-5555-5555-5555-555555555555";
const payload = {Title:"Title",CanvasContent1:JSON.stringify(controls),LayoutWebpartsContent:"[]"};
const digest = value => crypto.createHash("sha256").update(value).digest("hex");
const intent = {intent_id:"intent-1",operation:"save",login:"synthetic-operator",pin_epoch:1,
  expected_version:"1.0",expires_at:"2099-12-12T00:00:00Z",layout_fingerprint:digest("old layout"),
  payload_fingerprint:digest(JSON.stringify(Object.fromEntries(Object.entries(payload).sort()))),render_digest:"a".repeat(64)};
const bindings = {__VERTEX_PIN__:pin,__VERTEX_EXPECTED_VERSION__:"1.0",
  __VERTEX_RENDER_DIGEST__:"a".repeat(64),__VERTEX_PAYLOAD__:payload,__VERTEX_INTENT__:intent};
let rendered = source;
for (const [key,value] of Object.entries(bindings)) rendered = rendered.replace(key, JSON.stringify(value));
const downloads = [];
const document = {createElement:()=>({click(){downloads.push(JSON.parse(decodeURIComponent(this.href.split(",")[1])));},remove(){}})};
const window = {location:{origin:"https://example.test",pathname:"/sites/demo/SitePages/Issue-7.aspx"}};
const sandbox = {window,document,fetch:mock.fetch.bind(mock),console:{log(){},warn(){},error(){}},
  TextEncoder,crypto,URL};
process.on("unhandledRejection", () => {});
vm.runInNewContext(rendered,sandbox);
setTimeout(()=>process.stdout.write(JSON.stringify({downloads,requests:mock.requests,writes:mock.writes})),400);
"""
    result = json.loads(_js(script, str(ROOT), layout, str(identity), _encoded(controls), scenario))
    assert result["downloads"][0]["outcome"] == expected, result
    writes = [row for row in result["writes"] if "checkout" in row["url"]]
    assert bool(writes) is identity
    if identity:
        saves = [row for row in result["writes"] if "savepageasdraft" in row["url"]]
        assert len(saves) == 1
        assert set(saves[0]["body"]) == {"Title", "CanvasContent1", "LayoutWebpartsContent"}
        assert saves[0]["body"]["LayoutWebpartsContent"] == "[]"
        updates = [row for row in result["writes"] if "validateUpdateListItem" in row["url"]]
        assert len(updates) == (1 if layout != "Article" and scenario not in {"drift", "locked"} else 0)
        if scenario in {"drift", "locked", "field-error", "http-error"}:
            observation = result["downloads"][0]
            assert observation["draft_committed"] is (scenario in {"field-error", "http-error"})
            assert observation["step"] == ("article" if scenario in {"field-error", "http-error"} else "save")
            assert observation["version"] == "1.2"
            assert observation["field_hashes"]["layout"] == _hash("[]")
            assert observation["checked_out"] is False
            assert "re-pin" in observation["error_message"]
        else:
            assert result["downloads"][0]["page_layout_type"] == "Article"
            assert result["downloads"][0]["field_hashes"]["layout"] == _hash("[]")
    else:
        assert result["downloads"][0]["step"] == "banner-identity"
