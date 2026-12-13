import fs from "node:fs";
import path from "node:path";

export class SharePointMock {
  constructor(fixturesRoot = null) {
    this.provisional = true;
    this.requests = [];
    this.writes = [];
    this.fixturesRoot = fixturesRoot;
    this.capture = {
      schema_version: "1.0",
      page: {
        site: "https://acme.invalid/teams/example",
        listId: "00000000-0000-0000-0000-000000000001",
        itemId: "7",
        fileName: this.fixture("page-item-read.json")?.FileLeafRef || "Issue-7.aspx",
        version: "1.0",
        signedInLogin: "synthetic-operator"
      }
    };
    this.downloads = [];
    this.expectedLogin = null;
    this.itemFields = new Map();
    this.anchor = {
      click: () => this.downloads.push({name: this.anchor.download}),
      remove: () => {}
    };
  }

  configureGeneratedPlan(plan) {
    this.capture.page.site = String(plan?.site || plan?.target?.site || this.capture.page.site);
    this.capture.page.listId = String(
      plan?.list_id || plan?.target?.list_id || this.capture.page.listId
    );
    this.expectedLogin = plan?.login || null;
  }

  fixture(name) {
    if (this.fixturesRoot === null) return null;
    return JSON.parse(
      fs.readFileSync(path.join(this.fixturesRoot, name), "utf8")
    );
  }

  async goto(url) {
    this.requests.push({ method: "GET", url });
    this.body = this.bodyFor(url);
    return url;
  }

  locator() {
    return {
      innerText: async () => JSON.stringify(this.body || this.capture),
      body: async () => JSON.stringify(this.body || this.capture)
    };
  }

  bodyFor(url) {
    const target = String(url);
    if (target.includes("GetFileByServerRelativeUrl")) {
      return this.fixture("pin-by-url.json") || {ID: 7};
    }
    if (target.includes("/versions?")) {
      return this.fixture("page-versions.json") || {value: []};
    }
    if (target.includes("/currentuser")) {
      return this.fixture("current-user.json") || this.capture;
    }
    if (target.includes("/analytics/allTime")) {
      return this.fixture("analytics-all-time.json") || {value: []};
    }
    if (target.includes("/getActivitiesByInterval")) {
      return this.fixture("analytics-interval.json") || {value: []};
    }
    return this.fixture("page-item-read.json") || this.capture;
  }

  async fetch(url, options = {}) {
    const method = String(options.method || "GET").toUpperCase();
    this.requests.push({ method, url });
    if (method !== "GET") this.writes.push({ method, url });
    const path = String(url);
    let body;
    if (path.includes("/versions?")) {
      body = this.fixture("page-versions.json") || { value: [] };
    } else if (path.includes("/analytics/allTime")) {
      body = this.fixture("analytics-all-time.json") || { value: [] };
    } else if (path.includes("/getActivitiesByInterval")) {
      body = this.fixture("analytics-interval.json") || { value: [] };
    } else if (path.includes("/currentuser")) {
      const loginName = this.expectedLogin || "synthetic-operator";
      body = this.fixture("current-user.json") || {
        Id: 7,
        LoginName: loginName,
        Email: "synthetic-operator",
        Title: "Operator"
      };
      if (this.expectedLogin) {
        body = {...body, LoginName: loginName, d: {LoginName: loginName}};
      }
    } else if (path.includes("/contextinfo")) {
      body = {
        FormDigestValue: "provisional-digest",
        d: {
          GetContextWebInformation: {
            FormDigestValue: "provisional-digest"
          }
        }
      };
    } else if (method === "POST" && path.includes("/items(") && options.body) {
      const fields = JSON.parse(options.body);
      this.itemFields.set(path, fields);
      body = {...fields, d: fields};
    } else if (method === "GET" && path.includes("/items(")) {
      const fields = this.itemFields.get(path.split("?")[0]) || {};
      body = {d: fields, ...fields};
    } else {
      body = this.fixture("page-item-read.json") || {
        Title: "Provisional newsletter",
        Description: "Synthetic mock page",
        FileRef: "/sites/example/SitePages/Issue-7.aspx",
        FileLeafRef: "Issue-7.aspx",
        CanvasContent1: "<p>Provisional</p>",
        LayoutWebpartsContent: null,
        OData__UIVersionString: "1.0",
        CheckoutUser: null,
        ModerationStatus: 0,
        File: {Name: "Issue-7.aspx", CheckOutType: 2}
      };
    }
    return {
      ok: true,
      status: 200,
      url,
      json: async () => body,
      text: async () => JSON.stringify(body)
    };
  }

  createElement() {
    return this.anchor;
  }

  createDocument() {
    return {
      createElement: () => this.createElement(),
      body: {
        appendChild: () => {}
      }
    };
  }

  applyHandoff(handoff) {
    const action = String(handoff?.type || "unknown");
    const target = String(handoff?.target || this.capture.page.fileName);
    this.writes.push({ method: "UI", action, target });
    return { action, target, provisional: this.provisional };
  }
}
