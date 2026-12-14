import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {createRequire} from "node:module";
import test from "node:test";


function loadProgram(plan) {
  const root = path.resolve(import.meta.dirname, "..", "..");
  const template = fs.readFileSync(
    path.join(root, "templates", "intake_status.js"),
    "utf8",
  );
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "vertex-intake-"));
  const target = path.join(directory, "program.cjs");
  fs.writeFileSync(
    target,
    template.replace(
      "__VERTEX_INTAKE_STATUS_PLAN__",
      JSON.stringify(plan),
    ),
  );
  return createRequire(import.meta.url)(target);
}


test("intake status writes only configured status columns and preserves 412", async () => {
  const expiresAt = new Date(Date.now() + 60_000).toISOString();
  const program = loadProgram({
    intent_id: "status-1",
    payload_fingerprint: "f".repeat(64),
    site: "https://example.invalid",
    list_id: "11111111-1111-1111-1111-111111111111",
    login: "operator@example.invalid",
    issued_at: new Date().toISOString(),
    expires_at: expiresAt,
    columns: {
      status: "Status",
      status_note: "StatusNote",
      issue: "Issue",
    },
    rows: [
      {id: "1", etag: '"1"', decision: "Accepted", status_note: "Safe", issue: ""},
      {id: "2", etag: '"2"', decision: "Declined", status_note: "Safe", issue: ""},
    ],
  });
  globalThis.window = {location: {origin: "https://example.invalid"}};
  const requests = [];
  const readbacks = [];
  const updates = new Map();
  const result = await program.runPlan(undefined, async (url, request) => {
    if (url.endsWith("/_api/web?$select=Url,Id")) {
      return {status: 200, json: async () => ({d: {Url: "https://example.invalid"}})};
    }
    if (url.includes("/lists(guid'") && url.endsWith(")?$select=Id")) {
      return {
        status: 200,
        json: async () => ({d: {Id: "11111111-1111-1111-1111-111111111111"}}),
      };
    }
    if (url.includes("/currentuser?")) {
      return {
        status: 200,
        json: async () => ({d: {LoginName: "i:0#.f|membership|operator@example.invalid"}}),
      };
    }
    if (url.endsWith("/_api/contextinfo")) {
      return {
        status: 200,
        json: async () => ({
          d: {GetContextWebInformation: {FormDigestValue: "digest"}},
        }),
      };
    }
    if (request?.method === "GET") {
      const id = url.match(/items\(([^)]+)\)/)?.[1];
      readbacks.push({url, request});
      return {
        status: 200,
        json: async () => ({d: updates.get(id)}),
      };
    }
    requests.push({url, request});
    const id = url.match(/items\(([^)]+)\)/)?.[1];
    const body = JSON.parse(request.body);
    updates.set(id, body);
    return {status: requests.length === 2 ? 412 : 204};
  });

  assert.deepEqual(
    Object.keys(JSON.parse(requests[0].request.body)).sort(),
    ["Issue", "Status", "StatusNote"],
  );
  assert.equal(requests[0].request.headers["X-RequestDigest"], "digest");
  assert.equal(readbacks.length, 1);
  assert.equal(result.rows[0].outcome, "closed");
  assert.deepEqual(result.rows[1], {
    id: "2",
    etag: '"2"',
    outcome: "pending",
    code: 412,
  });
  const template = fs.readFileSync(
    path.join(path.resolve(import.meta.dirname, "..", ".."), "templates", "intake_status.js"),
    "utf8",
  );
  assert.match(template, /vertex-intake-\$\{plan\.intent_id\}\.json/);
  assert.doesNotMatch(template, /vertex-intake-status-result-/);
  assert.doesNotMatch(template, /\bURL\b/);
});

test("intake status refuses origin, list, and expired scripts before writes", async () => {
  const plan = {
    site: "https://example.invalid",
    list_id: "11111111-1111-1111-1111-111111111111",
    expires_at: new Date(Date.now() + 60_000).toISOString(),
  };
  const program = loadProgram(plan);
  globalThis.window = {location: {origin: "https://wrong.invalid"}};
  const fetchContext = async (url) => {
    if (url.endsWith("/_api/web?$select=Url,Id")) {
      return {status: 200, json: async () => ({d: {Url: plan.site}})};
    }
    return {status: 200, json: async () => ({d: {Id: plan.list_id}})};
  };
  await assert.rejects(
    () => program.assertPreWriteGuards(plan, fetchContext),
    /ORIGIN_MISMATCH/,
  );
  globalThis.window = {location: {origin: "https://example.invalid"}};
  await assert.rejects(
    () => program.assertPreWriteGuards(plan, async (url) => {
      if (url.endsWith("/_api/web?$select=Url,Id")) {
        return {status: 200, json: async () => ({d: {Url: plan.site}})};
      }
      return {
        status: 200,
        json: async () => ({d: {Id: "22222222-2222-2222-2222-222222222222"}}),
      };
    }),
    /LIST_MISMATCH/,
  );
  await assert.rejects(
    () => program.assertPreWriteGuards({
      ...plan,
      expires_at: "2000-01-01T00:00:00Z",
    }, fetchContext),
    /EXPIRED/,
  );
});
