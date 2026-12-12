/* Vertex-generated human-run intake status program. */
const PLAN = __VERTEX_INTAKE_STATUS_PLAN__;

function requestBody(row) {
  const body = {};
  body[PLAN.columns.status] = row.decision;
  body[PLAN.columns.status_note] = row.status_note || "";
  body[PLAN.columns.issue] = row.issue || "";
  return body;
}

function loginMatches(actual, expected) {
  const normalizedActual = String(actual || "").toLowerCase();
  const normalizedExpected = String(expected || "").toLowerCase();
  return normalizedActual === normalizedExpected
    || normalizedActual.endsWith(`|membership|${normalizedExpected}`);
}

async function runPlan(plan = PLAN, fetchImpl = globalThis.fetch) {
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
      body: JSON.stringify(requestBody(row)),
    });
    rows.push({
      id: String(row.id),
      etag: row.etag,
      outcome: response.status >= 200 && response.status < 300 ? "closed" : "pending",
      code: response.status,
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
    anchor.download = `vertex-intake-status-result-${plan.intent_id}.json`;
    anchor.click();
    URL.revokeObjectURL(anchor.href);
  }
  return result;
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {loginMatches, requestBody, runPlan};
} else {
  runPlan().catch((error) => {
    console.error(error);
  });
}
