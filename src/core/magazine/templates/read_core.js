(function () {
  "use strict";

  const canonicalJson = value => {
    if (value === null) return "null";
    if (typeof value === "string" || typeof value === "boolean") {
      return JSON.stringify(value);
    }
    if (typeof value === "number") {
      if (!Number.isSafeInteger(value)) {
        throw new TypeError("Canonical JSON only supports safe integers.");
      }
      return JSON.stringify(value);
    }
    if (Array.isArray(value)) {
      return `[${value.map(canonicalJson).join(",")}]`;
    }
    if (typeof value === "object") {
      return `{${Object.keys(value).sort().map(key => {
          const child = value[key];
          if (child === undefined) {
            throw new TypeError("Canonical JSON does not support undefined.");
          }
          return `${JSON.stringify(key)}:${canonicalJson(child)}`;
        }).join(",")}}`;
    }
    throw new TypeError("Canonical JSON contains an unsupported value.");
  };
  const rightRotate = (value, count) => (value >>> count) | (value << (32 - count));
  const utf8 = value => {
    const bytes = [];
    for (const codePoint of value) {
      let code = codePoint.codePointAt(0);
      if (code <= 0x7f) {
        bytes.push(code);
      } else if (code <= 0x7ff) {
        bytes.push(0xc0 | (code >>> 6), 0x80 | (code & 0x3f));
      } else if (code <= 0xffff) {
        bytes.push(
          0xe0 | (code >>> 12),
          0x80 | ((code >>> 6) & 0x3f),
          0x80 | (code & 0x3f)
        );
      } else {
        bytes.push(
          0xf0 | (code >>> 18),
          0x80 | ((code >>> 12) & 0x3f),
          0x80 | ((code >>> 6) & 0x3f),
          0x80 | (code & 0x3f)
        );
      }
    }
    return bytes;
  };

  const sha256 = value => {
    const constants = [
      0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5,
      0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
      0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3,
      0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
      0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc,
      0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
      0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7,
      0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
      0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
      0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
      0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3,
      0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
      0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5,
      0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
      0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
      0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2
    ];
    const hash = [
      0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
      0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19
    ];
    const bytes = utf8(value);
    const bitLength = bytes.length * 8;
    bytes.push(0x80);
    while (bytes.length % 64 !== 56) bytes.push(0);
    for (let shift = 56; shift >= 0; shift -= 8) {
      bytes.push(Math.floor(bitLength / 2 ** shift) & 0xff);
    }

    for (let offset = 0; offset < bytes.length; offset += 64) {
      const words = new Array(64);
      for (let index = 0; index < 16; index += 1) {
        const start = offset + index * 4;
        words[index] = (
          (bytes[start] << 24) |
          (bytes[start + 1] << 16) |
          (bytes[start + 2] << 8) |
          bytes[start + 3]
        ) >>> 0;
      }
      for (let index = 16; index < 64; index += 1) {
        const x = words[index - 15];
        const y = words[index - 2];
        const s0 = rightRotate(x, 7) ^ rightRotate(x, 18) ^ (x >>> 3);
        const s1 = rightRotate(y, 17) ^ rightRotate(y, 19) ^ (y >>> 10);
        words[index] = (
          words[index - 16] + s0 + words[index - 7] + s1
        ) >>> 0;
      }
      let [a, b, c, d, e, f, g, h] = hash;
      for (let index = 0; index < 64; index += 1) {
        const s1 = rightRotate(e, 6) ^ rightRotate(e, 11) ^ rightRotate(e, 25);
        const choose = (e & f) ^ (~e & g);
        const temporary1 = (h + s1 + choose + constants[index] + words[index]) >>> 0;
        const s0 = rightRotate(a, 2) ^ rightRotate(a, 13) ^ rightRotate(a, 22);
        const majority = (a & b) ^ (a & c) ^ (b & c);
        const temporary2 = (s0 + majority) >>> 0;
        h = g;
        g = f;
        f = e;
        e = (d + temporary1) >>> 0;
        d = c;
        c = b;
        b = a;
        a = (temporary1 + temporary2) >>> 0;
      }
      for (const [index, value] of [a, b, c, d, e, f, g, h].entries()) {
        hash[index] = (hash[index] + value) >>> 0;
      }
    }
    return hash.map(value => value.toString(16).padStart(8, "0")).join("");
  };

  const canonicalDigest = value => sha256(canonicalJson(value));
  const sanitizedCode = value => (
    typeof value === "string" && /^[A-Za-z0-9._-]{1,80}$/.test(value)
      ? value
      : "other"
  );
  const xmlLocalName = name => String(name).split(":").at(-1);
  const decodeXml = value => String(value).replace(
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
      const number = Number.parseInt(code.slice(radix === 16 ? 2 : 1), radix);
      return Number.isNaN(number) ? match : String.fromCodePoint(number);
    }
  );
  const decodeNestedEntities = value => {
    let decoded = String(value);
    for (let count = 0; count < 4; count += 1) {
      const next = decodeXml(decoded);
      if (next === decoded) break;
      decoded = next;
    }
    return decoded;
  };
  const intakeContributorFields = Object.freeze({
    "Title": "title",
    "Owner": "owner",
    "Team": "team",
    "Kind": "kind",
    "Problem": "problem",
    "What changed": "what_changed",
    "Before and after": "before_and_after",
    "Evidence": "evidence",
    "Try it": "try_it",
    "Restricted content": "restricted_content"
  });
  const intakeInternalName = (plan, key) => {
    const value = plan?.target?.columns?.[key];
    if (typeof value !== "string" || !value.trim()) {
      throw new Error(`VERTEX INTAKE COLUMNS: missing ${key}`);
    }
    return value;
  };
  const intakeRequiredFields = new Set(["title", "restricted_content"]);
  const intakeField = (plan, fields, key) => {
    const internalName = intakeInternalName(plan, key);
    if (!Object.prototype.hasOwnProperty.call(fields, internalName)) {
      if (intakeRequiredFields.has(key)) {
        throw new Error(`VERTEX INTAKE FIELDS: missing ${internalName}`);
      }
      return "";
    }
    return fields[internalName];
  };
  const intakeText = value => {
    if (value === null || value === undefined) return "";
    const withoutTags = String(value)
      .replace(/<[^>]*>/g, " ")
      .replace(
        /&(#x[0-9a-f]+|#\d+|amp|lt|gt|quot|apos|nbsp|copy|reg|trade|ndash|mdash|hellip|laquo|raquo|middot);/gi,
        (match, code) => {
          if (code[0] !== "#") {
            return {
              amp: "&",
              lt: "<",
              gt: ">",
              quot: "\"",
              apos: "'",
              nbsp: " ",
              copy: "\u00a9",
              reg: "\u00ae",
              trade: "\u2122",
              ndash: "\u2013",
              mdash: "\u2014",
              hellip: "\u2026",
              laquo: "\u00ab",
              raquo: "\u00bb",
              middot: "\u00b7"
            }[code.toLowerCase()] ?? match;
          }
          const radix = code[1]?.toLowerCase() === "x" ? 16 : 10;
          const number = Number.parseInt(code.slice(radix === 16 ? 2 : 1), radix);
          return Number.isNaN(number) ? match : String.fromCodePoint(number);
        }
      );
    return withoutTags.replace(/\s+/g, " ").trim();
  };
  const intakePersonEmail = value => {
    if (Array.isArray(value)) {
      return intakePersonEmail(value[0]);
    }
    if (value && typeof value === "object") {
      return intakeText(
        value.email ??
        value.Email ??
        value.emailAddress ??
        value.EMail ??
        value.value ??
        ""
      );
    }
    return intakeText(value);
  };
  const normalizeIntakeContent = (plan, value) => {
    const fields = value && typeof value === "object" ? value : {};
    if (!value || typeof value !== "object" || Array.isArray(value)) {
      throw new Error("VERTEX INTAKE FIELDS: fields expansion is missing");
    }
    return Object.fromEntries(
      Object.entries(intakeContributorFields).map(
        ([displayName, columnKey]) => {
          const normalized = displayName === "Owner"
            ? intakePersonEmail(intakeField(plan, fields, columnKey))
            : intakeText(intakeField(plan, fields, columnKey));
          if (columnKey === "title" && !normalized) {
            throw new Error("VERTEX INTAKE FIELDS: Title is blank");
          }
          if (
            columnKey === "restricted_content" &&
            !["yes", "no"].includes(normalized.toLowerCase())
          ) {
            throw new Error(
              "VERTEX INTAKE FIELDS: Restricted content must be Yes or No"
            );
          }
          return [displayName, normalized];
        }
      )
    );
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
  const parseXml = source => {
    const root = {name: "#document", attrs: {}, children: [], text: ""};
    const stack = [root];
    let offset = 0;
    const appendText = text => {
      if (text) stack.at(-1).text += decodeXml(text);
    };
    while (offset < source.length) {
      const start = source.indexOf("<", offset);
      if (start < 0) {
        appendText(source.slice(offset));
        break;
      }
      appendText(source.slice(offset, start));
      if (source.startsWith("<!--", start)) {
        const end = source.indexOf("-->", start + 4);
        if (end < 0) throw new SyntaxError("Unclosed XML comment.");
        offset = end + 3;
        continue;
      }
      if (source.startsWith("<![CDATA[", start)) {
        const end = source.indexOf("]]>", start + 9);
        if (end < 0) throw new SyntaxError("Unclosed CDATA.");
        appendText(source.slice(start + 9, end));
        offset = end + 3;
        continue;
      }
      const end = source.indexOf(">", start + 1);
      if (end < 0) throw new SyntaxError("Unclosed XML tag.");
      const tag = source.slice(start + 1, end).trim();
      if (tag.startsWith("?") || tag.startsWith("!")) {
        offset = end + 1;
        continue;
      }
      if (tag.startsWith("/")) {
        const expected = tag.slice(1).trim();
        if (xmlLocalName(stack.at(-1).name) !== xmlLocalName(expected)) {
          throw new SyntaxError("Mismatched XML tag.");
        }
        stack.pop();
        offset = end + 1;
        continue;
      }
      const selfClosing = tag.endsWith("/");
      const content = selfClosing ? tag.slice(0, -1).trim() : tag;
      const match = /^([^\s]+)/.exec(content);
      if (!match) throw new SyntaxError("Missing XML element name.");
      const attrs = {};
      const attributeText = content.slice(match[0].length);
      for (const attribute of attributeText.matchAll(
        /([^\s=]+)\s*=\s*(["'])(.*?)\2/g
      )) {
        attrs[attribute[1]] = decodeXml(attribute[3]);
      }
      const child = {
        name: match[0],
        attrs,
        children: [],
        text: ""
      };
      stack.at(-1).children.push(child);
      if (!selfClosing) stack.push(child);
      offset = end + 1;
    }
    if (stack.length !== 1 || root.children.length !== 1) {
      throw new SyntaxError("XML document has no single root.");
    }
    return root.children[0];
  };
  const findXml = (node, localName) => {
    if (xmlLocalName(node.name) === localName) return node;
    for (const child of node.children || []) {
      const found = findXml(child, localName);
      if (found) return found;
    }
    return null;
  };
  const childXml = (node, localName) => (
    (node?.children || []).find(
      child => xmlLocalName(child.name) === localName
    ) || null
  );
  const xmlAttribute = (node, localName) => {
    const entry = Object.entries(node.attrs).find(
      ([name]) => xmlLocalName(name) === localName
    );
    return entry?.[1];
  };
  const atomValue = node => {
    if (xmlAttribute(node, "null") === "true") return null;
    if (node.children.length) {
      const values = {};
      for (const child of node.children) {
        const key = xmlLocalName(child.name);
        const value = atomValue(child);
        if (Object.hasOwn(values, key)) {
          values[key] = Array.isArray(values[key])
            ? [...values[key], value]
            : [values[key], value];
        } else {
          values[key] = value;
        }
      }
      return values.element && Object.keys(values).length === 1
        ? values.element
        : values;
    }
    const raw = node.text;
    const value = raw.trim();
    const type = xmlAttribute(node, "type") || "";
    if (type === "Edm.Boolean") return value.toLowerCase() === "true";
    if (/^Edm\.(?:Byte|SByte|Int16|Int32|Int64|Single|Double|Decimal)$/.test(type)) {
      const number = Number(value);
      return Number.isNaN(number) ? raw : number;
    }
    return raw;
  };
  const atomProperties = node => {
    const content = childXml(node, "content");
    const properties = childXml(content, "properties");
    if (!properties) return null;
    return Object.fromEntries(
      properties.children.map(child => [
        xmlLocalName(child.name),
        atomValue(child)
      ])
    );
  };
  const parseAtom = source => {
    const root = parseXml(source);
    const error = findXml(root, "error");
    if (error) {
      return {
        error: {
          code: findXml(error, "code")?.text.trim() || "other"
        }
      };
    }
    if (xmlLocalName(root.name) === "feed") {
      const value = root.children
        .filter(child => xmlLocalName(child.name) === "entry")
        .map(atomProperties)
        .filter(item => item !== null);
      return {value};
    }
    const properties = atomProperties(root);
    if (!properties) throw new SyntaxError("Atom properties are unavailable.");
    return properties;
  };

  const parseResponse = (urlKey, finalUrl, body, site) => {
    if (site) {
      const finalOrigin = String(finalUrl).match(/^(https?:\/\/[^/?#]+)/i)?.[1];
      const siteOrigin = String(site).match(/^(https?:\/\/[^/?#]+)/i)?.[1];
      if (!finalOrigin || !siteOrigin) {
        return {url_key: urlKey, outcome: "auth_redirect", code: "other"};
      }
      if (finalOrigin.toLowerCase() !== siteOrigin.toLowerCase()) {
        return {url_key: urlKey, outcome: "auth_redirect", code: "other"};
      }
    }
    let parsed;
    try {
      try {
        parsed = typeof body === "string" ? JSON.parse(body) : body;
      } catch (_jsonError) {
        if (typeof body !== "string" || !body.trimStart().startsWith("<")) {
          throw _jsonError;
        }
        parsed = parseAtom(body);
      }
    } catch (_error) {
      return {url_key: urlKey, outcome: "not_json", code: "other"};
    }
    if (parsed && typeof parsed === "object" && parsed.error) {
      const code = sanitizedCode(parsed.error.code);
      const retryAfterSeconds = Number.isSafeInteger(
        parsed.error.retryAfterSeconds
      ) && parsed.error.retryAfterSeconds > 0
        ? parsed.error.retryAfterSeconds
        : null;
      return {
        url_key: urlKey,
        outcome: code === "serviceNotAvailable"
          ? "retryable_provider_error"
          : "provider_error",
        code,
        ...(retryAfterSeconds === null
          ? {}
          : {retry_after_seconds: retryAfterSeconds})
      };
    }
    return {
      url_key: urlKey,
      outcome: "ok",
      code: null,
      body: parsed
    };
  };

  const callRecord = response => ({
    url_key: response.url_key,
    outcome: response.outcome,
    code: response.code ?? null,
    ...(Number.isSafeInteger(response.retry_after_seconds)
      ? {retry_after_seconds: response.retry_after_seconds}
      : {})
  });
  const responseBody = (responses, key) => {
    const response = responses.find(row => row.url_key === key);
    return response?.outcome === "ok" ? response.body : null;
  };
  const textValue = value => (
    value === undefined || value === null
      ? ""
      : typeof value === "string"
        ? value
        : canonicalJson(value)
  );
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
  const fieldHashes = (item, sitePage) => {
    const effectiveItem = sitePage?.LayoutWebpartsContent == null
      ? item
      : {...item, LayoutWebpartsContent: sitePage.LayoutWebpartsContent};
    const titleArea = titleAreaFields(effectiveItem);
    const values = {
      title: titleArea.title,
      topic: titleArea.topic,
      banner: item?.BannerImageUrl,
      description: item?.Description,
      canvas: item?.CanvasContent1,
      layout: effectiveItem?.LayoutWebpartsContent
    };
    return Object.fromEntries(
      Object.entries(values).map(([key, value]) => [
        key,
        sha256(textValue(value))
      ])
    );
  };
  const complete = row => (
    row?.incompleteData !== true &&
    (
      !row?.incompleteData ||
      typeof row.incompleteData !== "object" ||
      !Object.values(row.incompleteData).some(value => value === true)
    )
  );
  const pageSummary = (plan, responses) => {
    const listedBody = responseBody(responses, "item") || {};
    const listedItem = listedBody.d ?? listedBody;
    const sitePageBody = responseBody(responses, "site-page") || {};
    const sitePage = sitePageBody.d ?? sitePageBody;
    const fileStateBody = responseBody(responses, "file-state") || {};
    const fileState = fileStateBody.d ?? fileStateBody;
    const item = {
      ...listedItem,
      ...(sitePage.Title == null ? {} : {Title: sitePage.Title}),
      ...(Object.hasOwn(sitePage, "Description") ? {Description: sitePage.Description} : {}),
      ...(Object.hasOwn(sitePage, "BannerImageUrl") ? {BannerImageUrl: sitePage.BannerImageUrl} : {}),
      ...(sitePage.CanvasContent1 == null ? {} : {CanvasContent1: sitePage.CanvasContent1}),
      ...(sitePage.LayoutWebpartsContent == null ? {} : {LayoutWebpartsContent: sitePage.LayoutWebpartsContent}),
    };
    const versionsBody = responseBody(responses, "versions") || {};
    const currentUser = responseBody(responses, "current-user") || {};
    const history = (versionsBody.value || [])
      .filter(row => row && row.VersionLabel)
      .sort((left, right) => compareVersions(
        left.VersionLabel,
        right.VersionLabel
      ))
      .map(row => ({
        version: String(row.VersionLabel),
        created: row.Created ?? null
      }));
    const versions = history.slice(-20);
    const latestPublished = history
      .filter(row => String(row.version).endsWith(".0"))
      .at(-1) || null;
    const providerVersion = sitePage.LatestPublishedVersion ?? sitePage.PublishedVersion ?? null;
    const publishedVersion = providerVersion ?? latestPublished?.version ?? null;
    const publishedRow = publishedVersion == null ? null : history.find(row => row.version === String(publishedVersion));
    const providerPublishedAt = sitePage.PublishedAt ?? sitePage.LastPublishedAt ?? null;
    const publishedVersionAt = publishedRow
      ? publishedRow.created
      : providerVersion != null ? providerPublishedAt : null;
    const resolved = responseBody(responses, "pin-resolve") || {};
    const page = {
      site: String(plan.target.site),
      list_id: String(plan.target.list_id),
      item_id: String(
        plan.target.item_id ||
        resolved.ID ||
        resolved.Id ||
        resolved.id ||
        ""
      ),
      file_name: String(item.FileLeafRef || item.File?.Name || plan.target.file_name),
      url: String(plan.target.page_url || plan.target.url || "")
    };
    return {
      page,
      version: (
        sitePage.OData__UIVersionString ??
        sitePage.UIVersionString ??
        sitePage.Version
      ) == null ? null : String(
        sitePage.OData__UIVersionString ??
        sitePage.UIVersionString ??
        sitePage.Version
      ),
      checked_out:
        typeof sitePage.IsPageCheckedOutToCurrentUser !== "boolean"
          || typeof fileState.CheckOutType !== "number"
          ? null
          : sitePage.IsPageCheckedOutToCurrentUser ||
            fileState.CheckOutType !== 2,
      versions,
      latest_published_version: publishedVersion,
      latest_published_version_at: publishedVersionAt,
      published_at: providerPublishedAt ?? latestPublished?.created ?? null,
      promoted_state: sitePage.PromotedState ?? item.PromotedState ?? null,
      page_layout_type: sitePage.PageLayoutType ?? null,
      moderation: sitePage.ModerationStatus ?? item.ModerationStatus ?? null,
      checkout_user_id: sitePage.IsPageCheckedOutToCurrentUser === true
        ? String(currentUser.Id ?? "")
        : null,
      signed_in: {
        id: String(currentUser.Id ?? ""),
        login: String(currentUser.LoginName ?? ""),
        email: String(currentUser.Email ?? "")
      },
      hashes: fieldHashes(item, sitePage)
    };
  };
  const compareVersions = (left, right) => {
    const a = String(left || "").split(".").map(Number);
    const b = String(right || "").split(".").map(Number);
    for (let index = 0; index < Math.max(a.length, b.length); index += 1) {
      const difference = (a[index] || 0) - (b[index] || 0);
      if (difference !== 0) return difference;
    }
    return 0;
  };
  const metricsSummary = (plan, responses) => {
    const lifetimeBody = responseBody(responses, "analytics-lifetime");
    const dailyBody = responseBody(responses, "analytics-daily");
    const weekBody = responseBody(responses, "analytics-window-7");
    const lifetime = lifetimeBody
      ? {
          views: Number.isInteger(lifetimeBody.access?.actionCount)
            ? lifetimeBody.access.actionCount
            : null,
          unique_viewers: Number.isInteger(lifetimeBody.access?.actorCount)
            ? lifetimeBody.access.actorCount
            : null,
          complete: complete(lifetimeBody)
        }
      : null;
    const rows = Array.isArray(dailyBody?.value)
      ? dailyBody.value
      : Array.isArray(dailyBody?.intervals)
        ? dailyBody.intervals
        : null;
    const weekRows = Array.isArray(weekBody?.value)
      ? weekBody.value
      : Array.isArray(weekBody?.intervals)
        ? weekBody.intervals
        : null;
    const week = weekRows?.length === 1
      ? {
          views: Number.isInteger(weekRows[0].access?.actionCount)
            ? weekRows[0].access.actionCount
            : null,
          unique_viewers: Number.isInteger(weekRows[0].access?.actorCount)
            ? weekRows[0].access.actorCount
            : null,
          complete: complete(weekRows[0])
        }
      : null;
    return {
      page: {
        site: String(plan.target.site),
        list_id: String(plan.target.list_id),
        item_id: String(plan.target.item_id),
        file_name: String(plan.target.file_name),
        url: String(plan.target.page_url || plan.target.url || "")
      },
      lifetime,
      daily: rows === null
        ? null
        : rows.map(row => ({
            date: String(
              row.startDateTime ||
              row.intervalStart ||
              row.date ||
              ""
            ).slice(0, 10),
            views: Number.isInteger(row.access?.actionCount)
              ? row.access.actionCount
              : null,
            unique_viewers: Number.isInteger(row.access?.actorCount)
              ? row.access.actorCount
              : null,
            complete: complete(row)
          })).filter(row => row.date),
      window_aggregates: {"7": week}
    };
  };
  const intakeIndexSummary = (plan, responses) => {
    const pages = responses.filter(row => (
      row.url_key === "intake-index" && row.outcome === "ok"
    ));
    const bodies = pages.map(row => row.body || {});
    const rows = bodies.flatMap(body => Array.isArray(body.value) ? body.value : []);
    const last = bodies.at(-1) || {};
    return {
      list_id: String(plan.target.list_id),
      complete: pages.length > 0 && !last["@odata.nextLink"],
      count: rows.length,
      signed_in: {
        id: String(responseBody(responses, "current-user")?.Id ?? ""),
        login: String(responseBody(responses, "current-user")?.LoginName ?? ""),
        email: String(responseBody(responses, "current-user")?.Email ?? "")
      },
      rows: rows.map(row => ({
        id: String(row.id),
        etag: String(row.eTag ?? ""),
        modified: String(row.lastModifiedDateTime ?? ""),
        content_sha256: canonicalDigest(
          normalizeIntakeContent(plan, row.fields)
        )
      }))
    };
  };
  const intakeContentSummary = (plan, responses) => ({
    list_id: String(plan.target.list_id),
    rows: responses
      .filter(row => row.outcome === "ok" && row.url_key.startsWith("intake-item:"))
      .map(row => {
        const body = row.body || {};
        const fields = body.fields || {};
        const content = normalizeIntakeContent(plan, fields);
        const status = intakeField(plan, fields, "status");
        const statusNote = intakeField(plan, fields, "status_note");
        const issue = intakeField(plan, fields, "issue");
        return {
          id: String(body.id ?? row.url_key.slice("intake-item:".length)),
          etag: String(body.eTag ?? ""),
          content,
          content_sha256: canonicalDigest(content),
          status: status === "" ? null : status,
          status_note: statusNote === "" ? null : statusNote,
          issue: issue === "" ? null : issue
        };
      })
  });
  const summarize = (purpose, plan, responses, observedAt) => {
    const fields = purpose === "metrics"
      ? metricsSummary(plan, responses)
      : purpose === "intake-index"
        ? intakeIndexSummary(plan, responses)
        : purpose === "intake-content"
          ? intakeContentSummary(plan, responses)
          : pageSummary(plan, responses);
    const unsigned = {
      schema_version: "3.0",
      read_id: String(plan.read_id),
      purpose,
      pin_epoch: plan.pin_epoch,
      observed_at: new Date(observedAt)
        .toISOString()
        .replace(/\.\d{3}Z$/, "Z"),
      runner: String(plan.runner),
      calls: responses.map(callRecord),
      ...fields
    };
    return {
      ...unsigned,
      summary_digest: canonicalDigest(unsigned)
    };
  };

  globalThis.VERTEX_READ_CORE = Object.freeze({
    canonicalJson,
    canonicalDigest,
    normalizeIntakeContent,
    parseResponse,
    summarize,
  });
})();
