// Wave 1 browser proof against the composed Admin ops handlers and portable exporters.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { lstat, mkdir, mkdtemp, readFile, realpath, rename, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { text as readStream } from "node:stream/consumers";
import { fileURLToPath, pathToFileURL } from "node:url";
import { chromium } from "playwright";
import { expect } from "playwright/test";
import { createIqArtifacts, proofRevision } from "./iq-proof-harness.mjs";
import { button, park, runGuarded } from "./iq-proof-steps.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";

const project = fileURLToPath(new URL("../../", import.meta.url));
const viewports = [
  { width: 1440, height: 900 },
  { width: 1360, height: 768 },
  { width: 1280, height: 800 },
  { width: 1024, height: 768 },
];
const stores = [
  "accounts.db",
  "watchlists.db",
  "screens.db",
  "iq.db",
  "host_private.db",
  "library.db",
  "market.sqlite",
  "signal.db",
  "shared_catalog.db",
];
// The snapshot fixture publishes a library run and leaves the search catalog empty.
const ftsLag = [
  { index: "fts_public_lag", reason: "Index membership or revisions are stale. Rebuild required." },
  { index: "fts_signal_authority_unavailable", reason: "Authority unavailable." },
];
const overviewApi = "/admin/api/overview";
const statusApi = "/admin/api/maintenance/status";
const chromeBackground =
  /(?:^|\.)(?:google\.com|googleapis\.com|gstatic\.com|gvt[12]\.com|chromium\.org)$/iu;
const text = (scope, name) => scope.getByText(name, { exact: true });
const region = (scope, name) => scope.getByRole("region", { name, exact: true });
const secrets = new Set();
const counters = { unexpectedBrowserErrors: 0, horizontalOverflow: 0, tokenLeaks: 0 };

function countTokenLeaks(output, tokens) {
  let count = 0;
  for (const token of tokens) {
    if (output.includes(token)) count++;
  }
  return count;
}

function checkNoTokens(output, location) {
  counters.tokenLeaks += countTokenLeaks(output, secrets);
  assert.equal(counters.tokenLeaks, 0, `Session token in ${location}`);
}

function parseJson(payload, label) {
  try {
    return JSON.parse(payload);
  } catch {
    throw new Error(`Invalid JSON in ${label}`);
  }
}

async function startSeed(resources, workspace) {
  const env = { PYTHONPATH: [project, path.join(project, "src")].join(path.delimiter) };
  for (const key of ["PATH", "LANG", "TMPDIR", "TMP", "TEMP", "SystemRoot", "LOCALAPPDATA"]) {
    if (process.env[key] !== undefined) env[key] = process.env[key];
  }
  const python = process.platform === "win32" ? "Scripts/python.exe" : "bin/python";
  const script = fileURLToPath(new URL("./iq-proof-p7-ops-seed.py", import.meta.url));
  const snapshot = path.join(workspace, "snapshot.html");
  const args = [script, "--snapshot-html", snapshot];
  for (const folder of ["root", "accounts-dir", "host-private-dir", "shared-catalog-dir"]) {
    args.push(`--${folder}`, path.join(workspace, folder));
  }
  const child = spawn(path.join(project, ".venv", python), args, {
    cwd: project,
    env,
    stdio: ["ignore", "pipe", "pipe", "pipe"],
  });
  let stdout = "";
  let stderr = "";
  child.stdout.setEncoding("utf8").on("data", (chunk) => (stdout += chunk));
  child.stderr.setEncoding("utf8").on("data", (chunk) => (stderr += chunk));
  const exited = new Promise((resolve, reject) =>
    child.once("error", reject).once("close", resolve),
  );
  const stop = async () => {
    if (child.exitCode === null && child.signalCode === null) child.kill("SIGTERM");
    const timer = setTimeout(() => child.kill("SIGKILL"), 5000);
    try {
      return await exited;
    } finally {
      clearTimeout(timer);
      checkNoTokens(stdout, "seed stdout");
      checkNoTokens(stderr, "seed stderr");
    }
  };
  resources.defer(stop);
  const lines = createInterface({ input: child.stdout });
  let timer;
  let ready;
  let tokens;
  try {
    const [line, sessionLine] = await Promise.race([
      Promise.all([
        new Promise((resolve) => lines.once("line", resolve)),
        readStream(child.stdio[3]),
      ]),
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error("Admin ops seed timed out")), 30000);
      }),
      exited.then((code) => {
        throw new Error(`Admin ops seed exited before readiness (${code})`);
      }),
    ]);
    tokens = parseJson(sessionLine, "session pipe");
    ready = parseJson(line, "seed announcement");
  } finally {
    clearTimeout(timer);
    lines.close();
    child.stdout.resume();
  }
  for (const role of ["admin", "analyst", "reader"]) {
    const token = tokens?.[role];
    assert.ok(
      typeof token === "string" && /^[\w-]{43}$/u.test(token),
      `Missing session for ${role}`,
    );
    secrets.add(token);
  }
  assert.equal(secrets.size, 3, "Each proof account needs its own session");
  checkNoTokens(stdout, "seed stdout");
  checkNoTokens(stderr, "seed stderr");
  assert.ok(/^http:\/\/127\.0\.0\.1:\d+\/$/u.test(ready?.endpoint), "Expected a loopback seed");
  assert.equal(ready.folder, "P7-ops");
  assert.equal(ready.snapshot_html, snapshot);
  assert.equal(ready.edition_html, path.join(workspace, "edition.html"));
  return {
    ...ready,
    tokens,
    async finish() {
      assert.equal(await stop(), 0, "Admin ops seed did not shut down cleanly");
      const reports = stdout.trim().split(/\r?\n/u);
      assert.equal(reports.length, 2, "Expected readiness and shutdown telemetry from seed");
      const counts = parseJson(reports[1], "seed shutdown report");
      assert.deepEqual(counts, { providerInvocations: 0, hostNetworkAttempts: 0 });
      return counts;
    },
  };
}

async function checkBrowserResponse(request) {
  const response = await request.response();
  assert.ok(response, "Missing completed browser HTTP response");
  checkNoTokens(response.url(), "browser HTTP response URL");
  checkNoTokens(JSON.stringify(await response.allHeaders()), "browser HTTP response headers");
  const status = response.status();
  const bodyAvailable = request.method() !== "HEAD" && status !== 204 && status !== 205;
  if (bodyAvailable && (status < 300 || status >= 400)) {
    checkNoTokens(await response.body(), "browser HTTP response body");
  }
}

function serializeConsoleArgument(value) {
  // Playwright evaluates this function in the browser without its module scope.
  function normalizeConsoleValue(value, seen = new WeakSet()) {
    if (typeof value === "bigint" || typeof value === "symbol") return String(value);
    if (typeof value === "function") return `[Function ${value.name || "anonymous"}]`;
    if (typeof value !== "object" || value === null) return value;
    if (seen.has(value)) return "[Circular]";
    seen.add(value);

    if (value instanceof Error) {
      const keys = new Set(["name", "message", "stack", ...Object.keys(value)]);
      if ("cause" in value) keys.add("cause");
      if (Array.isArray(value.errors)) keys.add("errors");
      return Object.fromEntries(
        Array.from(keys, (key) => [key, normalizeConsoleValue(value[key], seen)]),
      );
    }
    if (value instanceof Map) {
      return Array.from(value.entries(), ([key, entry]) => [
        normalizeConsoleValue(key, seen),
        normalizeConsoleValue(entry, seen),
      ]);
    }
    if (value instanceof Set || Array.isArray(value)) {
      return Array.from(value, (entry) => normalizeConsoleValue(entry, seen));
    }
    return Object.fromEntries(
      Object.keys(value).map((key) => [key, normalizeConsoleValue(value[key], seen)]),
    );
  }

  return JSON.stringify(normalizeConsoleValue(value)) ?? String(value);
}

function verifyConsoleSerialization() {
  const causeToken = "synthetic-cause-token";
  const propertyToken = "synthetic-property-token";
  const error = new Error("Synthetic console error", { cause: { nested: causeToken } });
  error.extra = propertyToken;
  error.self = error;

  function assertErrorDetails() {
    const serialized = serializeConsoleArgument(error);
    const record = JSON.parse(serialized);
    assert.equal(record.message, "Synthetic console error");
    assert.deepEqual(record.cause, { nested: causeToken });
    assert.equal(record.extra, propertyToken);
    assert.equal(record.self, "[Circular]");
    assert.equal(
      countTokenLeaks(serialized, [causeToken, propertyToken]),
      2,
      "Console leak detector missed a synthetic token",
    );
  }
  assertErrorDetails();
  error.toJSON = () => ({ message: "masked" });
  assertErrorDetails();

  const aggregateToken = "synthetic-aggregate-token";
  const serialized = serializeConsoleArgument(new AggregateError([new Error(aggregateToken)]));
  assert.equal(JSON.parse(serialized).errors[0].message, aggregateToken);
  assert.equal(
    countTokenLeaks(serialized, [aggregateToken]),
    1,
    "Console leak detector missed a synthetic token in an aggregate error",
  );
}

async function inspectConsoleMessage(message) {
  for (const arg of message.args()) {
    let inspectionFailure;
    try {
      const serialized = await arg.evaluate(serializeConsoleArgument);
      checkNoTokens(serialized, "browser console argument");
    } catch (error) {
      inspectionFailure = { error };
      throw error;
    } finally {
      try {
        await arg.dispose();
      } catch (error) {
        if (inspectionFailure) {
          throw new AggregateError(
            [inspectionFailure.error, error],
            "Console argument inspection and disposal failed",
          );
        }
        throw error;
      }
    }
  }
}

async function withPage(browser, viewport, options, journey) {
  await using resources = new AsyncDisposableStack();
  const context = await browser.newContext({ viewport, serviceWorkers: "block", ...options });
  resources.defer(() => context.close());
  const guard = await installOfflineGuard(context);
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  const errors = [];
  const pendingChecks = [];
  function onRequestFinished(request) {
    if (!/^https?:/u.test(request.url())) return;
    // Read while the response is available, then surface failures before closing the context.
    pendingChecks.push(checkBrowserResponse(request).catch((error) => ({ error })));
  }
  function recordError(message) {
    counters.unexpectedBrowserErrors++;
    errors.push(message);
  }
  page.on("pageerror", (error) => {
    counters.tokenLeaks += countTokenLeaks(error.message, secrets);
    recordError(`pageerror: ${error.message}`);
  });
  function onConsole(message) {
    const content = message.text();
    counters.tokenLeaks += countTokenLeaks(content, secrets);
    if (message.type() === "error") recordError(`console.error: ${content}`);
    pendingChecks.push(inspectConsoleMessage(message).catch((error) => ({ error })));
  }
  page.on("requestfinished", onRequestFinished);
  page.on("console", onConsole);
  const checks = {
    assertOffline() {
      assert.equal(counters.tokenLeaks, 0, "Session token in browser diagnostics");
      assert.deepEqual(errors, [], "Unexpected browser errors");
    },
  };
  await runGuarded(async () => {
    const failures = [];
    try {
      await journey(page);
    } catch (error) {
      failures.push(error);
    } finally {
      page.off("console", onConsole);
      page.off("requestfinished", onRequestFinished);
      const timedOut = Symbol("Browser inspection drain timeout");
      let timer;
      const deadline = new Promise((resolve) => {
        timer = setTimeout(() => resolve(timedOut), 10_000);
      });
      try {
        for (const check of pendingChecks) {
          const failure = await Promise.race([check, deadline]);
          if (failure === timedOut) {
            failures.push(new Error("Timed out draining browser inspection checks"));
            break;
          }
          if (failure) failures.push(failure.error);
        }
      } finally {
        clearTimeout(timer);
      }
    }
    if (failures.length === 1) throw failures[0];
    if (failures.length > 1) {
      throw new AggregateError(failures, "Page journey or browser inspections failed");
    }
    await context.close();
  }, [guard, checks]);
}

const at = (seed, route) => new URL(route, seed.endpoint).href;

async function checkedBody(response, label) {
  checkNoTokens(JSON.stringify(response.headers()), `${label} response headers`);
  const body = await response.text();
  checkNoTokens(body, `${label} response body`);
  return body;
}

async function signIn(page, seed, role) {
  const session = { name: "credit_os_session", value: seed.tokens[role], url: seed.endpoint };
  await page.context().addCookies([{ ...session, httpOnly: true }]);
  const response = await page.request.get(at(seed, "/auth/me"), { maxRedirects: 0 });
  assert.equal(response.status(), 200, `Session for ${role}`);
  const identity = parseJson(await checkedBody(response, "Session identity"), "Session identity");
  assert.equal(identity.account?.profile_type, role);
}

async function goto(page, seed, route) {
  const response = await page.goto(at(seed, route));
  assert.equal(response?.status(), 200, route);
  await park(page);
  return { response, body: await checkedBody(response, route) };
}

async function loadTab(page, seed, tab, action, endpoint) {
  await goto(page, seed, `/admin/${tab.toLowerCase()}`);
  const panel = page.getByRole("tabpanel", { name: tab, exact: true });
  const [response] = await Promise.all([
    page.waitForResponse((reply) => reply.url() === at(seed, endpoint)),
    button(panel, action).click(),
  ]);
  assert.equal(response.status(), 200, endpoint);
  return { panel, data: parseJson(await checkedBody(response, endpoint), endpoint) };
}

async function checkPage(page, name) {
  const fits = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
  if (!fits) counters.horizontalOverflow++;
  assert.ok(fits, `${name}: page overflows the viewport horizontally`);
  checkNoTokens(await page.content(), `${name} rendered HTML`);
  checkNoTokens(await page.locator("body").innerText(), `${name} page text`);
  const values = await page
    .locator("input, textarea, select")
    .evaluateAll((fields) => fields.map((field) => field.value));
  checkNoTokens(values.join("\n"), `${name} form values`);
}

async function captureChecked(artifacts, page, name) {
  await park(page);
  await checkPage(page, name);
  assert.equal(counters.unexpectedBrowserErrors, 0, "Unexpected browser errors before capture");
  const bytes = await page.screenshot({ animations: "disabled" });
  const filename = `${name}.png`;
  const target = path.join(artifacts.directory, filename);
  await writeFile(target, bytes);
  assert.ok((await lstat(target)).size > 0, name);
  return filename;
}

async function overview(page, seed, artifacts, cell) {
  const { panel, data } = await loadTab(page, seed, "Overview", "Load health status", overviewApi);
  assert.deepEqual(data.k12Health, {
    status: "unhealthy",
    authorityComplete: false,
    authorityRevision: null,
    schemaMismatches: [],
    missingEditions: [],
    ftsLag,
    pendingMarkers: [],
  });
  const integrity = region(panel, "Integrity and authority");
  await expect(text(integrity, "Unhealthy")).toBeVisible();
  await expect(text(integrity, "Healthy")).toHaveCount(0);
  await expect(text(integrity, "Authority reconciliation: Incomplete")).toBeVisible();
  for (const { index, reason } of ftsLag) {
    await expect(text(integrity, `Search index · ${index} — ${reason}`)).toBeVisible();
  }
  const list = panel.getByRole("list", { name: "SQLite stores", exact: true });
  await expect(list.getByRole("listitem")).toHaveCount(stores.length);
  for (const store of stores) {
    const item = list.getByRole("listitem").filter({ has: text(page, store) });
    await expect(text(item, "Healthy")).toBeVisible();
  }
  const release = region(panel, "Release details");
  await expect(text(release, "live")).toBeVisible();
  await expect(text(release, data.release.commit || "Unavailable")).toBeVisible();
  await integrity.scrollIntoViewIfNeeded();
  return captureChecked(artifacts, page, `${cell}-overview`);
}

async function maintenance(page, seed, artifacts, cell) {
  const { panel, data } = await loadTab(
    page,
    seed,
    "Maintenance",
    "Load maintenance status",
    statusApi,
  );
  assert.deepEqual(data.stores, Object.fromEntries(stores.map((store) => [store, "healthy"])));
  assert.deepEqual(data.backups, []);
  assert.equal(data.lastVerifiedBackup, null);
  assert.deepEqual(data.authorityState, { complete: false, revision: null });
  const diagnostics = panel.getByRole("table", { name: "SQLite stores", exact: true });
  await expect(diagnostics.getByRole("rowheader")).toHaveCount(stores.length);
  const operations = region(panel, "Maintenance operations");
  const selector = operations.getByLabel("Backup snapshot", { exact: true });
  await expect(selector).toBeDisabled();
  await expect(selector.locator("option:checked")).toHaveText("No verified backups");
  for (const [label, value] of [
    ["Last verified backup", "No verified backup"],
    ["Authority reconciliation", "Incomplete"],
  ]) {
    await expect(text(operations, label).locator("xpath=following-sibling::dd")).toHaveText(value);
  }
  const open = button(operations, "Restore drill");
  await expect(open).toBeEnabled();
  await operations.scrollIntoViewIfNeeded();
  const status = await captureChecked(artifacts, page, `${cell}-maintenance`);
  await open.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Restore drill", exact: true });
  const reason = dialog.getByRole("textbox", { name: /^Reason/u });
  const validation = text(dialog, "Enter a reason.");
  const submit = button(dialog, "Run restore drill");
  let invalidSubmissionPosts = 0;
  page.context().on("request", (request) => {
    if (request.method() === "POST") invalidSubmissionPosts++;
  });
  for (const value of ["", "   "]) {
    await reason.fill(value);
    await expect(reason).toHaveValue(value);
    await expect(validation).toBeHidden();
    await submit.click();
    await expect(validation).toBeVisible();
    await expect(reason).toBeFocused();
  }
  const overlong = "r".repeat(501);
  await reason.fill("");
  await reason.focus();
  await page.keyboard.insertText(overlong);
  await expect(reason).toHaveValue(overlong);
  await submit.click();
  await expect(dialog.getByRole("alert")).toHaveText(
    "Error: Enter a reason of 500 characters or fewer.",
  );
  await expect(reason).toHaveValue(overlong);
  const drill = await captureChecked(artifacts, page, `${cell}-restore-validation`);
  await button(dialog, "Cancel").click();
  await expect(open).toBeFocused();
  assert.equal(invalidSubmissionPosts, 0, "Invalid restore reasons must send zero POSTs");
  return { status, drill, restorePosts: invalidSubmissionPosts };
}

async function deny(page, seed, role) {
  const signedIn = role !== "unauthenticated";
  if (signedIn) await signIn(page, seed, role);
  const details = [
    ...stores,
    "Integrity and authority",
    "Maintenance operations",
    "Release details",
  ];
  for (const route of ["/admin/overview", "/admin/maintenance"]) {
    const { response, body: returned } = await goto(page, seed, route);
    if (signedIn) {
      assert.equal(new URL(page.url()).pathname, route);
      await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
    } else {
      const redirect = await response.request().redirectedFrom()?.response();
      assert.ok(
        redirect && [302, 303].includes(redirect.status()),
        `${route} redirects signed-out requests`,
      );
      assert.equal(await redirect.headerValue("content-length"), "0", "Sign-in redirect length");
      checkNoTokens(JSON.stringify(redirect.headers()), "sign-in redirect headers");
      // Playwright does not expose the body of a followed redirect.
      const denied = await page.request.get(at(seed, route), { maxRedirects: 0 });
      assert.ok([302, 303].includes(denied.status()), `${route} must redirect`);
      assert.equal(await checkedBody(denied, route), "", "Signed-out redirect must be empty");
      assert.equal(new URL(page.url()).pathname, "/sign-in");
      await expect(page.getByLabel("Work email", { exact: true })).toBeVisible();
    }
    const displayed = await page.locator("body").innerText();
    for (const detail of details) {
      assert.ok(
        !displayed.includes(detail) && !returned.includes(detail),
        `${role}: leaked ${detail}`,
      );
    }
    await expect(page.getByRole("tabpanel", { name: /Overview|Maintenance/u })).toHaveCount(0);
    await checkPage(page, `${role} ${route}`);
  }
  const status = signedIn ? 403 : 401;
  for (const route of [overviewApi, statusApi]) {
    const response = await page.request.get(at(seed, route), { maxRedirects: 0 });
    assert.equal(response.status(), status, `${role} ${route}`);
    assert.deepEqual(parseJson(await checkedBody(response, route), route), {
      error: signedIn ? "forbidden" : "sign in first",
    });
  }
  return { role, apiStatus: status };
}

async function offline(page, seed, modifiedEdition, artifacts, cell) {
  let networkRequests = 0;
  page.context().on("request", (request) => {
    if (/^(?:https?|wss?):/u.test(request.url())) networkRequests++;
  });
  page.on("websocket", () => networkRequests++);
  await page.goto(pathToFileURL(seed.snapshot_html).href);
  const verification = page.locator('section[aria-label="Snapshot verification"]');
  const banner = page.locator("#snapshot-modified-copy");
  const stamp = page.locator(".snapshot-edition > p").first();
  await expect(stamp).toHaveText(/^v1 · Example Analyst · \d{4}-\d{2}-\d{2}$/u);
  await expect(page.getByRole("heading", { name: "Example P", exact: true })).toBeVisible();
  await expect(verification).toBeVisible();
  await button(verification, "Verify").click();
  const modified = text(verification.getByRole("status"), "Modified copy");
  await expect(modified).toHaveCount(0);
  await button(page, "Edit").click();
  await page
    .getByRole("textbox", { name: "Investment thesis", exact: true })
    .fill("The offline copy includes a revised liquidity view.");
  await expect(modified).toBeVisible();
  // Hydration hides the fallback control. Reveal it for the separate print CSS assertion.
  const fallback = page.locator(".snapshot-verify");
  await fallback.evaluate((element) => (element.hidden = false));
  await expect(fallback).toBeVisible();
  await page.emulateMedia({ media: "print" });
  await expect(verification).toHaveCSS("display", "none");
  await expect(fallback).toHaveCSS("display", "none");
  await expect(banner).toHaveText("Modified copy");
  await expect(banner).toBeVisible();
  await expect(stamp).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 0));
  const snapshotPrint = await captureChecked(artifacts, page, `${cell}-snapshot-print`);

  await page.emulateMedia({ media: "screen" });
  await page.goto(pathToFileURL(seed.edition_html).href);
  const editionVerify = page.locator(".edition-verify");
  await editionVerify.locator("summary").click();
  await expect(editionVerify.getByRole("status")).toHaveText(
    "Verified — embedded content matches recorded digest.",
  );
  await page.goto(pathToFileURL(modifiedEdition).href);
  await expect(editionVerify).toBeVisible();
  const notice = page.getByRole("alert");
  await expect(notice).toHaveText(
    "Modified copy — embedded content does not match the recorded digest.",
  );
  await page.emulateMedia({ media: "print" });
  await expect(editionVerify).toHaveCSS("display", "none");
  await expect(notice).toBeVisible();
  await expect(page.locator(".advisory-badge")).toBeVisible();
  const recall = text(
    page,
    "Offline copies cannot be recalled after withdrawal or access revocation.",
  );
  await expect(recall).toBeVisible();
  const editionPrint = await captureChecked(artifacts, page, `${cell}-edition-print`);
  assert.equal(networkRequests, 0, "Portable HTML must make zero network requests");
  return { snapshotPrint, editionPrint, networkRequests };
}

async function assertOutputAncestor(output) {
  let ancestor = output;
  while (true) {
    const parent = path.dirname(ancestor);
    const entry = await lstat(ancestor).catch((error) => {
      if (error.code !== "ENOENT" || parent === ancestor) throw error;
      return null;
    });
    if (entry) {
      assert.ok(entry.isDirectory(), "Proof output ancestor must be a directory");
      assert.equal(await realpath(ancestor), ancestor, "Proof output must not traverse links");
      return;
    }
    ancestor = parent;
  }
}

async function run() {
  verifyConsoleSerialization();
  const revision = proofRevision(project);
  assert.equal(process.env.CREDIT_OS_PROOF_SHA ?? revision, revision, "Hosted proof revision");
  const base = path.join(project, "proof-artifacts");
  const configured = process.env.CREDIT_OS_IQ_PROOF_OUT || "proof-artifacts/iq-proof";
  const output = path.resolve(project, configured);
  assert.ok(output.startsWith(`${base}${path.sep}`), "Proof output must be under proof-artifacts");
  await assertOutputAncestor(output);
  await mkdir(output, { recursive: true });
  assert.equal(await realpath(output), output, "Proof output must not traverse links");
  await using resources = new AsyncDisposableStack();
  const artifacts = await createIqArtifacts();
  resources.defer(() => rm(artifacts.directory, { recursive: true, force: true }));
  await rm(path.join(artifacts.directory, "proof.json"));
  const workspace = await mkdtemp(path.join(await realpath(tmpdir()), "iq-p7-ops-"));
  resources.defer(() => rm(workspace, { recursive: true, force: true }));
  const seed = await startSeed(resources, workspace);
  const edition = await readFile(seed.edition_html, "utf8");
  checkNoTokens(edition, "portable edition");
  checkNoTokens(await readFile(seed.snapshot_html, "utf8"), "portable snapshot");
  const passage = '<article class="prose">Maturities fall in 2028.</article>';
  assert.equal(edition.split(passage).length, 2, "Expected a unique rendered edition passage");
  const modifiedEdition = path.join(workspace, "edition-modified.html");
  await writeFile(modifiedEdition, edition.replace(passage, passage.replace("2028", "2029")));
  const proxy = await createOfflineProxy();
  resources.defer(() => proxy.close());
  const channel = process.env.CREDIT_OS_PROOF_BROWSER ?? "chrome";
  const browser = await chromium.launch({ channel, proxy: proxy.settings });
  resources.defer(() => browser.close());
  const cells = [];
  for (const viewport of viewports) {
    const cell = `${viewport.width}x${viewport.height}`;
    const result = { viewport, denied: [] };
    await withPage(browser, viewport, {}, async (page) => {
      await signIn(page, seed, "admin");
      result.overview = await overview(page, seed, artifacts, cell);
      result.maintenance = await maintenance(page, seed, artifacts, cell);
    });
    for (const role of ["unauthenticated", "analyst", "reader"]) {
      await withPage(browser, viewport, {}, async (page) =>
        result.denied.push(await deny(page, seed, role)),
      );
    }
    await withPage(browser, viewport, { offline: true }, async (page) => {
      result.offline = await offline(page, seed, modifiedEdition, artifacts, cell);
    });
    cells.push(result);
  }
  const version = browser.version();
  await browser.close();
  // Per-context guards reject every external app request, including Chrome's service domains.
  const appProxyAttempts = proxy.attempts.filter(({ method, target }) => {
    const url = new URL(method === "CONNECT" ? `https://${target}` : target);
    return !chromeBackground.test(url.hostname);
  }).length;
  assert.equal(appProxyAttempts, 0, "Unexpected application proxy attempts");
  const seedCounts = await seed.finish();
  assert.equal(counters.unexpectedBrowserErrors, 0, "Unexpected browser errors");
  assert.equal(counters.horizontalOverflow, 0, "Horizontal overflow");
  assert.equal(counters.tokenLeaks, 0, "Session token leaks");
  const receipt = {
    revision,
    browser: `${channel} ${version}`,
    scope: "Wave 1 composed Admin ops and offline print from synthetic issuer data",
    examples: ["P7B-01(a,b)", "P7B-02(a)", "P7B-03", "P7B-04", "P7B-05"],
    appProxyAttempts,
    chromeBackgroundProxyBlocks: proxy.attempts.length - appProxyAttempts,
    ...counters,
    ...seedCounts,
    viewports: cells,
  };
  const proof = JSON.stringify(receipt, null, 2) + "\n";
  const destination = path.join(output, `p7-ops-${path.basename(artifacts.directory).slice(3)}`);
  const message = `PASS iq-proof-p7-ops (${path.relative(project, destination)})`;
  checkNoTokens(proof, "proof.json");
  checkNoTokens(message, "runner stdout");
  await writeFile(path.join(artifacts.directory, "proof.json"), proof);
  await rename(artifacts.directory, destination);
  return message;
}

function formatFailure(error) {
  const diagnostic = String(error?.stack ?? error);
  if (error instanceof AggregateError) {
    return [diagnostic, ...error.errors.map(formatFailure)].join("\n");
  }
  if (error instanceof SuppressedError) {
    return [diagnostic, formatFailure(error.error), formatFailure(error.suppressed)].join("\n");
  }
  return diagnostic;
}

try {
  console.log(await run());
} catch (error) {
  // Browser assertion failures can quote response data. Never forward credentials to CI logs.
  let diagnostic = formatFailure(error);
  for (const token of secrets) diagnostic = diagnostic.replaceAll(token, "[session token removed]");
  console.error(diagnostic);
  process.exitCode = 1;
}
