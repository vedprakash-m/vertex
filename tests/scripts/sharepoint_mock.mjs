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
    this.pageState = {
      version: this.fixture("page-item-read.json")?.OData__UIVersionString || "1.0",
      checkedOut: false,
      layoutType: "Article",
      fields: {}
    };
    this.preCheckoutVersion = null;
    this.itemFields = new Map();
    this.bannerIdentity = null;
    this.scenario = "";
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

  currentUser() {
    const body = this.fixture("current-user.json") || {
      Id: 7,
      LoginName: "synthetic-operator",
      Title: "Operator"
    };
    const loginName = this.expectedLogin || body.LoginName || "synthetic-operator";
    return {
      ...body,
      Id: body.Id ?? "7",
      LoginName: loginName,
      Email: body.Email || `${loginName}@example.invalid`
    };
  }

  fixture(name) {
    if (this.fixturesRoot === null) return null;
    return JSON.parse(
      fs.readFileSync(path.join(this.fixturesRoot, name), "utf8")
    );
  }

  advancePageVersion() {
    const [major, minor = 0] = String(this.pageState.version)
      .split(".")
      .map(value => Number.parseInt(value, 10));
    this.pageState.version = `${major}.${minor + 1}`;
    this.capture.page.version = this.pageState.version;
  }

  sitePageBody() {
    const fixture = this.fixture("page-item-read.json") || {};
    const fields = this.pageState.fields;
    return {
      Version: this.pageState.version,
      IsPageCheckedOutToCurrentUser: this.pageState.checkedOut,
      PageLayoutType: this.pageState.layoutType,
      LockedBy: fields.LockedBy ?? null,
      Title: fields.Title ?? fixture.Title ?? "Provisional newsletter",
      TopicHeader: Object.hasOwn(fields, "TopicHeader") ? fields.TopicHeader : fixture.TopicHeader ?? "",
      BannerImageUrl: Object.hasOwn(fields, "BannerImageUrl") ? fields.BannerImageUrl : fixture.BannerImageUrl,
      Description: fields.Description ?? fixture.Description ?? "Synthetic mock page",
      CanvasContent1: fields.CanvasContent1 ?? fixture.CanvasContent1,
      LayoutWebpartsContent:
        fields.LayoutWebpartsContent ?? fixture.LayoutWebpartsContent
    };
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
    if (this.unavailableSelectedFields(target).length) {
      return {error: {code: "InvalidClientQueryException"}};
    }
    if (
      target.includes("GetFileByServerRelativeUrl") &&
      target.includes("$select=CheckOutType")
    ) {
      return {CheckOutType: this.pageState.checkedOut ? 0 : 2};
    }
    if (target.includes("GetFileByServerRelativeUrl")) {
      return this.fixture("pin-by-url.json") || {ID: 7};
    }
    if (target.includes("/versions?")) {
      return this.fixture("page-versions.json") || {value: []};
    }
    if (target.includes("/_api/sitepages/pages(")) {
      return this.fixture("site-page-read.json") || {
        Version: this.capture.page.version,
        IsPageCheckedOutToCurrentUser: false,
        LayoutWebpartsContent: "{}"
      };
    }
    if (target.includes("/currentuser")) {
      return this.currentUser();
    }
    if (target.includes("/_api/sitepages/pages(")) {
      return this.sitePageBody();
    }
    if (target.includes("/graph/next-page-1")) {
      const page = this.fixture("intake-index.json") || {value: []};
      const {"@odata.nextLink": _nextLink, ...lastPage} = page;
      return lastPage;
    }
    if (target.includes("/items/") && target.includes("$expand=fields")) {
      const item = this.fixture("intake-item.json") || this.capture;
      const match = target.match(/\/items\/([^/?]+)/);
      if (match) {
        const id = decodeURIComponent(match[1]);
        return {...item, id, fields: {...item.fields, id}};
      }
      return item;
    }
    if (target.includes("/items?")) {
      if (!target.includes("$expand=fields")) {
        throw new Error("MOCK INTAKE INDEX: fields expansion is required");
      }
      const page = this.fixture("intake-index.json") || {value: []};
      return {
        ...page,
        "@odata.nextLink": `${this.capture.page.site}/graph/next-page-1`
      };
    }
    if (target.includes("/analytics/allTime")) {
      return this.fixture("analytics-all-time.json") || {value: []};
    }
    if (target.includes("/getActivitiesByInterval")) {
      return this.fixture(
        target.includes("interval='week'")
          ? "analytics-window.json"
          : "analytics-interval.json"
      ) || {value: []};
    }
    return this.fixture("page-item-read.json") || this.capture;
  }

  async fetch(url, options = {}) {
    const method = String(options.method || "GET").toUpperCase();
    this.requests.push({ method, url });
    if (method !== "GET") this.writes.push({
      method, url, ...(options.body ? {body: JSON.parse(options.body)} : {}),
    });
    const path = String(url);
    let body;
    if (path.includes("/_api/site?$select=Id")) {
      body = {Id: this.bannerIdentity?.siteId || "synthetic-site"};
    } else if (path.includes("/_api/web?$select=Id")) {
      body = {Id: this.bannerIdentity?.webId || "synthetic-web", Url: this.capture.page.site};
    } else if (path.includes("/_api/web?$select=Url,Id")) {
      body = {Url: this.capture.page.site, Id: this.bannerIdentity?.webId || "synthetic-web"};
    } else if (path.includes("GetFileByServerRelativeUrl") && path.includes("$select=UniqueId")) {
      body = {UniqueId: this.bannerIdentity?.uniqueId};
    } else if (path.includes("GetFileByServerRelativeUrl") && path.includes("/ParentList?")) {
      body = {Id: path.includes("SiteAssets") ? this.bannerIdentity?.listId : this.capture.page.listId};
    } else if (
      path.includes("GetFileByServerRelativeUrl") &&
      path.includes("$select=CheckOutType")
    ) {
      body = {CheckOutType: this.pageState.checkedOut ? 0 : 2,
        LockedByUser: this.scenario === "locked" ? {Id: 99} : null};
    } else if (
      path.includes("GetFileByServerRelativeUrl")
    ) {
      body = {ID: this.capture.page.itemId};
    } else if (
      path.includes("/lists(guid'") &&
      path.endsWith("?$select=Id")
    ) {
      const match = path.match(/lists\(guid'([^']+)'\)\?/i);
      body = {Id: match?.[1] || this.capture.page.listId};
    } else if (this.unavailableSelectedFields(path).length) {
      return {
        ok: false,
        status: 400,
        url,
        clone: () => ({
          json: async () => ({
            error: {code: "InvalidClientQueryException"}
          })
        }),
        json: async () => ({
          error: {code: "InvalidClientQueryException"}
        }),
        text: async () => JSON.stringify({
          error: {code: "InvalidClientQueryException"}
        })
      };
    }
    if (body !== undefined) {
      return {
        ok: true,
        status: 200,
        url,
        clone: () => ({json: async () => body}),
        json: async () => body,
        text: async () => JSON.stringify(body)
      };
    }
    const saveFields = new Set([
      "Title",
      "CanvasContent1",
      "LayoutWebpartsContent"
    ]);
    const saveWrite = method === "POST" && path.includes("/savepageasdraft");
    const checkoutWrite = method === "POST" && path.includes("/checkoutpage");
    const discardWrite = method === "POST" && path.includes("/discardpage");
    const articleWrite = method === "POST" && path.includes("/validateUpdateListItem");
    if (checkoutWrite) {
      this.preCheckoutVersion = this.pageState.version;
      this.advancePageVersion();
      this.pageState.checkedOut = true;
      body = {};
    } else if (discardWrite) {
      if (this.preCheckoutVersion !== null) {
        this.pageState.version = this.preCheckoutVersion;
      }
      this.pageState.checkedOut = false;
      body = {};
    } else if (saveWrite) {
      const fields = JSON.parse(options.body || "{}");
      const unknown = Object.keys(fields).filter(name => !saveFields.has(name));
      if (unknown.length) {
        return {
          ok: false,
          status: 400,
          url,
          clone: () => ({
            json: async () => ({
              error: {code: "UnknownField"}
            })
          }),
          json: async () => ({error: {code: "UnknownField"}}),
          text: async () => JSON.stringify({error: {code: "UnknownField"}})
        };
      }

      this.itemFields.set("saved", fields);
      this.pageState.fields = {
        ...this.pageState.fields, ...fields, BannerImageUrl: null, TopicHeader: null,
      };
      if (this.scenario === "drift") this.pageState.fields.CanvasContent1 = "[]";
      if (this.scenario === "locked") this.pageState.fields.LockedBy = "another-user";
      this.advancePageVersion();
      this.pageState.checkedOut = false;
      body = fields;
    } else if (articleWrite) {
      const fields = JSON.parse(options.body || "{}").formValues || [];
      if (this.scenario === "field-error") body = {value: [{ErrorMessage: "rejected"}]};
      else if (this.scenario === "http-error") return {
        ok: false, status: 500, url, clone: () => ({json: async () => ({error: {code: "article.failed"}})}),
        json: async () => ({error: {code: "article.failed"}}),
      };
      else body = {value: []};
      if (fields.some(field => field.FieldName === "PageLayoutType" && field.FieldValue === "Article")) {
        if (!["field-error", "http-error"].includes(this.scenario)) {
          this.pageState.layoutType = "Article";
          this.advancePageVersion();
        }
      }
    } else if (path.includes("/_api/sitepages/pages(")) {
      body = this.sitePageBody();
    } else if (path.includes("/versions?")) {
      body = {value: [{VersionLabel: this.pageState.version, Created: "2026-12-12T00:00:00Z"}]};
    } else if (path.includes("/analytics/allTime")) {
      body = this.fixture("analytics-all-time.json") || { value: [] };
    } else if (path.includes("/getActivitiesByInterval")) {
      body = this.fixture(
        path.includes("interval='week'")
          ? "analytics-window.json"
          : "analytics-interval.json"
      ) || { value: [] };
    } else if (path.includes("/currentuser")) {
      const current = this.currentUser();
      body = {...current, d: {...current}};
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
      body = {
        d: fields, ...fields,
        File: {Name: this.capture.page.fileName, CheckOutType: 2},
        FileLeafRef: this.capture.page.fileName,
        ...this.pageState.fields,
      };
    } else {
      body = this.fixture("page-item-read.json") || {
        Title: "Provisional newsletter",
        Description: "Synthetic mock page",
        FileRef: "/sites/example/SitePages/Issue-7.aspx",
        FileLeafRef: "Issue-7.aspx",
        CanvasContent1: "<p>Provisional</p>",
        LayoutWebpartsContent: JSON.stringify([{
          id: "synthetic-title",
          position: {zoneIndex: 1},
          webPartData: {
            title: "Banner",
            properties: {
              title: "Provisional newsletter",
              topicHeader: "Synthetic topic",
              layoutType: "FullWidthImage",
              textAlignment: "Left",
              showTopicHeader: true,
              showPublishDate: false,
              imageSource: ""
            }
          }
        }]),
        OData__UIVersionString: "1.0",
        CheckoutUser: null,
        File: {Name: "Issue-7.aspx", CheckOutType: 2}
      };
    }
    return {
      ok: true,
      status: 200,
      url,
      clone: () => ({json: async () => body}),
      json: async () => body,
      text: async () => JSON.stringify(body)
    };
  }

  unavailableSelectedFields(url) {
    const match = String(url).match(/[?&]\$select=([^&]+)/i);
    if (!match) return [];
    const selected = new Set(
      decodeURIComponent(match[1]).split(",").map(value => value.trim())
    );
    return ["ModerationStatus"].filter(field => selected.has(field));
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
