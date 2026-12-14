__VERTEX_READ_CORE__

const PLAN = __VERTEX_PLAN__;
(async () => {
  const responses = [];
  let resolvedItemId = String(PLAN.target.item_id || "");
  let operations = 0;
  const visit = async (urlKey, url) => {
    let sitePagePolls = 0;
    while (true) {
      operations += 1;
      if (operations > 256) throw new Error("Read exceeds the 256-operation budget.");
      const response = await fetch(url, {
        method: "GET",
        credentials: "same-origin",
        headers: {
          Accept: "application/json;odata=nometadata"
        }
      });
      const body = await response.text();
      const parsed = VERTEX_READ_CORE.parseResponse(
        urlKey,
        response.url || window.location.href,
        body,
        PLAN.target.site
      );
      const bodyValue = parsed.body?.d || parsed.body;
      if (
        parsed.outcome === "ok" &&
        urlKey === "site-page" &&
        typeof PLAN.target.expected_version === "string" &&
        (
          String(bodyValue?.Version ?? "") !== PLAN.target.expected_version ||
          bodyValue?.IsPageCheckedOutToCurrentUser === true
        ) &&
        sitePagePolls < 4
      ) {
        sitePagePolls += 1;
        await new Promise(resolve => setTimeout(resolve, 250));
        continue;
      }
      responses.push(parsed);
      return parsed;
    }
  };
  for (const entry of PLAN.urls) {
    let parsed = await visit(
      entry.url_key,
      entry.url.replace("{item}", resolvedItemId)
    );
    if (entry.url_key === "pin-resolve" && parsed.outcome === "ok") {
      resolvedItemId = String(parsed.body.ID || parsed.body.Id || parsed.body.id || "");
    }
    while (
      entry.url_key === "intake-index" &&
      parsed.outcome === "ok" &&
      parsed.body?.["@odata.nextLink"]
    ) {
      parsed = await visit("intake-index", parsed.body["@odata.nextLink"]);
    }
  }
  const summary = VERTEX_READ_CORE.summarize(
    PLAN.purpose,
    PLAN,
    responses,
    new Date().toISOString()
  );
  const text = JSON.stringify(summary, null, 2) + "\n";
  const link = document.createElement("a");
  link.href = (
    `data:application/json;charset=utf-8,${encodeURIComponent(text)}`
  );
  link.download = `vertex-read-${PLAN.read_id}.json`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  console.log(
    `VERTEX RESULT: OK. Tell the agent: read ${PLAN.read_id} downloaded`
  );
  return summary;
})().catch(error => {
  console.error(error);
  throw error;
});
