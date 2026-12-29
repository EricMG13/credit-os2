// EX-50-PROOF-01 [HOSTED-4VP-BROWSER]. The hosted Linux seed uses an inherited pipe.
import assert from "node:assert/strict";
import { execFile, execFileSync, spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdir, mkdtemp, readFile, realpath, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { text as readStream } from "node:stream/consumers";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { chromium } from "playwright";
import { createIqArtifacts, proofRevision } from "./iq-proof-harness.mjs";
import { button, park, runGuarded } from "./iq-proof-steps.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";
import {
  assertManifestMatches,
  builtBundleHashes,
  sourceProvenance,
  verifyServedBundle,
} from "./source-provenance.mjs";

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
const definition = "Closing option-adjusted spread";
const restrictedValue = "999999937";
const restrictedDefinition = "Restricted proof spread definition";
const adminIq =
  /^\/connected\/iq\/(sessions|memory|topics|starters|budget|admin|selections)(\/|$)/u;
const text = (scope, name) => scope.getByText(name, { exact: true });

function seedJson(line, message) {
  try {
    return JSON.parse(line);
  } catch {
    throw new Error(message);
  }
}

async function startSeed(resources, out) {
  const workspace = await mkdtemp(path.join(await realpath(tmpdir()), "iq-p5-"));
  resources.defer(() => rm(workspace, { recursive: true, force: true }));
  const relative = path.relative(out, workspace);
  assert.ok(relative.startsWith(".." + path.sep), "Seed workspace must be outside proof artifacts");
  const args = [seedScript, "--workspace", workspace];
  const env = {
    PATH: process.env.PATH,
    LANG: process.env.LANG,
    PYTHONPATH: [project, path.join(project, "src")].join(path.delimiter),
  };
  const options = { cwd: project, env };
  const child = spawn(python, [...args, "--serve"], {
    ...options,
    stdio: ["ignore", "pipe", "inherit", "pipe"],
  });
  const exited = new Promise((resolve, reject) => {
    child.once("error", reject).once("close", resolve);
  });
  const metrics = {};
  resources.defer(async () => {
    if (child.exitCode === null && child.signalCode === null) child.kill();
    const timer = setTimeout(() => child.kill("SIGKILL"), 5000);
    const code = await exited.finally(() => clearTimeout(timer));
    assert.equal(code, 0, "Phase 5 seed stopped cleanly");
    const invocations = JSON.parse(
      await readFile(path.join(workspace, "provider-invocations.json"), "utf8"),
    );
    assert.equal(invocations, 0, "Phase 5 seed measured zero IQ provider invocations");
    metrics.providerInvocations = invocations;
  });
  const lines = createInterface({ input: child.stdout });
  let timer;
  let seed;
  let tokens;
  try {
    const [line, sessionLine] = await Promise.race([
      Promise.all([
        new Promise((resolve) => lines.once("line", resolve)),
        readStream(child.stdio[3]),
      ]),
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error("Phase 5 seed timed out")), 30000);
      }),
      exited.then((code) => {
        throw new Error(`Phase 5 seed exited (${code}) before announcing readiness`);
      }),
    ]);
    seed = seedJson(line, "Invalid Phase 5 seed announcement");
    tokens = seedJson(sessionLine, "Invalid Phase 5 session message");
  } finally {
    clearTimeout(timer);
    lines.close();
    child.stdout.resume();
  }
  const keys = ["connector_id", "restricted_connector_id", "restricted_obs_id", "unknown_obs_id"];
  assert.ok(
    Object.keys(seed).length === keys.length + 2 &&
      keys.every((key) => typeof seed[key] === "string" && /^[\w-]+$/u.test(seed[key])),
    "Invalid Phase 5 seed IDs",
  );
  assert.ok(
    typeof seed.endpoint === "string" && /^http:\/\/127\.0\.0\.1:\d+\/$/u.test(seed.endpoint),
    "Invalid Phase 5 loopback endpoint",
  );
  assert.ok(
    typeof seed.observation_time === "string" &&
      /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{6})?\+00:00$/u.test(seed.observation_time),
    "Invalid Phase 5 fixture timestamp",
  );
  assert.ok(
    roles.every((role) => typeof tokens?.[role] === "string" && /^[\w-]{43}$/u.test(tokens[role])),
    "Three sessions required",
  );
  assert.equal(new Set(roles.map((role) => tokens[role])).size, roles.length);
  return {
    ...seed,
    tokens,
    metrics,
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

function observeConnectedAssets(page, endpoint, builtBundles) {
  const origin = new URL(endpoint).origin;
  const observed = new Map();
  const pending = [];
  const failures = [];
  const observe = (response) => {
    const url = new URL(response.url());
    const pathname = url.pathname;
    if (
      url.origin !== origin ||
      !pathname.startsWith("/connected-assets/") ||
      !/\.(?:js|css)$/u.test(pathname)
    )
      return;

    const capture = (async () => {
      assert.equal(response.status(), 200, `Connected asset ${pathname} loaded`);
      const sha256 = verifyServedBundle(pathname, await response.body(), builtBundles);
      observed.set(pathname, sha256);
    })().catch((error) => failures.push(error));
    pending.push(capture);
  };
  page.on("response", observe);
  return async () => {
    page.off("response", observe);
    await Promise.all(pending);
    if (failures.length) throw new AggregateError(failures, "Connected bundle verification failed");
    const assets = [...observed].sort(([left], [right]) => left.localeCompare(right));
    for (const extension of [".js", ".css"]) {
      assert.ok(
        assets.some(([name]) => name.endsWith(extension)),
        `Chrome loaded ${extension}`,
      );
    }
    return assets.map(([pathname, sha256]) => ({ path: pathname, sha256 }));
  };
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
  assert.equal(impact.affectedDraftCount, 0);
  assert.equal(impact.affectedEditionCount, 0);
  assert.equal(impact.cacheInvalidationCount, 1);
  assert.match(impact.impactDigest, /^[0-9a-f]{64}$/u);
  assert.deepEqual(impact.affectedItems, []);
  assert.deepEqual(
    impact.permissionDelta.display,
    currentStatus === "suspended" ? { before: false, after: true } : undefined,
  );
  const dialog = page.getByRole("dialog", { name: `Review impact for ${sourceName}` });
  await dialog.waitFor();
  await text(dialog, currentStatus).waitFor();
  for (const [label, value] of [
    ["Proposed action", "Repair"],
    ["Affected drafts", "0"],
    ["Affected editions", "0"],
    ["Cache invalidations", "1"],
  ]) {
    await dialog
      .locator("span")
      .filter({ hasText: new RegExp(`^${label}\\s*${value}$`, "u") })
      .waitFor();
  }
  await text(dialog, "Permission changes").waitFor();
  if (currentStatus === "suspended") {
    for (const [right, allowed] of Object.entries(rights)) {
      if (!allowed) continue;
      const label = right.replaceAll("_", " ");
      await text(dialog, `${label} false → true`).waitFor();
      await text(dialog, `spread: ${label} false → true`).waitFor();
    }
  } else {
    await text(dialog, "No permission changes.").waitFor();
  }
  expectUnchanged(before, await seed.snapshot(), "Impact preview");
  return { dialog, impactDigest: impact.impactDigest };
}

async function apply(page, { dialog, impactDigest }, repairUrl, expectedRev, expectedStatus) {
  await dialog.getByRole("textbox", { name: /^Reason(?:\s*\*)?$/u }).fill(repairReason);
  const [reply] = await Promise.all([
    responseFor(page, repairUrl, "POST"),
    button(dialog, "Apply").click(),
  ]);
  assert.equal(reply.status(), expectedStatus);
  const request = reply.request().postDataJSON();
  assert.equal(request.expectedRev, expectedRev);
  assert.equal(request.expectedImpactDigest, impactDigest);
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
  const restrictedRoute = `${pickerApi}/${seed.restricted_connector_id}/observations`;
  const restrictedUrl = new URL(`${restrictedRoute}/${seed.restricted_obs_id}`, seed.endpoint);
  const allowed = await page.request.get(restrictedUrl.href, { maxRedirects: 0 });
  assert.equal(allowed.status(), 200, "The authorized account can read the restricted fixture");
  const restricted = (await allowed.json()).observation;
  assert.equal(restricted?.valueText, restrictedValue);
  assert.equal(restricted?.definition, restrictedDefinition);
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
  await health.getByText(/^Status suspended ·/u).waitFor();
  expectUnchanged(suspended, await seed.snapshot(), "Stale Apply");
  await expectFigi();
  await capture(page, "stale-preview");

  const fresh = await preview(page, opener, impactUrl, seed, rev + 1, "suspended");
  await capture(page, "suspended-impact-preview");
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

  const repeat = await preview(page, opener, impactUrl, seed, rev + 2, "approved");
  const refuseRefresh = (route) => route.fulfill({ status: 503, json: { error: "unavailable" } });
  await page.route(listUrl, refuseRefresh, { times: 1 });
  expectHttpError(listUrl, 503);
  const [failure, repairedAgain] = await Promise.all([
    responseFor(page, listUrl, "GET"),
    apply(page, repeat, repairUrl, rev + 2, 200),
  ]);
  const repeatedReceipt = await repairedAgain.json();
  assert.equal(repeatedReceipt.status, "approved");
  assert.equal(repeatedReceipt.rev, rev + 3);
  assert.equal(failure.status(), 503);
  await text(health.getByRole("alert"), "Connector health could not be confirmed.").waitFor();
  await text(health.getByRole("status"), `${sourceName} repaired.`).waitFor();
  assert.equal(await health.getByText(/^Status /u).count(), 0);
  assert.equal(await health.getByRole("combobox", { name: "Connector" }).count(), 0);
  assert.equal(await health.getByRole("combobox", { name: "Action" }).count(), 0);
  assert.equal(await opener.count(), 0);
  await expectFigi();
  await capture(page, "connector-refresh-refused", {
    response: { status: 503, simulated: true },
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

async function expectPermittedObservation(page, seed, reply) {
  assert.equal(reply.status(), 200);
  const body = await reply.json();
  const { observationVersion } = body.observation;
  assert.match(observationVersion, /^[0-9a-f]{64}$/u);
  const stamp = seed.observation_time;
  const period = stamp.slice(0, 10);
  assert.deepEqual(body, {
    observation: {
      connectorId: seed.connector_id,
      descriptorVersion: 1,
      observationId: "reported-spread",
      observationVersion,
      fieldId: "spread",
      issuerId: "xp",
      period,
      valueText: "42",
      displayText: "42 bp",
      unit: "bp",
      scale: "1",
      currency: "USD",
      definition,
      limitations,
      observationTime: stamp,
      publicationTime: stamp,
      releaseVintage: null,
      ingestionTime: stamp,
      timezone: "UTC",
      status: "fresh",
      rights,
    },
  });
  const heading = page.getByRole("heading", { name: "Observation", exact: true });
  await heading.waitFor();
  for (const field of ["42 bp", `${period} · fresh`, definition, limitations]) {
    await text(page, field).waitFor();
  }
  const card = heading.locator("xpath=ancestor::section[1]");
  assert.equal(await card.evaluate((element) => element.scrollWidth - element.clientWidth), 0);
  const responseText = await reply.text();
  const domText = await page.locator("body").textContent();
  for (const sentinel of [restrictedValue, restrictedDefinition]) {
    assert.ok(!responseText.includes(sentinel), "Permitted response exposed private data");
    assert.ok(!domText.includes(sentinel), "Permitted observation exposed private data in the DOM");
  }
}

async function analystFlow({ page, expectHttpError }, seed, capture) {
  const chatRequests = [];
  page.on("request", (request) => {
    const { pathname } = new URL(request.url());
    if (adminIq.test(pathname)) {
      chatRequests.push(pathname);
    }
  });
  await goto(page, seed, "/iq");
  const account = await expectAccount(page, "analyst", "Proof Analyst");
  assert.equal(account.capabilities?.iq_access, true, "The Analyst has an IQ access grant");
  await page.getByRole("tab", { name: "Published", selected: true }).waitFor();
  assert.equal(await page.getByRole("tab", { name: "Ask" }).count(), 0);
  assert.equal(await page.getByRole("link", { name: /memory/iu }).count(), 0);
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
  await expectPermittedObservation(page, seed, visible);
  await capture(page, "permitted-observation");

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
  assert.deepEqual(chatRequests, [], "Research Notes grant did not activate Admin chat routes");
}

async function proveViewport(browser, out, viewport, builtBundles) {
  await using resources = new AsyncDisposableStack();
  const seed = await startSeed(resources, out);
  const guards = [];
  const errors = { unexpectedConsoleErrors: 0, pageErrors: 0, details: [] };
  const steps = {};
  const capture = async (page, step, evidence = {}) => {
    await park(page);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    assert.equal(Math.max(0, overflow), 0, `Horizontal overflow at ${step}`);
    const filename = `${viewport.width}x${viewport.height}-${step}.png`;
    await page.screenshot({ path: path.join(out, filename), animations: "disabled" });
    steps[step] = { outcome: "passed", screenshot: filename, ...evidence };
  };
  const admin = await openAccount(resources, browser, seed, "admin_a", viewport, guards, errors);
  const analyst = await openAccount(resources, browser, seed, "analyst", viewport, guards, errors);
  const adminAssets = observeConnectedAssets(admin.page, seed.endpoint, builtBundles);
  const analystAssets = observeConnectedAssets(analyst.page, seed.endpoint, builtBundles);
  await runGuarded(async () => {
    await adminFlow(admin, seed, capture);
    await analystFlow(analyst, seed, capture);
    const { details, ...counts } = errors;
    assert.deepEqual(counts, { unexpectedConsoleErrors: 0, pageErrors: 0 }, details.join("\n"));
  }, guards);
  const [adminBundles, analystBundles] = await Promise.all([adminAssets(), analystAssets()]);
  const { unexpectedConsoleErrors, pageErrors } = errors;
  await resources.disposeAsync();
  return {
    ...viewport,
    horizontalOverflow: 0,
    unexpectedConsoleErrors,
    pageErrors,
    providerInvocations: seed.metrics.providerInvocations,
    servedBundles: { admin: adminBundles, analyst: analystBundles },
    steps,
  };
}

function gitClean() {
  return execFileSync("git", ["status", "--porcelain"], { cwd: project, encoding: "utf8" }) === "";
}

async function verifyBuild(sha) {
  const assets = path.join(project, "web", "dist", "connected-assets");
  const [source, retained, compiled, bundles] = await Promise.all([
    sourceProvenance(project),
    readFile(path.join(project, "proof-artifacts", "connected-build-manifest.json")),
    readFile(path.join(assets, "source-provenance.json"), "utf8"),
    builtBundleHashes(assets),
  ]);
  assert.equal(source.git_commit, sha, "Build source matches the proof revision");
  assert.equal(source.git_clean, true, "Build source has a clean worktree");
  const manifest = JSON.parse(retained.toString("utf8"));
  assertManifestMatches(JSON.parse(compiled), manifest);
  assertManifestMatches({ ...source, built_bundles: bundles }, manifest);
  return {
    bundles: manifest.built_bundles,
    sha256: createHash("sha256").update(retained).digest("hex"),
  };
}

const sha = proofRevision(project);
assert.equal(process.env.CREDIT_OS_PROOF_SHA ?? sha, sha, "Proof SHA matches checkout");
assert.ok(gitClean(), "Proof requires a clean checkout");
const build = await verifyBuild(sha);
const outEnv = process.env.CREDIT_OS_IQ_PROOF_OUT;
const output = outEnv
  ? path.resolve(project, outEnv, "p5-data-sources")
  : (await createIqArtifacts()).directory;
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
for (const viewport of viewports) {
  results.push(await proveViewport(browser, out, viewport, build.bundles));
}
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
  buildManifestSha256: build.sha256,
  browser: `Chrome ${browser.version()}`,
  browserProxyBlocks: proxy.attempts.length,
  appProxyAttempts: appProxyAttempts.length,
  chromeBackgroundProxyBlocks: proxy.attempts.length - appProxyAttempts.length,
  providerInvocations: results.reduce((count, result) => count + result.providerInvocations, 0),
  viewports: results,
};
await writeFile(path.join(out, "proof.json"), JSON.stringify(proof, null, 2) + "\n");
console.log("PASS EX-50-PROOF-01 (four Chrome viewports)");
