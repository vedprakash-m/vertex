const PIN = __VERTEX_PIN__;
const EXPECTED_VERSION = __VERTEX_EXPECTED_VERSION__;
const RENDER_DIGEST = __VERTEX_RENDER_DIGEST__;
const PAYLOAD = __VERTEX_PAYLOAD__;
const INTENT = __VERTEX_INTENT__;

(async () => {
  const site = PIN.site.replace(/\/+$/, "");
  const siteUrl = new URL(site);
  if (window.location.origin !== siteUrl.origin) {
    throw new Error("SharePoint target origin differs from the active tab.");
  }
  const pageContext = window._spPageContextInfo;
  if (!pageContext) {
    throw new Error("SharePoint page context is unavailable.");
  }
  const normalizeGuid = value => String(value || "").replace(/[{}]/g, "").toLowerCase();
  if (
    pageContext.webAbsoluteUrl?.replace(/\/+$/, "").toLowerCase() !== site.toLowerCase() ||
    normalizeGuid(pageContext.pageListId) !== normalizeGuid(PIN.list_id) ||
    String(pageContext.pageItemId) !== String(PIN.item_id) ||
    !window.location.pathname.toLowerCase().includes(String(PIN.file_name).toLowerCase())
  ) {
    throw new Error("SharePoint tab context differs from the pinned page.");
  }
  if (INTENT.operation !== "save" || INTENT.expected_version !== EXPECTED_VERSION) {
    throw new Error("SharePoint save intent differs from the expected operation.");
  }
  if (Date.parse(INTENT.expires_at) <= Date.now()) {
    throw new Error("SharePoint save intent has expired.");
  }

  const request = async (url, options = {}) => {
    const response = await fetch(url, {
      credentials: "same-origin",
      headers: {
        Accept: "application/json;odata=nometadata",
        ...(options.body ? {"Content-Type": "application/json;odata=nometadata"} : {}),
        ...(options.headers || {}),
      },
      ...options,
    });
    if (!response.ok) {
      throw new Error(`SharePoint request failed: ${response.status}`);
    }
    return response;
  };
  const get = async (url) => (await request(url)).json();
  const compareVersions = (left, right) => {
    const a = String(left || "").split(".").map(Number);
    const b = String(right || "").split(".").map(Number);
    for (let index = 0; index < Math.max(a.length, b.length); index += 1) {
      if ((a[index] || 0) !== (b[index] || 0)) {
        return (a[index] || 0) - (b[index] || 0);
      }
    }
    return 0;
  };
  const fingerprint = async value => {
    const bytes = new TextEncoder().encode(value);
    const digest = await crypto.subtle.digest("SHA-256", bytes);
    return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
  };
  const pageEndpoint = `${site}/_api/sitepages/pages(${PIN.item_id})`;
  const listItemEndpoint =
    `${site}/_api/web/lists(guid'${PIN.list_id}')/items(${PIN.item_id})`;
  const readState = async () => {
    const [item, versionsResult] = await Promise.all([
      get(
        `${listItemEndpoint}?$expand=CheckoutUser,File&$select=Title,Description,FileRef,FileLeafRef,` +
        "CanvasContent1,LayoutWebpartsContent,OData__UIVersionString," +
        "CheckoutUser/Id,CheckoutUser/Title,ModerationStatus,File/Name,File/CheckOutType"
      ),
      get(`${listItemEndpoint}/versions?$select=VersionLabel,Created`),
    ]);
    const versions = versionsResult.value || [];
    const latestPublished = versions
      .filter((row) => String(row.VersionLabel).endsWith(".0"))
      .sort((left, right) => compareVersions(left.VersionLabel, right.VersionLabel))
      .at(-1) || null;
    const newestVersion = versions
      .map((row) => row.VersionLabel)
      .filter(Boolean)
      .sort(compareVersions)
      .at(-1);
    let analytics = {
      views_daily: null,
      unique_viewers_daily: null,
      unique_viewers_lifetime: null,
    };
    try {
      const [lifetime, interval] = await Promise.all([
        get(
          `${site}/_api/v2.1/sites/root/lists/${normalizeGuid(PIN.list_id)}/items/` +
          `${PIN.item_id}/driveItem/analytics/allTime`
        ),
        get(
          `${site}/_api/v2.1/sites/root/lists/${normalizeGuid(PIN.list_id)}/items/` +
          `${PIN.item_id}/driveItem/getActivitiesByInterval`
        ),
      ]);
      const rows = Array.isArray(interval?.value)
        ? interval.value
        : Array.isArray(interval?.intervals)
          ? interval.intervals
          : [];
      const complete = row => row?.incompleteData !== true;
      const daily = rows.map(row => ({
        interval: String(row.startDateTime || row.intervalStart || row.date || "").slice(0, 10),
        views: row.access?.actionCount,
        unique_viewers: row.access?.actorCount,
        complete: complete(row),
      })).filter(row => row.interval);
      const lifetimeRows = Array.isArray(lifetime?.value)
        ? lifetime.value
        : lifetime ? [lifetime] : [];
      const lifetimeRow = lifetimeRows[lifetimeRows.length - 1];
      analytics = {
        views_daily: daily.filter(row => Number.isInteger(row.views)).map(row => ({
          interval: row.interval, value: row.views, complete: row.complete,
        })),
        unique_viewers_daily: daily
          .filter(row => Number.isInteger(row.unique_viewers))
          .map(row => ({
            interval: row.interval,
            value: row.unique_viewers,
            complete: row.complete,
          })),
        unique_viewers_lifetime: Number.isInteger(lifetimeRow?.access?.actorCount)
          ? {
              interval: "lifetime",
              value: lifetimeRow.access.actorCount,
              complete: complete(lifetimeRow),
            }
          : null,
        errors: [],
      };
    } catch (_error) {
      analytics = {
        views_daily: null,
        unique_viewers_daily: null,
        unique_viewers_lifetime: null,
        errors: ["analytics unavailable"],
      };
    }
    return {
      item,
      latestPublished,
      newestVersion,
      analytics,
    };
  };
  const assertIdentity = (state) => {
    const item = state.item;
    if (
      String(item.File?.Name || item.FileLeafRef) !== String(PIN.file_name)
    ) {
      throw new Error("SharePoint file name differs from the pinned page.");
    }
    return state;
  };
  const assertTarget = async (state) => {
    assertIdentity(state);
    const item = state.item;
    if (String(item.OData__UIVersionString) !== String(EXPECTED_VERSION)) {
      throw new Error("SharePoint version differs from the expected version.");
    }
    const layout = item.LayoutWebpartsContent == null
      ? ""
      : String(item.LayoutWebpartsContent);
    if (await fingerprint(layout) !== INTENT.layout_fingerprint) {
      throw new Error("SharePoint layout differs from the pinned layout.");
    }
    return state;
  };

  const before = await assertTarget(await readState());
  if (before.item.CheckoutUser || before.item.File?.CheckOutType !== 2) {
    throw new Error("SharePoint page is already checked out.");
  }

  const currentUser = await request(
    `${site}/_api/web/currentuser?$select=Id,LoginName,Title,Email`
  ).then((response) => response.json());
  const principal = String(INTENT.principal).toLowerCase();
  if (
    principal !== String(currentUser.LoginName || "").toLowerCase() &&
    principal !== String(currentUser.Email || "").toLowerCase()
  ) {
    throw new Error("SharePoint signed-in principal differs from the save intent.");
  }
  if (
    INTENT.render_digest !== RENDER_DIGEST ||
    await fingerprint(JSON.stringify(PAYLOAD)) !== INTENT.payload_fingerprint
  ) {
    throw new Error("SharePoint save payload differs from the save intent.");
  }
  const context = await request(`${site}/_api/contextinfo`, {
    method: "POST",
    headers: {Accept: "application/json;odata=nometadata"},
  });
  const digest = (await context.json()).FormDigestValue;
  const postHeaders = {
    Accept: "application/json;odata=nometadata",
    "Content-Type": "application/json;odata=nometadata",
    "X-RequestDigest": digest,
  };
  await request(`${pageEndpoint}/checkoutpage`, {method: "POST", headers: postHeaders});

  const checkedOut = await assertTarget(await readState());
  if (
    String(checkedOut.item.CheckoutUser?.Id) !== String(currentUser.Id) ||
    checkedOut.item.File?.CheckOutType === 2
  ) {
    throw new Error("SharePoint checkout was not established.");
  }
  await request(`${pageEndpoint}/savepageasdraft`, {
    method: "POST",
    headers: postHeaders,
    body: JSON.stringify({
      ...PAYLOAD,
      LayoutWebpartsContent: checkedOut.item.LayoutWebpartsContent || "",
    }),
  });

  const after = assertIdentity(await readState());
  const currentVersion = String(after.item.OData__UIVersionString);
  const outcome = compareVersions(currentVersion, EXPECTED_VERSION) > 0
    ? "match"
    : "no_change";
  if (outcome === "no_change") {
    console.warn("SharePoint save reported as no change.");
  }
  const observation = {
    schema_version: "1.0",
    intent_id: INTENT.intent_id,
    pin_epoch: INTENT.pin_epoch,
    outcome,
    observation_id: crypto.randomUUID(),
    observed_at: new Date().toISOString(),
    page: {...PIN, item_id: String(PIN.item_id)},
    page_version: currentVersion,
    has_newer_draft: after.newestVersion
      ? compareVersions(after.newestVersion, currentVersion) > 0
      : false,
    publication: {
      published_version: currentVersion.endsWith(".0") ? currentVersion : null,
      latest_published_version: after.latestPublished?.VersionLabel ?? null,
      published_at: after.latestPublished?.Created ?? null,
      approved: after.item.ModerationStatus == null
        ? null
        : after.item.ModerationStatus === 0,
    },
    checkout: after.item.CheckoutUser?.Title ?? null,
    payload: {
      title: after.item.Title || "",
      description: after.item.Description || "",
      layout: after.item.LayoutWebpartsContent || "",
      canvas: after.item.CanvasContent1 || "",
    },
    analytics: after.analytics,
    payload_fingerprint: await fingerprint(JSON.stringify(PAYLOAD)),
    layout_fingerprint: await fingerprint(after.item.LayoutWebpartsContent || ""),
    render_digest: RENDER_DIGEST,
  };
  const blob = new Blob([JSON.stringify(observation, null, 2) + "\n"], {
    type: "application/json",
  });
  const download = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = download;
  link.download = `magazine-draft-${observation.observation_id}.json`;
  link.click();
  URL.revokeObjectURL(download);
  return observation;
})().catch((error) => {
  console.error(error);
  throw error;
});
