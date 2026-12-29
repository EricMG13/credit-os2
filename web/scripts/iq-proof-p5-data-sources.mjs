// EX-50-PROOF-01 [HOSTED-4VP-BROWSER].
import assert from "node:assert/strict";
import { execFile, execFileSync, spawn } from "node:child_process";
import { mkdir, mkdtemp, readFile, realpath, rm, stat, unlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { chromium } from "playwright";
import { createIqArtifacts, proofRevision } from "./iq-proof-harness.mjs";
import { button, park, runGuarded } from "./iq-proof-steps.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";

const project = fileURLToPath(new URL("../../", import.meta.url));
const seedScript = fileURLToPath(new URL("./iq-proof-p5-data-sources-seed.py", import.meta.url));
const python = path.join(project, ".venv", "bin", "python");
const run = promisify(execFile);
const roles = ["admin_a", "admin_b", "analyst"];
const adminApi = "/admin/api/data/connectors";
const pickerApi = "/connected/iq/data-sources";
const sourceName = "Internal Research Library";
const reason = "Checked the exact FIGI against the issuer.";
const repairReason = "Restore after checking connector impact.";
const stale = "This source has changed. Review the latest impact.";
const viewports = [
  { width: 1440, height: 900 },
  { width: 1360, height: 768 },
  { width: 1280, height: 800 },
  { width: 1024, height: 768 },
];
const rights = {
  display: true,
  model_processing: true,
  retention: true,
  quote: true,
  export: true,
  onward_distribution: false,
};
const limitations = "Fixture series, end-of-day only.";
const text = (scope, name) => scope.getByText(name, { exact: true });

async function startSeed(resources, out) {
  const workspace = await mkdtemp(path.join(await realpath(tmpdir()), "iq-p5-"));
  resources.defer(() => rm(workspace, { recursive: true, force: true }));
  const tokenFile = path.join(workspace, "sessions.json");
  const relative = path.relative(out, tokenFile);
  assert.ok(relative.startsWith(".." + path.sep), "Session file must be outside proof artifacts");
  const args = [seedScript, "--workspace", workspace];
  const env = {
    PATH: process.env.PATH,
    LANG: process.env.LANG,
    PYTHONPATH: [project, path.join(project, "src")].join(path.delimiter),
    CREDIT_OS_IQ_PROOF_OUT: out,
  };
  const options = { cwd: project, env };
  const child = spawn(python, [...args, "--token-file", tokenFile], {
    ...options,
    stdio: ["ignore", "pipe", "pipe"],
  });
  let stderr = "";
  child.stderr.setEncoding("utf8").on("data", (chunk) => (stderr = (stderr + chunk).slice(-4000)));
  const exited = new Promise((resolve, reject) => {
    child.once("error", reject).once("close", resolve);
  });
  resources.defer(async () => {
    if (child.exitCode === null && child.signalCode === null) child.kill();
    const timer = setTimeout(() => child.kill("SIGKILL"), 5000);
    await exited.finally(() => clearTimeout(timer));
  });
  const lines = createInterface({ input: child.stdout });
  let timer;
  let seed;
  try {
    const line = await Promise.race([
      new Promise((resolve) => lines.once("line", resolve)),
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error("Phase 5 seed timed out")), 30000);
      }),
      exited.then((code) => {
        throw new Error(`Phase 5 seed exited (${code}). ${stderr}`);
      }),
    ]);
    try {
      seed = JSON.parse(line);
    } catch {
      throw new Error("Invalid Phase 5 seed announcement");
    }
  } finally {
    clearTimeout(timer);
    lines.close();
    child.stdout.resume();
  }
  const keys = ["connector_id", "restricted_connector_id", "restricted_obs_id", "unknown_obs_id"];
  assert.ok(
    Object.keys(seed).length === keys.length + 1 &&
      keys.every((key) => typeof seed[key] === "string" && /^[\w-]+$/u.test(seed[key])),
    "Invalid Phase 5 seed IDs",
  );
  assert.ok(
    typeof seed.endpoint === "string" && /^http:\/\/127\.0\.0\.1:\d+\/$/u.test(seed.endpoint),
    "Invalid Phase 5 loopback endpoint",
  );
  assert.equal((await stat(tokenFile)).mode & 0o777, 0o600, "Session file is private");
  let tokens;
  try {
    tokens = JSON.parse(await readFile(tokenFile, "utf8"));
  } catch {
    throw new Error("Cannot read the temporary session file");
  } finally {
    await unlink(tokenFile);
  }
  assert.ok(
    roles.every((role) => typeof tokens?.[role] === "string" && /^[\w-]{43}$/u.test(tokens[role])),
    "Three sessions required",
  );
  assert.equal(new Set(roles.map((role) => tokens[role])).size, roles.length);
  return {
    ...seed,
    tokens,
    async snapshot() {
      await run(python, [...args, "--snapshot"], { ...options, timeout: 15000 });
      return readFile(path.join(workspace, "snapshot.json"), "utf8");
    },
  };
}

async function openAccount(resources, browser, seed, role, viewport, guardList, errors) {
  const context = await browser.newContext({ viewport, serviceWorkers: "block" });
  resources.defer(() => context.close());
  guardList.push(await installOfflineGuard(context));
  await context.addCookies([
    { name: "credit_os_session", value: seed.tokens[role], url: seed.endpoint, httpOnly: true },
  ]);
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  const expected = new Map();
  page.on("pageerror", (error) => {
    errors.pageErrors++;
    errors.details.push(`${role} pageerror: ${error.message}`);
  });
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    const url = message.location().url;
    const status = expected.get(url);
    const failure = /^Failed to load resource: the server responded with a status of (\d{3})\b/u;
    if (status && failure.exec(message.text())?.[1] === String(status)) {
      expected.delete(url);
    } else {
      errors.unexpectedConsoleErrors++;
      errors.details.push(`${role} [${url}]: ${message.text()}`);
    }
  });
  return { page, expectHttpError: (url, status) => expected.set(url, status) };
}

async function goto(page, seed, route) {
  const url = new URL(route, seed.endpoint).href;
  assert.equal((await page.goto(url))?.status(), 200, route);
  assert.equal(page.url(), url);
  await park(page);
}

async function expectAccount(page, profile, name) {
  const account = await page.evaluate(async () => {
    const response = await fetch("/auth/me");
    if (!response.ok) throw new Error("Could not load the signed-in proof account");
    return (await response.json()).account;
  });
  assert.equal(account?.profile_type, profile);
  assert.equal(account?.display_name, name);
  return account;
}

function responseFor(page, url, method) {
  const matches = (reply) => reply.url() === url && reply.request().method() === method;
  return page.waitForResponse(matches);
}

function expectUnchanged(before, after, step) {
  assert.ok(before === after, `${step} left host, IQ, catalog and account tables unchanged`);
}

async function preview(page, opener, impactUrl, seed, rev, currentStatus) {
  const before = await seed.snapshot();
  await opener.focus();
  const [reply] = await Promise.all([
    responseFor(page, impactUrl, "GET"),
    page.keyboard.press("Enter"),
  ]);
  assert.equal(reply.status(), 200);
  const impact = await reply.json();
  assert.equal(impact.connectorId, seed.connector_id);
  assert.equal(impact.currentRev, rev);
  assert.equal(impact.currentStatus, currentStatus);
  assert.equal(impact.proposedAction, "apply_repair");
  assert.equal(impact.cacheInvalidationCount, 1);
  assert.deepEqual(impact.affectedItems, []);
  assert.deepEqual(
    impact.permissionDelta.display,
    currentStatus === "suspended" ? { before: false, after: true } : undefined,
  );
  const dialog = page.getByRole("dialog", { name: `Review impact for ${sourceName}` });
  await dialog.waitFor();
  await text(dialog, currentStatus).waitFor();
  expectUnchanged(before, await seed.snapshot(), "Impact preview");
  return dialog;
}

async function apply(page, dialog, repairUrl, expectedRev, expectedStatus) {
  await dialog.getByRole("textbox", { name: /^Reason(?:\s*\*)?$/u }).fill(repairReason);
  const [reply] = await Promise.all([
    responseFor(page, repairUrl, "POST"),
    button(dialog, "Apply").click(),
  ]);
  assert.equal(reply.status(), expectedStatus);
  const request = reply.request().postDataJSON();
  assert.equal(request.expectedRev, expectedRev);
  assert.equal(request.action, "apply_repair");
  assert.equal(request.reason, repairReason);
  assert.match(request.operationId, /^[\w-]+$/u);
  return reply;
}

async function suspend(seed, listUrl, expectedRev) {
  const response = await fetch(listUrl, {
    method: "POST",
    redirect: "error",
    signal: AbortSignal.timeout(10000),
    headers: {
      Cookie: `credit_os_session=${seed.tokens.admin_b}`,
      Origin: new URL(seed.endpoint).origin,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      connectorId: seed.connector_id,
      action: "suspend",
      expectedRev,
      operationId: "second-admin-suspend",
    }),
  });
  assert.equal(response.status, 200, "Admin B suspended the source");
  const receipt = await response.json();
  assert.equal(receipt.status, "suspended");
  assert.equal(receipt.rev, expectedRev + 1);
}

async function adminFlow({ page, expectHttpError }, seed, capture) {
  await goto(page, seed, "/admin/data");
  await expectAccount(page, "admin", "Admin A");
  // The open modal hides the panel from the accessibility tree. Read the form in the DOM.
  const panel = page.locator('[role="tabpanel"]');
  const queue = panel.locator("section").filter({ has: text(page, "Unmatched candidates") });
  await button(queue, "Load data sources").click();
  const row = queue.locator("tr").filter({ hasText: "BBG000TEST01" });
  const checkbox = row.locator('input[type="checkbox"]');
  const reasonField = queue.locator('input[name="reason"]');
  await text(row, "Exact FIGI").waitFor();
  await checkbox.check();
  await reasonField.fill(reason);
  const expectFigi = async () => {
    assert.equal(await checkbox.isChecked(), true);
    assert.equal(await reasonField.inputValue(), reason);
    assert.equal(await text(queue, "No unmatched candidates are pending.").count(), 0);
  };
  const health = panel.getByRole("region", { name: "Connector health" });
  const refresh = button(health, "Refresh connectors");
  await refresh.click();
  await health.getByRole("combobox", { name: "Connector" }).selectOption(seed.connector_id);
  await reasonField.scrollIntoViewIfNeeded();
  await capture(page, "figi-selected");
  const opener = button(health, "Preview impact");
  const listUrl = new URL(adminApi, seed.endpoint).href;
  const sourceUrl = `${listUrl}/${seed.connector_id}`;
  const impactUrl = `${sourceUrl}/impact-preview?action=apply_repair`;
  const repairUrl = `${sourceUrl}/repair`;

  // Production register, validate and approve advance the original revision to 3.
  const rev = 3;
  const initial = await preview(page, opener, impactUrl, seed, rev, "approved");
  await expectFigi();
  await capture(page, "impact-preview");
  await suspend(seed, listUrl, rev);
  const suspended = await seed.snapshot();
  expectHttpError(repairUrl, 409);
  const conflict = await apply(page, initial, repairUrl, rev, 409);
  assert.deepEqual(await conflict.json(), { error: "stale_preview", message: stale });
  await text(health.getByRole("alert"), stale).waitFor();
  expectUnchanged(suspended, await seed.snapshot(), "Stale Apply");
  await expectFigi();
  await capture(page, "stale-preview");

  const fresh = await preview(page, opener, impactUrl, seed, rev + 1, "suspended");
  const [refreshed, applied] = await Promise.all([
    responseFor(page, listUrl, "GET"),
    apply(page, fresh, repairUrl, rev + 1, 200),
  ]);
  const result = await applied.json();
  assert.equal(result.replayed, false);
  assert.equal(result.status, "approved");
  assert.equal(result.rev, rev + 2);
  assert.equal(refreshed.status(), 200);
  await health.getByText(/^Status approved ·/u).waitFor();
  await text(health.getByRole("status"), `${sourceName} repaired.`).waitFor();
  await opener.and(page.locator(":focus")).waitFor();
  await expectFigi();
  await capture(page, "repaired-focus-returned");

  const refuseRefresh = (route) => route.fulfill({ status: 503, json: { error: "unavailable" } });
  await page.route(listUrl, refuseRefresh, { times: 1 });
  expectHttpError(listUrl, 503);
  const [failure] = await Promise.all([responseFor(page, listUrl, "GET"), refresh.click()]);
  assert.equal(failure.status(), 503);
  await text(health.getByRole("alert"), "Connector health could not be confirmed.").waitFor();
  await expectFigi();
  await capture(page, "connector-refresh-refused", {
    simulatedFailure: "playwright-route-503-frontend-error-handling",
  });
}

async function observation(page, seed, connector, id) {
  const url = new URL(`${pickerApi}/${connector}/observations/${id}`, seed.endpoint).href;
  const query = new URLSearchParams({ source: connector, obs: id });
  const navigation = `/iq?${query}`;
  const [reply] = await Promise.all([responseFor(page, url, "GET"), goto(page, seed, navigation)]);
  return reply;
}

async function analystFlow({ page, expectHttpError }, seed, capture) {
  expectHttpError(new URL("/connected/iq/sessions", seed.endpoint).href, 403);
  expectHttpError(new URL("/connected/iq/topics?q=", seed.endpoint).href, 403);
  await goto(page, seed, "/iq");
  const account = await expectAccount(page, "analyst", "Proof Analyst");
  assert.equal(account.capabilities?.iq_access, true, "The Analyst has an IQ access grant");
  const trigger = button(page, "Data sources");
  await trigger.waitFor();
  const [reply] = await Promise.all([
    responseFor(page, new URL(pickerApi, seed.endpoint).href, "GET"),
    trigger.click(),
  ]);
  assert.equal(reply.status(), 200);
  // The offline source has no successful provider health check timestamp.
  assert.deepEqual(await reply.json(), {
    connectors: [
      {
        connectorId: seed.connector_id,
        displayName: sourceName,
        sourceClass: "internal_documents",
        cutoffPolicy: "as_of_date",
        freshness: "unavailable",
        coverage: ["issuer", "period"],
        fields: [{ fieldId: "spread", label: "Reported spread", unit: "bp", limitations }],
        rights,
      },
    ],
  });
  const picker = page.getByRole("region", { name: "Data sources" });
  await picker.getByRole("heading", { name: sourceName, exact: true }).waitFor();
  for (const label of [
    "internal documents · unavailable",
    "Coverage issuer, period · Cutoff policy as of date",
    ...Object.entries(rights).map(
      ([right, allowed]) => `${right.replaceAll("_", " ")} · ${allowed ? "Allowed" : "Denied"}`,
    ),
  ]) {
    await text(picker, label).waitFor();
  }
  const field = picker.getByRole("listitem").filter({ hasText: /^Reported spread · /u });
  await text(field, limitations).waitFor();
  assert.equal(
    (await field.innerText()).replace(/\s+/gu, " "),
    `Reported spread · bp ${limitations}`,
  );
  const pickerText = await picker.innerText();
  const privateDetails = /private proof|private_library|operator|@example\.test|binding/iu;
  const internalDetails = /\/tmp\/|host_private|retr(?:y|ies)|spend|cost|denied count|\$/iu;
  assert.doesNotMatch(pickerText, privateDetails);
  assert.doesNotMatch(pickerText, internalDetails);
  await capture(page, "analyst-source-picker");

  const visible = await observation(page, seed, seed.connector_id, "reported-spread");
  assert.equal(visible.status(), 200);
  await text(page, "42 bp").waitFor();

  const denied = [];
  for (const [connector, id, step] of [
    [seed.restricted_connector_id, seed.restricted_obs_id, "restricted-observation"],
    [seed.connector_id, seed.unknown_obs_id, "unknown-observation"],
  ]) {
    const route = `${pickerApi}/${connector}/observations/${id}`;
    expectHttpError(new URL(route, seed.endpoint).href, 404);
    const reply = await observation(page, seed, connector, id);
    assert.equal(reply.status(), 404);
    assert.deepEqual(await reply.json(), { error: "unavailable" });
    const heading = page.getByRole("heading", { name: "Unavailable", exact: true });
    await heading.waitFor();
    const view = page.locator("section").filter({ has: heading });
    await text(view.getByRole("status"), "This item is unavailable.").waitFor();
    denied.push(await view.innerText());
    await capture(page, step);
  }
  assert.equal(denied[0], denied[1], "Restricted and unknown observations render identically");
}

async function proveViewport(browser, out, viewport) {
  await using resources = new AsyncDisposableStack();
  const seed = await startSeed(resources, out);
  const guards = [];
  const errors = { unexpectedConsoleErrors: 0, pageErrors: 0, details: [] };
  const steps = {};
  const capture = async (page, step, meta = {}) => {
    await park(page);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    assert.equal(Math.max(0, overflow), 0, `Horizontal overflow at ${step}`);
    const filename = `${viewport.width}x${viewport.height}-${step}.png`;
    await page.screenshot({ path: path.join(out, filename), animations: "disabled" });
    steps[step] = { outcome: "passed", screenshot: filename, ...meta };
  };
  const admin = await openAccount(resources, browser, seed, "admin_a", viewport, guards, errors);
  const analyst = await openAccount(resources, browser, seed, "analyst", viewport, guards, errors);
  await runGuarded(async () => {
    await adminFlow(admin, seed, capture);
    await analystFlow(analyst, seed, capture);
    const { details, ...counts } = errors;
    assert.deepEqual(counts, { unexpectedConsoleErrors: 0, pageErrors: 0 }, details.join("\n"));
  }, guards);
  const { unexpectedConsoleErrors, pageErrors } = errors;
  return { ...viewport, horizontalOverflow: 0, unexpectedConsoleErrors, pageErrors, steps };
}

function gitClean() {
  return execFileSync("git", ["status", "--porcelain"], { cwd: project, encoding: "utf8" }) === "";
}

const sha = proofRevision(project);
assert.equal(process.env.CREDIT_OS_PROOF_SHA ?? sha, sha, "Proof SHA matches checkout");
assert.ok(gitClean(), "Proof requires a clean checkout");
const outEnv = process.env.CREDIT_OS_IQ_PROOF_OUT;
const output = outEnv ? path.resolve(project, outEnv) : (await createIqArtifacts()).directory;
await mkdir(output, { recursive: true });
const out = await realpath(output);

await using resources = new AsyncDisposableStack();
const proxy = await createOfflineProxy();
resources.defer(() => proxy.close());
const channel = process.env.CREDIT_OS_PROOF_BROWSER ?? "chrome";
assert.equal(channel, "chrome", "EX-50-PROOF-01 requires Chrome");
const browser = await chromium.launch({ channel, proxy: proxy.settings });
resources.defer(() => browser.close());
const results = [];
for (const viewport of viewports) results.push(await proveViewport(browser, out, viewport));
const chromeBackgroundHost =
  /(?:^|\.)(?:google\.com|googleapis\.com|gstatic\.com|gvt1\.com|gvt2\.com|chromium\.org)$/iu;
const appProxyAttempts = proxy.attempts.filter(({ target }) => {
  try {
    const host = target.includes("://") ? new URL(target).hostname : target.split(":")[0];
    return !chromeBackgroundHost.test(host);
  } catch {
    return true;
  }
});
assert.deepEqual(appProxyAttempts, [], "No external application proxy attempts permitted");
assert.ok(gitClean(), "Proof left the checkout clean");
const proof = {
  git_clean: true,
  sha,
  browser: `Chrome ${browser.version()}`,
  appProxyAttempts: appProxyAttempts.length,
  chromeBackgroundProxyBlocks: proxy.attempts.length,
  viewports: results,
};
await writeFile(path.join(out, "proof.json"), JSON.stringify(proof, null, 2) + "\n");
console.log("PASS EX-50-PROOF-01 (four Chrome viewports)");
