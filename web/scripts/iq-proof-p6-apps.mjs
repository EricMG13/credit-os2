// Phase 6 Apps acceptance proof for hosted Chrome. The Linux seed uses an inherited pipe.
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
const seedScript = fileURLToPath(new URL("./iq-proof-p6-apps-seed.py", import.meta.url));
const python = path.join(project, ".venv", "bin", "python");
const run = promisify(execFile);
const roles = ["admin", "analyst_a", "analyst_b"];
const apps = "/connected/iq/apps";
const roster = "/admin/api/desk-roster";
const defaults = "/admin/api/desk-defaults";
const desk = "hy-credit";
const held = { error: "sharing_held_pending_d04a" };
const title = "Relative value challenge";
const titleV2 = "Relative value challenge v2";
const cloneId = "proof-private-clone";
const viewports = [
  { width: 1440, height: 900 },
  { width: 1360, height: 768 },
  { width: 1280, height: 800 },
  { width: 1024, height: 768 },
];
const text = (scope, name) => scope.getByText(name, { exact: true });
const input = (form, name) => form.locator(`input[name="${name}"]`);
const fill = (form, name, value) => input(form, name).fill(value);
const view = (page, name) => button(page.getByRole("group", { name: "App views" }), name);

function seedJson(line, message) {
  try {
    return JSON.parse(line);
  } catch {
    throw new Error(message);
  }
}

async function startSeed(resources, out) {
  const workspace = await mkdtemp(path.join(await realpath(tmpdir()), "iq-p6-"));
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
    if (child.exitCode === null && child.signalCode === null) child.kill("SIGTERM");
    const timer = setTimeout(() => child.kill("SIGKILL"), 5000);
    const code = await exited.finally(() => clearTimeout(timer));
    assert.equal(code, 0, "Phase 6 seed stopped cleanly");
    const invocations = JSON.parse(
      await readFile(path.join(workspace, "provider-invocations.json"), "utf8"),
    );
    assert.equal(invocations, 0, "Phase 6 seed measured zero IQ provider invocations");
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
        timer = setTimeout(() => reject(new Error("Phase 6 seed timed out")), 30000);
      }),
      exited.then((code) => {
        throw new Error(`Phase 6 seed exited (${code}) before announcing readiness`);
      }),
    ]);
    seed = seedJson(line, "Invalid Phase 6 seed announcement");
    tokens = seedJson(sessionLine, "Invalid Phase 6 session message");
  } finally {
    clearTimeout(timer);
    lines.close();
    child.stdout.resume();
  }
  const ids = [seed.admin_id, seed.analyst_a_id, seed.analyst_b_id];
  assert.ok(ids.every((id) => Number.isSafeInteger(id) && id > 0));
  assert.equal(new Set(ids).size, roles.length, "Distinct seeded accounts required");
  assert.match(seed.endpoint, /^http:\/\/127\.0\.0\.1:\d+\/$/u);
  assert.equal(seed.connector_id, "internal_library");
  assert.equal(seed.restricted_connector_id, "private_library");
  assert.equal(seed.restricted_canary, "999999937");
  assert.match(seed.cutoff_date, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{6})?\+00:00$/u);
  assert.equal(seed.period, seed.cutoff_date.slice(0, 10));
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

const endpoint = (seed, route) => new URL(route, seed.endpoint).href;
const responseFor = (page, url, method) =>
  page.waitForResponse((reply) => reply.url() === url && reply.request().method() === method);

function expectUnchanged(before, after, step) {
  assert.ok(before === after, `${step} left host, IQ, catalog and account tables unchanged`);
}

async function submit(control, seed, route, status = 200, alternate = status) {
  const [reply] = await Promise.all([
    responseFor(control.page(), endpoint(seed, route), "POST"),
    control.click(),
  ]);
  assert.ok(
    [status, alternate].includes(reply.status()),
    `POST ${route} returned ${reply.status()}`,
  );
  return reply;
}

function expectNoPrivateData(content, seed, surface) {
  for (const sentinel of [seed.restricted_canary, seed.restricted_connector_id]) {
    assert.ok(!content.includes(sentinel), `Restricted data appeared in ${surface}`);
  }
}

async function expectAnalystDom(page, seed) {
  expectNoPrivateData(
    await page.locator("body").evaluate((body) => body.outerHTML),
    seed,
    "IQ DOM",
  );
}

async function enrollDeskAnalysts(page, seed) {
  await goto(page, seed, "/admin/users");
  const account = await expectAccount(page, "admin", "Proof Admin");
  assert.equal(account.id, seed.admin_id);
  await button(page, "Load directory & governance").click();
  await button(page, "Desk roster & defaults").click();
  const form = page.getByRole("form", { name: "Desk membership" });
  const reason = "Assign analyst to HY credit desk for Phase 6 proof";
  await text(page, "Roster rev 0").waitFor();
  assert.equal(await page.getByRole("alert").count(), 0);
  const analystIds = [seed.analyst_a_id, seed.analyst_b_id];
  for (const [expectedRev, analystId] of analystIds.entries()) {
    await fill(form, "desk", desk);
    await form.locator('select[name="account"]').selectOption(String(analystId));
    await form.locator('select[name="action"]').selectOption("add");
    await fill(form, "reason", reason);
    const reply = await submit(button(form, "Save membership"), seed, roster, 200, 201);
    assert.deepEqual(reply.request().postDataJSON(), {
      desk_id: desk,
      account_id: analystId,
      action: "add",
      reason,
      expected_roster_rev: expectedRev,
    });
    const receipt = await reply.json();
    assert.equal(receipt.rosterRev, expectedRev + 1);
    assert.equal(receipt.status, "active");
    await text(page, `Roster rev ${expectedRev + 1}`).waitFor();
  }
  const rows = page
    .locator('table[aria-label="Desk memberships"]')
    .getByRole("row")
    .filter({ hasText: desk });
  const analystA = rows.filter({ hasText: "Analyst A (analyst-a@example.test)" });
  const analystB = rows.filter({ hasText: "Analyst B (analyst-b@example.test)" });
  await text(analystA, "Active").waitFor();
  await text(analystB, "Active").waitFor();
  assert.equal(await page.getByRole("alert").count(), 0);
  return analystA;
}

async function expectDeskDefaultHold({ page, expectHttpError }, seed, appId) {
  const form = page.getByRole("form", { name: "Desk default" });
  await fill(form, "desk", desk);
  await fill(form, "app", appId);
  await fill(form, "version", "1");
  await form.locator('select[name="status"]').selectOption("active");
  await fill(form, "reason", "Check the Phase 6 desk-default approval hold");
  expectHttpError(endpoint(seed, defaults), 409);
  const before = await seed.snapshot();
  const reply = await submit(button(form, "Save desk default"), seed, defaults, 409);
  assert.deepEqual(await reply.json(), held);
  expectUnchanged(before, await seed.snapshot(), "Admin D04a desk-default hold");
  await page
    .getByRole("alert")
    .filter({ hasText: "Activating desk defaults is held pending D04a approval." })
    .waitFor();
}

async function runSafeAlternative(page, seed, capture) {
  const composer = page.getByRole("form", { name: "App composer" });
  assert.equal(await input(composer, "title").inputValue(), "");
  const blocks = composer.getByRole("list", { name: "Block order" });
  assert.equal(await blocks.getByRole("listitem").count(), 0);
  await view(page, "Templates").click();
  const gallery = page.getByRole("region", { name: "Starter templates" });
  const onboarding = gallery.getByRole("region", { name: "App onboarding" });
  await text(onboarding, "Get started with apps").waitFor();
  assert.equal(await onboarding.getByRole("listitem").count(), 3);
  const templateCard = (name) => gallery.getByRole("article", { name, exact: true });
  await templateCard(title).waitFor();
  await templateCard("Earnings and decision review").waitFor();
  await text(templateCard("New issue review"), "Held clauses (K3, 40D K9a)").waitFor();
  const ll2 = templateCard("Leveraged loans grid (LL-2)");
  await text(ll2, "Held (LL-2 / V4-K16-14)").waitFor();
  const launch = button(ll2, "Launch Leveraged Loans (LL-2)");
  assert.equal(await launch.isDisabled(), true);
  assert.equal(await launch.getAttribute("aria-disabled"), "true");
  const before = await seed.snapshot();
  await button(onboarding, "Dismiss onboarding").click();
  await onboarding.waitFor({ state: "hidden" });
  expectUnchanged(before, await seed.snapshot(), "Dismissing onboarding");
  await capture(page, "analyst-templates-gallery");

  const beforeSafeAlternative = await seed.snapshot();
  await button(ll2, "Safe alternative").click();
  const grid = page.getByRole("region", { name: "Trial-3 document grid" });
  const runTrial = button(grid, "Run Trial-3");
  await runTrial.waitFor();
  assert.equal(await view(page, "Trial-3 Grid").getAttribute("aria-pressed"), "true");
  await page.getByText(/does not satisfy V4-K16-14/u).waitFor();
  assert.equal(await runTrial.isEnabled(), true);
  expectUnchanged(beforeSafeAlternative, await seed.snapshot(), "Opening the safe alternative");

  const confirm = button(grid, "Confirm Trial-3 & unlock bulk");
  assert.equal(await confirm.isDisabled(), true);
  const route = `${apps}/trial-grid`;
  const reply = await submit(runTrial, seed, route);
  const { definition } = reply.request().postDataJSON();
  assert.equal(definition.title, "Generic Trial-3");
  assert.ok(definition.blocks.some(({ blockId }) => blockId === "clause_check"));
  const result = await reply.json();
  assert.equal(result.modelCalls, 0);
  assert.equal(result.bulkOfferAllowed, false);
  await text(grid, "Bulk locked until Trial-3 confirmed").waitFor();
  for (const label of ["Model calls: 0", "Trial: 3 / 3", "Queued for bulk: 2"]) {
    await text(grid, label).waitFor();
  }
  const table = grid.getByRole("table", { name: "Trial-3 results" });
  for (const [id, label] of [
    ["L1", "Absent in fully searched document"],
    ["L2", "Unreadable evidence"],
    ["L3", "Found"],
    ["L4", "Not attempted"],
    ["L5", "Not attempted"],
  ]) {
    const row = table.getByRole("row").filter({ has: text(page, id) });
    await text(row, label).waitFor();
  }
  const confirmed = await submit(confirm, seed, route);
  const request = confirmed.request().postDataJSON();
  assert.equal(request.trialConfirmed, true);
  assert.ok(
    typeof result.trialReceipt === "string" && request.trialReceipt === result.trialReceipt,
  );
  const offer = await confirmed.json();
  assert.equal(offer.modelCalls, 0);
  assert.equal(offer.bulkOfferAllowed, true);
  await text(grid, "Bulk offered").waitFor();
  expectUnchanged(beforeSafeAlternative, await seed.snapshot(), "Running and confirming Trial-3");
  await capture(page, "analyst-trial3-safe-alt");
}

async function previewAndSave(page, seed, capture) {
  await view(page, "Templates").click();
  const template = page.getByRole("article", { name: title, exact: true });
  const route = "/connected/iq/app-templates/tpl-rv-challenge/instantiate";
  const created = await submit(button(template, "Use defaults"), seed, route, 201);
  const { app } = await created.json();
  assert.match(app.appId, /^[\w-]+$/u);
  assert.equal(app.version, 1);
  assert.equal(app.status, "private");
  const form = page.getByRole("form", { name: "App composer" });
  const save = button(form, "Save version");
  await save.waitFor();
  assert.equal(await view(page, "Composer").getAttribute("aria-pressed"), "true");
  assert.equal(await input(form, "appId").inputValue(), app.appId);
  assert.equal(await input(form, "title").inputValue(), title);
  await fill(form, "issuers", "issuer_a, issuer_b, issuer_c");
  await fill(form, "period", seed.period);
  await fill(form, "cutoffDate", seed.cutoff_date);
  const before = await seed.snapshot();
  const reply = await submit(button(form, "Run preview"), seed, `${apps}/preview`);
  const request = reply.request().postDataJSON();
  assert.equal(request.appId, app.appId);
  assert.equal(request.expectedVersion, app.version);
  assert.equal(request.expectedRev, app.rev);
  const raw = await reply.text();
  expectNoPrivateData(raw, seed, "preview response");
  const preview = JSON.parse(raw);
  assert.equal(preview.appVersion, app.version);
  assert.equal(preview.appRev, app.rev);
  assert.equal(preview.modelCalls, 0);
  assert.equal(preview.completionStatus, "complete");
  const rendered = form.getByRole("region", { name: "Source Preview" });
  for (const label of ["Model calls: 0", "Complete", "Cohort median: 140"]) {
    await text(rendered, label).waitFor();
  }
  const metric = rendered.locator("div").filter({ has: text(page, "m_spread") });
  for (const [issuer, value] of [
    ["issuer_a", "125 bp"],
    ["issuer_b", "140 bp"],
    ["issuer_c", "160 bp"],
  ]) {
    await text(metric.getByRole("listitem").filter({ has: text(page, issuer) }), value).waitFor();
  }
  expectUnchanged(before, await seed.snapshot(), "Running Source Preview");
  await text(rendered, "Cohort median: 140").scrollIntoViewIfNeeded();
  await capture(page, "analyst-composer-preview");

  await fill(form, "title", titleV2);
  const saved = await submit(save, seed, `${apps}/${app.appId}/versions`, 201);
  assert.equal((await saved.json()).version, 2);
  await text(page, "Saved version 2.").waitFor();
  return app.appId;
}

async function shareCloneAndRollback({ page, expectHttpError }, seed, appId, capture) {
  await view(page, "Sharing & Versions").click();
  const panel = page.getByRole("region", { name: "Sharing and versions" });
  const versions = panel.getByRole("list", { name: "Versions" });
  const versionRow = (version) =>
    versions.getByRole("listitem").filter({ has: text(page, version) });
  await text(versionRow("v1"), "v1").waitFor();
  await text(versionRow("v2"), "Active").waitFor();
  const share = panel.locator("form").filter({ has: input(page, "recipientId") });
  await fill(share, "recipientId", String(seed.analyst_b_id));
  await fill(share, "deskId", desk);
  await fill(share, "rosterRev", "2");
  const appPath = `${apps}/${appId}`;
  const shares = `${appPath}/shares`;
  expectHttpError(endpoint(seed, shares), 409);
  const before = await seed.snapshot();
  const refused = await submit(button(share, "Share read-only version"), seed, shares, 409);
  assert.deepEqual(await refused.json(), held);
  expectUnchanged(before, await seed.snapshot(), "Analyst D04a share hold");
  await panel
    .getByRole("alert")
    .filter({
      hasText: "Template sharing is currently held pending D04a approval",
    })
    .waitFor();
  await text(panel, "No shares yet.").waitFor();

  const cloneForm = panel.locator("form").filter({ has: input(page, "newAppId") });
  await fill(cloneForm, "newAppId", cloneId);
  const clone = await submit(
    button(cloneForm, "Clone to private copy"),
    seed,
    `${appPath}/clone`,
    201,
  );
  const copied = await clone.json();
  assert.equal(copied.appId, cloneId);
  assert.equal(copied.version, 1);
  assert.equal(copied.status, "private");
  await text(panel, `Cloned to ${cloneId} v1`).waitFor();
  const rollbackButton = button(versionRow("v1"), "Roll back pointer");
  const rollback = await submit(rollbackButton, seed, `${appPath}/rollback-pointer`);
  assert.equal((await rollback.json()).version, 1);
  await text(panel, "Rolled back to v1.").waitFor();
  await text(versionRow("v1"), "Active").waitFor();
  await text(versionRow("v2"), "v2").waitFor();
  await text(versionRow("v1"), "Active").scrollIntoViewIfNeeded();
  await capture(page, "analyst-sharing-versions");
}

async function analystFlow(analyst, seed, capture) {
  const { page } = analyst;
  await goto(page, seed, "/iq");
  const account = await expectAccount(page, "analyst", "Analyst A");
  assert.equal(account.id, seed.analyst_a_id);
  assert.equal(account.capabilities?.iq_access, true);
  const url = endpoint(seed, "/connected/iq/app-catalogue");
  const [catalogue] = await Promise.all([
    responseFor(page, url, "GET"),
    button(page, "Apps").click(),
  ]);
  assert.equal(catalogue.status(), 200);
  expectNoPrivateData(await catalogue.text(), seed, "app catalogue");
  await expectAnalystDom(page, seed);
  await runSafeAlternative(page, seed, capture);
  const appId = await previewAndSave(page, seed, capture);
  await shareCloneAndRollback(analyst, seed, appId, capture);
  return appId;
}

const chromeBackgroundHost =
  /(?:^|\.)(?:google\.com|googleapis\.com|gstatic\.com|gvt1\.com|gvt2\.com|chromium\.org)$/iu;
const applicationAttempts = (proxy) =>
  proxy.attempts.filter(({ target }) => {
    try {
      const host = target.includes("://") ? new URL(target).hostname : target.split(":")[0];
      return !chromeBackgroundHost.test(host);
    } catch {
      return true;
    }
  });

async function proveViewport(browser, proxy, out, viewport, builtBundles) {
  await using resources = new AsyncDisposableStack();
  const seed = await startSeed(resources, out);
  const guards = [];
  const errors = { unexpectedConsoleErrors: 0, pageErrors: 0, details: [] };
  const steps = {};
  const admin = await openAccount(resources, browser, seed, "admin", viewport, guards, errors);
  const analyst = await openAccount(
    resources,
    browser,
    seed,
    "analyst_a",
    viewport,
    guards,
    errors,
  );
  const adminAssets = observeConnectedAssets(admin.page, seed.endpoint, builtBundles);
  const analystAssets = observeConnectedAssets(analyst.page, seed.endpoint, builtBundles);
  const assertClean = () => {
    assert.equal(applicationAttempts(proxy).length, 0, "No external application proxy attempts");
    const { details, ...counts } = errors;
    assert.deepEqual(counts, { unexpectedConsoleErrors: 0, pageErrors: 0 }, details.join("\n"));
  };
  const capture = async (page, step) => {
    await park(page);
    if (page === analyst.page) await expectAnalystDom(page, seed);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    assert.equal(Math.max(0, overflow), 0, `Horizontal overflow at ${step}`);
    assertClean();
    for (const guard of guards) guard.assertOffline();
    const filename = `${viewport.width}x${viewport.height}-${step}.png`;
    await page.screenshot({ path: path.join(out, filename), animations: "disabled" });
    steps[step] = { outcome: "passed", screenshot: filename };
  };

  await runGuarded(async () => {
    const member = await enrollDeskAnalysts(admin.page, seed);
    const appId = await analystFlow(analyst, seed, capture);
    await expectDeskDefaultHold(admin, seed, appId);
    await member.scrollIntoViewIfNeeded();
    await capture(admin.page, "admin-desk-roster");
    assertClean();
  }, guards);
  const [adminBundles, analystBundles] = await Promise.all([adminAssets(), analystAssets()]);
  await resources.disposeAsync();
  assertClean();
  return {
    ...viewport,
    horizontalOverflow: 0,
    appProxyAttempts: 0,
    unexpectedConsoleErrors: errors.unexpectedConsoleErrors,
    pageErrors: errors.pageErrors,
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
  ? path.resolve(project, outEnv, "p6-apps")
  : (await createIqArtifacts()).directory;
await mkdir(output, { recursive: true });
const out = await realpath(output);

await using resources = new AsyncDisposableStack();
const proxy = await createOfflineProxy();
resources.defer(() => proxy.close());
const channel = process.env.CREDIT_OS_PROOF_BROWSER ?? "chrome";
assert.equal(channel, "chrome", "Phase 6 Apps proof requires Chrome");
const browser = await chromium.launch({ channel, proxy: proxy.settings });
resources.defer(() => browser.close());
const results = [];
for (const viewport of viewports) {
  results.push(await proveViewport(browser, proxy, out, viewport, build.bundles));
}
const appProxyAttempts = applicationAttempts(proxy);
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
console.log("PASS Phase 6 Apps (four Chrome viewports)");
