const PIN = __VERTEX_PIN__;
const EXPECTED_VERSION = __VERTEX_EXPECTED_VERSION__;
const RENDER_DIGEST = __VERTEX_RENDER_DIGEST__;
const PAYLOAD = __VERTEX_PAYLOAD__;

(async () => {
  const site = PIN.site.replace(/\/+$/, "");
  const siteUrl = new URL(site);
  if (window.location.origin !== siteUrl.origin) {
    throw new Error("SharePoint target origin differs from the active tab.");
  }
  if (!window.location.pathname.toLowerCase().includes(String(PIN.file_name).toLowerCase())) {
    throw new Error("SharePoint target file differs from the pinned page.");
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
  const pageEndpoint = `${site}/_api/sitepages/pages(${PIN.item_id})`;
  const listItemEndpoint =
    `${site}/_api/web/lists(guid'${PIN.list_id}')/items(${PIN.item_id})`;
  const readState = async () => {
    const [item, versionsResult] = await Promise.all([
      get(
        `${listItemEndpoint}?$expand=File&$select=Title,Description,FileRef,FileLeafRef,` +
        "CanvasContent1,LayoutWebpartsContent,OData__UIVersionString," +
        "CheckoutUser/Title,ModerationStatus,File/Name,File/CheckOutType"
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
      const metrics = await get(`${pageEndpoint}/analytics`);
      analytics = {
        views_daily: metrics.views_daily ?? null,
        unique_viewers_daily: metrics.unique_viewers_daily ?? null,
        unique_viewers_lifetime: metrics.unique_viewers_lifetime ?? null,
      };
    } catch (_error) {
      analytics = {
        views_daily: null,
        unique_viewers_daily: null,
        unique_viewers_lifetime: null,
      };
    }
    return {
      item,
      latestPublished,
      newestVersion,
      analytics,
    };
  };
  const assertTarget = (state) => {
    const item = state.item;
    if (
      String(item.File?.Name || item.FileLeafRef) !== String(PIN.file_name)
    ) {
      throw new Error("SharePoint file name differs from the pinned page.");
    }
    if (String(item.OData__UIVersionString) !== String(EXPECTED_VERSION)) {
      throw new Error("SharePoint version differs from the expected version.");
    }
    return state;
  };

  const before = assertTarget(await readState());
  if (before.item.CheckoutUser || before.item.File?.CheckOutType !== 2) {
    throw new Error("SharePoint page is already checked out.");
  }

  const currentUser = await request(
    `${site}/_api/web/currentuser?$select=Id,LoginName,Title`
  ).then((response) => response.json());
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

  const checkedOut = assertTarget(await readState());
  if (
    checkedOut.item.CheckoutUser?.Title !== currentUser.Title ||
    checkedOut.item.File?.CheckOutType === 2
  ) {
    throw new Error("SharePoint checkout was not established.");
  }
  await request(`${pageEndpoint}/savepageasdraft`, {
    method: "POST",
    headers: postHeaders,
    body: JSON.stringify(PAYLOAD),
  });

  const after = await readState();
  const currentVersion = String(after.item.OData__UIVersionString);
  const observation = {
    schema_version: "1.0",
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
