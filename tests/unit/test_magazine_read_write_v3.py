from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess

import pytest

from src.core.magazine.reads import (
    ReadPlan,
    ReadSummary,
    load_read_summary,
    verify_summary_digest,
    _canonical_json as python_canonical_json,
)


FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "magazine"
TEMPLATE_ROOT = (
    Path(__file__).resolve().parents[2] / "src" / "core" / "magazine" / "templates"
)


@pytest.mark.parametrize(("provider", "rows", "expected", "published_at"), [
    (None, [("7.0", "major"), *((f"7.{index}", f"draft-{index}") for index in range(1, 26))], ("7.0", "major"), "major"),
    ("7.0", [("6.0", "six"), ("7.0", "seven")], ("7.0", "seven"), "provider"),
    ("8.0", [("6.0", "six"), ("7.0", "seven")], ("8.0", "provider"), "provider"),
    ("8.0", [("6.0", "six"), ("7.0", "seven")], ("8.0", None), "seven"),
    ("8.0", [("7.0", "seven"), ("8.0", None)], ("8.0", None), "provider"),
])
def test_page_summary_binds_published_time_to_full_history_label(provider: str | None, rows: list[tuple[str, str | None]], expected: tuple[str, str | None], published_at: str) -> None:
    script = r"""
const fs = require("fs"), vm = require("vm");
const sandbox = {console, URL};
vm.runInNewContext(fs.readFileSync(process.argv[1], "utf8"), sandbox);
const config = JSON.parse(process.argv[2]);
const site = "https://acme.invalid";
const plan = {read_id:"pin",pin_epoch:1,runner:"agent",target:{site,list_id:"list",item_id:"42",file_name:"Example.aspx"}};
const parse = sandbox.VERTEX_READ_CORE.parseResponse;
const page = {Version:"7.25",IsPageCheckedOutToCurrentUser:false};
if (config.provider !== null) page.LatestPublishedVersion = config.provider;
if (config.published_at === "provider") page.PublishedAt = "provider";
const rows = config.rows.map(([VersionLabel,Created]) => ({VersionLabel,Created})).reverse();
const summary = sandbox.VERTEX_READ_CORE.summarize("pin",plan,[
  parse("site-page",site,JSON.stringify(page)),
  parse("item",site,JSON.stringify({FileLeafRef:"Example.aspx"})),
  parse("file-state",site,JSON.stringify({CheckOutType:2})),
  parse("versions",site,JSON.stringify({value:rows}))
],"2026-12-12T20:01:00Z");
process.stdout.write(JSON.stringify(summary));
"""
    completed = subprocess.run(["node", "-e", script, str(TEMPLATE_ROOT / "read_core.js"), json.dumps({"provider": provider, "rows": rows, "published_at": published_at})], check=False, capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr
    summary = json.loads(completed.stdout)
    assert (summary["latest_published_version"], summary["latest_published_version_at"]) == expected
    assert summary["published_at"] == published_at
    assert len(summary["versions"]) == min(20, len(rows))
    if len(rows) > 20:
        assert "7.0" not in [row["version"] for row in summary["versions"]]


def _canonical_json(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def test_canonical_summary_digest_matches_python_and_javascript() -> None:
    vectors = json.loads(
        (FIXTURE_ROOT / "canonical_vectors.json").read_text(encoding="utf-8")
    )["vectors"]
    vector = vectors[0]
    expected = hashlib.sha256(python_canonical_json(vector["value"])).hexdigest()

    script = """
const fs = require("fs");
const vm = require("vm");
const source = fs.readFileSync(process.argv[1], "utf8");
const value = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const sandbox = {TextEncoder, crypto, console};
vm.runInNewContext(source, sandbox, {filename: "read_core.js"});
const digest = sandbox.VERTEX_READ_CORE.canonicalDigest(value);
process.stdout.write(digest);
"""
    core = TEMPLATE_ROOT / "read_core.js"
    value_file = Path(__file__).with_name("tmp-read-vector.json")
    digests = []
    for item in vectors:
        value_file.write_text(json.dumps(item["value"]), encoding="utf-8")
        completed = subprocess.run(
            ["node", "-e", script, str(core), str(value_file)],
            check=False,
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0, completed.stderr
        assert completed.stdout == hashlib.sha256(
            python_canonical_json(item["value"])
        ).hexdigest() == item["sha256"]
        digests.append(completed.stdout)
    value_file.unlink(missing_ok=True)

    assert digests[0] == expected

    fields = dict(vector["value"])
    for key in (
        "schema_version",
        "read_id",
        "purpose",
        "pin_epoch",
        "observed_at",
        "runner",
        "calls",
    ):
        fields.pop(key)
    summary = ReadSummary(
        read_id="read-1",
        purpose="check",
        pin_epoch=1,
        observed_at=datetime.fromisoformat(vector["value"]["observed_at"].replace("Z", "+00:00")),
        runner="agent",
        calls=tuple(vector["value"]["calls"]),
        fields=fields,
        summary_digest=expected,
    )
    verify_summary_digest(summary)

    with pytest.raises(ValueError, match="SUMMARY CORRUPT"):
        verify_summary_digest(
            replace(
                summary,
                summary_digest=(
                    "0" if summary.summary_digest[0] != "0" else "1"
                ) + summary.summary_digest[1:],
            )
        )


@pytest.mark.parametrize(
    ("purpose", "expected_calls"),
    [
        ("check", ["site-page", "item", "file-state", "versions", "current-user"]),
        (
            "metrics",
            [
                "analytics-lifetime",
                "analytics-daily",
                "analytics-window-7",
            ],
        ),
    ],
)
def test_read_core_builds_python_verifiable_v3_summaries_from_captures(
    purpose: str,
    expected_calls: list[str],
) -> None:
    script = r"""
const fs = require("fs");
const vm = require("vm");
const corePath = process.argv[1];
const fixtures = process.argv[2];
const purpose = process.argv[3];
const site = "https://acme.invalid/teams/example";
const plan = {
  schema_version: "3.0",
  read_id: "read-capture",
  purpose,
  pin_epoch: 1,
  issued_at: "2026-12-12T20:00:00Z",
  expires_at: "2099-12-12T20:10:00Z",
  runner: "agent",
  urls: [],
  target: {
    site,
    list_id: "00000000-0000-0000-0000-000000000001",
    item_id: "42",
    file_name: "synthetic-newsletter.aspx",
    page_url: site + "/SitePages/synthetic-newsletter.aspx"
  }
};
const sandbox = {console, URL};
vm.runInNewContext(
  fs.readFileSync(corePath, "utf8"),
  sandbox,
  {filename: "read_core.js"}
);
const read = name => fs.readFileSync(fixtures + "/" + name + ".json", "utf8");
const pairs = purpose === "metrics"
  ? [
      ["analytics-lifetime", "analytics-all-time"],
      ["analytics-daily", "analytics-interval"],
      ["analytics-window-7", "analytics-window"]
    ]
  : [
      ["site-page", "page-item-read"],
      ["item", "page-item-read"],
      ["file-state", null],
      ["versions", "page-versions"],
      ["current-user", "current-user"]
    ];
const responses = pairs.map(([key, fixture]) => {
  const body = key === "site-page"
    ? JSON.stringify({
        OData__UIVersionString: "2.2",
        LatestPublishedVersion: "2.0",
      PublishedAt: "2026-12-12T18:00:00Z",
      IsPageCheckedOutToCurrentUser: false
      })
    : key === "file-state"
      ? JSON.stringify({CheckOutType: 2})
    : read(fixture);
  return sandbox.VERTEX_READ_CORE.parseResponse(
    key,
    site + "/_api/test",
    body,
    site
  );
});
const summary = sandbox.VERTEX_READ_CORE.summarize(
  purpose,
  plan,
  responses,
  "2026-12-12T20:01:00Z"
);
process.stdout.write(JSON.stringify(summary));
"""
    core = TEMPLATE_ROOT / "read_core.js"
    completed = subprocess.run(
        [
        "node",
        "-e",
        script,
        str(core),
        str(FIXTURE_ROOT / "sharepoint"),
        purpose,
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    summary_payload = json.loads(completed.stdout)
    assert [call["url_key"] for call in summary_payload["calls"]] == expected_calls
    assert all(call["outcome"] == "ok" for call in summary_payload["calls"])
    assert "provisional" not in json.dumps(summary_payload)
    if purpose == "check":
        assert summary_payload["page"]["file_name"] == "synthetic-newsletter.aspx"
        assert summary_payload["version"] == "2.2"
        assert summary_payload["checked_out"] is False
        assert summary_payload["latest_published_version"] == "2.0"
        assert summary_payload["signed_in"]["login"] == (
        "i:0#.f|membership|account_a"
        )
        assert summary_payload["hashes"]["canvas"] == hashlib.sha256(
        (
            '<div data-sp-canvascontrol=""><p>Synthetic page body.</p></div>'
        ).encode()
        ).hexdigest()
        assert summary_payload["hashes"]["title"] == hashlib.sha256(
            b"Synthetic Newsletter"
        ).hexdigest()
        assert summary_payload["hashes"]["topic"] == hashlib.sha256(
            b"Synthetic topic"
        ).hexdigest()
    else:
        all_time = json.loads(
            (FIXTURE_ROOT / "sharepoint" / "analytics-all-time.json").read_text(
                encoding="utf-8"
            )
        )
        assert all_time["access"] == {
            "actionCount": 47,
            "actorCount": 2,
        }
        assert all_time["incompleteData"] is False

        interval = json.loads(
            (FIXTURE_ROOT / "sharepoint" / "analytics-interval.json").read_text(
                encoding="utf-8"
            )
        )
        assert [row["aggregationInterval"] for row in interval["value"]] == ["day", "day"]
        assert interval["value"][0]["startDateTime"] == "2026-01-02T00:00:00Z"
        assert interval["value"][0]["access"] == {
            "actionCount": 5,
            "actorCount": 1,
            "timeSpentInSeconds": 120,
        }
        assert interval["value"][1]["incompleteData"]["resultsPending"] is True

        window = json.loads(
            (FIXTURE_ROOT / "sharepoint" / "analytics-window.json").read_text(
                encoding="utf-8"
            )
        )
        assert window["value"][0]["aggregationInterval"] == "week"
        assert window["value"][0]["startDateTime"] == "2026-01-02T00:00:00Z"
        assert window["value"][0]["access"]["actionCount"] == 13
        assert window["value"][0]["access"]["actorCount"] == 2

        assert summary_payload["lifetime"] == {
        "views": 47,
        "unique_viewers": 2,
        "complete": True,
        }
        assert summary_payload["daily"] == [
            {
                "date": "2026-01-02",
                "views": 5,
                "unique_viewers": 1,
                "complete": True,
            },
            {
                "date": "2026-01-03",
                "views": 8,
                "unique_viewers": 2,
                "complete": False,
            },
        ]
        assert summary_payload["window_aggregates"]["7"] == {
            "views": 13,
            "unique_viewers": 2,
            "complete": True,
        }

    plan = ReadPlan(
        read_id="read-capture",
        purpose=purpose,  # type: ignore[arg-type]
        pin_epoch=1,
        issued_at=datetime.fromisoformat("2026-12-12T20:00:00+00:00"),
        expires_at=datetime(2099, 12, 12, 20, 10, tzinfo=timezone.utc),
        runner="agent",
        urls=(),
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        target={
        "site": "https://acme.invalid/teams/example",
        "list_id": "00000000-0000-0000-0000-000000000001",
        "item_id": "42",
        "file_name": "synthetic-newsletter.aspx",
        "page_url": (
            "https://acme.invalid/teams/example/SitePages/"
            "synthetic-newsletter.aspx"
        ),
        },
        root_relative=("issues", "issue_001", "browser", "read-capture"),
    )
    loaded = load_read_summary(
        plan,
        summary_payload,
        now=datetime.fromisoformat("2026-12-12T20:01:00+00:00"),
    )
    assert loaded.summary_digest == summary_payload["summary_digest"]


def test_read_core_sanitizes_provider_failures() -> None:
    script = r"""
const fs = require("fs");
const vm = require("vm");
const sandbox = {console, URL};
vm.runInNewContext(
  fs.readFileSync(process.argv[1], "utf8"),
  sandbox,
  {filename: "read_core.js"}
);
const parse = sandbox.VERTEX_READ_CORE.parseResponse;
const fixtures = process.argv[2] + "/";
const provider = parse(
  "item",
  "https://acme.invalid/teams/example/_api/item",
  fs.readFileSync(fixtures + "provider-error.json", "utf8"),
  "https://acme.invalid/teams/example"
);
const redirected = parse(
  "item",
  "https://login.invalid/",
  "{}",
  "https://acme.invalid/teams/example"
);
const malformed = parse(
  "item",
  "https://acme.invalid/teams/example/_api/item",
  "<html>not JSON</html>",
  "https://acme.invalid/teams/example"
);
const retryable = parse(
  "analytics-daily",
  "https://acme.invalid/teams/example/_api/analytics",
  JSON.stringify({
    error: {
      code: "serviceNotAvailable",
      retryAfterSeconds: 120
    }
  }),
  "https://acme.invalid/teams/example"
);
process.stdout.write(JSON.stringify({
  provider,
  redirected,
  malformed,
  retryable
}));
"""
    completed = subprocess.run(
        [
        "node",
        "-e",
        script,
        str(TEMPLATE_ROOT / "read_core.js"),
        str(FIXTURE_ROOT / "sharepoint"),
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    results = json.loads(completed.stdout)
    assert results["provider"]["outcome"] == "provider_error"
    assert results["provider"]["code"] == "logicalPermissionAccessDenied"
    assert "message" not in json.dumps(results)
    assert results["redirected"] == {
        "url_key": "item",
        "outcome": "auth_redirect",
        "code": "other",
    }
    assert results["malformed"] == {
        "url_key": "item",
        "outcome": "not_json",
        "code": "other",
    }
    assert results["retryable"] == {
        "url_key": "analytics-daily",
        "outcome": "retryable_provider_error",
        "code": "serviceNotAvailable",
        "retry_after_seconds": 120,
    }


def test_read_core_refuses_non_boolean_sitepage_checkout_state() -> None:
    script = r"""
const fs = require("fs");
const vm = require("vm");
const sandbox = {console, URL};
vm.runInNewContext(
  fs.readFileSync(process.argv[1], "utf8"),
  sandbox,
  {filename: "read_core.js"}
);
const site = "https://acme.invalid/teams/example";
const plan = {
  schema_version: "3.0",
  read_id: "read-checkout-type",
  purpose: "check",
  pin_epoch: 1,
  issued_at: "2026-12-12T20:00:00Z",
  expires_at: "2099-12-12T20:10:00Z",
  runner: "agent",
  urls: [],
  target: {
    site,
    list_id: "list",
    item_id: "42",
    file_name: "Example.aspx",
    page_url: site + "/SitePages/Example.aspx"
  }
};
const parse = sandbox.VERTEX_READ_CORE.parseResponse;
const responses = [
  parse("site-page", site, JSON.stringify({
    Version: "2.1",
    IsPageCheckedOutToCurrentUser: "false"
  })),
  parse("item", site, JSON.stringify({FileLeafRef: "Example.aspx"})),
  parse("file-state", site, JSON.stringify({CheckOutType: 2}))
];
const summary = sandbox.VERTEX_READ_CORE.summarize(
  "check",
  plan,
  responses,
  "2026-12-12T20:01:00Z"
);
process.stdout.write(JSON.stringify({checked_out: summary.checked_out}));
"""
    completed = subprocess.run(
        [
            "node",
            "-e",
            script,
            str(TEMPLATE_ROOT / "read_core.js"),
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout) == {"checked_out": None}


@pytest.mark.parametrize(
    ("site_banner", "site_ok", "expected", "layout", "topic"),
    [
        (None, True, "", '{"sections":[]}', ""),
        ("", True, "", '{"sections":[]}', ""),
        ("/site.png", True, "/site.png", '{"sections":[]}', ""),
        ("missing", True, "/list.png", '{"sections":[]}', ""),
        (None, False, "/list.png", '{"sections":[]}', ""),
        ("/site.png", True, "/site.png", "[]", "populated page topic"),
    ],
)
def test_pin_banner_agrees_with_save_precheck(
    site_banner: str | None, site_ok: bool, expected: str, layout: str, topic: str,
) -> None:
    script = r"""
const fs = require("fs");
const vm = require("vm");
const core = {console, URL};
vm.runInNewContext(fs.readFileSync(process.argv[1], "utf8"), core, {filename: "read_core.js"});
const site = "https://example.test/sites/demo";
const plan = {read_id: "pin", pin_epoch: 1, runner: "agent",
  target: {site, list_id: "site-pages", item_id: "42", file_name: "Example.aspx"}};
const siteBanner = JSON.parse(process.argv[2]);
const siteOk = process.argv[3] === "true";
const layout = process.argv[4], topic = process.argv[5];
const parse = core.VERTEX_READ_CORE.parseResponse;
const siteFields = {
  Version: "7.0", IsPageCheckedOutToCurrentUser: false, Title: "Example",
  TopicHeader: topic, Description: "Description", CanvasContent1: "[]",
  LayoutWebpartsContent: layout
};
if (siteBanner !== "missing") siteFields.BannerImageUrl = siteBanner;
const responses = [
  parse("item", site, JSON.stringify({
    Title: "List title", BannerImageUrl: "/list.png", Description: "List description",
    CanvasContent1: "[]", LayoutWebpartsContent: layout,
    FileLeafRef: "Example.aspx"
  })),
  parse("site-page", site, JSON.stringify(siteOk ? siteFields : {error: {code: "failure"}})),
  parse("file-state", site, JSON.stringify({CheckOutType: 2}))
];
const summary = core.VERTEX_READ_CORE.summarize("pin", plan, responses, "2026-12-12T20:01:00Z");
process.stdout.write(JSON.stringify(summary));
"""
    completed = subprocess.run(
        ["node", "-e", script, str(TEMPLATE_ROOT / "read_core.js"),
         json.dumps(site_banner), str(site_ok).lower(), layout, topic],
        check=False, capture_output=True, text=True,
    )
    assert completed.returncode == 0, completed.stderr
    summary = json.loads(completed.stdout)
    hashes = summary["hashes"]
    assert hashes["banner"] == hashlib.sha256(expected.encode()).hexdigest()
    assert hashes["topic"] == hashlib.sha256(b"").hexdigest()
    assert hashes["title"] == hashlib.sha256(b"Example" if site_ok else b"List title").hexdigest()
    assert hashes["description"] == hashlib.sha256(
        b"Description" if site_ok else b"List description"
    ).hexdigest()
    if not site_ok:
        return

    source = _save_source("account-a", include_field_hashes=True, pinned_layout=layout)
    bindings = [
        line for line in source.splitlines() if line.startswith("const INTENT = ")
    ]
    assert len(bindings) == 1
    intent = json.loads(bindings[0].removeprefix("const INTENT = ").removesuffix(";"))
    intent["field_hashes"] = hashes
    source = source.replace(bindings[0], f"const INTENT = {json.dumps(intent)};")
    save_script = r"""
const fs = require("fs");
const vm = require("vm");
const source = fs.readFileSync(0, "utf8");
const pin = JSON.parse(process.argv[1]);
const siteBanner = JSON.parse(process.argv[2]);
const layout = process.argv[3], topic = process.argv[4];
let checkedOut = false;
const downloads = [];
const writes = [];
const response = body => ({ok: true, status: 200, json: async () => body});
const fetch = async (url, options = {}) => {
  if (url.endsWith("/_api/web?$select=Url,Id")) return response({Url: pin.site, Id: "site-id"});
  if (url.includes("/ParentList?")) return response({Id: pin.list_id});
  if (url.includes("/GetFileByServerRelativeUrl(") && url.includes("$select=CheckOutType")) return response({CheckOutType: 2});
  if (url.includes("/GetFileByServerRelativeUrl(")) return response({ID: pin.item_id});
  if (url.includes("/currentuser")) return response({Id: 17, LoginName: "account-a"});
  if (url.endsWith("/contextinfo")) return response({FormDigestValue: "digest"});
  if (url.includes("/_api/sitepages/pages(42)?")) {
    const site = {Version: "7.0", IsPageCheckedOutToCurrentUser: checkedOut, Title: "Example",
    PageLayoutType: "Article",
      TopicHeader: topic, Description: "Description", CanvasContent1: "[]",
      LayoutWebpartsContent: layout};
    if (siteBanner !== "missing") site.BannerImageUrl = siteBanner;
    return response(site);
  }
  if (url.includes("/versions?")) return response({value: []});
  if (url.includes("/items(42)?")) return response({
    Title: "List title", BannerImageUrl: "/list.png", Description: "List description",
    CanvasContent1: "[]", LayoutWebpartsContent: layout,
    FileLeafRef: "Example.aspx", File: {Name: "Example.aspx", CheckOutType: 2}
  });
  if (url.endsWith("/checkoutpage")) {
    writes.push("checkout");
    return {ok: false, status: 409, clone: () => ({json: async () => ({error: {code: "stop"}})})};
  }
  throw new Error("unexpected URL " + url);
};
const document = {createElement: () => ({
  click() {downloads.push(JSON.parse(decodeURIComponent(this.href.slice(this.href.indexOf(",") + 1))));},
  remove() {}
})};
vm.runInNewContext(source, {window: {location: {origin: "https://example.test",
  pathname: "/sites/demo/SitePages/Example.aspx"}}, document, fetch,
  console: {log() {}, warn() {}, error() {}}, TextEncoder, crypto},
  {filename: "save.js"});
process.on("unhandledRejection", () => {});
setTimeout(() => process.stdout.write(JSON.stringify({downloads, writes})), 300);
"""
    completed = subprocess.run(
        ["node", "-e", save_script, json.dumps(_pin()), json.dumps(site_banner), layout, topic],
        check=False, capture_output=True, text=True, input=source,
    )
    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    assert result["writes"] == ["checkout"], result
    assert result["downloads"][0]["step"] == "checkout", result


def test_sharepoint_mock_rejects_unknown_save_fields() -> None:
    script = r"""
import {pathToFileURL} from "node:url";
const {SharePointMock} = await import(
  pathToFileURL(process.argv[1]).href
);
const mock = new SharePointMock(null);
const response = await mock.fetch(
  "https://acme.invalid/_api/sitepages/pages(42)/savepageasdraft",
  {
    method: "POST",
    body: JSON.stringify({Title: "Valid", TopicHeader: "Invalid"})
  }
);
const body = await response.json();
process.stdout.write(JSON.stringify({
  ok: response.ok,
  status: response.status,
  code: body.error.code
}));
"""
    completed = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            script,
            str(
                Path(__file__).resolve().parents[1]
                / "scripts"
                / "sharepoint_mock.mjs"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout) == {
        "ok": False,
        "status": 400,
        "code": "UnknownField",
    }


def test_sharepoint_mock_rejects_unavailable_selected_fields() -> None:
    script = r"""
import {pathToFileURL} from "node:url";
const {SharePointMock} = await import(
  pathToFileURL(process.argv[1]).href
);
const mock = new SharePointMock(null);
const response = await mock.fetch(
  "https://acme.invalid/_api/web/lists(guid'x')/items(42)" +
  "?$select=Title,ModerationStatus&$expand=File"
);
const body = await response.json();
process.stdout.write(JSON.stringify({
  ok: response.ok,
  status: response.status,
  code: body.error.code
}));
"""
    completed = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            script,
            str(
                Path(__file__).resolve().parents[1]
                / "scripts"
                / "sharepoint_mock.mjs"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout) == {
        "ok": False,
        "status": 400,
        "code": "InvalidClientQueryException",
    }


def test_sharepoint_mock_fetch_tracks_sitepage_checkout_and_save_state() -> None:
    script = r"""
import {pathToFileURL} from "node:url";
const {SharePointMock} = await import(
  pathToFileURL(process.argv[1]).href
);
const mock = new SharePointMock(null);
const endpoint = "https://acme.invalid/_api/sitepages/pages(42)";
const read = async () => (await mock.fetch(endpoint + "?$select=Version,IsPageCheckedOutToCurrentUser,Title")).json();
const before = await read();
await mock.fetch(endpoint + "/checkoutpage", {method: "POST"});
const checkedOut = await read();
await mock.fetch(endpoint + "/savepageasdraft", {
  method: "POST",
  body: JSON.stringify({Title: "Saved"})
});
const saved = await read();
process.stdout.write(JSON.stringify({before, checkedOut, saved}));
"""
    completed = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            script,
            str(
                Path(__file__).resolve().parents[1]
                / "scripts"
                / "sharepoint_mock.mjs"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    state = json.loads(completed.stdout)
    assert state["before"]["Version"] == "1.0"
    assert state["before"]["IsPageCheckedOutToCurrentUser"] is False
    assert state["checkedOut"]["Version"] == "1.1"
    assert state["checkedOut"]["IsPageCheckedOutToCurrentUser"] is True
    assert state["saved"]["Version"] == "1.2"
    assert state["saved"]["IsPageCheckedOutToCurrentUser"] is False
    assert state["saved"]["Title"] == "Saved"


def test_read_core_atom_and_json_responses_have_identical_normalized_bytes() -> None:
    script = r"""
const fs = require("fs");
const vm = require("vm");
const sandbox = {console, URL};
vm.runInNewContext(
  fs.readFileSync(process.argv[1], "utf8"),
  sandbox,
  {filename: "read_core.js"}
);
const fixtures = process.argv[2] + "/";
const site = "https://acme.invalid/teams/example";
const plan = {
  schema_version: "3.0",
  read_id: "read-parity",
  purpose: "check",
  pin_epoch: 1,
  issued_at: "2026-12-12T20:00:00Z",
  expires_at: "2099-12-12T20:10:00Z",
  runner: "agent",
  urls: [],
  target: {
    site,
    list_id: "00000000-0000-0000-0000-000000000001",
    item_id: "42",
    file_name: "synthetic-newsletter.aspx",
    page_url: site + "/SitePages/synthetic-newsletter.aspx"
  }
};
const normalize = extension => {
  const read = name => fs.readFileSync(
    fixtures + name + "." + extension,
    "utf8"
  );
  const parse = sandbox.VERTEX_READ_CORE.parseResponse;
  const responses = [
    ["item", "page-item-read"],
    ["site-page", "site-page-read"],
    ["versions", "page-versions"],
    ["current-user", "current-user"]
  ].map(([key, fixture]) =>
    parse(key, site + "/_api/test", read(fixture), site)
  );
  const summary = sandbox.VERTEX_READ_CORE.summarize(
    plan.purpose,
    plan,
    responses,
    "2026-12-12T20:01:00Z"
  );
  const error = parse(
    "item",
    site + "/_api/test",
    read("provider-error"),
    site
  );
  const errorSummary = sandbox.VERTEX_READ_CORE.summarize(
    plan.purpose,
    plan,
    [error],
    "2026-12-12T20:01:00Z"
  );
  return JSON.stringify({summary, errorSummary});
};
process.stdout.write(JSON.stringify({
  json: normalize("json"),
  xml: normalize("xml")
}));
"""
    completed = subprocess.run(
        [
            "node",
            "-e",
            script,
            str(TEMPLATE_ROOT / "read_core.js"),
            str(FIXTURE_ROOT / "sharepoint"),
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    normalized = json.loads(completed.stdout)
    assert normalized["xml"] == normalized["json"]


def test_guest_wrapper_needs_only_tab_and_handles_atom_title_area_html() -> None:
    script = r"""
const fs = require("fs");
const vm = require("vm");
const fixtures = process.argv[3] + "/";
const site = "https://acme.invalid/teams/example";
const plan = {
  schema_version: "3.0",
  read_id: "read-guest",
  purpose: "pin",
  pin_epoch: 1,
  issued_at: "2026-12-12T20:00:00Z",
  expires_at: "2099-12-12T20:10:00Z",
  runner: "agent",
  urls: [
    {url_key: "item", url: site + "/_api/item"},
    {url_key: "versions", url: site + "/_api/versions"},
    {url_key: "current-user", url: site + "/_api/current-user"}
  ],
  target: {
    site,
    list_id: "00000000-0000-0000-0000-000000000001",
    item_id: "42",
    file_name: "synthetic-newsletter.aspx",
    page_url: site + "/SitePages/synthetic-newsletter.aspx"
  }
};
let body = "";
const tab = {
  goto: async url => {
    const name = url.includes("/versions")
      ? "page-versions.xml"
      : url.includes("/current-user")
        ? "current-user.xml"
        : "page-item-read.xml";
    body = fs.readFileSync(fixtures + name, "utf8");
    return url;
  },
  locator: () => ({
    innerText: async () => body
  })
};
const source = fs.readFileSync(process.argv[2], "utf8")
  .replace("__VERTEX_READ_CORE__", fs.readFileSync(process.argv[1], "utf8"))
  .replace("__VERTEX_PLAN__", JSON.stringify(plan));
const result = vm.runInNewContext(
  "(async function() {" + source + "\n})()",
  {tab}
);
result.then(summary => process.stdout.write(JSON.stringify(summary)))
  .catch(error => {
    process.stderr.write(String(error));
    process.exitCode = 1;
  });
"""
    completed = subprocess.run(
        [
            "node",
            "-e",
            script,
            str(TEMPLATE_ROOT / "read_core.js"),
            str(TEMPLATE_ROOT / "read_guest.js"),
            str(FIXTURE_ROOT / "sharepoint"),
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    summary = json.loads(completed.stdout)
    assert all(call["outcome"] == "ok" for call in summary["calls"])
    assert summary["hashes"]["title"] == hashlib.sha256(
        b"Synthetic Newsletter"
    ).hexdigest()
    assert summary["hashes"]["topic"] == hashlib.sha256(
        b"Synthetic topic"
    ).hexdigest()


def test_publish_guest_polls_sitepage_until_major_version_is_checked_in() -> None:
    script = r"""
const fs = require("fs");
const vm = require("vm");
const fixtures = process.argv[3] + "/";
const site = "https://acme.invalid/teams/example";
const plan = {
  schema_version: "3.0",
  read_id: "read-publish",
  purpose: "publish",
  pin_epoch: 1,
  issued_at: "2026-12-12T20:00:00Z",
  expires_at: "2099-12-12T20:10:00Z",
  runner: "agent",
  urls: [
    {url_key: "item", url: site + "/_api/item"},
    {url_key: "site-page", url: site + "/_api/site-page"},
    {url_key: "versions", url: site + "/_api/versions"},
    {url_key: "current-user", url: site + "/_api/current-user"}
  ],
  target: {
    site,
    list_id: "00000000-0000-0000-0000-000000000001",
    item_id: "42",
    file_name: "synthetic-newsletter.aspx",
    page_url: site + "/SitePages/synthetic-newsletter.aspx",
    expected_version: "8.0"
  }
};
let sitePageReads = 0;
const delays = [];
const tab = {
  goto: async url => url,
  locator: name => ({
    innerText: async () => {
      if (name && String(name) !== "pre") throw new Error("unexpected locator");
      if (!name) throw new Error("locator is missing");
      if (String(arguments[0]).includes("site-page")) {
        throw new Error("unexpected");
      }
      if (sitePageReads >= 0 && this.url?.includes("/site-page")) {
        throw new Error("unexpected");
      }
      return "";
    }
  })
};
let currentUrl = "";
tab.goto = async url => {
  currentUrl = String(url);
  return currentUrl;
};
tab.locator = () => ({
  innerText: async () => {
    if (currentUrl.includes("/site-page")) {
      sitePageReads += 1;
      const states = [
        {Version: "7.2", IsPageCheckedOutToCurrentUser: false},
        {Version: "8.0", IsPageCheckedOutToCurrentUser: true},
        {Version: "8.0", IsPageCheckedOutToCurrentUser: false}
      ];
      return JSON.stringify(states[sitePageReads - 1] || states.at(-1));
    }
    if (currentUrl.includes("/versions")) {
      return JSON.stringify({
        value: [
          {VersionLabel: "7.2", Created: "2026-12-12T19:59:00Z"},
          {VersionLabel: "8.0", Created: "2026-12-12T20:01:00Z"}
        ]
      });
    }
    const name = currentUrl.includes("/versions")
      ? "page-versions.json"
      : currentUrl.includes("/current-user")
        ? "current-user.json"
        : "page-item-read.json";
    return fs.readFileSync(fixtures + name, "utf8");
  }
});
const source = fs.readFileSync(process.argv[2], "utf8")
  .replace("__VERTEX_READ_CORE__", fs.readFileSync(process.argv[1], "utf8"))
  .replace("__VERTEX_PLAN__", JSON.stringify(plan));
const result = vm.runInNewContext(
  "(async function() {" + source + "\n})()",
  {
    tab,
    setTimeout: (callback, delay) => {
      delays.push(delay);
      callback();
    }
  }
);
result.then(summary => process.stdout.write(JSON.stringify({
  summary,
  sitePageReads,
  delays
}))).catch(error => {
  process.stderr.write(String(error));
  process.exitCode = 1;
});
"""
    completed = subprocess.run(
        [
            "node",
            "-e",
            script,
            str(TEMPLATE_ROOT / "read_core.js"),
            str(TEMPLATE_ROOT / "read_guest.js"),
            str(FIXTURE_ROOT / "sharepoint"),
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    assert result["sitePageReads"] == 3
    assert result["delays"] == [250, 250]
    assert result["summary"]["version"] == "8.0"
    assert result["summary"]["latest_published_version"] == "8.0"
    assert result["summary"]["checkout_user_id"] is None


def test_guest_wrapper_retries_transient_sharepoint_analytics() -> None:
    script = r"""
const fs = require("fs");
const vm = require("vm");
const site = "https://acme.invalid/teams/example";
const plan = {
  schema_version: "3.0",
  read_id: "read-guest-retry",
  purpose: "metrics",
  pin_epoch: 1,
  issued_at: "2026-12-12T20:00:00Z",
  expires_at: "2099-12-12T20:10:00Z",
  runner: "agent",
  urls: [
    {url_key: "analytics-lifetime", url: site + "/_api/analytics"}
  ],
  target: {
    site,
    list_id: "00000000-0000-0000-0000-000000000001",
    item_id: "42",
    file_name: "synthetic-newsletter.aspx",
    page_url: site + "/SitePages/synthetic-newsletter.aspx"
  }
};
let attempts = 0;
const delays = [];
const tab = {
  goto: async url => url,
  locator: () => ({
    innerText: async () => {
      attempts += 1;
      return attempts === 1
        ? JSON.stringify({
            error: {code: "serviceNotAvailable", retryAfterSeconds: 3}
          })
        : fs.readFileSync(process.argv[3], "utf8");
    }
  })
};
const source = fs.readFileSync(process.argv[2], "utf8")
  .replace("__VERTEX_READ_CORE__", fs.readFileSync(process.argv[1], "utf8"))
  .replace("__VERTEX_PLAN__", JSON.stringify(plan));
const result = vm.runInNewContext(
  "(async function() {" + source + "\n})()",
  {
    tab,
    setTimeout: (callback, delay) => {
      delays.push(delay);
      callback();
    }
  }
);
result.then(summary => process.stdout.write(JSON.stringify({
  summary,
  attempts,
  delays
}))).catch(error => {
  process.stderr.write(String(error));
  process.exitCode = 1;
});
"""
    completed = subprocess.run(
        [
            "node",
            "-e",
            script,
            str(TEMPLATE_ROOT / "read_core.js"),
            str(TEMPLATE_ROOT / "read_guest.js"),
            str(FIXTURE_ROOT / "sharepoint" / "analytics-all-time.json"),
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    assert result["attempts"] == 2
    assert result["delays"] == [3000]
    assert result["summary"]["calls"] == [
        {
            "url_key": "analytics-lifetime",
            "outcome": "ok",
            "code": None,
        }
    ]


@pytest.mark.parametrize(
    ("live_login", "expected_writes"),
    [
        ("ACCOUNT-A", 3),
        ("other-account", 0),
    ],
)
def test_save_script_uses_sharepoint_login_not_os_principal(
    live_login: str,
    expected_writes: int,
) -> None:
    source = _save_source(live_login)
    script = r"""
const vm = require("vm");
const source = require("fs").readFileSync(0, "utf8");
const writes = [];
const reads = [];
const downloads = [];
const lines = [];
let checkedOut = false;
let version = "7.0";
let sitePageVersion = "7.0";
let title = "Example";
let banner = undefined;
let description = "Description";
let canvas = "[]";
let topic = "";
let layout = '{"sections":[]}';
const liveLogin = process.argv[2];
const pin = JSON.parse(process.argv[3]);
const item = () => ({
  Title: title,
  BannerImageUrl: banner,
  Description: description,
  FileRef: "/sites/demo/SitePages/Example.aspx",
  FileLeafRef: "Example.aspx",
  CanvasContent1: canvas,
  LayoutWebpartsContent: layout,
  OData__UIVersionString: version,
  CheckoutUser: null,
  ModerationStatus: 0,
  File: {Name: "Example.aspx", CheckOutType: 2}
});
const response = body => ({
  ok: true,
  status: 200,
  json: async () => body
});
const fetch = async (url, options = {}) => {
  const method = String(options.method || "GET").toUpperCase();
  reads.push(url);
  if (method !== "GET") writes.push(method + " " + url);
  if (url.endsWith("/_api/web?$select=Url,Id")) {
    return response({Url: pin.site, Id: "site-id"});
  }
  if (url.includes("/GetFileByServerRelativeUrl(") && url.includes("/ParentList?")) {
    return response({Id: pin.list_id});
  }
  if (url.includes("$select=CheckOutType")) return response({CheckOutType: 2});
  if (url.includes("/GetFileByServerRelativeUrl(")) {
    return response({ID: pin.item_id});
  }
  if (url.includes("/currentuser")) {
    return response({Id: 17, LoginName: liveLogin, Title: "Account A", Email: "account-a"});
  }
  if (url.endsWith("/contextinfo")) return response({FormDigestValue: "digest"});
  if (url.includes("/_api/sitepages/pages(42)?")) {
    return response({
      Version: sitePageVersion,
      IsPageCheckedOutToCurrentUser: checkedOut,
      PageLayoutType: "Article",
      Title: title,
      TopicHeader: topic,
      BannerImageUrl: banner,
      Description: description,
      CanvasContent1: canvas,
      LayoutWebpartsContent: layout
    });
  }
  if (url.endsWith("/checkoutpage")) {
    checkedOut = true;
    sitePageVersion = "7.1";
    return response({});
  }
  if (url.endsWith("/discardpage")) {
    checkedOut = false;
    return response({});
  }
  if (url.endsWith("/savepageasdraft")) {
    const body = JSON.parse(options.body || "{}");
    title = body.Title;
    banner = null;
    description = "Description";
    canvas = body.CanvasContent1;
    topic = null;
    layout = body.LayoutWebpartsContent;
    checkedOut = false;
    return response({});
  }
  if (url.includes("/versions?")) {
    return response({value: [{VersionLabel: sitePageVersion, Created: "2026-12-12T00:00:00Z"}]});
  }
  if (url.includes("/items(42)?")) return response(item());
  if (url.includes("/driveItem/analytics") || url.includes("/getActivitiesByInterval")) {
    throw new Error("analytics unavailable");
  }
  throw new Error("unexpected URL " + url);
};
const window = {
  location: {
    origin: "https://example.test",
    pathname: "/sites/demo/SitePages/Example.aspx"
  }
};
const document = {
  createElement: () => ({
    click() {downloads.push(this.download);},
    remove() {}
  })
};
const consoleMock = {
  log: (...args) => lines.push("OK " + args.join(" ")),
  warn: (...args) => lines.push("WARN " + args.join(" ")),
  error: (...args) => lines.push("ERROR " + args.map(String).join(" "))
};
const sandbox = {
  window, document, fetch, console: consoleMock,
  Blob, TextEncoder, crypto
};
process.on("unhandledRejection", error => lines.push("REJECT " + String(error)));
vm.runInNewContext(source, sandbox, {filename: "save.js"});
setTimeout(() => {
  process.stdout.write(JSON.stringify({writes, reads, downloads, lines}));
}, 1000);
"""
    completed = subprocess.run(
        ["node", "-e", script, "source", live_login, json.dumps(_pin())],
        check=False,
        capture_output=True,
        text=True,
        input=source,
    )

    assert completed.returncode == 0, completed.stderr
    outcome = json.loads(completed.stdout)
    assert len(outcome["writes"]) == expected_writes, outcome
    assert not any("analytics" in url or "getActivities" in url for url in outcome["reads"])
    assert outcome["downloads"] == ["vertex-save-intent-1.json"], outcome
    result = "\n".join(outcome["lines"])
    if expected_writes:
        assert "VERTEX RESULT: OK" in result
    else:
        assert "VERTEX RESULT: FAILED principal" in result


@pytest.mark.parametrize(
    ("scenario", "expected_step", "expected_discarded"),
    [
        ("checkout-version", "version", True),
        ("checkout-user", "checkout-user", False),
        ("checkout-layout", None, False),
        ("checkout-sitepage-layout", "layout", True),
        ("preflight-layout", "layout", False),
        ("checkout-other", "checkout", False),
        ("checkout-field-hashes", "field-hashes", True),
        ("checkout-equal", None, False),
        ("live-checkout-save", None, False),
        ("checkout-bumped", None, False),
        ("save-stale", None, False),
        ("list-version-drift", None, False),
        ("save-equal-checkout", None, False),
        ("sitepage-minor", "version", False),
        ("sitepage-missing", "version", False),
        ("save-no-change", "save", False),
        ("save-version-missing-feed", "save", False),
        ("save-failure", "save", False),
        ("message-sanitize", "save", False),
        ("discard-423", "save", False),
        ("discard-failure", "save", False),
    ],
)
def test_save_script_discards_established_checkout_on_later_failure(
    scenario: str,
    expected_step: str | None,
    expected_discarded: bool,
) -> None:
    expected_version = "0.5" if scenario == "live-checkout-save" else "7.0"
    source = _save_source(
        "account-a",
        expected_version=expected_version,
        include_field_hashes=scenario == "checkout-field-hashes",
    )
    script = r"""
const vm = require("vm");
const source = require("fs").readFileSync(0, "utf8");
const scenario = process.argv[2];
const pin = JSON.parse(process.argv[3]);
const expectedVersion = process.argv[4];
const writes = [];
const downloads = [];
let savePayload = null;
let checkedOut = false;
let checkoutFailed = false;
let version = scenario === "list-version-drift" ? "7.9" : expectedVersion;
let sitePageVersion =
  scenario === "sitepage-minor" ? "7.1" : expectedVersion;
let layout = "{\"sections\":[]}";
let title = "Example";
let banner = undefined;
let description = "Description";
let savedStateReads = 0;
let saveRequested = false;
let canvas = "[]";
let topic = "";
let sitePageLayout =
  scenario === "preflight-layout" ? '{"sections":["changed"]}' : layout;
const response = body => ({
  ok: true,
  status: 200,
  json: async () => body
});
const failure = code => ({
  ok: false,
  status: 500,
  clone: () => ({json: async () => ({error: {code}})})
});
const item = () => ({
  Title: title,
  BannerImageUrl: banner,
  Description: description,
  FileRef: "/sites/demo/SitePages/Example.aspx",
  FileLeafRef: "Example.aspx",
  CanvasContent1: canvas,
  LayoutWebpartsContent: layout,
  OData__UIVersionString: version,
  CheckoutUser: scenario === "checkout-other" ? {Id: 18, Title: "Other"} : null,
  ModerationStatus: 0,
  File: {Name: "Example.aspx", CheckOutType: 2}
});
const fetch = async (url, options = {}) => {
  const method = String(options.method || "GET").toUpperCase();
  if (method !== "GET") writes.push(method + " " + url);
  if (url.endsWith("/_api/web?$select=Url,Id")) {
    return response({Url: pin.site, Id: "site-id"});
  }
  if (url.includes("/GetFileByServerRelativeUrl(") && url.includes("/ParentList?")) {
    return response({Id: pin.list_id});
  }
  if (url.includes("$select=CheckOutType")) return response({CheckOutType: 2});
  if (url.includes("/GetFileByServerRelativeUrl(")) return response({ID: pin.item_id});
  if (url.includes("/currentuser")) {
    return response({
      Id: 17,
      LoginName: "account-a",
      Title: "Account A",
      Email: "account-a"
    });
  }
  if (url.endsWith("/contextinfo")) return response({FormDigestValue: "digest"});
  if (url.includes("/_api/sitepages/pages(42)?")) {
    if (!url.includes("LayoutWebpartsContent")) {
      throw new Error("site page layout was not selected");
    }
    if (saveRequested) savedStateReads += 1;
    if (scenario === "sitepage-missing") return response({});
    return response({
      Version: sitePageVersion,
      PageLayoutType: "Article",
      IsPageCheckedOutToCurrentUser:
        scenario === "checkout-user" && checkedOut
          ? false
          : scenario === "save-stale" &&
              saveRequested &&
              savedStateReads === 1
            ? true
            : checkedOut,
      Title: title,
      TopicHeader: topic,
      BannerImageUrl: banner,
      Description: description,
      CanvasContent1: canvas,
      LayoutWebpartsContent: sitePageLayout
    });
  }
  if (url.endsWith("/checkoutpage")) {
    if (scenario === "checkout-other") return failure("checkout.failed");
    checkedOut = true;
    if (scenario === "checkout-version") sitePageVersion = "6.9";
    else if (
      scenario !== "checkout-equal" &&
      scenario !== "live-checkout-save" &&
      scenario !== "save-no-change"
    ) {
      sitePageVersion = "7.1";
    }
    if (scenario === "checkout-layout") layout = "{\"sections\":[\"changed\"]}";
    if (scenario === "checkout-sitepage-layout") {
      sitePageLayout = "{\"sections\":[\"changed\"]}";
    }
    if (scenario === "checkout-field-hashes") description = "Changed";
    return response({});
  }
  if (url.endsWith("/discardpage")) {
    if (scenario === "discard-423") {
      return {
        ok: false,
        status: 423,
        clone: () => ({
          json: async () => ({error: {code: "notCheckedOut"}})
        })
      };
    }
    if (scenario === "discard-failure") return failure("discard.failed");
    checkedOut = false;
    sitePageVersion = expectedVersion;
    return response({});
  }
  if (url.endsWith("/savepageasdraft")) {
    savePayload = JSON.parse(options.body || "{}");
    if (
      scenario === "save-failure" ||
      scenario === "discard-423" ||
      scenario === "discard-failure"
    ) {
      checkoutFailed = true;
      return failure("save.failed");
    }
    if (scenario === "message-sanitize") {
      throw new Error((" unsafe\u0000 alpha\nbeta " + "x".repeat(250)));
    }
    saveRequested = true;
    title = savePayload.Title;
    banner = null;
    description = "Description";
    canvas = savePayload.CanvasContent1;
    topic = null;
    sitePageLayout = savePayload.LayoutWebpartsContent;
    if (
      scenario !== "save-no-change" &&
      scenario !== "save-equal-checkout"
    ) {
      sitePageVersion = scenario === "live-checkout-save" ? "0.6" :
        scenario === "checkout-equal" ? "7.1" : "7.2";
    }
    checkedOut = false;
    return response({});
  }
  if (url.includes("/versions?")) {
    if (scenario === "save-version-missing-feed" && sitePageVersion === "7.2") {
      return response({value: [{VersionLabel: "7.1", Created: "2026-12-12T00:00:00Z"}]});
    }
    return response({value: [{VersionLabel: sitePageVersion, Created: "2026-12-12T00:00:00Z"}]});
  }
  if (url.includes("/items(42)?")) return response(item());
  throw new Error("unexpected URL " + url);
};
const document = {
  createElement: () => ({
    click() {
      const text = decodeURIComponent(this.href.slice(this.href.indexOf(",") + 1));
      downloads.push(JSON.parse(text));
    },
    remove() {}
  })
};
const sandbox = {
  window: {
    location: {
      origin: "https://example.test",
      pathname: "/sites/demo/SitePages/Example.aspx"
    }
  },
  document,
  fetch,
  console: {log() {}, warn() {}, error() {}},
  TextEncoder,
  crypto,
  setTimeout
};
process.on("unhandledRejection", () => {});
vm.runInNewContext(source, sandbox, {filename: "save.js"});
setTimeout(() => {
  process.stdout.write(JSON.stringify({writes, downloads, checkoutFailed, savePayload}));
}, 1500);
"""
    completed = subprocess.run(
        [
            "node",
            "-e",
            script,
            "source",
            scenario,
            json.dumps(_pin()),
            expected_version,
        ],
        check=False,
        capture_output=True,
        text=True,
        input=source,
    )

    assert completed.returncode == 0, completed.stderr
    outcome = json.loads(completed.stdout)
    if not expected_discarded:
        assert not any(url.endswith("/discardpage") for url in outcome["writes"]), outcome
    else:
        assert any(url.endswith("/discardpage") for url in outcome["writes"]), outcome
    assert len(outcome["downloads"]) == 1, outcome
    observation = outcome["downloads"][0]
    if expected_step is None:
        assert observation["outcome"] == "saved"
        if scenario == "live-checkout-save":
            assert observation["checkout_version"] == "0.5"
            assert observation["version"] == "0.6"
        elif scenario == "save-equal-checkout":
            assert observation["checkout_version"] == "7.1"
            assert observation["version"] == "7.1"
        else:
            assert observation["checkout_version"] in {"7.0", "7.1"}
        assert observation["checked_out"] is False
    else:
        assert observation["outcome"] == "failed"
        assert observation["step"] == expected_step
        assert observation["discarded"] is expected_discarded
        if scenario == "sitepage-missing":
            assert observation["version"] is None
    assert observation["render_digest"] == "a" * 64
    assert observation["page"]["item_id"] == "42"
    if scenario in {"save-failure", "discard-failure"}:
        assert observation["provider_error_code"] == "save.failed"
    if outcome["savePayload"] is not None:
        assert set(outcome["savePayload"]) == {
            "Title", "CanvasContent1", "LayoutWebpartsContent",
        }
        assert outcome["savePayload"]["Title"] == "Example"
        assert outcome["savePayload"]["LayoutWebpartsContent"] == "[]"
        assert json.loads(outcome["savePayload"]["CanvasContent1"]) == []
    if scenario in {"checkout-sitepage-layout", "preflight-layout"}:
        assert not any(
            url.endswith("/savepageasdraft") for url in outcome["writes"]
        )
    if expected_step is not None:
        assert isinstance(observation.get("error_message"), str)
        assert len(observation["error_message"]) <= 200
        assert not any(ord(char) < 32 for char in observation["error_message"])
        if scenario == "message-sanitize":
            assert len(observation["error_message"]) == 200
            assert observation["error_message"].startswith("unsafe alpha beta ")


@pytest.mark.parametrize(
    ("changed_after_save", "canvas_mode"),
    [(False, "same"), (False, "order"), (False, "other-order"), (False, "content"),
     (False, "description"), (False, "missing-settings"), (False, "duplicate-settings"),
     (False, "wrong-settings"), (False, "banner"), (False, "topic"), (False, "empty-topic"),
     (False, "missing-banner"), (False, "missing-topic"), (False, "approved-settings"), (True, "same")],
)
def test_save_observation_verifies_layout_and_canvas_after_saving(
    changed_after_save: bool,
    canvas_mode: str,
) -> None:
    list_layout = (
        '<div data-sp-controldata="{&quot;webPartData&quot;:'
        '{&quot;properties&quot;:{&quot;title&quot;:&quot;Example&quot;,'
        '&quot;topicHeader&quot;:&quot;Synthetic topic&quot;}}}"></div>'
    )
    site_page_layout = (
        '<div data-sp-webpartdata="{&quot;id&quot;:&quot;layout-one&quot;}">'
        "</div>"
    )
    settings = '{"controlType":0,"pageSettingsSlice":{"isDefaultDescription":true,"isDefaultThumbnail":true,"isEmailReady":false}}'
    approved_canvas = '{"controlType":4,"id":"body","innerHTML":"<p>Text</p>","position":{"zoneIndex":1}}'
    approved_canvas = "[" + approved_canvas + ("" if canvas_mode == "missing-settings" else "," + settings) + "]"
    with_settings = "[" + approved_canvas[1:-1].rstrip(",") + (
        "" if canvas_mode != "missing-settings" else "," + settings
    ) + "]"
    live_canvas = (
        '[{"controlType":4,"id":"body","position":{"zoneIndex":1},"innerHTML":"<p>Text</p>"},' + settings + ']'
        if canvas_mode == "order" else
        '[{"id":"body","controlType":4,"position":{"zoneIndex":1},"innerHTML":"<p>Text</p>"},' + settings + ']'
        if canvas_mode == "other-order" else
        with_settings.replace("Text", "Changed") if canvas_mode == "content" else
        approved_canvas if canvas_mode == "missing-settings" else
        with_settings[:-1] + "," + settings + "]" if canvas_mode == "duplicate-settings" else
        with_settings.replace('"isDefaultDescription":true', '"isDefaultDescription":false')
        if canvas_mode == "wrong-settings" else with_settings
    )
    source = _save_source(
        "account-a", pinned_layout=site_page_layout, canvas=approved_canvas,
    )
    script = r"""
const vm = require("vm");
const source = require("fs").readFileSync(0, "utf8");
const pin = JSON.parse(process.argv[2]);
const listLayout = process.argv[3];
const sitePageLayout = process.argv[4];
const changedAfterSave = process.argv[5] === "true";
const canvas = process.argv[6], liveCanvas = process.argv[7], mode = process.argv[8];
const downloads = [];
let savePayload = null;
let checkedOut = false;
let saved = false;
const response = body => ({
  ok: true,
  status: 200,
  json: async () => body
});
const fetch = async (url, options = {}) => {
  if (url.endsWith("/_api/web?$select=Url,Id")) {
    return response({Url: pin.site, Id: "site-id"});
  }
  if (url.includes("/GetFileByServerRelativeUrl(") && url.includes("/ParentList?")) {
    return response({Id: pin.list_id});
  }
  if (url.includes("$select=CheckOutType")) return response({CheckOutType: checkedOut ? 0 : 2});
  if (url.includes("/GetFileByServerRelativeUrl(")) return response({ID: pin.item_id});
  if (url.includes("/currentuser")) {
    return response({Id: 17, LoginName: "account-a", Email: "account-a"});
  }
  if (url.endsWith("/contextinfo")) return response({FormDigestValue: "digest"});
  if (url.includes("/_api/sitepages/pages(42)?")) {
    return response({
      Version: saved || checkedOut ? "7.1" : "7.0",
      IsPageCheckedOutToCurrentUser: checkedOut,
      PageLayoutType: "Article",
      Title: "Example",
      ...(mode === "missing-topic" && saved ? {} : {TopicHeader: mode === "topic" && saved ? "changed" : saved ? null : "Synthetic topic"}),
      ...(mode === "missing-banner" && saved ? {} : {BannerImageUrl: mode === "banner" && saved ? "/changed.png" : saved ? null : "/banner.png"}),
      Description: saved && mode === "description" ? "Changed" : "Description",
      CanvasContent1: saved ? liveCanvas : canvas,
      LayoutWebpartsContent:
        saved ? (changedAfterSave ? sitePageLayout + "changed" : "[]") : sitePageLayout
    });
  }
  if (url.endsWith("/checkoutpage")) {
    checkedOut = true;
    return response({});
  }
  if (url.endsWith("/savepageasdraft")) {
    savePayload = JSON.parse(options.body || "{}");
    if (savePayload.LayoutWebpartsContent !== "[]") {
      return {
        ok: false,
        status: 500,
        clone: () => ({
          json: async () => ({error: {code: "layout.notSupported"}})
        })
      };
    }
    saved = true;
    checkedOut = false;
    return response({});
  }
  if (url.includes("/versions?")) {
    return response({value: [{
      VersionLabel: saved || checkedOut ? "7.1" : "7.0",
      Created: "2026-12-12T00:00:00Z"
    }]});
  }
  if (url.includes("/items(42)?")) {
    return response({
      Title: "Example",
      Description: "Description",
      FileRef: "/sites/demo/SitePages/Example.aspx",
      FileLeafRef: "Example.aspx",
      CanvasContent1: canvas,
      LayoutWebpartsContent: listLayout,
      OData__UIVersionString: "7.0",
      CheckoutUser: null,
      File: {Name: "Example.aspx", CheckOutType: 2}
    });
  }
  throw new Error("unexpected URL " + url);
};
process.on("unhandledRejection", () => {});
vm.runInNewContext(source, {
  window: {
    location: {
      origin: "https://example.test",
      pathname: "/sites/demo/SitePages/Example.aspx"
    }
  },
  document: {
    createElement: () => ({
      click() {
        const text = decodeURIComponent(this.href.slice(this.href.indexOf(",") + 1));
        downloads.push(JSON.parse(text));
      },
      remove() {}
    })
  },
  fetch,
  console: {log() {}, warn() {}, error() {}},
  TextEncoder,
  crypto,
  setTimeout
}, {filename: "save.js"});
setTimeout(() => process.stdout.write(JSON.stringify({downloads, savePayload})), 1000);
"""
    completed = subprocess.run(
        [
            "node",
            "-e",
            script,
            "source",
            json.dumps(_pin()),
            list_layout,
            site_page_layout,
            str(changed_after_save).lower(),
            approved_canvas,
            live_canvas,
            canvas_mode,
        ],
        check=False,
        capture_output=True,
        text=True,
        input=source,
    )

    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    observation = result["downloads"][0]
    assert set(result["savePayload"]) == {
        "Title", "CanvasContent1", "LayoutWebpartsContent",
    }
    assert result["savePayload"]["LayoutWebpartsContent"] == "[]"
    if changed_after_save or canvas_mode in {
        "other-order", "content", "missing-settings", "duplicate-settings",
        "wrong-settings", "banner", "topic", "missing-banner", "missing-topic",
    }:
        if canvas_mode == "missing-settings":
            assert observation["outcome"] == "saved"
        else:
            assert observation["outcome"] == "failed"
            assert observation["step"] == "save"
    else:
        assert observation["outcome"] == "saved"
        assert observation["field_hashes"]["canvas"] == hashlib.sha256(live_canvas.encode()).hexdigest()
        assert "canvas_comparison_hash" not in observation
        if canvas_mode == "order":
            assert observation["field_hashes"]["canvas"] != hashlib.sha256(approved_canvas.encode()).hexdigest()
        assert observation["field_hashes"]["layout"] == hashlib.sha256(
            b"[]"
        ).hexdigest()
        assert observation["layout_fingerprint"] == hashlib.sha256(
            b"[]"
        ).hexdigest()


def _pin() -> dict[str, str]:
    return {
        "site": "https://example.test/sites/demo",
        "list_id": "site-pages",
        "item_id": "42",
        "file_name": "Example.aspx",
    }


def _save_source(
    live_login: str,
    *,
    include_field_hashes: bool = False,
    pinned_layout: str | None = None,
    expected_version: str = "7.0",
    canvas: str = "[]",
) -> str:
    del live_login
    template = (TEMPLATE_ROOT / "save.js").read_text(encoding="utf-8")
    payload = {
        "Title": "Example",
        "CanvasContent1": canvas,
        "LayoutWebpartsContent": "[]",
    }
    layout_fingerprint = hashlib.sha256(
        (pinned_layout or '{"sections":[]}').encode()
    ).hexdigest()
    payload_fingerprint = hashlib.sha256(_canonical_json(payload)).hexdigest()
    intent = {
        "intent_id": "intent-1",
        "operation": "save",
        "login": "account-a",
        "os_principal": "CONTOSO\\ved",
        "pin_epoch": 1,
        "expected_version": expected_version,
        "expires_at": "2099-12-12T00:00:00Z",
        "layout_fingerprint": layout_fingerprint,
        "payload_fingerprint": payload_fingerprint,
        "render_digest": "a" * 64,
    }
    if include_field_hashes:
        values = {
            "title": "Example",
            "topic": "",
            "banner": "",
            "description": "Description",
            "canvas": "[]",
            "layout": '{"sections":[]}',
        }
        intent["field_hashes"] = {
            key: hashlib.sha256(value.encode()).hexdigest()
            for key, value in values.items()
        }
    replacements = {
        "__VERTEX_PIN__": json.dumps(_pin()),
        "__VERTEX_EXPECTED_VERSION__": json.dumps(expected_version),
        "__VERTEX_RENDER_DIGEST__": json.dumps("a" * 64),
        "__VERTEX_PAYLOAD__": _canonical_json(payload).decode("utf-8"),
        "__VERTEX_INTENT__": json.dumps(intent),
    }
    for marker, value in replacements.items():
        template = template.replace(marker, value)
    return template
