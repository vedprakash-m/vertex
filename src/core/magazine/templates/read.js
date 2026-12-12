(() => {
  "use strict";
  const context = window._spPageContextInfo;
  if (!context) throw new Error("SharePoint page context is unavailable.");
  const get = async url => {
    const response = await fetch(url, {
      credentials: "include",
      headers: {Accept: "application/json;odata=nometadata", "X-Requested-With": "XMLHttpRequest"}
    });
    if (!response.ok) throw new Error(`SharePoint read failed: ${response.status}`);
    return response.json();
  };
  const required = (value, name) => {
    if (value === undefined || value === null || value === "") {
      throw new Error(`SharePoint page context is missing ${name}.`);
    }
    return value;
  };
  const compareVersions = (left, right) => {
    const a = String(left || "").split(".").map(Number);
    const b = String(right || "").split(".").map(Number);
    for (let i = 0; i < Math.max(a.length, b.length); i += 1) {
      if ((a[i] || 0) !== (b[i] || 0)) return (a[i] || 0) - (b[i] || 0);
    }
    return 0;
  };
  const providerComplete = row => {
    const incomplete = row?.incompleteData;
    return incomplete !== true &&
      !(incomplete && (incomplete.access === true || incomplete.all === true));
  };
  const providerRows = result => (
    Array.isArray(result?.value)
      ? result.value
      : Array.isArray(result?.intervals)
        ? result.intervals
        : []
  );
  const download = value => {
    const blob = new Blob([`${JSON.stringify(value, null, 2)}\n`], {type: "application/json"});
    const anchor = document.createElement("a");
    anchor.href = URL.createObjectURL(blob);
    anchor.download = "newsletter-readback.json";
    document.body.appendChild(anchor);
    anchor.click();
    URL.revokeObjectURL(anchor.href);
    anchor.remove();
  };
  return (async () => {
    const site = required(context.webAbsoluteUrl, "webAbsoluteUrl");
    const listId = required(context.pageListId, "pageListId");
    const itemId = required(context.pageItemId, "pageItemId");
    const itemPath = `${site}/_api/web/lists(guid'${listId}')/items(${itemId})`;
    const item = await get(
      `${itemPath}?$expand=CheckoutUser&$select=Title,Description,FileRef,FileLeafRef,CanvasContent1,` +
      "LayoutWebpartsContent,OData__UIVersionString,CheckoutUser/Id,CheckoutUser/Title,ModerationStatus"
    );
    const versions = (await get(`${itemPath}/versions?$select=VersionLabel,Created`)).value || [];
    const latestPublished = versions
      .filter(row => String(row.VersionLabel).endsWith(".0"))
      .sort((left, right) => compareVersions(left.VersionLabel, right.VersionLabel))
      .at(-1) || null;
    const currentVersion = required(item.OData__UIVersionString, "page version");
    const newestVersion = versions.map(row => row.VersionLabel).filter(Boolean).sort(compareVersions).at(-1);
    let analytics = {
      views_daily: null, unique_viewers_daily: null, unique_viewers_lifetime: null
    };
    try {
      const [lifetime, interval] = await Promise.all([
        get(
          `${site}/_api/v2.1/sites/root/lists/${String(listId).replace(/[{}]/g, "")}/items/` +
          `${itemId}/driveItem/analytics/allTime`
        ),
        get(
          `${site}/_api/v2.1/sites/root/lists/${String(listId).replace(/[{}]/g, "")}/items/` +
          `${itemId}/driveItem/getActivitiesByInterval`
        )
      ]);
      const lifetimeRows = Array.isArray(lifetime?.value)
        ? lifetime.value
        : lifetime ? [lifetime] : [];
      const lifetimeRow = lifetimeRows[lifetimeRows.length - 1];
      const daily = providerRows(interval).map(row => ({
        interval: String(row.startDateTime || row.intervalStart || row.date || "")
          .slice(0, 10),
        views: row.access?.actionCount,
        unique_viewers: row.access?.actorCount,
        complete: providerComplete(row)
      })).filter(row => row.interval);
      analytics = {
        views_daily: daily
          .filter(row => Number.isInteger(row.views))
          .map(row => ({
            interval: row.interval, value: row.views, complete: row.complete
          })),
        unique_viewers_daily: daily
          .filter(row => Number.isInteger(row.unique_viewers))
          .map(row => ({
            interval: row.interval,
            value: row.unique_viewers,
            complete: row.complete
          })),
        unique_viewers_lifetime: Number.isInteger(lifetimeRow?.access?.actorCount)
          ? {
              interval: "lifetime",
              value: lifetimeRow.access.actorCount,
              complete: providerComplete(lifetimeRow)
            }
          : null,
        errors: []
      };
    } catch (_error) {
      analytics.errors = ["analytics unavailable"];
    }
    download({
      schema_version: "1.0",
      observation_id: crypto.randomUUID(),
      observed_at: new Date().toISOString(),
      page: {site, list_id: listId, item_id: String(itemId), file_name: required(item.FileLeafRef, "file name")},
      page_version: currentVersion,
      has_newer_draft: newestVersion ? compareVersions(newestVersion, currentVersion) > 0 : false,
      publication: {
        published_version: String(currentVersion).endsWith(".0") ? currentVersion : null,
        latest_published_version: latestPublished?.VersionLabel ?? null,
        published_at: latestPublished?.Created ?? null,
        approved: item.ModerationStatus == null ? null : item.ModerationStatus === 0
      },
      checkout: item.CheckoutUser
        ? {id: String(item.CheckoutUser.Id), title: item.CheckoutUser.Title}
        : null,
      payload: {
        title: item.Title || "",
        description: item.Description || "",
        canvas: item.CanvasContent1 || "",
        layout: item.LayoutWebpartsContent || null
      },
      analytics
    });
  })();
})();
