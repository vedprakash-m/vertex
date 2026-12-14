/* Vertex-generated human-run intake status program. */
const PLAN = __VERTEX_INTAKE_STATUS_PLAN__;

function requestBody(row, plan = PLAN) {
  const body = {};
  body[plan.columns.status] = row.decision;
  body[plan.columns.status_note] = row.status_note || "";
  body[plan.columns.issue] = row.issue || "";
  return body;
}

function loginMatches(actual, expected) {
  const normalizedActual = String(actual || "").toLowerCase();
  const normalizedExpected = String(expected || "").toLowerCase();
  return normalizedActual === normalizedExpected
    || normalizedActual.endsWith(`|membership|${normalizedExpected}`);
}

function normalizedGuid(value) {
  return String(value || "").replaceAll("{", "").replaceAll("}", "")
    .replaceAll("-", "").toLowerCase();
}

async function assertPreWriteGuards(plan, fetchImpl = globalThis.fetch) {
  const expectedOrigin = String(plan.site)
    .match(/^(https?:\/\/[^/?#]+)/i)?.[1];
  if (typeof window === "undefined"
      || !expectedOrigin
      || window.location.origin.toLowerCase() !== expectedOrigin.toLowerCase()) {
    throw new Error("VERTEX RESULT: FAILED ORIGIN_MISMATCH");
  }
  if (Date.now() >= Date.parse(plan.expires_at)) {
    throw new Error("VERTEX RESULT: FAILED EXPIRED");
  }
  const response = await fetchImpl(
    `${plan.site}/_api/web?$select=Url,Id`,
    {method: "GET", headers: {"Accept": "application/json;odata=verbose"}},
  );
  const list = await fetchImpl(
    `${plan.site}/_api/web/lists(guid'${plan.list_id}')?$select=Id`,
    {method: "GET", headers: {"Accept": "application/json;odata=verbose"}},
  );
  if (
    response.status < 200
    || response.status >= 300
    || list.status < 200
    || list.status >= 300
  ) {
    throw new Error("VERTEX RESULT: FAILED CONTEXT_CHECK");
  }
  const webPayload = await response.json();
  const listPayload = await list.json();
  const webUrl = webPayload?.d?.Url || webPayload?.Url || "";
  const listId = listPayload?.d?.Id || listPayload?.Id;
  if (
    String(webUrl).replace(/\/+$/, "").toLowerCase()
      !== plan.site.replace(/\/+$/, "").toLowerCase()
    || normalizedGuid(listId) !== normalizedGuid(plan.list_id)
  ) {
    throw new Error("VERTEX RESULT: FAILED LIST_MISMATCH");
  }
}

async function runPlan(plan = PLAN, fetchImpl = globalThis.fetch) {
  await assertPreWriteGuards(plan, fetchImpl);
  const loginResponse = await fetchImpl(
    `${plan.site}/_api/web/currentuser?$select=Id,LoginName,Email`,
    {headers: {"Accept": "application/json;odata=verbose"}},
  );
  if (loginResponse.status < 200 || loginResponse.status >= 300) {
    throw new Error("VERTEX RESULT: FAILED LOGIN_CHECK");
  }
  const loginPayload = await loginResponse.json();
  const actualLogin = loginPayload?.d?.LoginName || loginPayload?.LoginName;
  if (!loginMatches(actualLogin, plan.login)) {
    throw new Error("VERTEX RESULT: FAILED LOGIN_MISMATCH");
  }
  const digestResponse = await fetchImpl(`${plan.site}/_api/contextinfo`, {
    method: "POST",
    headers: {"Accept": "application/json;odata=verbose"},
  });
  if (digestResponse.status < 200 || digestResponse.status >= 300) {
    throw new Error("VERTEX RESULT: FAILED DIGEST");
  }
  const digestPayload = await digestResponse.json();
  const requestDigest =
    digestPayload?.d?.GetContextWebInformation?.FormDigestValue;
  if (!requestDigest) {
    throw new Error("VERTEX RESULT: FAILED DIGEST");
  }
  const rows = [];
  for (const row of plan.rows) {
    const url = `${plan.site}/_api/web/lists(guid'${plan.list_id}')/items(${row.id})`;
    const response = await fetchImpl(url, {
      method: "POST",
      headers: {
        "Accept": "application/json;odata=verbose",
        "Content-Type": "application/json;odata=verbose",
        "IF-MATCH": row.etag,
        "X-HTTP-Method": "MERGE",
        "X-RequestDigest": requestDigest,
      },
      body: JSON.stringify(requestBody(row, plan)),
    });
    let code = response.status;
    let outcome = "pending";
    if (response.status >= 200 && response.status < 300) {
      const fields = [
        plan.columns.status,
        plan.columns.status_note,
        plan.columns.issue,
      ];
      const readback = await fetchImpl(
        `${url}?$select=${fields.map(encodeURIComponent).join(",")}`,
        {method: "GET", headers: {"Accept": "application/json;odata=verbose"}},
      );
      code = readback.status;
      if (readback.status >= 200 && readback.status < 300) {
        const payload = (await readback.json()).d || {};
        const expected = requestBody(row, plan);
        const matches = fields.every(
          (field) => String(payload[field] ?? "") === String(expected[field] ?? ""),
        );
        outcome = matches ? "closed" : "pending";
        if (!matches) {
          code = 409;
        }
      }
    }
    rows.push({
      id: String(row.id),
      etag: row.etag,
      outcome,
      code,
    });
  }
  const result = {
    schema_version: "3.0",
    intent_id: plan.intent_id,
    payload_fingerprint: plan.payload_fingerprint,
    rows,
  };
  console.log(`VERTEX INTAKE STATUS RESULT: ${JSON.stringify(result)}`);
  if (typeof document !== "undefined") {
    const blob = new Blob([JSON.stringify(result)], {type: "application/json"});
    const anchor = document.createElement("a");
    anchor.href = URL.createObjectURL(blob);
    anchor.download = `vertex-intake-${plan.intent_id}.json`;
    anchor.click();
    URL.revokeObjectURL(anchor.href);
  }
  return result;
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {assertPreWriteGuards, loginMatches, requestBody, runPlan};
} else {
  runPlan().catch((error) => {
    console.error(error);
  });
}
