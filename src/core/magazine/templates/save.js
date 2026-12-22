const PIN = __VERTEX_PIN__;
const EXPECTED_VERSION = __VERTEX_EXPECTED_VERSION__;
const RENDER_DIGEST = __VERTEX_RENDER_DIGEST__;
const PAYLOAD = __VERTEX_PAYLOAD__;
const INTENT = __VERTEX_INTENT__;
let failureStep = "preflight";
let latestState = null;
let providerCode = "other";
let checkoutEstablished = false;
let discardRequest = null;
let discarded = false;
let committedDraft = null;

const downloadRecord = value => {
  const text = JSON.stringify(value, null, 2) + "\n";
  const link = document.createElement("a");
  link.href = `data:application/json;charset=utf-8,${encodeURIComponent(text)}`;
  link.download = `vertex-save-${INTENT.intent_id}.json`;
  document.body?.appendChild?.(link);
  link.click();
  link.remove();
};
const sanitizeCode = value => (
  typeof value === "string" && /^[A-Za-z0-9._-]{1,80}$/.test(value)
    ? value
    : "other"
);
const sanitizeErrorMessage = error => {
  const message = error && typeof error.message === "string"
    ? error.message
    : String(error);
  return String(message || "Save failed.")
    .replace(/[\u0000-\u001f\u007f-\u009f]+/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 200) || "Save failed.";
};
const canonicalJson = value => {
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(",")}]`;
  if (value && typeof value === "object") {
    return `{${Object.keys(value).sort().map(
      key => `${JSON.stringify(key)}:${canonicalJson(value[key])}`
    ).join(",")}}`;
  }
  return JSON.stringify(value);
};
const predictedCanvasText = (value, site) => {
  if (typeof value !== "string") return value == null ? "" : canonicalJson(value);
  let controls;
  try { controls = JSON.parse(value); } catch (_error) { return value; }
  if (!Array.isArray(controls) || controls.some(row => !row || typeof row !== "object" || Array.isArray(row))) return value;
  const hasFloat = row => typeof row === "number" ? !Number.isInteger(row) :
    Array.isArray(row) ? row.some(hasFloat) :
    row && typeof row === "object" ? Object.values(row).some(hasFloat) : false;
  if (hasFloat(controls)) return value;
  const relative = input => {
    try {
      if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(input) || input.includes("\\")) return input;
      const target = new URL(input), origin = new URL(site);
      if (target.username || target.password || origin.username || origin.password ||
          target.origin !== origin.origin || target.pathname.split("/").some(part => part === "." || part === "..")) return input;
      const suffix = input.replace(/^[a-z][a-z0-9+.-]*:\/\/[^/?#]+/i, "");
      if (suffix.startsWith("//")) return input;
      if (suffix.split(/[?#]/)[0].split("/").some(part => part === "." || part === "..")) return input;
      const raw = suffix.startsWith("/") ? suffix : "/" + suffix;
      const resolved = new URL(raw, site);
      if (resolved.href !== target.href) return input;
      return raw;
    } catch (_error) { return input; }
  };
  const teamsUsers = input => {
    try {
      const target = new URL(input);
      if (!["teams.microsoft.com", "teams.test"].includes(target.hostname) ||
          !/^\/l\/chat(?:\/|$)/.test(target.pathname)) return input;
      const query = input.match(/\?([^#]*)/);
      if (!query) return input;
      const parts = query[1].split(/(&amp;|&#38;|&#x26;|&)/i);
      for (let index = 0; index < parts.length; index += 2) {
        if (parts[index].startsWith("users=")) parts[index] = parts[index].replaceAll("@", "%40");
      }
      const start = input.indexOf("?") + 1;
      return input.slice(0, start) + parts.join("") + input.slice(start + query[1].length);
    } catch (_error) { return input; }
  };
  const html = value => value.replaceAll("&#39;", "'").replace(
    /(<strong\b[^>]*?)\s+style=(['"])\s*(?:\2|(?=>))/gi, "$1"
  ).replace(/(\bhref)\s*=\s*(["'])(.*?)\2/gi, (match, attribute, quote, url) => {
    if (!url) return match;
    url = teamsUsers(relative(url));
    return `${attribute}=${quote}${url}${quote}`;
  });
  const processedContent = processed => {
    const htmlStrings = processed.htmlStrings;
    if (htmlStrings && typeof htmlStrings === "object" && !Array.isArray(htmlStrings)) {
      for (const [key, value] of Object.entries(htmlStrings)) {
        if (typeof value === "string") htmlStrings[key] = html(value);
      }
    }
    for (const key of ["imageSources", "links"]) {
      const values = processed[key];
      if (values && typeof values === "object" && !Array.isArray(values)) {
        for (const [name, value] of Object.entries(values)) {
          if (typeof value === "string") values[name] = relative(value);
        }
      }
    }
    const source = processed.customMetadata?.imageSource;
    if (source && typeof source === "object" && !Array.isArray(source)) {
      const keys = ["siteId", "webId", "listId", "uniqueId"];
      const result = Object.create(null);
      for (const [key, value] of Object.entries(source)) {
        result[keys.includes(key) ? key.toLowerCase() : key] = value;
      }
      processed.customMetadata.imageSource = result;
    }
  };
  const order = (object, preferred, slots = false) => {
    const ordered = preferred.filter(key => Object.hasOwn(object, key));
    const keys = Object.keys(object);
    const result = Object.create(null);
    if (!slots) {
      for (const key of keys.filter(key => !preferred.includes(key))) result[key] = object[key];
      for (const key of ordered) result[key] = object[key];
    } else {
      let index = 0;
      for (const key of keys) {
        const selected = preferred.includes(key) ? ordered[index++] : key;
        result[selected] = object[selected];
      }
    }
    return result;
  };
  for (const [index, row] of controls.entries()) {
    if (typeof row.innerHTML === "string") row.innerHTML = html(row.innerHTML);
    const data = row.webPartData;
    if (data && typeof data === "object" && !Array.isArray(data)) {
      const processed = data.serverProcessedContent;
      if (processed && typeof processed === "object" && !Array.isArray(processed)) {
        processedContent(processed);
        data.serverProcessedContent = order(processed, ["htmlStrings", "searchablePlainTexts", "imageSources", "links"], true);
      }
    }
    controls[index] = order(row, ["innerHTML", "webPartData"]);
  }
  return JSON.stringify(controls);
};
const bannerIdentity = value => {
  let controls;
  try { controls = JSON.parse(value); } catch (_error) { return null; }
  if (!Array.isArray(controls)) return null;
  const titleId = "cbe7b0a9-3504-44dd-a3a3-0e5cacd07788";
  const row = controls.find(control => control?.controlType === 3 &&
    String(control.webPartData?.id ?? control.webPartId).toLowerCase() === titleId);
  if (!row) return null;
  const data = row.webPartData || {};
  return {
    url: data.serverProcessedContent?.imageSources?.imageSource,
    ids: Object.fromEntries(["siteId", "webId", "listId", "uniqueId"].map(key => [key, data.properties?.[key]])),
  };
};
const decodeNestedEntities = value => {
  const decode = input => String(input).replace(
    /&(#x[0-9a-f]+|#\d+|amp|lt|gt|quot|apos);/gi,
    (match, code) => {
      if (code[0] !== "#") {
        return {
          amp: "&",
          lt: "<",
          gt: ">",
          quot: "\"",
          apos: "'"
        }[code.toLowerCase()] ?? match;
      }
      const radix = code[1]?.toLowerCase() === "x" ? 16 : 10;
      const number = Number.parseInt(
        code.slice(radix === 16 ? 2 : 1),
        radix
      );
      return Number.isNaN(number) ? match : String.fromCodePoint(number);
    }
  );
  let decoded = String(value);
  for (let count = 0; count < 4; count += 1) {
    const next = decode(decoded);
    if (next === decoded) break;
    decoded = next;
  }
  return decoded;
};
const parseNestedJson = value => {
  let parsed = value;
  for (let count = 0; count < 4 && typeof parsed === "string"; count += 1) {
    try {
      parsed = JSON.parse(parsed);
    } catch (_error) {
      return null;
    }
  }
  return parsed;
};
const titleAreaFields = item => {
  const controlData = layout => {
    const controls = [];
    const pattern = /data-sp-(?:controldata|webpartdata)\s*=\s*(["'])([\s\S]*?)\1/gi;
    let match;
    while ((match = pattern.exec(layout)) !== null) {
      const parsed = parseNestedJson(decodeNestedEntities(match[2]));
      if (parsed !== null) controls.push(parsed);
    }
    return controls;
  };
  let layout = item?.LayoutWebpartsContent;
  let parsedLayout = parseNestedJson(layout);
  if (parsedLayout === null && typeof layout === "string") {
    parsedLayout = controlData(layout);
  }
  const findTitleProperties = value => {
    if (Array.isArray(value)) {
      for (const child of value) {
        const found = findTitleProperties(child);
        if (found) return found;
      }
      return null;
    }
    if (!value || typeof value !== "object") return null;
    if (
      typeof value.title === "string" &&
      (
        Object.hasOwn(value, "topicHeader") ||
        Object.hasOwn(value, "showTopicHeader")
      )
    ) {
      return value;
    }
    for (const child of Object.values(value)) {
      const found = findTitleProperties(child);
      if (found) return found;
    }
    return null;
  };
  const properties = findTitleProperties(parsedLayout);
  return {
    title: properties?.title ?? item?.Title,
    topic: properties?.topicHeader ?? ""
  };
};

(async () => {
  const site = PIN.site.replace(/\/+$/, "");
  const siteOrigin = String(site).match(/^(https?:\/\/[^/?#]+)/i)?.[1];
  if (!siteOrigin || window.location.origin.toLowerCase() !== siteOrigin.toLowerCase()) {
    throw new Error("SharePoint target origin differs from the active tab.");
  }
  const normalizeGuid = value => String(value || "").replace(/[{}]/g, "").toLowerCase();
  const pagePath = decodeURIComponent(window.location.pathname);
  if (
    pagePath.split("/").at(-1).toLowerCase() !==
    String(PIN.file_name).toLowerCase()
  ) {
    throw new Error("SharePoint file name differs from the pinned page.");
  }
  if (INTENT.operation !== "save" || INTENT.expected_version !== EXPECTED_VERSION) {
    throw new Error("SharePoint save intent differs from the expected operation.");
  }
  if (Date.parse(INTENT.expires_at) <= Date.now()) {
    throw new Error("SharePoint save intent has expired.");
  }

  const request = async (url, options = {}, allowedStatuses = []) => {
    const response = await fetch(url, {
      credentials: "same-origin",
      headers: {
        Accept: "application/json;odata=nometadata",
        ...(options.body ? {"Content-Type": "application/json;odata=nometadata"} : {}),
        ...(options.headers || {}),
      },
      ...options,
    });
    if (!response.ok && !allowedStatuses.includes(response.status)) {
      try {
        providerCode = sanitizeCode(
          (await response.clone().json()).error?.code
        );
      } catch (_error) {
        providerCode = "other";
      }
      throw new Error(`SharePoint request failed: ${response.status}`);
    }
    return response;
  };
  const get = async (url) => (await request(url)).json();
  const responseValue = (payload, key) => payload?.d?.[key] ?? payload?.[key];
  const pageItemPath =
    `${site}/_api/web/GetFileByServerRelativeUrl(` +
    `'${pagePath.replaceAll("'", "''")}')/ListItemAllFields`;
  const [web, pageItem, parentList] = await Promise.all([
    get(`${site}/_api/web?$select=Url,Id`),
    get(`${pageItemPath}?$select=ID`),
    get(`${pageItemPath}/ParentList?$select=Id`),
  ]);
  if (
    String(responseValue(web, "Url") || "").replace(/\/+$/, "").toLowerCase() !==
      site.toLowerCase() ||
    normalizeGuid(responseValue(parentList, "Id")) !==
      normalizeGuid(PIN.list_id) ||
    String(responseValue(pageItem, "ID") ?? "") !== String(PIN.item_id)
  ) {
    throw new Error("SharePoint REST context differs from the pinned page.");
  }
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
  const fieldHashes = async (
    item,
    titleArea = titleAreaFields(item),
    sitePage = null
  ) => {
    const effectiveItem = sitePage == null ? item : {...item, ...sitePage};
    const values = {
      title: titleArea.title,
      topic: titleArea.topic ?? "",
      banner: effectiveItem.BannerImageUrl,
      description: effectiveItem.Description,
      canvas: effectiveItem.CanvasContent1,
      layout: effectiveItem.LayoutWebpartsContent,
    };
    return Object.fromEntries(await Promise.all(
      Object.entries(values).map(async ([key, value]) => [
        key,
        await fingerprint(
          value == null
            ? ""
            : typeof value === "string"
              ? value
              : canonicalJson(value)
        ),
      ])
    ));
  };
  const pageEndpoint = `${site}/_api/sitepages/pages(${PIN.item_id})`;
  const listItemEndpoint =
    `${site}/_api/web/lists(guid'${PIN.list_id}')/items(${PIN.item_id})`;
  const readState = async () => {
    const [item, sitePageResult, fileState, versionsResult] = await Promise.all([
      get(
        `${listItemEndpoint}?$expand=CheckoutUser,File&$select=Title,BannerImageUrl,` +
        "Description,FileRef,FileLeafRef,CanvasContent1,LayoutWebpartsContent," +
        "OData__UIVersionString,PromotedState," +
        "CheckoutUser/Id,CheckoutUser/Title,File/Name,File/CheckOutType"
      ),
      get(
        `${pageEndpoint}?$select=Version,IsPageCheckedOutToCurrentUser,Title,` +
        "TopicHeader,BannerImageUrl,Description,CanvasContent1," +
        "LayoutWebpartsContent,PageLayoutType"
      ),
      get(
        `${site}/_api/web/GetFileByServerRelativeUrl(` +
        `'${pagePath.replaceAll("'", "''")}')?$select=CheckOutType,LockedByUser/Id&$expand=LockedByUser`
      ),
      get(`${listItemEndpoint}/versions?$select=VersionLabel,Created`),
    ]);
    const sitePage = sitePageResult?.d || sitePageResult;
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
    const contentItem = {
      ...item,
      ...(sitePage?.Title == null ? {} : {Title: sitePage.Title}),
      ...(sitePage && Object.hasOwn(sitePage, "Description") ? {Description: sitePage.Description} : {}),
      ...(sitePage && Object.hasOwn(sitePage, "BannerImageUrl") ? {BannerImageUrl: sitePage.BannerImageUrl} : {}),
      ...(sitePage?.CanvasContent1 == null ? {} : {CanvasContent1: sitePage.CanvasContent1}),
      ...(sitePage?.LayoutWebpartsContent == null ? {} : {LayoutWebpartsContent: sitePage.LayoutWebpartsContent}),
      ...(sitePage?.PageLayoutType == null ? {} : {PageLayoutType: sitePage.PageLayoutType}),
    };
    const state = {
      item: contentItem,
      listItem: item,
      sitePage,
      fileState,
      versions,
      latestPublished,
      newestVersion,
    };
    latestState = state;
    return state;
  };
  const pollState = async predicate => {
    let state = await readState();
    for (let attempt = 1; attempt < 5 && !predicate(state); attempt += 1) {
      if (typeof setTimeout === "function") {
        await new Promise(resolve => setTimeout(resolve, 250));
      }
      state = await readState();
    }
    return state;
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
  const checkedIn = state => state.sitePage.IsPageCheckedOutToCurrentUser === false &&
    state.fileState.CheckOutType === 2 &&
    (state.item.CheckoutUser?.Id == null || String(state.item.CheckoutUser.Id) === String(currentUser.Id)) &&
    (state.fileState.LockedByUser?.Id == null || String(state.fileState.LockedByUser.Id) === String(currentUser.Id)) &&
    state.sitePage.LockedBy == null;
  const nextVersion = version => {
    const parts = String(version).split(".").map(Number);
    return `${parts[0]}.${(parts[1] || 0) + 1}`;
  };
  const stateHashes = async state => {
    const titleArea = titleAreaFields(state.item);
    return fieldHashes(state.item, {
      title: state.sitePage.Title ?? titleArea.title,
      topic: Object.hasOwn(state.sitePage, "TopicHeader") ? state.sitePage.TopicHeader ?? "" : "",
    }, state.sitePage);
  };
  const stateMatches = async (state, expectedItem) => {
    const hashes = await stateHashes(state);
    const expected = await fieldHashes({
      ...expectedItem, Title: PAYLOAD.Title, CanvasContent1: PAYLOAD.CanvasContent1,
      LayoutWebpartsContent: "[]",
    }, {title: PAYLOAD.Title, topic: ""}, {
      BannerImageUrl: null, Description: state.sitePage.Description,
    });
    const predicted = await fingerprint(predictedCanvasText(PAYLOAD.CanvasContent1, site));
    return Object.hasOwn(state.sitePage, "BannerImageUrl") &&
      (state.sitePage.BannerImageUrl == null || state.sitePage.BannerImageUrl === "") &&
      Object.hasOwn(state.sitePage, "TopicHeader") &&
      (state.sitePage.TopicHeader == null || state.sitePage.TopicHeader === "") &&
      state.sitePage.LayoutWebpartsContent === "[]" &&
      Object.entries(expected).every(([key, value]) => key === "description" ||
        hashes[key] === value || (key === "canvas" && hashes[key] === predicted)) &&
      Object.keys(hashes).length === Object.keys(expected).length;
  };
  const assertTarget = async (state, expectedVersion = EXPECTED_VERSION) => {
    assertIdentity(state);
    const item = state.item;
    const currentVersion = String(state.sitePage.Version);
    if (
      expectedVersion === null
        ? compareVersions(currentVersion, EXPECTED_VERSION) < 0
          || currentVersion.split(".")[0] !== String(EXPECTED_VERSION).split(".")[0]
        : currentVersion !== String(expectedVersion)
    ) {
      failureStep = "version";
      throw new Error("SharePoint version differs from the expected version.");
    }
    const layout = state.sitePage.LayoutWebpartsContent
      ?? item.LayoutWebpartsContent
      ?? "";
    const layoutText = String(layout);
    if (await fingerprint(layoutText) !== INTENT.layout_fingerprint) {
      failureStep = "layout";
      throw new Error("SharePoint layout differs from the pinned layout.");
    }
    if (INTENT.field_hashes) {
      const titleArea = titleAreaFields(item);
      const liveHashes = await fieldHashes(item, {
        title: state.sitePage.Title ?? titleArea.title,
        topic: Object.hasOwn(state.sitePage, "TopicHeader") ? state.sitePage.TopicHeader ?? "" : titleArea.topic,
      }, state.sitePage);
      if (
        Object.entries(INTENT.field_hashes).some(
          ([key, value]) => liveHashes[key] !== value
        )
      ) {
        failureStep = "field-hashes";
        throw new Error("SharePoint page fields differ from the pinned page.");
      }
    }
    return state;
  };

  const before = await assertTarget(await readState());
  if (
    before.sitePage.IsPageCheckedOutToCurrentUser !== false
      || before.fileState.CheckOutType !== 2
  ) {
    failureStep = "checkout";
    throw new Error("SharePoint page is already checked out.");
  }

  const currentUser = await request(
    `${site}/_api/web/currentuser?$select=Id,LoginName,Title,Email`
  ).then((response) => response.json());
  failureStep = "principal";
  const login = String(INTENT.login || "").toLowerCase();
  if (!login || login !== String(currentUser.LoginName || "").toLowerCase()) {
    throw new Error("SharePoint signed-in login differs from the save intent.");
  }
  if (
    INTENT.pinned_user_id != null &&
    String(currentUser.Id) !== String(INTENT.pinned_user_id)
  ) {
    throw new Error("SharePoint signed-in user differs from the pinned user.");
  }
  if (
    INTENT.render_digest !== RENDER_DIGEST ||
    await fingerprint(canonicalJson(PAYLOAD)) !== INTENT.payload_fingerprint
  ) {
    failureStep = "payload";
    throw new Error("SharePoint save payload differs from the save intent.");
  }
  if (Object.keys(PAYLOAD).sort().join(",") !== "CanvasContent1,LayoutWebpartsContent,Title" ||
      PAYLOAD.LayoutWebpartsContent !== "[]") {
    failureStep = "payload";
    throw new Error("Approved save payload must contain exactly Title, CanvasContent1 and layout [].");
  }
  const banner = bannerIdentity(PAYLOAD.CanvasContent1);
  if (banner) {
    failureStep = "banner-identity";
    const guid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
    if (typeof banner.url !== "string" || !banner.url ||
        !Object.values(banner.ids).every(value => typeof value === "string" && guid.test(value))) {
      throw new Error("Approved banner identity is missing a URL or GUID.");
    }
    const target = new URL(banner.url, site);
    if (target.origin !== new URL(site).origin) throw new Error("Approved banner URL is outside the pinned site.");
    const filePath = target.pathname.replaceAll("'", "''");
    const file = await get(`${site}/_api/web/GetFileByServerRelativeUrl('${filePath}')` +
      "?$select=UniqueId");
    const parent = await get(`${site}/_api/web/GetFileByServerRelativeUrl('${filePath}')` +
      "/ListItemAllFields/ParentList?$select=Id");
    const bannerWeb = await get(`${site}/_api/web?$select=Id`);
    const siteCollection = await get(`${site}/_api/site?$select=Id`);
    const identity = {
      siteId: responseValue(siteCollection, "Id"),
      webId: responseValue(bannerWeb, "Id"),
      listId: responseValue(parent, "Id"),
      uniqueId: responseValue(file, "UniqueId"),
    };
    if (Object.entries(banner.ids).some(([key, value]) =>
      normalizeGuid(identity[key]) !== normalizeGuid(value))) {
      throw new Error("SharePoint banner file identity differs from the approved banner.");
    }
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
  discardRequest = () => request(`${pageEndpoint}/discardpage`, {
    method: "POST",
    headers: postHeaders
  }, [423]);
  failureStep = "checkout";
  await request(`${pageEndpoint}/checkoutpage`, {method: "POST", headers: postHeaders});
  checkoutEstablished = true;

  const checkedOut = await assertTarget(
    await pollState(state =>
      state.sitePage.IsPageCheckedOutToCurrentUser === true &&
      compareVersions(state.sitePage.Version, EXPECTED_VERSION) >= 0
    ),
    null
  );
  const checkoutVersion = String(checkedOut.sitePage.Version);
  if (checkedOut.sitePage.IsPageCheckedOutToCurrentUser !== true) {
    failureStep = "checkout-user";
    throw new Error("SharePoint checkout was not established.");
  }
  failureStep = "save";
  const sitePagePayload = {
    Title: PAYLOAD.Title,
    CanvasContent1: PAYLOAD.CanvasContent1,
    LayoutWebpartsContent: "[]",
  };
  const saveResponse = await request(`${pageEndpoint}/savepageasdraft`, {
    method: "POST",
    headers: postHeaders,
    body: JSON.stringify(sitePagePayload),
  });
  let saveVersion = null;
  try {
    const saved = await saveResponse.clone().json();
    saveVersion = saved?.Version ?? saved?.d?.Version ?? null;
  } catch (_error) {}
  const saveVersionMatches = version => saveVersion != null
    ? String(version) === String(saveVersion)
    : String(version) === nextVersion(checkoutVersion) ||
      (compareVersions(checkoutVersion, EXPECTED_VERSION) > 0 && String(version) === checkoutVersion);

  let after = assertIdentity(
    await pollState(state => (
      checkedIn(state) &&
      saveVersionMatches(state.sitePage.Version) &&
      state.versions.some(
        row => String(row.VersionLabel) === String(state.sitePage.Version)
      )
    ))
  );
  if (!saveVersionMatches(after.sitePage.Version) || !checkedIn(after) ||
      !await stateMatches(after, checkedOut.item)) {
    failureStep = "save";
    throw new Error("SharePoint draft did not verify; stop and re-pin before any further write.");
  }
  committedDraft = {
    version: String(after.sitePage.Version), checked_out: false,
    field_hashes: await stateHashes(after), page_layout_type: after.sitePage.PageLayoutType,
    layout_fingerprint: await fingerprint(after.sitePage.LayoutWebpartsContent),
  };
  const expectedSaveVersion = String(after.sitePage.Version);
  if (after.sitePage.PageLayoutType !== "Article") {
    failureStep = "article";
    const fresh = assertIdentity(await readState());
    if (String(fresh.sitePage.Version) !== expectedSaveVersion || !checkedIn(fresh) ||
        !await stateMatches(fresh, checkedOut.item) || fresh.sitePage.PageLayoutType !== after.sitePage.PageLayoutType) {
      throw new Error("SharePoint draft changed before Article; stop and re-pin before any further write.");
    }
    const listItem = `${site}/_api/web/lists(guid'${PIN.list_id}')/items(${PIN.item_id})`;
    // validateUpdateListItem cannot enforce a version; the final read detects a concurrent change.
    const response = await request(`${listItem}/validateUpdateListItem`, {
      method: "POST", headers: postHeaders,
      body: JSON.stringify({formValues: [{FieldName: "PageLayoutType", FieldValue: "Article"}]}),
    });
    const result = await response.json();
    if (result?.value?.some(row => row.HasException || row.ErrorMessage) ||
        result?.d?.ValidateUpdateListItem?.results?.some(row => row.HasException || row.ErrorMessage)) {
      throw new Error("SharePoint rejected Article after committing the draft; stop and re-pin.");
    }
    after = assertIdentity(await pollState(state => state.sitePage.PageLayoutType === "Article"));
    if (after.sitePage.PageLayoutType !== "Article" || !checkedIn(after) ||
        ![expectedSaveVersion, nextVersion(expectedSaveVersion)].includes(String(after.sitePage.Version)) ||
        !await stateMatches(after, checkedOut.item) ||
        canonicalJson(await stateHashes(after)) !== canonicalJson(committedDraft.field_hashes)) {
      throw new Error("SharePoint Article update did not verify; draft committed; stop and re-pin.");
    }
  }
  const currentVersion = String(after.sitePage.Version);
  const itemTitleArea = titleAreaFields(after.item);
  const liveFieldHashes = await fieldHashes(
    after.item,
    {
      title: after.sitePage.Title ?? itemTitleArea.title,
      topic: Object.hasOwn(after.sitePage, "TopicHeader") ? after.sitePage.TopicHeader ?? "" : "",
    },
    after.sitePage
  );
  const fieldsMatch = after.sitePage.PageLayoutType === "Article" && await stateMatches(after, checkedOut.item);
  const outcome = (
    after.sitePage.IsPageCheckedOutToCurrentUser !== true &&
    compareVersions(currentVersion, EXPECTED_VERSION) > 0 &&
    compareVersions(currentVersion, checkoutVersion) >= 0 &&
    currentVersion.split(".")[0] === String(EXPECTED_VERSION).split(".")[0] &&
    after.sitePage.IsPageCheckedOutToCurrentUser === false &&
    after.fileState.CheckOutType === 2 &&
    fieldsMatch
  )
    ? "match"
    : "no_change";
  if (outcome === "no_change") {
    throw new Error(
      "SharePoint save reported no change or did not verify the pinned version and fields."
    );
  }
  const observation = {
    schema_version: "3.0",
    record_type: "save_observation",
    intent_id: INTENT.intent_id,
    pin_epoch: INTENT.pin_epoch,
    outcome: "saved",
    step: "done",
    provider_error_code: null,
    observed_at: new Date().toISOString(),
    page: {...PIN, item_id: String(PIN.item_id)},
    checkout_version: checkoutVersion,
    version: currentVersion,
    checked_out: after.sitePage.IsPageCheckedOutToCurrentUser,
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
    checkout_user_id: after.sitePage.IsPageCheckedOutToCurrentUser === true
      ? String(currentUser.Id)
      : null,
    field_hashes: liveFieldHashes,
    draft_committed: true,
    page_layout_type: after.sitePage.PageLayoutType,
    payload_fingerprint: await fingerprint(canonicalJson(PAYLOAD)),
    layout_fingerprint: await fingerprint(
      after.sitePage.LayoutWebpartsContent
      ?? after.item.LayoutWebpartsContent
      ?? ""
    ),
    render_digest: RENDER_DIGEST,
    version_changed: true,
  };
  checkoutEstablished = false;
  downloadRecord(observation);
  console.log(
    `VERTEX RESULT: OK draft ${currentVersion}. Tell the agent: save done ${INTENT.intent_id}`
  );
  return observation;
})().catch(async (error) => {
  const item = latestState?.item;
  const latestVersion = committedDraft?.version ?? latestState?.sitePage?.Version;
  const originalProviderCode = providerCode;
  if (
    !committedDraft &&
    checkoutEstablished &&
    discardRequest &&
    latestState?.sitePage?.IsPageCheckedOutToCurrentUser === true
  ) {
    try {
      const response = await discardRequest();
      discarded = response.ok || response.status === 423;
    } catch (_discardError) {
      discarded = false;
    }
  }
  providerCode = originalProviderCode;
  downloadRecord({
    schema_version: "3.0",
    record_type: "save_observation",
    intent_id: INTENT.intent_id,
    pin_epoch: INTENT.pin_epoch,
    outcome: "failed",
    draft_committed: Boolean(committedDraft),
    recovery: "stop and re-pin",
    page_layout_type: committedDraft?.page_layout_type ?? latestState?.sitePage?.PageLayoutType ?? null,
    checked_out: committedDraft?.checked_out ?? latestState?.sitePage?.IsPageCheckedOutToCurrentUser ?? null,
    layout_fingerprint: committedDraft?.layout_fingerprint ?? null,
    discarded,
    step: failureStep,
    error_message: sanitizeErrorMessage(committedDraft
      ? new Error(`${sanitizeErrorMessage(error)} Draft committed; stop and re-pin.`)
      : error),
    provider_error_code: sanitizeCode(providerCode),
    observed_at: new Date().toISOString(),
    page: {...PIN, item_id: String(PIN.item_id)},
    version: latestVersion == null ? null : String(latestVersion),
    checkout_user_id:
      latestState?.sitePage?.IsPageCheckedOutToCurrentUser === true
        ? INTENT.pinned_user_id ?? null
        : null,
    field_hashes: committedDraft?.field_hashes ?? (item ? await (async () => {
      const effectiveItem = latestState?.sitePage?.LayoutWebpartsContent == null
        ? item
        : {
            ...item,
            LayoutWebpartsContent:
              latestState.sitePage.LayoutWebpartsContent
          };
      const titleArea = titleAreaFields(effectiveItem);
      const values = {
        title: titleArea.title,
        topic: titleArea.topic,
        banner: item.BannerImageUrl,
        description: item.Description,
        canvas: item.CanvasContent1,
        layout: effectiveItem.LayoutWebpartsContent,
      };
      const result = {};
      for (const [key, value] of Object.entries(values)) {
        const bytes = new TextEncoder().encode(
          value == null
            ? ""
            : typeof value === "string"
              ? value
              : canonicalJson(value)
        );
        const digest = await crypto.subtle.digest("SHA-256", bytes);
        result[key] = Array.from(
          new Uint8Array(digest),
          byte => byte.toString(16).padStart(2, "0")
        ).join("");
      }
      return result;
    })() : null),
    render_digest: RENDER_DIGEST,
  });
  console.log(
    `VERTEX RESULT: FAILED ${failureStep}. ` +
    (committedDraft ? `Draft committed ${committedDraft.version}; stop and re-pin. ` : "") +
    `Tell the agent: save failed ${INTENT.intent_id}`
  );
  console.error(error);
  throw error;
});
