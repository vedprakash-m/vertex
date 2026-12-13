__VERTEX_READ_CORE__

const PLAN = __VERTEX_PLAN__;
(async () => {
  const responses = [];
  let resolvedItemId = String(PLAN.target.item_id || "");
  let operations = 0;
  const visit = async (urlKey, url) => {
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
    responses.push(parsed);
    return parsed;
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
  const download = (filename, value) => {
    const bytes = JSON.stringify(value, null, 2) + "\n";
    if (new Blob([bytes]).size > 256 * 1024) {
      throw new Error("Read evidence exceeds the 256 KB download budget.");
    }
    const blob = new Blob([bytes], {type: "application/json"});
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    URL.revokeObjectURL(link.href);
    link.remove();
  };
  const blob = new Blob(
    [JSON.stringify(summary, null, 2) + "\n"],
    {type: "application/json"}
  );
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `vertex-read-${PLAN.read_id}.json`;
  document.body.appendChild(link);
  link.click();
  URL.revokeObjectURL(link.href);
  link.remove();
  if (PLAN.full_fields) {
    download(
      `vertex-read-${PLAN.read_id}-full.json`,
      VERTEX_READ_CORE.fullFieldEvidence(
        PLAN,
        responses,
        new Date().toISOString()
      )
    );
  }
  console.log(
    `VERTEX RESULT: OK. Tell the agent: read ${PLAN.read_id} downloaded`
  );
  return summary;
})().catch(error => {
  console.error(error);
  throw error;
});
