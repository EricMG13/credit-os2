import assert from "node:assert/strict";

const watchlistsPath = "/connected/watchlists";
const libraryPath = "/connected/library";
const listName = "Pinned issuers";
const previewReason = "Retained test record for the S12a Library proof.";
const fields = (items) => ({ name: listName, kind: "issuers", items, shared: false });
const privatePins = (watchlists) =>
  watchlists.find(
    (item) =>
      item.name === listName &&
      item.kind === "issuers" &&
      !item.shared &&
      !item.deskDefault &&
      !item.preset,
  );

async function serviceWatchlists(page, url) {
  const response = await page.request.get(new URL(watchlistsPath, url).href, { maxRedirects: 0 });
  const data = await response.json();
  if (
    (response.status() === 401 && data.error === "unauthorized") ||
    (response.status() === 404 && data.error === "not_available")
  ) {
    return { refusal: response.status(), watchlists: [] };
  }
  assert.equal(response.status(), 200, "watchlist capability check");
  assert.ok(Array.isArray(data.watchlists), "watchlist response contains a collection");
  return { refusal: null, watchlists: data.watchlists };
}

function headersForReplacement(response) {
  const headers = response.headers();
  delete headers["content-length"];
  delete headers["content-encoding"];
  return headers;
}

// proof.serve runs without an account store. In that case only, the candidate's normal
// Library and Watchlists routes get a same-origin fixture that commits and serves revisions.
async function installRoutes(page, url, refusal) {
  const mode = { current: "editable" };
  let saved;
  if (refusal !== null) {
    await page.route(new URL(`${watchlistsPath}**`, url).href, async (route) => {
      const request = route.request();
      const pathname = new URL(request.url()).pathname;
      if (request.method() === "GET" && pathname === watchlistsPath) {
        return route.fulfill({
          json: { watchlists: saved ? [saved] : [], revision: String(saved?.revision ?? 0) },
        });
      }
      const create = request.method() === "POST" && pathname === watchlistsPath && !saved;
      const update =
        request.method() === "PUT" && saved && pathname === `${watchlistsPath}/${saved.id}`;
      if (!create && !update) {
        return route.fulfill({ status: 400, json: { error: "unexpected_watchlist_write" } });
      }
      const payload = request.postDataJSON();
      if (
        payload.name !== listName ||
        payload.kind !== "issuers" ||
        payload.shared !== false ||
        !Array.isArray(payload.items) ||
        payload.revision !== saved?.revision
      ) {
        return route.fulfill({ status: 400, json: { error: "invalid_watchlist" } });
      }
      saved = {
        ...fields(payload.items),
        id: "s12afixture",
        ownerId: 1,
        deskDefault: false,
        preset: false,
        revision: (saved?.revision ?? 0) + 1,
        createdAt: "2026-12-12T09:00:00Z",
        updatedAt: "2026-12-12T09:00:00Z",
      };
      return route.fulfill({ status: create ? 201 : 200, json: saved });
    });
  }

  await page.route(new URL(libraryPath, url).href, async (route) => {
    if (!saved && mode.current !== "preview") return route.fallback();
    const response = await route.fetch({ maxRedirects: 0 });
    assert.equal(response.status(), 200, "the service supplies the published Library fixture");
    const index = await response.json();
    return route.fulfill({
      response,
      headers: headersForReplacement(response),
      json: {
        ...index,
        ...(saved ? { watchlists: [{ ...saved, issuerKeys: saved.items }] } : {}),
        ...(mode.current === "preview" ? { preview: { reason: previewReason } } : {}),
      },
    });
  });
  await page.route(url.href, async (route) => {
    if (mode.current !== "read-only") return route.fallback();
    const response = await route.fetch({ maxRedirects: 0 });
    assert.equal(response.status(), 200);
    const html = await response.text();
    const metadata = /(<meta name="credit-os-mode" content=")(?:synthetic|live)(">)/u;
    assert.match(html, metadata, "the proof switches the real connected entry to read-only mode");
    return route.fulfill({
      response,
      headers: headersForReplacement(response),
      body: html.replace(metadata, "$1preview$2"),
    });
  });
  return mode;
}

function pinControl(cell, issuer, pressed) {
  return cell
    .getByRole("button", { name: `${pressed ? "Unpin" : "Pin"} ${issuer}`, exact: true })
    .and(cell.locator(`button[type="button"][aria-pressed="${String(pressed)}"]`));
}

async function pinState(cell, issuer, pressed, words) {
  const pin = pinControl(cell, issuer, pressed);
  await pin.waitFor({ state: "visible" });
  assert.equal(await pin.textContent(), "", "the control is icon-only");
  assert.equal(await cell.textContent(), words, "the rowheader's text is unchanged");
  const disclosure = cell.getByRole("button", { name: `Show runs of ${issuer}`, exact: true });
  assert.equal(await disclosure.getAttribute("aria-expanded"), "false", "the row is collapsed");
  return pin;
}

async function writePin(page, pin, url, record, items) {
  const method = record ? "PUT" : "POST";
  const address = new URL(record ? `${watchlistsPath}/${record.id}` : watchlistsPath, url).href;
  const [response] = await Promise.all([
    page.waitForResponse(
      (result) => result.url() === address && result.request().method() === method,
    ),
    pin.click(),
  ]);
  const expected = fields(items);
  assert.deepEqual(
    response.request().postDataJSON(),
    record ? { ...expected, revision: record.revision } : expected,
    "the row control writes the exact private list and current revision",
  );
  assert.equal(response.status(), record ? 200 : 201);
  const saved = await response.json();
  assert.deepEqual(saved.items, items);
  assert.equal(saved.revision, (record?.revision ?? 0) + 1);
  if (record) assert.equal(saved.id, record.id);
  return saved;
}

async function diagnostics(page) {
  const policy = await page
    .locator('meta[http-equiv="Content-Security-Policy"]')
    .getAttribute("content");
  assert.match(policy, /(?:^|;\s*)style-src 'self'(?:;|$)/u);
  const record = await page.evaluate(() => window.__motionProbe.diagnostics);
  assert.deepEqual(record.csp, [], "zero CSP violations");
  assert.equal(record.styleElementsAdded, 0, "no runtime style elements added");
  return record;
}

async function checkScene(page, url, issuer, key, theme, width, reducedMotion) {
  await page.setViewportSize({ width, height: 1080 });
  await page.emulateMedia({ reducedMotion });
  await page.addInitScript((value) => localStorage.setItem("credit-os:theme", value), theme);
  const { refusal, watchlists } = await serviceWatchlists(page, url);
  const mode = await installRoutes(page, url, refusal);
  const existing = privatePins(watchlists);
  const items = existing?.items ?? [];
  assert.ok(
    !items.includes(key),
    "the proof starts with an unpinned issuer in the isolated service",
  );
  await page.goto(url.href);
  await page.locator(`html[data-theme="${theme}"]`).waitFor({ state: "attached" });
  const disclosure = page.getByRole("button", { name: `Show runs of ${issuer}`, exact: true });
  const cell = page.getByRole("rowheader").filter({ has: disclosure });
  await cell.waitFor({ state: "visible" });
  const words = `▸${issuer}`;
  const pin = await pinState(cell, issuer, false, words);
  const saved = await writePin(page, pin, url, existing, [key, ...items]);
  await pinState(cell, issuer, true, words);
  const pinned = await diagnostics(page);

  await page.reload();
  await pinState(cell, issuer, true, words);
  const reloaded = await diagnostics(page);
  await page.emulateMedia({ media: "print" });
  const print = await diagnostics(page);
  await page.emulateMedia({ media: "screen" });

  const unpin = await pinState(cell, issuer, true, words);
  await writePin(page, unpin, url, saved, items);
  await pinState(cell, issuer, false, words);
  const unpinned = await diagnostics(page);

  const restricted = {};
  for (const current of ["read-only", "preview"]) {
    mode.current = current;
    await page.reload();
    if (current === "preview") await page.getByText(previewReason, { exact: true }).waitFor();
    await cell.waitFor({ state: "visible" });
    assert.equal(
      await cell.locator('button[aria-label^="Pin "], button[aria-label^="Unpin "]').count(),
      0,
      current,
    );
    restricted[current] = await diagnostics(page);
  }
  return {
    persistence: refusal === null ? "local watchlist service" : "same-origin fixture",
    serviceRefusal: refusal,
    notVerified:
      refusal === null ? [] : ["Authenticated browser writes to the account watchlist store"],
    pinned,
    reloaded,
    print,
    unpinned,
    restricted,
  };
}

// The connected-proof runner supplies a seeded run on its isolated loopback service and installs
// the frame probe on context before navigation.
export async function checkMotionS12a(context, { endpoint, run }) {
  const url = new URL("/", endpoint);
  assert.ok(
    url.protocol === "http:" && url.hostname === "127.0.0.1",
    "S12a writes within the isolated loopback proof service",
  );
  const response = await context.request.get(new URL(libraryPath, url).href, { maxRedirects: 0 });
  assert.equal(response.status(), 200);
  const index = await response.json();
  assert.ok(!index.preview, "the seeded Library is editable before the two restricted scenes");
  const entry = index.catalogue.real.find(({ id }) => id === run);
  const record = Object.values(index.workspace.runs).findLast(({ folder }) => folder === run);
  assert.ok(entry?.name && record?.issuerKey, "the seeded run has a Library row and an issuer key");

  const results = {};
  for (const [theme, width] of [
    ["light", 1440],
    ["dim", 1440],
    ["dark", 1440],
    ["light", 1024],
  ]) {
    for (const reducedMotion of ["no-preference", "reduce"]) {
      const page = await context.newPage();
      try {
        page.setDefaultTimeout(10000);
        results[`${theme}-${width}-${reducedMotion}`] = await checkScene(
          page,
          url,
          entry.name,
          record.issuerKey,
          theme,
          width,
          reducedMotion,
        );
      } finally {
        await page.close();
      }
    }
  }
  return results;
}
