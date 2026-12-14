__VERTEX_READ_CORE__

const PLAN = __VERTEX_PLAN__;
return (async () => {
  const responses = [];
  let resolvedItemId = String(PLAN.target.item_id || "");
  let operations = 0;
  const visit = async (urlKey, url) => {
    let retried = false;
    while (true) {
      operations += 1;
      if (operations > 256) throw new Error("Read exceeds the 256-operation budget.");
      const finalUrl = await tab.goto(url);
      const body = await tab.locator("pre").innerText().catch(() =>
        tab.locator("body").innerText()
      );
      const parsed = VERTEX_READ_CORE.parseResponse(
        urlKey,
        finalUrl,
        body,
        PLAN.target.site
      );
      if (
        parsed.outcome === "retryable_provider_error" &&
        Number.isSafeInteger(parsed.retry_after_seconds) &&
        !retried
      ) {
        retried = true;
        await new Promise(resolve =>
          setTimeout(resolve, parsed.retry_after_seconds * 1000)
        );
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
  return VERTEX_READ_CORE.summarize(
    PLAN.purpose,
    PLAN,
    responses,
    new Date().toISOString()
  );
})();
