import fs from "node:fs/promises";
import { webcrypto } from "node:crypto";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath, pathToFileURL } from "node:url";
import { SharePointMock } from "./sharepoint_mock.mjs";

const args = process.argv.slice(2);
const fixturesRoot = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
  "fixtures",
  "magazine",
  "sharepoint"
);
if (args.includes("--self-test")) {
  const mock = new SharePointMock(fixturesRoot);
  console.log(JSON.stringify({
    provisional: mock.provisional,
    requests: mock.requests.length,
    writes: mock.writes.length,
    downloads: mock.downloads.length,
    reason: "P0.5 PLACEHOLDER: browser scripts are not integrated"
  }));
  process.exit(0);
}

const handoffIndex = args.indexOf("--handoff");
if (handoffIndex >= 0 && args[handoffIndex + 1]) {
  let handoff;
  try {
    handoff = JSON.parse(await fs.readFile(args[handoffIndex + 1], "utf8"));
  } catch (error) {
    console.error(`MOCK HANDOFF FAILED: ${error.message}`);
    process.exit(1);
  }
  const mock = new SharePointMock(fixturesRoot);
  const applied = mock.applyHandoff(handoff);
  console.log(JSON.stringify({
    provisional: mock.provisional,
    requests: mock.requests,
    writes: mock.writes,
    downloads: mock.downloads,
    applied
  }));
  process.exit(0);
}

const scriptIndex = args.indexOf("--script");
if (scriptIndex < 0 || !args[scriptIndex + 1]) {
  console.error("P0.5 PLACEHOLDER: --script is required");
  process.exit(2);
}

const scriptPath = args[scriptIndex + 1];
let source;
try {
  source = await fs.readFile(scriptPath, "utf8");
} catch (error) {
  console.error(`P0.5 PLACEHOLDER: script unavailable: ${scriptPath}`);
  process.exit(1);
}

const mock = new SharePointMock(fixturesRoot);
const planMatch = source.match(/^const PLAN = (.+);$/m);
let generatedPlan = null;
if (planMatch) {
  generatedPlan = JSON.parse(planMatch[1]);
  mock.configureGeneratedPlan(generatedPlan);
}
const document = mock.createDocument();
const window = {
  _spPageContextInfo: {
    webAbsoluteUrl: mock.capture.page.site,
    pageListId: mock.capture.page.listId,
    pageItemId: mock.capture.page.itemId
  },
  location: {
    origin: new URL(mock.capture.page.site).origin,
    pathname: `/SitePages/${mock.capture.page.fileName}`
  }
};
const context = vm.createContext({
  _spPageContextInfo: window._spPageContextInfo,
  Blob,
  console: {
    log: () => {},
    warn: () => {},
    error: (...values) => console.error(...values)
  },
  crypto: webcrypto,
  document,
  fetch: mock.fetch.bind(mock),
  TextEncoder,
  tab: mock,
  URL,
  JSON,
  Promise,
  URLSearchParams,
  window
});

try {
  const executableSource = generatedPlan?.intent_id
    ? source.replace(
        "runPlan().catch((error) => {\n    console.error(error);\n  });",
        "return runPlan();"
      )
    : source;
  const result = await vm.runInContext(`(async () => {\n${executableSource}\n})()`, context, {
    filename: pathToFileURL(scriptPath).href,
    timeout: 10_000
  });
  console.log(JSON.stringify({
    provisional: mock.provisional,
    requests: mock.requests,
    writes: mock.writes,
    downloads: mock.downloads,
    result
  }));
} catch (error) {
  console.error(`MOCK SCRIPT FAILED: ${error.message}`);
  process.exit(1);
}
