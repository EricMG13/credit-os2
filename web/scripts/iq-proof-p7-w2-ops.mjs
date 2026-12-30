// W2-E05 / P7B-06: run the Admin Ops journeys against the real Wave 2 HTTP server.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { lstat, mkdir, mkdtemp, readFile, realpath, rename, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { text as readStream } from "node:stream/consumers";
import { fileURLToPath } from "node:url";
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
const authorityRevision = "AR-W2-PROOF";
const signalWarning = {
  index: "fts_signal_authority_unavailable",
  reason: "Authority unavailable.",
};
const marker = "proof-pending-marker";
const reason = "Wave 2 integrated restore verification";
const overviewApi = "/admin/api/overview";
const maintenanceApi = "/admin/api/maintenance";
const statusApi = `${maintenanceApi}/status`;
const restoreApi = `${maintenanceApi}/restore-drill`;
const adminDetails = [...stores, "Integrity and authority", "Maintenance operations"];
const chromeBackground =
  /(?:^|\.)(?:google\.com|googleapis\.com|gstatic\.com|gvt[12]\.com|chromium\.org)$/iu;
const exactText = (scope, name) => scope.getByText(name, { exact: true });
const region = (scope, name) => scope.getByRole("region", { name, exact: true });
const digest = (bytes) => createHash("sha256").update(bytes).digest("hex");
const at = (seed, route) => new URL(route, seed.baseUrl).href;
const origin = (seed) => ({ Origin: new URL(seed.baseUrl).origin });
const secrets = new Set();
const counters = { unexpectedBrowserErrors: 0, horizontalOverflow: 0, tokenLeaks: 0 };

function checkNoDetails(body, details, label) {
  for (const detail of details) assert.ok(!body.includes(detail), `Admin detail in ${label}`);
}

function countTokenLeaks(body, tokens) {
  let count = 0;
  for (const token of tokens) {
    if (body.includes(token)) count++;
  }
  return count;
}

function checkNoTokens(body, label) {
  counters.tokenLeaks += countTokenLeaks(body, secrets);
  assert.equal(counters.tokenLeaks, 0, `Session token in ${label}`);
}

function parseJson(body, label) {
  try {
    return JSON.parse(body);
  } catch {
    throw new Error(`Invalid JSON in ${label}`);
  }
}

async function privateFile(file) {
  const info = await lstat(file);
  assert.ok(info.isFile() && (info.mode & 0o777) === 0o600, "Expected a private fixture file");
  return readFile(file);
}

async function startSeed(resources, workspace) {
  const env = { PYTHONPATH: [project, path.join(project, "src")].join(path.delimiter) };
  for (const key of ["PATH", "LANG", "TMPDIR"]) {
    if (process.env[key] !== undefined) env[key] = process.env[key];
  }
  const authorityFile = path.join(workspace, "authority.json");
  const script = fileURLToPath(new URL("./iq-proof-p7-w2-ops-seed.py", import.meta.url));
  const args = [script, "--authority-file", authorityFile];
  const folders = ["root", "accounts-dir", "host-private-dir", "shared-catalog-dir"];
  for (const folder of folders) args.push(`--${folder}`, path.join(workspace, folder));
  const child = spawn(path.join(project, ".venv", "bin", "python"), args, {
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
        timer = setTimeout(() => reject(new Error("Admin Ops seed timed out")), 30000);
      }),
      exited.then((code) => {
        throw new Error(`Admin Ops seed exited before readiness (${code})`);
      }),
    ]);
    tokens = parseJson(sessionLine, "session pipe");
    ready = parseJson(line, "seed readiness");
  } finally {
    clearTimeout(timer);
    lines.close();
    child.stdout.resume();
  }
  for (const role of ["admin", "analyst", "reader"]) {
    const token = tokens?.[role];
    assert.ok(typeof token === "string" && /^[\w-]{43}$/u.test(token), `Missing ${role} session`);
    secrets.add(token);
  }
  assert.equal(secrets.size, 3, "Each proof role needs its own session");
  checkNoTokens(stdout, "seed stdout");
  checkNoTokens(stderr, "seed stderr");
  assert.match(ready?.baseUrl, /^http:\/\/127\.0\.0\.1:[1-9]\d*\/$/u);
  assert.equal(ready.authorityPath, authorityFile);
  assert.equal(ready.authorityRevision, authorityRevision);
  assert.equal(ready.authoritySha256, digest(await privateFile(authorityFile)));
  assert.equal(ready.editionId, "rev-p7-w2-edition-01");
  return {
    ...ready,
    tokens,
    async finish() {
      assert.equal(await stop(), 0, "Admin Ops seed did not shut down cleanly");
      const reports = stdout.trim().split(/\r?\n/u);
      assert.equal(reports.length, 2, "Expected seed readiness and shutdown telemetry");
      const counts = parseJson(reports[1], "seed shutdown");
      assert.deepEqual(counts, {
        providerInvocations: 0,
        hostNetworkAttempts: 0,
        liveAuthorityUnchanged: true,
        liveHostPinsUnchanged: true,
      });
      assert.equal(digest(await privateFile(authorityFile)), ready.authoritySha256);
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

async function withPage(browser, viewport, journey) {
  await using resources = new AsyncDisposableStack();
  const context = await browser.newContext({ viewport, serviceWorkers: "block" });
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

async function checkedBody(response, label) {
  checkNoTokens(JSON.stringify(response.headers()), `${label} response headers`);
  const body = await response.text();
  checkNoTokens(body, `${label} response body`);
  return body;
}

async function checkedJson(response, status, label, privateDetails = []) {
  assert.equal(response.status(), status, label);
  const body = await checkedBody(response, label);
  checkNoDetails(body, privateDetails, label);
  return parseJson(body, label);
}

async function signIn(page, seed, role) {
  await page
    .context()
    .addCookies([
      { name: "credit_os_session", value: seed.tokens[role], url: seed.baseUrl, httpOnly: true },
    ]);
  const response = await page.request.get(at(seed, "/auth/me"), { maxRedirects: 0 });
  assert.equal((await checkedJson(response, 200, "Session identity")).account?.profile_type, role);
}

async function goto(page, seed, route) {
  const response = await page.goto(at(seed, route));
  assert.equal(response?.status(), 200, route);
  await park(page);
  return checkedBody(response, route);
}

async function checkPage(page, label) {
  const fits = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
  if (!fits) counters.horizontalOverflow++;
  assert.ok(fits, `${label}: horizontal overflow`);
  checkNoTokens(await page.content(), `${label} rendered HTML`);
  checkNoTokens(await page.locator("body").innerText(), `${label} page text`);
  const values = await page
    .locator("input, textarea, select")
    .evaluateAll((fields) => fields.map((field) => field.value));
  checkNoTokens(values.join("\n"), `${label} form values`);
}

async function shot(artifacts, page, name) {
  await park(page);
  await checkPage(page, name);
  assert.equal(counters.unexpectedBrowserErrors, 0, "Unexpected browser errors before capture");
  const bytes = await page.screenshot({ animations: "disabled" });
  assert.ok(bytes.length > 8, `Missing screenshot bytes for ${name}`);
  const filename = `${name}.png`;
  await writeFile(path.join(artifacts.directory, filename), bytes);
  return filename;
}

async function deny(page, seed, role, artifacts, cell) {
  const signedIn = role !== "signed-out";
  if (signedIn) await signIn(page, seed, role);
  const privateDetails = [seed.authorityPath, path.basename(seed.authorityPath), seed.editionId];
  const details = [...adminDetails, authorityRevision, ...privateDetails];
  const screenshots = [];
  for (const tab of ["overview", "maintenance"]) {
    const route = `/admin/${tab}`;
    if (!signedIn) {
      const response = await page.request.get(at(seed, route), { maxRedirects: 0 });
      assert.ok([302, 303].includes(response.status()), `${route} must redirect`);
      assert.equal(await checkedBody(response, route), "", "Signed-out redirect body");
    }
    const returned = await goto(page, seed, route);
    assert.equal(new URL(page.url()).pathname, signedIn ? route : "/sign-in");
    if (signedIn) await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
    else await expect(page.getByLabel("Work email", { exact: true })).toBeVisible();
    const label = `${role} ${tab}`;
    checkNoDetails(returned, details, `${label} response`);
    checkNoDetails(await page.locator("body").innerText(), details, `${label} page text`);
    checkNoDetails(await page.content(), privateDetails, `${label} rendered HTML`);
    await expect(page.getByRole("tabpanel", { name: /Overview|Maintenance/u })).toHaveCount(0);
    const name = `${cell}-${role}-${tab}`;
    if (role === "analyst") await checkPage(page, name);
    else screenshots.push(await shot(artifacts, page, name));
  }
  const status = signedIn ? 403 : 401;
  for (const route of [overviewApi, statusApi, restoreApi]) {
    const options = { maxRedirects: 0, headers: origin(seed) };
    const response =
      route === restoreApi
        ? await page.request.post(at(seed, route), { ...options, data: { reason } })
        : await page.request.get(at(seed, route), options);
    assert.deepEqual(await checkedJson(response, status, `${role} ${route}`, privateDetails), {
      error: signedIn ? "forbidden" : "sign in first",
    });
  }
  return { role, apiStatus: status, screenshots };
}

async function loadTab(page, seed, tab, action, endpoint) {
  await goto(page, seed, `/admin/${tab.toLowerCase()}`);
  const panel = page.getByRole("tabpanel", { name: tab, exact: true });
  const url = at(seed, endpoint);
  const [response] = await Promise.all([
    page.waitForResponse((reply) => reply.url() === url && reply.request().method() === "GET"),
    button(panel, action).click(),
  ]);
  return { panel, data: await checkedJson(response, 200, endpoint) };
}

async function overview(page, seed, artifacts, cell) {
  const { panel, data } = await loadTab(page, seed, "Overview", "Load health status", overviewApi);
  const health = data.k12Health;
  assert.equal(health.status, "degraded");
  assert.equal(health.authorityComplete, true);
  assert.equal(health.authorityRevision, authorityRevision);
  assert.deepEqual(health.schemaMismatches, []);
  assert.deepEqual(health.missingEditions, []);
  assert.deepEqual(health.ftsLag, [signalWarning]);
  assert.deepEqual(health.pendingMarkers, [
    { store: "watchlists.db", kind: "pending_watchlists", count: 1 },
  ]);
  assert.ok(!JSON.stringify(data).includes(marker), "Raw pending marker in overview API");
  const integrity = region(panel, "Integrity and authority");
  await expect(exactText(integrity, "Degraded")).toBeVisible();
  await expect(exactText(integrity, "Healthy")).toHaveCount(0);
  const reconciliation = `Authority reconciliation: Complete · Revision ${authorityRevision}`;
  await expect(exactText(integrity, reconciliation)).toBeVisible();
  const fts = `Search index · ${signalWarning.index} — ${signalWarning.reason}`;
  await expect(exactText(integrity, fts)).toBeVisible();
  const pending = "Pending markers · watchlists.db — pending_watchlists (1)";
  await expect(integrity.getByRole("listitem").filter({ hasText: pending })).toBeVisible();
  await expect(exactText(panel, "Unknown — not reported by server")).toHaveCount(0);
  await expect(panel).not.toContainText(marker);
  await integrity.scrollIntoViewIfNeeded();
  return { health, screenshot: await shot(artifacts, page, `${cell}-overview`) };
}

async function backupAndRefresh(page, seed, operations, selector) {
  await button(operations, "Quiesced backup").click();
  const dialog = page.getByRole("dialog", { name: "Quiesced backup", exact: true });
  const backupUrl = at(seed, `${maintenanceApi}/backup`);
  const statusUrl = at(seed, statusApi);
  const refreshStarted = Promise.withResolvers();
  const releaseRefresh = Promise.withResolvers();
  const pauseRefresh = async (route) => {
    refreshStarted.resolve();
    await releaseRefresh.promise;
    await route.fallback();
  };
  await page.route(statusUrl, pauseRefresh, { times: 1 });
  try {
    const refreshResponse = page.waitForResponse(
      (reply) => reply.url() === statusUrl && reply.request().method() === "GET",
    );
    const backupComplete = page
      .waitForResponse((reply) => reply.url() === backupUrl && reply.request().method() === "POST")
      .then(async (response) => {
        const backup = await checkedJson(response, 200, "Nine-store backup");
        assert.equal(backup.ok, true);
        assert.equal(backup.status, "ok");
        assert.equal(backup.message, "Verified backup of all nine stores.");
      });
    await Promise.all([
      backupComplete,
      // Use the response deadline to bound the wait for the route to start.
      Promise.race([
        refreshStarted.promise,
        refreshResponse.then(() => {
          throw new Error("Maintenance status refresh bypassed the route pause");
        }),
      ]),
      button(dialog, "Confirm").click(),
    ]);
    await expect(selector).toBeDisabled();
    await expect(selector.locator("option:checked")).toHaveText("Loading…");
    await expect(button(operations, "Restore drill")).toBeDisabled();

    const beforeVerification = Date.now();
    releaseRefresh.resolve();
    const response = await refreshResponse;
    const afterVerification = Date.now();
    const data = await checkedJson(response, 200, statusApi);
    const verifiedTime = Date.parse(data.lastVerifiedBackup?.verifiedAt);
    assert.ok(
      beforeVerification <= verifiedTime && verifiedTime <= afterVerification,
      "Verification timestamp must fall within the first verification window",
    );
    return data;
  } finally {
    releaseRefresh.resolve();
    await page.unroute(statusUrl, pauseRefresh);
  }
}

async function maintenance(page, seed, artifacts, cell, firstVerified) {
  const { panel, data: initial } = await loadTab(
    page,
    seed,
    "Maintenance",
    "Load maintenance status",
    statusApi,
  );
  const operations = region(panel, "Maintenance operations");
  const selector = operations.getByRole("combobox", { name: "Backup snapshot", exact: true });
  const restore = button(operations, "Restore drill");
  let data = initial;
  if (firstVerified === null) {
    assert.deepEqual(initial.backups, []);
    assert.equal(initial.lastVerifiedBackup, null);
    await expect(selector).toBeDisabled();
    await expect(selector.locator("option:checked")).toHaveText("No verified backups");
    // An empty selection allows the server-default drill until metadata is refreshing.
    await expect(restore).toBeEnabled();
    data = await backupAndRefresh(page, seed, operations, selector);
  } else {
    assert.deepEqual(
      data.lastVerifiedBackup,
      firstVerified,
      "Subsequent status reads return the cached verification record",
    );
  }
  assert.deepEqual(data.stores, Object.fromEntries(stores.map((store) => [store, "healthy"])));
  assert.ok(Array.isArray(data.backups));
  assert.equal(data.backups.length, 1);
  const [backup] = data.backups;
  assert.equal(backup.verified, true);
  assert.match(backup.id, /^backup-[A-Za-z0-9._-]+$/u);
  assert.ok(Number.isFinite(Date.parse(backup.createdAt)), "Backup creation timestamp");
  const { verifiedAt } = data.lastVerifiedBackup;
  assert.deepEqual(data.lastVerifiedBackup, { id: backup.id, verifiedAt });
  assert.equal(typeof verifiedAt, "string");
  assert.match(verifiedAt, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)$/u);
  assert.notEqual(
    verifiedAt,
    backup.createdAt,
    "Verification timestamp must differ from creation timestamp",
  );
  const verifiedTime = Date.parse(verifiedAt);
  assert.ok(
    verifiedTime > Date.parse(backup.createdAt),
    "Verification must occur after backup creation",
  );
  assert.equal(new Date(verifiedTime).toISOString().slice(0, 19), verifiedAt.slice(0, 19));
  assert.deepEqual(data.authorityState, { complete: true, revision: authorityRevision });
  const diagnostics = panel.getByRole("table", { name: "SQLite stores", exact: true });
  await expect(diagnostics.getByRole("rowheader")).toHaveCount(stores.length);
  for (const [index, store] of stores.entries()) {
    const zone = index < 5 ? "Private" : "Shared";
    const row = diagnostics.getByRole("row", { name: `${store} ${zone} Healthy`, exact: true });
    await expect(row).toBeVisible();
  }
  const stamp = new Intl.DateTimeFormat("en-GB", {
    timeZone: "UTC",
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(verifiedTime);
  await expect(
    exactText(operations, "Last verified backup").locator("xpath=following-sibling::dd"),
  ).toHaveText(`${backup.id} · ${stamp} UTC`);
  await expect(
    exactText(operations, "Authority reconciliation").locator("xpath=following-sibling::dd"),
  ).toHaveText(`Complete · Revision ${authorityRevision}`);
  await expect(selector).toBeEnabled();
  await expect(selector.getByRole("option", { name: backup.id, exact: true })).toHaveCount(1);
  await selector.selectOption(backup.id);
  await expect(selector).toHaveValue(backup.id);
  await operations.scrollIntoViewIfNeeded();
  const screenshots = [await shot(artifacts, page, `${cell}-maintenance`)];
  await restore.click();
  const dialog = page.getByRole("dialog", { name: "Restore drill", exact: true });
  await expect(exactText(dialog, backup.id)).toBeVisible();
  const input = dialog.getByRole("textbox", { name: /^Reason/u });
  const validation = exactText(dialog, "Enter a reason.");
  const submit = button(dialog, "Run restore drill");
  const url = at(seed, restoreApi);
  const posts = [];
  page.context().on("request", (request) => {
    if (request.method() === "POST") posts.push(request);
  });
  for (const value of ["", "   "]) {
    await input.fill(value);
    await expect(input).toHaveValue(value);
    await expect(validation).toBeHidden();
    await submit.click();
    await expect(validation).toBeVisible();
    await expect(input).toBeFocused();
    assert.equal(posts.length, 0, "Invalid reason sent a browser-context restore POST");
  }
  const overlong = "r".repeat(501);
  await input.fill("");
  await input.focus();
  await page.keyboard.insertText(overlong);
  await expect(input).toHaveValue(overlong);
  await submit.click();
  await expect(dialog.getByRole("alert")).toHaveText(
    "Error: Enter a reason of 500 characters or fewer.",
  );
  await expect(input).toHaveValue(overlong);
  screenshots.push(await shot(artifacts, page, `${cell}-restore-validation`));
  const invalidRestorePosts = posts.length;
  assert.equal(invalidRestorePosts, 0, "Overlong reason sent a browser-context restore POST");
  await input.fill(reason);
  const [response] = await Promise.all([
    page.waitForResponse((reply) => reply.url() === url && reply.request().method() === "POST"),
    submit.click(),
  ]);
  const receipt = await checkedJson(response, 200, "Isolated restore drill");
  assert.equal(posts.length, 1, "Expected exactly one browser-context restore POST");
  assert.deepEqual(posts[0].postDataJSON(), { backup_id: backup.id, reason });
  assert.equal(receipt.ok, true);
  assert.equal(receipt.status, "ok");
  const message = "Backup restored and verified in isolated store paths.";
  assert.equal(receipt.message, message);
  await expect(dialog).toBeHidden();
  const result = operations.getByRole("heading", { name: "Restore drill result", exact: true });
  await expect(result).toBeVisible();
  await expect(operations.locator("p").filter({ hasText: message })).toBeVisible();
  await result.scrollIntoViewIfNeeded();
  screenshots.push(await shot(artifacts, page, `${cell}-restore-receipt`));
  return {
    backup,
    lastVerifiedBackup: data.lastVerifiedBackup,
    invalidRestorePosts,
    restoreStatus: response.status(),
    receipt,
    screenshots,
  };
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
  const workspace = await mkdtemp(path.join(await realpath(tmpdir()), "iq-p7-w2-ops-"));
  resources.defer(() => rm(workspace, { recursive: true, force: true }));
  const seed = await startSeed(resources, workspace);
  const proxy = await createOfflineProxy();
  resources.defer(() => proxy.close());
  const browser = await chromium.launch({ channel: "chrome", proxy: proxy.settings });
  resources.defer(() => browser.close());
  const cells = [];
  let firstVerified = null;
  for (const viewport of viewports) {
    const cell = `${viewport.width}x${viewport.height}`;
    const denied = [];
    for (const role of ["signed-out", "reader", "analyst"]) {
      await withPage(browser, viewport, async (page) => {
        denied.push(await deny(page, seed, role, artifacts, cell));
      });
    }
    await withPage(browser, viewport, async (page) => {
      await signIn(page, seed, "admin");
      const health = await overview(page, seed, artifacts, cell);
      const restored = await maintenance(page, seed, artifacts, cell, firstVerified);
      firstVerified ??= restored.lastVerifiedBackup;
      cells.push({ viewport, denied, overview: health, maintenance: restored });
    });
  }
  const browserVersion = browser.version();
  await browser.close();
  const appProxyAttempts = proxy.attempts.filter(({ method, target }) => {
    const url = new URL(method === "CONNECT" ? `https://${target}` : target);
    return !chromeBackground.test(url.hostname);
  }).length;
  assert.equal(appProxyAttempts, 0, "Unexpected application proxy attempts");
  const screenshots = cells.flatMap(({ denied, overview, maintenance }) => [
    ...denied.flatMap((result) => result.screenshots),
    overview.screenshot,
    ...maintenance.screenshots,
  ]);
  assert.equal(screenshots.length, 32, "Expected 32 checked screenshots");
  assert.equal(new Set(screenshots).size, 32, "Expected 32 distinct checked screenshots");
  const seedCounts = await seed.finish();
  assert.equal(counters.unexpectedBrowserErrors, 0, "Unexpected browser errors");
  assert.equal(counters.horizontalOverflow, 0, "Horizontal overflow");
  assert.equal(counters.tokenLeaks, 0, "Session token leaks");
  const receipt = {
    revision,
    browser: `chrome ${browserVersion}`,
    examples: ["P7B-03", "P7B-06", "W2-E05"],
    authorityRevision,
    authoritySha256: seed.authoritySha256,
    appProxyAttempts,
    chromeBackgroundProxyBlocks: proxy.attempts.length - appProxyAttempts,
    ...counters,
    ...seedCounts,
    viewports: cells,
  };
  const proof = JSON.stringify(receipt, null, 2) + "\n";
  checkNoTokens(proof, "proof.json");
  checkNoDetails(proof, [seed.authorityPath, path.basename(seed.authorityPath)], "proof.json");
  const sha256 = digest(proof);
  const proofPath = path.join(artifacts.directory, "proof.json");
  await writeFile(proofPath, proof);
  assert.equal(digest(await readFile(proofPath)), sha256, "Retained proof.json SHA-256");
  const checksum = JSON.stringify({ file: "proof.json", sha256 }) + "\n";
  checkNoTokens(checksum, "proof checksum");
  await writeFile(path.join(artifacts.directory, "proof.sha256.json"), checksum);
  const destination = path.join(output, `p7-w2-ops-${path.basename(artifacts.directory).slice(3)}`);
  const relative = path.relative(project, destination);
  const message = `PASS iq-proof-p7-w2-ops (${relative}) SHA-256 ${sha256}`;
  checkNoTokens(message, "runner stdout");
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
  let diagnostic = formatFailure(error);
  for (const token of secrets) diagnostic = diagnostic.replaceAll(token, "[session token removed]");
  console.error(diagnostic);
  process.exitCode = 1;
}
