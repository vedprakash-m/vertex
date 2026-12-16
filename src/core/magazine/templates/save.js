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
const withDescriptionSettings = value => {
  if (typeof value !== "string") throw new Error("Approved canvas is not JSON text.");
  let rows;
  try { rows = JSON.parse(value); } catch (_error) { throw new Error("Approved canvas is not valid JSON."); }
  if (!Array.isArray(rows) || rows.some(row => !row || typeof row !== "object" || Array.isArray(row))) {
    throw new Error("Approved canvas must contain control objects.");
  }
  const settings = {controlType:0,htmlAttributes:["modifiedDescription"],pageSettingsSlice:{isDefaultDescription:false}};
  const marked = rows.map((row, index) => (Array.isArray(row.htmlAttributes) && row.htmlAttributes.includes("modifiedDescription")) || (row.controlType === 0 && Object.hasOwn(row.pageSettingsSlice ?? {}, "isDefaultDescription")) ? index : -1).filter(index => index >= 0);
  if (marked.length) {
    if (marked.length !== 1 || marked[0] !== rows.length - 1 || canonicalJson(rows.at(-1)) !== canonicalJson(settings)) {
      throw new Error("Invalid description settings control.");
    }
    return value;
  }
  const closing = value.lastIndexOf("]");
  return value.slice(0, closing) + (rows.length ? "," : "") + JSON.stringify(settings) + value.slice(closing);
};
const hasDescriptionSettings = value => {
  try {
    const rows = JSON.parse(value);
    if (!Array.isArray(rows)) return false;
    const marked = rows.filter(row => (Array.isArray(row?.htmlAttributes) && row.htmlAttributes.includes("modifiedDescription")) || (row?.controlType === 0 && Object.hasOwn(row.pageSettingsSlice ?? {}, "isDefaultDescription")));
    return marked.length === 1 && marked[0] === rows.at(-1) &&
      canonicalJson(marked[0]) === canonicalJson({controlType:0,htmlAttributes:["modifiedDescription"],pageSettingsSlice:{isDefaultDescription:false}});
  } catch (_error) { return false; }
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
  const titleId = "cbe7b0a9-3504-44dd-a3a3-0e5cacd07788";
  const relative = input => {
    try {
      if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(input) || input.includes("\\")) return input;
      const target = new URL(input), origin = new URL(site);
      if (target.username || target.password || origin.username || origin.password ||
          target.origin !== origin.origin || target.pathname.split("/").some(part => part === "." || part === "..")) return input;
      const rawPath = input.match(/^[a-z][a-z0-9+.-]*:\/\/[^/?#]+(\/[^?#]*)?/i)?.[1] || "/";
      if (rawPath.split("/").some(part => part === "." || part === "..")) return input;
      return rawPath + (target.search || "") + (target.hash || "");
    } catch (_error) { return input; }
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
    const data = row.webPartData;
    if (data && typeof data === "object" && !Array.isArray(data)) {
      const processed = data.serverProcessedContent;
      if (processed && typeof processed === "object" && !Array.isArray(processed)) {
        const id = data.id ?? row.webPartId;
        if (row.controlType === 3 && typeof id === "string" && id.toLowerCase() === titleId) {
          const images = processed.imageSources;
          if (images && typeof images.imageSource === "string") images.imageSource = relative(images.imageSource);
        }
        data.serverProcessedContent = order(processed, ["htmlStrings", "searchablePlainTexts", "imageSources", "links"], true);
      }
    }
    controls[index] = order(row, ["innerHTML", "webPartData"]);
  }
  return JSON.stringify(controls);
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
        "LayoutWebpartsContent"
      ),
      get(
        `${site}/_api/web/GetFileByServerRelativeUrl(` +
        `'${pagePath.replaceAll("'", "''")}')?$select=CheckOutType`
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
      ...(sitePage?.Description == null ? {} : {Description: sitePage.Description}),
      ...(sitePage && Object.hasOwn(sitePage, "BannerImageUrl") ? {BannerImageUrl: sitePage.BannerImageUrl} : {}),
      ...(sitePage?.CanvasContent1 == null ? {} : {CanvasContent1: sitePage.CanvasContent1}),
      ...(sitePage?.LayoutWebpartsContent == null ? {} : {LayoutWebpartsContent: sitePage.LayoutWebpartsContent}),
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
    await fingerprint(JSON.stringify(PAYLOAD)) !== INTENT.payload_fingerprint
  ) {
    failureStep = "payload";
    throw new Error("SharePoint save payload differs from the save intent.");
  }
  if (!Object.hasOwn(PAYLOAD, "BannerImageUrl") || PAYLOAD.BannerImageUrl == null) {
    failureStep = "payload";
    throw new Error("Approved save payload is missing banner.");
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
  const {LayoutWebpartsContent: payloadLayout} = PAYLOAD;
  const payloadTitleArea = titleAreaFields({
    LayoutWebpartsContent: payloadLayout,
    Title: PAYLOAD.Title,
  });
  const sitePagePayload = {
    Title: PAYLOAD.Title,
    BannerImageUrl: PAYLOAD.BannerImageUrl,
    TopicHeader: Object.hasOwn(PAYLOAD, "TopicHeader") ? PAYLOAD.TopicHeader ?? "" : payloadTitleArea.topic,
    Description: PAYLOAD.Description ?? "",
    CanvasContent1: withDescriptionSettings(PAYLOAD.CanvasContent1),
  };
  const verifiedLayout = String(
    checkedOut.sitePage.LayoutWebpartsContent
      ?? checkedOut.item.LayoutWebpartsContent
      ?? ""
  );
  await request(`${pageEndpoint}/savepageasdraft`, {
    method: "POST",
    headers: postHeaders,
    body: JSON.stringify(sitePagePayload),
  });

  const after = assertIdentity(
    await pollState(state => (
      state.sitePage.IsPageCheckedOutToCurrentUser !== true &&
      compareVersions(state.sitePage.Version, EXPECTED_VERSION) > 0 &&
      state.versions.some(
        row => String(row.VersionLabel) === String(state.sitePage.Version)
      )
    ))
  );
  const currentVersion = String(after.sitePage.Version);
  const itemTitleArea = titleAreaFields(after.item);
  const liveFieldHashes = await fieldHashes(
    after.item,
    {
      title: after.sitePage.Title ?? itemTitleArea.title,
      topic: Object.hasOwn(after.sitePage, "TopicHeader") ? after.sitePage.TopicHeader ?? "" : itemTitleArea.topic,
    },
    after.sitePage
  );
  const expectedFieldHashes = await fieldHashes({
    ...checkedOut.item,
    Title: sitePagePayload.Title ?? checkedOut.item.Title,
    BannerImageUrl: sitePagePayload.BannerImageUrl,
    Description: sitePagePayload.Description,
    CanvasContent1: sitePagePayload.CanvasContent1,
    LayoutWebpartsContent: verifiedLayout,
  }, {
    title: sitePagePayload.Title ?? payloadTitleArea.title,
    topic: sitePagePayload.TopicHeader ?? "",
  });
  const predictedCanvasHash = Object.hasOwn(sitePagePayload, "CanvasContent1")
    ? await fingerprint(predictedCanvasText(sitePagePayload.CanvasContent1, site))
    : null;
  const fieldsMatch = hasDescriptionSettings(after.sitePage.CanvasContent1) &&
    Object.hasOwn(after.sitePage, "BannerImageUrl") &&
    after.sitePage.BannerImageUrl === sitePagePayload.BannerImageUrl &&
    Object.hasOwn(after.sitePage, "Description") &&
    after.sitePage.Description === sitePagePayload.Description &&
    Object.hasOwn(after.sitePage, "TopicHeader") &&
    (after.sitePage.TopicHeader === sitePagePayload.TopicHeader ||
      (sitePagePayload.TopicHeader === "" && after.sitePage.TopicHeader === null)) &&
    Object.entries(expectedFieldHashes).every(([key, value]) =>
    liveFieldHashes[key] === value ||
    (key === "canvas" && liveFieldHashes[key] === predictedCanvasHash)
  ) && Object.keys(liveFieldHashes).length === Object.keys(expectedFieldHashes).length;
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
    payload_fingerprint: await fingerprint(JSON.stringify(PAYLOAD)),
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
  const latestVersion = latestState?.sitePage?.Version;
  const originalProviderCode = providerCode;
  if (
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
    discarded,
    step: failureStep,
    error_message: sanitizeErrorMessage(error),
    provider_error_code: sanitizeCode(providerCode),
    observed_at: new Date().toISOString(),
    page: {...PIN, item_id: String(PIN.item_id)},
    version: latestVersion == null ? null : String(latestVersion),
    checkout_user_id:
      latestState?.sitePage?.IsPageCheckedOutToCurrentUser === true
        ? INTENT.pinned_user_id ?? null
        : null,
    field_hashes: item ? await (async () => {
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
    })() : null,
    render_digest: RENDER_DIGEST,
  });
  console.log(
    `VERTEX RESULT: FAILED ${failureStep}. ` +
    `Tell the agent: save failed ${INTENT.intent_id}`
  );
  console.error(error);
  throw error;
});
