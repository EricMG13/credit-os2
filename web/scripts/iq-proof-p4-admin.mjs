// Cloud Chrome proof for P4-09 (AE-2 Admin, AK-DG9 working routes).
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { createIqArtifacts, proofRevision } from "./iq-proof-harness.mjs";
import { checkThemeContrast, park, runGuarded } from "./iq-proof-steps.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";

const project = fileURLToPath(new URL("../../", import.meta.url));
const roles = ["admin", "analyst", "reader"];
const widths = [1024, 1280, 1360, 1440];
const themes = ["light", "dark", "dim"];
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
const capRoute = "/admin/api/caps/lite_credit_assessment";
const activityDetail = "/connected/activity/p4-admin-lite";
const capReason = "Lower the Lite cap for the Admin proof";
const editLite = "Edit cap for Lite credit assessment";
const maskedChart = "USD chart masked while Hide USD is enabled";
const providerCopy =
  /\b(?:provider (?:cost|spend|charge|budget)\w*|spending cap|estimated cost|what it will cost)\b/i;
const forbiddenKeys = new Set([
  "submission_caps_usd",
  "settled_spent",
  "estimated_remaining",
  "previous_spent",
  "previous_unsettled",
  "nano_aiu",
  "cap_ceiling",
  "cap_usd",
  "provider_cost_usd",
  "hold_usd",
  "step_holds",
  "settled_usd",
  "cost_usd",
  "cap",
  "spent",
  "hold",
  "estimate",
  "previous_cap",
  "held_usd",
  "unknown_exposure_usd",
  "iq_budget_remaining_usd",
  "signal_budget_remaining_usd",
]);
const activityDetailForbiddenKeys = new Set([...forbiddenKeys, "held"]);
const text = (scope, name) => scope.getByText(name, { exact: true });
const button = (scope, name) => scope.getByRole("button", { name, exact: true });
const region = (scope, name) => scope.getByRole("region", { name, exact: true });
const row = (scope, contents) => scope.getByRole("row").filter({ hasText: contents });
const hideUsd = (scope) => scope.getByRole("checkbox", { name: "Hide USD", exact: true });

async function startSeedService(resources) {
  const workspace = await mkdtemp(path.join(tmpdir(), "iq-p4-admin-"));
  resources.defer(() => rm(workspace, { recursive: true, force: true }));
  const pythonBin = process.platform === "win32" ? "Scripts/python.exe" : "bin/python";
  const env = { PYTHONPATH: [project, path.join(project, "src")].join(path.delimiter) };
  for (const key of ["PATH", "LANG", "TMPDIR", "TMP", "TEMP", "SystemRoot", "LOCALAPPDATA"]) {
    if (process.env[key] !== undefined) env[key] = process.env[key];
  }
  const args = [fileURLToPath(new URL("./iq-proof-p4-admin-seed.py", import.meta.url))];
  for (const name of ["root", "accounts-dir", "host-private-dir", "shared-catalog-dir"]) {
    args.push(`--${name}`, path.join(workspace, name));
  }
  const child = spawn(path.join(project, ".venv", pythonBin), args, {
    cwd: project,
    env,
    stdio: ["ignore", "pipe", "pipe"],
  });
  let stderr = "";
  child.stderr.setEncoding("utf8").on("data", (chunk) => (stderr = (stderr + chunk).slice(-8000)));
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
  try {
    const line = await Promise.race([
      new Promise((resolve) => lines.once("line", resolve)),
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error(`Admin seed timed out. ${stderr}`)), 30000);
      }),
      exited.then((code) => Promise.reject(new Error(`Admin seed exited (${code}). ${stderr}`))),
    ]);
    let seed;
    try {
      seed = JSON.parse(line);
    } catch {
      throw new Error("Invalid JSON from the Admin seed service");
    }
    assert.match(seed?.endpoint ?? "", /^http:\/\/127\.0\.0\.1:\d+\/$/u);
    assert.match(seed?.folder ?? "", /^[\w.-]+$/u);
    assert.ok(roles.every((role) => /^[\w-]{43}$/u.test(seed?.tokens?.[role])));
    return seed;
  } finally {
    clearTimeout(timer);
    lines.close();
    child.stdout.resume();
  }
}

async function goto(page, endpoint, route) {
  const response = await page.goto(new URL(route, endpoint).href);
  assert.equal(response?.status(), 200, route);
  await park(page);
  assert.equal(new URL(page.url()).pathname, new URL(route, endpoint).pathname);
}

async function mutation(page, method, route, trigger) {
  const [response] = await Promise.all([
    page.waitForResponse(
      (reply) => new URL(reply.url()).pathname === route && reply.request().method() === method,
    ),
    trigger.click(),
  ]);
  assert.equal(response.status(), 200, `${method} ${route}`);
  return response.json();
}

async function tab(page, endpoint, route, name, load) {
  await goto(page, endpoint, `/admin/${route}`);
  const panel = page.getByRole("tabpanel", { name, exact: true });
  await button(panel, load).click();
  return panel;
}

async function overview(page, endpoint) {
  const panel = await tab(page, endpoint, "overview", "Overview", "Load health status");
  await text(panel, "9 / 9").waitFor();
  const list = panel.locator('ul[aria-label="SQLite stores"]');
  assert.equal(await list.getByRole("listitem").count(), stores.length);
  for (const store of stores) {
    const item = list.getByRole("listitem").filter({ has: text(page, store) });
    await text(item, "Healthy").waitFor();
  }
  const release = region(panel, "Release details");
  await text(release, "live").waitFor();
  assert.doesNotMatch(await release.innerText(), /\$|usd|spend|spent|\bcaps?\b|cost|pric|budget/i);
  return panel;
}

async function maskedSpend(page, endpoint) {
  const panel = await tab(page, endpoint, "spend", "Controls", "Load spend and controls");
  await text(panel, maskedChart).waitFor();
  assert.equal(await hideUsd(panel).isChecked(), true, "Hide USD defaults to checked");
  for (const read of [await panel.innerText(), await panel.ariaSnapshot()]) {
    assert.doesNotMatch(read, /\$|\bUSD\s*[\d.,]/i, "Masked spend leaked an amount");
  }
  assert.equal(await panel.locator("svg.recharts-surface").count(), 0);
  return panel;
}

async function revealSpend(panel) {
  await hideUsd(panel).uncheck();
  for (const [label, amount] of [
    ["Settled", "17.50"],
    ["Held", "0.45"],
    ["Unknown exposure", "2.70"],
    ["IQ budget remaining", "20.25"],
    ["Signal AI budget remaining", "1.50"],
  ]) {
    const metric = panel.locator("dl > div").filter({ has: text(panel.page(), label) });
    await text(metric, `USD ${amount}`).waitFor();
  }
  const unknown = region(panel, "Unknown IQ holds");
  await text(unknown, "USD 1.20").waitFor();
  await text(unknown, "USD 0.22").waitFor();
  await panel.locator("svg.recharts-surface").waitFor();
}

async function editCap(page, panel) {
  await button(panel, editLite).click();
  await panel.getByRole("textbox", { name: "New cap in USD" }).fill("15");
  await panel.getByRole("textbox", { name: "Reason", exact: true }).fill(capReason);
  await button(panel, "Review change").click();
  await text(panel, "Current cap USD 20").waitFor();
  await text(panel, "New cap USD 15").waitFor();
  await mutation(page, "PUT", capRoute, button(panel, "Confirm cap update"));
  await text(panel, "Cap update saved.").waitFor();
  const lite = row(region(panel, "Pathway caps"), "Lite credit assessment");
  await text(lite, "USD 15").waitFor();
  await hideUsd(panel).check();
}

async function analytics(page, endpoint) {
  const panel = await tab(page, endpoint, "analytics", "Analytics", "Load analytics");
  for (const name of [
    "Run turnaround",
    "Trust mix",
    "Run and module failures",
    "Blank proposal causes",
    "Research Notes and model agreement",
  ]) {
    await panel.getByRole("heading", { name, exact: true }).waitFor();
  }
  await text(panel, "Missing peer cohort").waitFor();
}

async function users(page, endpoint) {
  const panel = await tab(page, endpoint, "users", "Users", "Load directory & governance");
  const group = panel.getByRole("group", { name: "Governance sections" });
  const directory = region(panel, "Account directory");
  for (const role of roles) await text(directory, `${role}@example.org`).waitFor();
  await button(group, "Access & entitlements").click();
  const analyst = "Analyst A (analyst@example.org)";
  const access = row(region(panel, "Research Notes access"), analyst);
  await button(access, "Disable access").waitFor();
  const entitlements = row(region(panel, "Deal entitlements"), "XP");
  await text(entitlements, analyst).waitFor();
  await text(entitlements, "Private read").waitFor();
  await button(group, "Coverage owners").click();
  const owners = region(panel, "Designated coverage owners");
  await text(row(owners, "XP"), analyst).waitFor();
  await button(group, "Audit log").click();
  const audit = region(panel, "Governance audit log");
  await text(audit, "Proof access").waitFor();
  const capRow = row(audit, capReason);
  await text(capRow, "set_cap").waitFor();
  await text(capRow, "cap_usd.lite_credit_assessment").waitFor();
}

async function dataSources(page, endpoint, out) {
  const panel = await tab(page, endpoint, "data", "Data", "Load data sources");
  const queue = region(panel, "Ranked unmatched candidates");
  const candidate = (name) => row(queue, name);
  const bound = candidate("BBG000TEST01").getByRole("checkbox");
  const unboundRow = candidate("BBG000UNBND2");
  const unbound = unboundRow.getByRole("checkbox");
  const fuzzy = candidate("Example P similar name").getByRole("checkbox");
  await fuzzy.waitFor();
  assert.equal(await fuzzy.isDisabled(), true);
  const ids = [];
  for (const exact of [bound, unbound]) {
    assert.equal(await exact.isEnabled(), true);
    ids.push(Number(await exact.inputValue()));
    await exact.check();
  }
  await panel.getByRole("textbox", { name: "Approval reason" }).fill("Review the two exact FIGIs");
  await button(panel, "Review approvals").click();
  const dialog = page.getByRole("dialog", { name: "Confirm exact FIGI approvals" });
  const reply = await mutation(
    page,
    "POST",
    "/admin/api/data/batch-approve-figi",
    button(dialog, "Approve selected matches"),
  );
  assert.deepEqual(reply, {
    approved: [ids[0]],
    rejected: { [ids[1]]: "instrument_metadata_required" },
  });
  await text(panel, "1 approved · 1 declined").waitFor();
  await candidate("BBG000TEST01").waitFor({ state: "detached" });
  await text(unboundRow, "Verified instrument details are missing").waitFor();
  await capture(page, out, "admin-data-1024-light.png");
}

async function maintenance(page, endpoint) {
  const panel = await tab(page, endpoint, "maintenance", "Maintenance", "Load maintenance status");
  const table = panel.getByRole("table", { name: "SQLite stores" });
  await table.waitFor();
  assert.equal(await table.locator("tbody tr").count(), stores.length);
  assert.equal(await text(table, "Healthy").count(), stores.length);
  await button(panel, "Load job history").click();
  await text(panel.getByRole("table", { name: "Job schedule" }), "Daily at 01:00 UTC").waitFor();
  await text(panel.getByRole("table", { name: "Recent job logs" }), "Stores checked").waitFor();
  await button(panel, "Integrity check").click();
  const confirm = page.getByRole("dialog", { name: "Integrity check" });
  const action = "/admin/api/maintenance/integrity-check";
  const reply = await mutation(page, "POST", action, button(confirm, "Confirm"));
  assert.equal(reply.status, "ok");
  await text(panel, "Completed integrity-check on the configured stores.").waitFor();
}

function cleanJson(value, where, keys) {
  if (value === null || typeof value !== "object") return;
  for (const [key, child] of Object.entries(value)) {
    assert.ok(!keys.has(key), `Provider-spend key ${where}.${key}`);
    cleanJson(child, `${where}.${key}`, keys);
  }
}

async function workingRoutes(page, { endpoint, folder }, role) {
  const routes = ["/connected/activity", activityDetail, "/connected/context"];
  for (const route of routes) {
    const reply = await page.request.get(new URL(route, endpoint).href, { maxRedirects: 0 });
    assert.equal(reply.status(), 200, `${role} ${route}`);
    const json = await reply.json();
    const keys = route === activityDetail ? activityDetailForbiddenKeys : forbiddenKeys;
    cleanJson(json, `${role} ${route}`, keys);
    if (route === "/connected/activity") {
      assert.ok(
        json.ended.some(({ id }) => id === "p4-admin-lite"),
        "Seeded run in activity",
      );
    }
  }
  await goto(page, endpoint, `/report/${folder}#overview`);
  await page.getByRole("heading", { name: "Overview", exact: true }).waitFor();
  assert.doesNotMatch(await page.locator("main").ariaSnapshot(), providerCopy);
  await goto(page, endpoint, "/start");
  await button(page, "Continue to purpose").waitFor();
  assert.doesNotMatch(await page.locator("main").ariaSnapshot(), /\$|\bUSD\b|Spending cap/i);
}

async function capture(page, out, name) {
  await park(page);
  await page.screenshot({ path: path.join(out, name), fullPage: true, animations: "disabled" });
}

async function geometry(page, targets, cell) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
  assert.equal(overflow, false, `Horizontal overflow in ${cell}`);
  for (const target of targets) {
    const box = await target.boundingBox();
    assert.ok(box && box.width >= 32 && box.height >= 32, `Small hit target in ${cell}`);
  }
}

async function matrix(page, endpoint, out) {
  const tabList = page.getByRole("tablist", { name: "Admin sections" });
  const cells = [];
  for (const width of widths) {
    for (const theme of themes) {
      await page.setViewportSize({ width, height: 900 });
      const cell = `${width} ${theme}`;
      await page.evaluate((choice) => localStorage.setItem("credit-os:theme", choice), theme);
      const health = await overview(page, endpoint);
      await page.locator(`html[data-theme="${theme}"]`).waitFor();
      const tabs = await tabList.getByRole("tab").all();
      assert.equal(tabs.length, 6);
      await geometry(page, [...tabs, button(health, "Refresh health")], `Overview ${cell}`);
      if (width === 1440 && theme === "light") {
        await capture(page, out, "admin-overview-1440-light.png");
      }
      const contrast = theme === "light" && (width === 1024 || width === 1440);
      if (contrast) await checkThemeContrast(page, `/admin/overview ${width}`);

      const spend = await maskedSpend(page, endpoint);
      await page.locator(`html[data-theme="${theme}"]`).waitFor();
      const toggle = spend.locator("label").filter({ has: hideUsd(page) });
      await geometry(page, [...tabs, toggle], `Masked ${cell}`);
      if (width === 1280 && theme === "dark") {
        await capture(page, out, "admin-spend-masked-1280-dark.png");
      }
      if (contrast) await checkThemeContrast(page, `/admin/spend masked ${width}`);
      await revealSpend(spend);
      await geometry(page, [toggle, button(spend, editLite)], `Revealed ${cell}`);
      if (width === 1440 && theme === "dim") {
        await capture(page, out, "admin-spend-revealed-1440-dim.png");
      }
      if (contrast) await checkThemeContrast(page, `/admin/spend revealed ${width}`);
      await hideUsd(spend).check();
      cells.push({ width, theme });
    }
  }
  return cells;
}

await using resources = new AsyncDisposableStack();
const outEnv = process.env.CREDIT_OS_IQ_PROOF_OUT;
const outDir = outEnv ? path.resolve(project, outEnv) : (await createIqArtifacts()).directory;
const rel = path.relative(project, outDir);
assert.ok(rel && !rel.startsWith("..") && !path.isAbsolute(rel), "out dir inside workspace");
const out = path.join(outDir, "p4-09");
await mkdir(out, { recursive: true });
const proxy = await createOfflineProxy();
resources.defer(() => proxy.close());
const ch = process.env.CREDIT_OS_PROOF_BROWSER;
const browser = await chromium.launch({ ...(ch ? { channel: ch } : {}), proxy: proxy.settings });
resources.defer(() => browser.close());
const seed = await startSeedService(resources);
const guards = [];
const errors = [];
const pages = {};
for (const role of roles) {
  const context = await browser.newContext({
    viewport: { width: 1024, height: 900 },
    serviceWorkers: "block",
  });
  resources.defer(() => context.close());
  guards.push(await installOfflineGuard(context));
  await context.addCookies([
    { name: "credit_os_session", value: seed.tokens[role], url: seed.endpoint, httpOnly: true },
  ]);
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  page.on("pageerror", (error) => errors.push(`${role} pageerror: ${error.message}`));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(`${role} console.error: ${message.text()}`);
  });
  pages[role] = page;
}

let cells;
await runGuarded(async () => {
  const { admin } = pages;
  await overview(admin, seed.endpoint);
  const spend = await maskedSpend(admin, seed.endpoint);
  await revealSpend(spend);
  await editCap(admin, spend);
  await analytics(admin, seed.endpoint);
  await users(admin, seed.endpoint);
  await dataSources(admin, seed.endpoint, out);
  await maintenance(admin, seed.endpoint);
  for (const role of ["analyst", "reader"]) {
    const url = new URL("/admin/api/spend", seed.endpoint).href;
    const reply = await pages[role].request.get(url, { maxRedirects: 0 });
    assert.equal(reply.status(), 403, `${role} cannot load Admin spend`);
    assert.equal((await reply.json()).error, "forbidden");
  }
  for (const role of ["admin", "analyst"]) await workingRoutes(pages[role], seed, role);
  cells = await matrix(admin, seed.endpoint, out);
  assert.deepEqual(errors, [], "Expected zero console and page errors");
}, guards);

const receipt = {
  revision: process.env.CREDIT_OS_PROOF_SHA ?? proofRevision(project),
  browser: `${ch || "Chromium"} ${browser.version()}`,
  browserProxyBlocks: proxy.attempts.length,
  adminTabs: ["Overview", "Controls", "Analytics", "Users", "Data", "Maintenance"],
  cells,
  contrastWidths: [1024, 1440],
  checks: ["No horizontal overflow", "32 px primary targets", "WCAG AA text contrast"],
  figiFixture: "BBG000TEST01 was pre-bound to xp. BBG000UNBND2 lacked verified instrument details.",
};
await writeFile(path.join(out, "impeccable-receipt.json"), JSON.stringify(receipt, null, 2) + "\n");
console.log(`PASS iq-proof-p4-admin (${out})`);
