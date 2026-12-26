// RUN-10c P4-11. Run through the IQ proof workflow with built web assets and real Chrome.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { proofRevision } from "./iq-proof-harness.mjs";
import { button, checkThemeContrast, park, runGuarded } from "./iq-proof-steps.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";

const project = fileURLToPath(new URL("../../", import.meta.url));
const pythonBin = process.platform === "win32" ? "Scripts/python.exe" : "bin/python";
const python = path.join(project, ".venv", pythonBin);
const seed = path.join(project, "web/scripts/iq-proof-p4-forecast-seed.py");
const baselineLabel = "Published Baseline (Locked)";
const sandboxLabel = "Analyst Sandbox (Editable)";
const resetLabel = "Reset to Baseline";
const snapshotLabel = "Open Snapshot";
const dirtyLabel = "Unsaved sandbox edits";
const drivers = [
  ["Revenue growth (pp)", "2"],
  ["EBITDA margin (pp)", "-1"],
  ["Capex (% of sales, pp)", "1"],
  ["Tax & working capital (pp)", "0"],
];
const comparison = (page) => page.getByRole("table", { name: "Base case forecast comparison" });
const exactText = (scope, text) => scope.getByText(text, { exact: true });
const group = (scope, name) => scope.getByRole("group", { name, exact: true });
const dirtyStatus = (page) => page.getByRole("status").filter({ hasText: dirtyLabel });
const resetPrompt = "Discard all sandbox edits and restore the published assumptions?";

function parseAnnouncement(line) {
  let reply;
  try {
    reply = JSON.parse(line);
  } catch {
    throw new Error("Invalid JSON from the Forecast proof service");
  }
  if (
    !/^http:\/\/127\.0\.0\.1:\d+\/$/u.test(reply?.endpoint) ||
    !/^[a-z0-9][a-z0-9_-]+$/u.test(reply?.folder) ||
    !["admin", "analyst"].every((role) => /^[\w-]{43}$/u.test(reply.tokens?.[role]))
  ) {
    throw new Error("Invalid signed-in Forecast proof announcement");
  }
  assert.equal(reply.pythonOracleParity?.scope, "python_oracle_only");
  return reply;
}

async function startSeedService(resources) {
  const workspace = await mkdtemp(path.join(tmpdir(), "iq-p4-11-"));
  resources.defer(() => rm(workspace, { recursive: true, force: true }));
  const pythonPath = [project, path.join(project, "src"), path.join(project, "tests")];
  const env = { PYTHONPATH: pythonPath.join(path.delimiter), PYTHONDONTWRITEBYTECODE: "1" };
  for (const key of ["PATH", "LANG", "TMPDIR", "TMP", "TEMP", "SystemRoot", "LOCALAPPDATA"]) {
    if (process.env[key] !== undefined) env[key] = process.env[key];
  }
  const folders = ["root", "accounts-dir", "host-private-dir", "shared-catalog-dir"];
  const args = [seed, ...folders.flatMap((name) => [`--${name}`, path.join(workspace, name)])];
  const child = spawn(python, args, { cwd: project, env, stdio: ["ignore", "pipe", "pipe"] });
  let stderr = "";
  child.stderr.setEncoding("utf8").on("data", (chunk) => (stderr = (stderr + chunk).slice(-8000)));
  const exited = new Promise((resolve, reject) => {
    child.once("error", reject).once("close", resolve);
  });
  resources.defer(async () => {
    if (child.exitCode === null && child.signalCode === null) child.kill();
    const force = setTimeout(() => child.kill("SIGKILL"), 5000);
    await exited.finally(() => clearTimeout(force));
  });
  const lines = createInterface({ input: child.stdout });
  let timer;
  try {
    const timeout = new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error("Forecast seed startup timed out")), 30000);
    });
    const announced = new Promise((resolve) => lines.once("line", resolve));
    const line = await Promise.race([
      announced,
      timeout,
      exited.then((code) => {
        throw new Error(`Forecast seed exited (${code}). ${stderr}`);
      }),
    ]);
    return parseAnnouncement(line);
  } finally {
    clearTimeout(timer);
    lines.close();
    child.stdout.resume();
  }
}

async function goto(page, url) {
  assert.equal((await page.goto(url.href))?.status(), 200, url.href);
  await park(page);
}

async function capture(page, directory, name) {
  await park(page);
  await page.screenshot({ path: path.join(directory, name), animations: "disabled" });
}

async function openSandbox(page) {
  const choose = button(group(page, "Forecast mode"), sandboxLabel);
  await choose.click();
  assert.equal(await choose.getAttribute("aria-pressed"), "true");
  await comparison(page).waitFor();
  for (const [name, value] of drivers) {
    const input = page.getByRole("spinbutton", { name, exact: true });
    assert.equal(await input.isEnabled(), true, name);
    if (value !== "0") await input.fill(value);
  }
  await dirtyStatus(page).waitFor();
}

async function assertComparison(page, baseline, sandbox) {
  assert.deepEqual(
    baseline.map(({ period }) => period),
    ["FY27E", "FY28E", "FY29E"],
  );
  const expected = baseline.flatMap(({ period, values }, index) =>
    Object.entries(values).map(([label, figure]) => [
      label,
      period,
      figure.display,
      sandbox[index].values[label].display,
    ]),
  );
  const table = comparison(page);
  const headers = await table.getByRole("columnheader").allTextContents();
  assert.deepEqual(
    headers.slice(1, 4).map((text) => text.trim()),
    ["Fiscal year", "Published baseline", "Analyst sandbox"],
  );
  const actual = await table
    .locator("tbody tr")
    .evaluateAll((rows) =>
      rows.map((row) => [...row.cells].slice(0, 4).map((cell) => cell.textContent.trim())),
    );
  assert.deepEqual(actual, expected);
}

async function verifyForecast(page, url, data, directory) {
  const { expectedBaseline, expectedStressed } = data;
  await goto(page, url);
  const modes = group(page, "Forecast mode");
  await modes.waitFor();
  assert.equal(await button(modes, baselineLabel).getAttribute("aria-pressed"), "true");
  assert.equal(await button(modes, sandboxLabel).getAttribute("aria-pressed"), "false");
  await exactText(page, "The published forecast is read only.").waitFor();
  const reset = button(page, resetLabel);
  assert.equal(await reset.isDisabled(), true);
  await modes.scrollIntoViewIfNeeded();
  await capture(page, directory, "forecast-baseline-1440-light.png");

  await openSandbox(page);
  await assertComparison(page, expectedBaseline, expectedStressed);
  const snapshot = button(page, snapshotLabel);
  assert.equal(await snapshot.isEnabled(), true);
  const [opened] = await Promise.all([page.waitForEvent("popup"), snapshot.click()]);
  await opened.waitForURL(
    new URL(`/connected/deliverables/${encodeURIComponent(data.folder)}/credit-snapshot.html`, url)
      .href,
  );
  await opened.close();
  const confirm = group(page, "Reset sandbox");
  await reset.click();
  await exactText(confirm, resetPrompt).waitFor();
  await button(confirm, "Cancel").click();
  await dirtyStatus(page).waitFor();
  await assertComparison(page, expectedBaseline, expectedStressed);
  await reset.click();
  await button(confirm, "Confirm reset").click();
  await exactText(page, dirtyLabel).waitFor({ state: "hidden" });
  await assertComparison(page, expectedBaseline, expectedBaseline);
}

async function sweepForecast(page, url, directory) {
  const cells = [];
  for (const theme of ["light", "dark", "dim"]) {
    await page.evaluate((choice) => localStorage.setItem("credit-os:theme", choice), theme);
    await page.reload();
    await park(page);
    await page.locator(`html[data-theme="${theme}"]`).waitFor({ state: "attached" });
    await openSandbox(page);
    for (const width of [1024, 1280, 1360, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      await comparison(page).waitFor();
      const label = `${width} ${theme}`;
      const overflow = await page.evaluate(() => {
        const { body, documentElement } = document;
        return Math.max(documentElement.scrollWidth, body.scrollWidth) > innerWidth;
      });
      assert.equal(overflow, false, `${label}: horizontal overflow`);
      for (const name of [baselineLabel, sandboxLabel, resetLabel, snapshotLabel]) {
        const box = await button(page, name).boundingBox();
        assert.ok(box && box.height >= 32 && box.width >= 32, `${label}: ${name} hit target`);
      }
      if (label === "1360 dark" || label === "1024 dim") {
        await comparison(page).locator("thead").scrollIntoViewIfNeeded();
        await capture(page, directory, `forecast-sandbox-${width}-${theme}.png`);
      }
      cells.push({ width, height: 900, theme });
    }
  }
  for (const width of [1024, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await checkThemeContrast(page, url.pathname + url.hash);
  }
  return cells;
}

async function snapshotStyles(page) {
  return page.evaluate(() => {
    const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
    const yellow = (color) => {
      ctx.clearRect(0, 0, 1, 1);
      ctx.fillStyle = "rgba(0, 0, 0, 0)";
      ctx.fillStyle = color;
      ctx.fillRect(0, 0, 1, 1);
      const [r, g, b, alpha] = ctx.getImageData(0, 0, 1, 1).data;
      const max = Math.max(r, g, b);
      const min = Math.min(r, g, b);
      if (alpha === 0 || max === min || (max - min) / max < 0.08) return false;
      const hue = 60 * (max === r ? (g - b) / (max - min) : 2 + (b - r) / (max - min));
      return max !== b && hue >= 45 && hue <= 72;
    };
    const findings = [];
    for (const node of document.body.querySelectorAll("*")) {
      const css = getComputedStyle(node);
      if (node.getClientRects().length === 0 || css.visibility !== "visible") continue;
      if (Number(css.fontWeight) >= 700 && node.closest("main")) {
        findings.push(`weight ${css.fontWeight} on ${node.tagName}`);
      }
      if (yellow(css.backgroundColor)) findings.push(`yellow fill on ${node.tagName}`);
      for (const side of ["Top", "Right", "Bottom", "Left"]) {
        if (parseFloat(css[`border${side}Width`]) > 0 && yellow(css[`border${side}Color`])) {
          findings.push(`yellow border on ${node.tagName}`);
        }
      }
    }
    return findings;
  });
}

const normalizedDecimal = (value) => value.replace(/(\.\d*?[1-9])0+$|\.0+$/u, "$1");

async function verifySnapshotCsv(page, model, expected) {
  const downloading = page.waitForEvent("download");
  const [download] = await Promise.all([downloading, button(model, "Export CSV").click()]);
  const csv = (await readFile(await download.path(), "utf8")).split(/\r?\n/u);
  const periods = csv.find((line) => line.startsWith("Line item,"))?.split(",");
  const revenue = csv
    .slice(csv.indexOf("Income statement") + 1)
    .find((row) => row.startsWith("Revenue,"));
  assert.ok(periods && revenue?.startsWith("Revenue,"), "The CSV contains Revenue and periods");
  const fields = revenue.split(",");
  assert.deepEqual(
    expected.map(({ period }) => {
      const column = periods.indexOf(period);
      assert.ok(column > 0, `CSV contains ${period}`);
      return normalizedDecimal(fields[column]);
    }),
    expected.map(({ values }) => normalizedDecimal(values.Revenue.exact)),
    "Browser CSV revenue exactly matches independent Decimal after the assumption change",
  );
}

async function verifySnapshot(page, url, directory, data) {
  await goto(page, url);
  const model = page.getByRole("region", { name: "Model and forecast", exact: true });
  await model.waitFor();
  const modelLink = page.getByRole("link", { name: /^Model and forecast\b/u });
  assert.equal(await modelLink.getAttribute("aria-current"), "page");
  const edit = button(group(page, "View mode"), "Edit");
  if ((await edit.getAttribute("aria-pressed")) !== "true") await edit.click();
  assert.equal(await edit.getAttribute("aria-pressed"), "true");
  const inputs = button(group(model, "Model panels"), "Inputs");
  if ((await inputs.getAttribute("aria-pressed")) !== "true") await inputs.click();
  const rail = model.getByRole("complementary", { name: "Assumptions", exact: true });
  const growth = rail.getByRole("spinbutton", { name: /^Revenue growth — all years$/u });
  const lastYear = model.locator('[data-cell="Income statement|Revenue:Base FY2029"]');
  await lastYear.waitFor();
  const before = await lastYear.innerText();
  await growth.fill(drivers[0][1]);
  await lastYear.and(model.locator('[data-scrubbed="true"]')).waitFor();
  const updated = data.expectedSnapshot[2].values.Revenue.display;
  assert.notEqual(updated, before);
  assert.equal(await lastYear.innerText(), updated);
  await verifySnapshotCsv(page, model, data.expectedSnapshot);
  await lastYear.scrollIntoViewIfNeeded();
  await capture(page, directory, "snapshot-model-1440.png");
  assert.deepEqual(await snapshotStyles(page), [], "Snapshot type and colour rules");

  await page.emulateMedia({ media: "print" });
  try {
    await page.locator(".snap-model-print").waitFor();
    const root = page.locator("#root > :has(main)");
    const { paper, wrapper, sectionGrounds } = await root.evaluate((element) => {
      const sectionGrounds = [];
      for (const section of element.querySelectorAll("main section")) {
        const css = getComputedStyle(section);
        if (
          section.getClientRects().length > 0 &&
          css.visibility === "visible" &&
          css.backgroundColor !== "rgba(0, 0, 0, 0)"
        ) {
          sectionGrounds.push(css.backgroundColor);
        }
      }
      return {
        paper: getComputedStyle(document.body).backgroundColor,
        wrapper: getComputedStyle(element).backgroundColor,
        sectionGrounds,
      };
    });
    const lightGrounds = ["rgb(250, 250, 250)", "rgb(255, 255, 255)"];
    assert.equal(paper, "rgb(255, 255, 255)", "Snapshot prints on white paper");
    assert.ok(lightGrounds.includes(wrapper), `Printed Snapshot wrapper background: ${wrapper}`);
    for (const ground of sectionGrounds) {
      assert.ok(lightGrounds.includes(ground), `Printed Snapshot section background: ${ground}`);
    }
    assert.deepEqual(await snapshotStyles(page), [], "Printed Snapshot type and colour rules");
  } finally {
    await page.emulateMedia({ media: "screen" });
  }
}

await using resources = new AsyncDisposableStack();
const outDir = path.resolve(project, process.env.CREDIT_OS_IQ_PROOF_OUT || "proof-artifacts/iq");
const relative = path.relative(project, outDir);
assert.ok(relative && !relative.startsWith("..") && !path.isAbsolute(relative));
const directory = path.join(outDir, "p4-11");
const receiptPath = path.join(directory, "impeccable-receipt.json");
await mkdir(directory, { recursive: true });
await rm(receiptPath, { force: true });
const revision = proofRevision(project);
assert.equal(process.env.CREDIT_OS_PROOF_SHA ?? revision, revision);
const data = await startSeedService(resources);
const proxy = await createOfflineProxy();
resources.defer(() => proxy.close());
const channel = process.env.CREDIT_OS_PROOF_BROWSER ?? "chrome";
const browser = await chromium.launch({ ...(channel ? { channel } : {}), proxy: proxy.settings });
resources.defer(() => browser.close());
const context = await browser.newContext({
  viewport: { width: 1440, height: 900 },
  serviceWorkers: "block",
});
resources.defer(() => context.close());
const guard = await installOfflineGuard(context);
await context.addCookies([
  { name: "credit_os_session", value: data.tokens.analyst, url: data.endpoint, httpOnly: true },
]);
const page = await context.newPage();
const errors = [];
page.on("pageerror", (error) => errors.push(`pageerror: ${error.message}`));
page.on("console", (message) => {
  if (message.type() === "error") errors.push(`console.error: ${message.text()}`);
});
const forecastUrl = new URL(`/report/${data.folder}#forecast`, data.endpoint);
const snapshotUrl = new URL(
  `/connected/deliverables/${data.folder}/credit-snapshot.html#model`,
  data.endpoint,
);
let cells;
await runGuarded(async () => {
  await verifyForecast(page, forecastUrl, data, directory);
  cells = await sweepForecast(page, forecastUrl, directory);
  await verifySnapshot(page, snapshotUrl, directory, data);
  await page.close();
  assert.deepEqual(errors, [], "Expected zero console.error and pageerror events");
}, [guard]);
const receipt = {
  revision,
  browser: `${channel || "Chromium"} ${browser.version()}`,
  browserProxyBlocks: proxy.attempts.length,
  forecastMatrix: cells,
  liveSandboxParity: "passed",
  resetCancelAndConfirm: "passed",
  snapshotExactCsv: "passed",
  snapshotTypographyAndPrint: "passed",
  contrastWidths: [1024, 1440],
  consoleAndPageErrors: 0,
  pythonOracleParity: data.pythonOracleParity,
  visualReview: "pending_screenshot_review",
};
await writeFile(receiptPath, JSON.stringify(receipt, null, 2) + "\n");
console.log(`PASS iq-proof-p4-forecast (${directory})`);
