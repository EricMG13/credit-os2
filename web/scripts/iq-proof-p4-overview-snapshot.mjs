// P4-08 Chrome proof for synthetic Overview (AE-1) and Snapshot editions (AE-4).
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath, pathToFileURL } from "node:url";
import { chromium, request } from "playwright";
import { proofRevision } from "./iq-proof-harness.mjs";
import { button, checkThemeContrast, park, runGuarded } from "./iq-proof-steps.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";

const project = fileURLToPath(new URL("../../", import.meta.url));
const SEED = fileURLToPath(new URL("./iq-proof-p4-overview-snapshot-seed.py", import.meta.url));
const WIDTHS = [1024, 1280, 1360, 1440];
const THEMES = ["light", "dark", "dim"];
const HEIGHT = 900;
const CAPTURE_THEMES = { 1024: "light", 1360: "dim", 1440: "dark" };
const SNAPSHOT_SHOTS = ["snapshot-mode1-1440.png", "snapshot-mode2-verify.png"];
const SNAPSHOTS = "/connected/deliverables/snapshot";
const CONNECTED = "#credit-snapshot-connected";
const THESIS = "The desk will revisit liquidity after final pricing.";
const OFFLINE_THESIS = "The offline copy includes a revised liquidity view.";
const SHA256 = /^[0-9a-f]{64}$/u;
const text = (scope, name) => scope.getByText(name, { exact: true });
const snapshotChrome = (page) => page.locator('section[aria-label="Snapshot verification"]');
const thesis = (page) => page.getByRole("textbox", { name: "Investment thesis", exact: true });
const shot = (page, outDir, name, fullPage = false) =>
  page.screenshot({ path: path.join(outDir, name), fullPage, animations: "disabled" });

async function startSeed(resources, workspace, publicCase = false) {
  const pythonBin = process.platform === "win32" ? "Scripts/python.exe" : "bin/python";
  const python = path.join(project, ".venv", pythonBin);
  const env = {
    PATH: process.env.PATH,
    PYTHONPATH: [project, path.join(project, "src")].join(path.delimiter),
    LOCALAPPDATA: process.env.LOCALAPPDATA,
    SystemRoot: process.env.SystemRoot,
  };
  const args = publicCase ? [SEED, "--public-case"] : [SEED];
  for (const dir of ["root", "accounts-dir", "host-private-dir", "shared-catalog-dir"]) {
    args.push(`--${dir}`, path.join(workspace, dir));
  }
  const child = spawn(python, args, { cwd: project, env, stdio: ["pipe", "pipe", "inherit"] });
  const exited = new Promise((resolve, reject) => {
    child.once("error", reject).once("close", resolve);
  });
  resources.defer(async () => {
    if (child.exitCode === null && child.signalCode === null) child.kill("SIGINT");
    const timer = setTimeout(() => child.kill("SIGKILL"), 5000);
    await exited.finally(() => clearTimeout(timer));
  });
  const lines = createInterface({ input: child.stdout });
  let deadline;
  try {
    const line = await Promise.race([
      new Promise((resolve) => lines.once("line", resolve)),
      exited.then((code) => {
        throw new Error(`Snapshot seed exited (${code})`);
      }),
      new Promise((_, reject) => {
        deadline = setTimeout(() => reject(new Error("Snapshot seed timed out")), 60000);
      }),
    ]);
    const seed = parseSeed(line);
    assert.equal(seed.caseKind, publicCase ? "public" : "synthetic");
    if (publicCase) {
      seed.release = async () => {
        const ready = new Promise((resolve) => child.stdout.once("data", resolve));
        child.stdin.write("1");
        assert.equal(String(await ready).trim(), "ready");
      };
    }
    return seed;
  } finally {
    clearTimeout(deadline);
    lines.close();
    child.stdout.resume();
  }
}

function parseSeed(line) {
  let seed;
  try {
    seed = JSON.parse(line);
  } catch {
    // Parser failures can include fragments of the test session tokens.
    throw new Error("Invalid JSON from the Snapshot seed");
  }
  assert.ok(/^http:\/\/127\.0\.0\.1:[1-9]\d{0,4}\/$/u.test(seed?.endpoint));
  assert.ok(["admin", "owner", "other"].every((role) => /^[\w-]{43}$/u.test(seed.tokens?.[role])));
  assert.match(seed.folder, /^[a-z0-9][a-z0-9_-]+$/u);
  assert.match(seed.revisionId, /^[1-9]\d{0,15}$/u);
  assert.match(seed.runDigest, SHA256);
  return seed;
}

function watchErrors(page, errors) {
  page.on("pageerror", (error) => errors.push(`pageerror: ${error.message}`));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(`console.error: ${message.text()}`);
  });
}

async function setTheme(page, theme) {
  await page.evaluate(async (active) => {
    localStorage.setItem("credit-os:theme", active);
    document.documentElement.dataset.theme = active;
    await document.fonts.ready;
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  }, theme);
}

async function hitTarget(control, name) {
  // Measure the action after Playwright has verified that it is visible and stable.
  await control.click({ trial: true });
  const box = await control.boundingBox();
  assert.ok(
    box && box.width >= 32 && box.height >= 32,
    `${name} must be at least 32×32px (measured ${box?.width}×${box?.height})`,
  );
}

async function verifyOverviewContent(page) {
  const desk = page.getByRole("heading", { name: "Published desk view", exact: true });
  const owner = text(page, "Coverage owner / House view");
  const model = text(page, "Model second opinion");
  await Promise.all([desk.waitFor(), owner.waitFor(), model.waitFor()]);
  const box = await model.boundingBox();
  assert.ok(box, "The model caption must have a visible box");
  for (const item of [desk, owner]) {
    const above = await item.boundingBox();
    assert.ok(above && above.y < box.y, "The desk view and owner pin must precede the model");
  }
  await verifyTrancheProposals(page);
}

async function verifyTrancheProposals(page) {
  const proposals = page.getByRole("list", { name: "Tranche proposals", exact: true });
  await proposals.waitFor();
  const rows = proposals.getByRole("listitem");
  assert.equal(await rows.count(), 2);
  for (const [name, badge] of [
    ["1L Loan", "Indicative (Talk)"],
    ["Sr Unsecured Bond", "Indicative (n=4, Talk)"],
  ]) {
    const row = rows.filter({ has: text(page, name) });
    await text(row, "Provisional credit score · 3.00").waitFor();
    // D1591 and the sealed AE-1 key give Hold at both valuation endpoints for score 3.
    await text(row, "Hold").waitFor();
    await text(row, badge).waitFor();
  }
}

async function openTrustStrip(page) {
  const name = { name: "Trust strip", exact: true };
  const group = page.getByRole("group", name);
  const trust = group.or(page.getByRole("region", name).filter({ hasNot: group }));
  const readiness = button(trust, "Readiness · Conditional");
  await text(trust, "Evidence · Preliminary").waitFor();
  await text(trust, "Grounding · Strong").waitFor();
  assert.equal(await text(trust, "Legacy Archive").count(), 0);
  await hitTarget(readiness, "Readiness");
  assert.equal(await readiness.getAttribute("aria-expanded"), "false");
  await readiness.click();
  assert.equal(await readiness.getAttribute("aria-expanded"), "true");
  await text(trust, "Conditional · Executed credit agreement pending").waitFor();
  await text(trust, "Conditional · Final pricing pending").waitFor();
  assert.equal(await trust.getByRole("listitem").count(), 2);
  return readiness;
}

async function proveOverview(context, route, outDir) {
  for (const width of WIDTHS) {
    const page = await context.newPage();
    const errors = [];
    watchErrors(page, errors);
    try {
      await page.setViewportSize({ width, height: HEIGHT });
      assert.equal((await page.goto(route.href))?.status(), 200);
      await park(page);
      for (const theme of THEMES) {
        await setTheme(page, theme);
        await verifyOverviewContent(page);
        const readiness = await openTrustStrip(page);
        assert.equal(await page.locator("html").getAttribute("data-theme"), theme);
        const fits = await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);
        assert.ok(fits, `Horizontal overflow at ${width}/${theme}`);
        if (CAPTURE_THEMES[width] === theme) {
          await park(page);
          await page.evaluate(() => window.scrollTo(0, 0));
          await shot(page, outDir, `overview-${width}-${theme}.png`, true);
        }
        if (theme === "dim" && (width === 1024 || width === 1440)) {
          await checkThemeContrast(page, `${route.pathname}${route.hash}`);
        }
        await readiness.press("Escape");
        assert.equal(await readiness.getAttribute("aria-expanded"), "false");
        assert.deepEqual(errors, [], `Browser errors at ${width}/${theme}`);
      }
    } finally {
      await page.close();
    }
  }
}

async function verifySnapshotProjection(page) {
  await verifyTrancheProposals(page);
  const proposal = page.getByRole("list", { name: "Tranche proposals", exact: true });
  const gaps = await proposal
    .getByRole("listitem")
    .first()
    .evaluate((row) => {
      const label = row.firstElementChild;
      const call = row.querySelector("dl > div");
      return [label, call].map((group) => Number.parseFloat(getComputedStyle(group).columnGap));
    });
  assert.ok(
    gaps.every((gap) => gap >= 8),
    "Tranche names, badges and call labels need space",
  );
  const readiness = await openTrustStrip(page);
  await readiness.press("Escape");
  assert.equal(await readiness.getAttribute("aria-expanded"), "false");
}

async function checkCsp(page, header, mode) {
  const policy = page.locator('meta[http-equiv="Content-Security-Policy"]');
  const meta = await policy.getAttribute("content");
  assert.equal(header, `${meta}; frame-ancestors 'none'`);
  if (mode === "connected") {
    assert.match(meta, /(?:^|; )script-src 'nonce-[\w+/=-]+';/u);
    assert.match(meta, /(?:^|; )connect-src 'self';/u);
    assert.ok(!meta.includes("'unsafe-inline'"));
  } else {
    assert.match(meta, /(?:^|; )connect-src 'none';/u);
    assert.ok(!meta.includes("'nonce-"));
    assert.equal(await page.locator(`${CONNECTED}, [nonce]`).count(), 0);
  }
}

async function editMode(page) {
  const edit = button(page, "Edit");
  await edit.waitFor();
  await hitTarget(edit, "Edit");
  if ((await edit.getAttribute("aria-pressed")) !== "true") await edit.click();
  assert.equal(await edit.getAttribute("aria-pressed"), "true");
}

async function openVerify(page) {
  const chrome = snapshotChrome(page);
  const verify = button(chrome, "Verify");
  await verify.waitFor();
  await hitTarget(verify, "Verify");
  assert.equal(await verify.getAttribute("aria-pressed"), "false");
  await verify.click();
  assert.equal(await verify.getAttribute("aria-pressed"), "true");
  assert.ok(await chrome.evaluate((element) => !element.closest("main")));
}

async function verifySnapshotStyles(page) {
  const violations = await page.locator("main").evaluate((main) => {
    const canvas = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
    function yellow(color) {
      canvas.clearRect(0, 0, 1, 1);
      canvas.fillStyle = "rgba(0, 0, 0, 0)";
      canvas.fillStyle = color;
      canvas.fillRect(0, 0, 1, 1);
      const [r, g, b, a] = canvas.getImageData(0, 0, 1, 1).data;
      // Warm yellows and their pastel tints, excluding neutral paper and orange/red accents.
      const hue = Math.atan2(Math.sqrt(3) * (g - b), 2 * r - g - b) * (180 / Math.PI);
      return a > 0 && Math.max(r, g, b) - Math.min(r, g, b) > 4 && hue >= 40 && hue <= 70;
    }
    return [main, ...main.querySelectorAll("*")].flatMap((el) => {
      const style = getComputedStyle(el);
      if (el.getClientRects().length === 0 || style.visibility !== "visible") return [];
      const border = ["top", "right", "bottom", "left"].some((side) => {
        const width = parseFloat(style.getPropertyValue(`border-${side}-width`));
        return width > 0 && yellow(style.getPropertyValue(`border-${side}-color`));
      });
      const fill = yellow(style.backgroundColor);
      const weight = Number(style.fontWeight);
      return border || fill || weight >= 700 ? [{ tag: el.localName, border, fill, weight }] : [];
    });
  });
  assert.deepEqual(violations, [], "Unexpected Snapshot colors or font weights in main");
}

async function verifyPrint(page) {
  await snapshotChrome(page).waitFor();
  await page.emulateMedia({ media: "print" });
  await snapshotChrome(page).waitFor({ state: "hidden" });
  const [body, wrapper] = await page
    .locator("#root > :has(main)")
    .evaluate((element) => [
      getComputedStyle(document.body).backgroundColor,
      getComputedStyle(element).backgroundColor,
    ]);
  await page.emulateMedia({ media: "screen" });
  assert.equal(body, "rgb(255, 255, 255)", "The printed body must use white paper");
  assert.match(wrapper, /^rgb\((250, 250, 250|255, 255, 255)\)$/u, "Print wrapper must be light");
  await snapshotChrome(page).waitFor();
}

async function saveConnectedDraft(page, seed) {
  const config = JSON.parse(await page.locator(CONNECTED).textContent());
  const original = `${SNAPSHOTS}/${seed.revisionId}`;
  assert.equal(config.endpoint, original);
  assert.equal(config.runDigest, seed.runDigest);
  assert.equal(config.version, 1);
  assert.equal(config.csrfHeader, "X-CSRF-Token");
  assert.ok(/^[0-9a-f]{64}$/u.test(config.csrfToken), "Snapshot must supply a CSRF token");
  await editMode(page);
  const target = new URL(original, seed.endpoint).href;
  const [reply] = await Promise.all([
    page.waitForResponse((res) => res.request().method() === "POST" && res.url() === target),
    thesis(page).fill(THESIS),
  ]);
  assert.equal(reply.status(), 201);
  const current = await reply.json();
  assert.equal(current.version, 2);
  assert.equal(current.run_digest, seed.runDigest);
  assert.equal(current.analyst_state.thesis, THESIS);
  assert.match(String(current.id), /^[1-9]\d{0,15}$/u);
  await text(snapshotChrome(page), "Draft saved").waitFor();
  return { original, current, csrf: config.csrfToken };
}

async function checkSnapshotAccess(owner, other, seed, saved) {
  const endpoint = new URL(saved.original, seed.endpoint).href;
  const headers = {
    Origin: new URL(seed.endpoint).origin,
    "Sec-Fetch-Site": "same-origin",
    "X-CSRF-Token": saved.csrf,
  };
  const stale = await owner.post(endpoint, {
    headers,
    data: { base_version: 1, analyst_state: { thesis: "Stale tab's edit" } },
    maxRedirects: 0,
  });
  assert.deepEqual([stale.status(), (await stale.json()).error], [409, "version_conflict"]);
  const denied = await other.get(endpoint, { maxRedirects: 0 });
  assert.deepEqual([denied.status(), (await denied.json()).error], [403, "forbidden"]);
  return headers;
}

async function proveSnapshots(owner, other, portable, seed, outDir, workspace) {
  const errors = [];
  const page = await owner.newPage();
  watchErrors(page, errors);
  const route = new URL(
    `/connected/deliverables/${seed.folder}/credit-snapshot.html`,
    seed.endpoint,
  );
  const shell = await page.goto(route.href);
  assert.equal(shell?.status(), 200);
  await checkCsp(page, shell.headers()["content-security-policy"], "connected");
  await verifySnapshotProjection(page);
  const saved = await saveConnectedDraft(page, seed);
  const headers = await checkSnapshotAccess(owner.request, other, seed, saved);
  await verifySnapshotStyles(page);
  await verifyPrint(page);
  await page.evaluate(() => window.scrollTo(0, 0));
  await shot(page, outDir, SNAPSHOT_SHOTS[0]);
  assert.equal((await page.reload())?.status(), 200);
  await thesis(page).waitFor();
  assert.equal(await thesis(page).inputValue(), THESIS);
  await page.close();

  const current = `${SNAPSHOTS}/${String(saved.current.id)}`;
  const publication = await owner.request.post(new URL(`${current}/publish`, seed.endpoint).href, {
    headers,
    data: { base_version: saved.current.version },
    maxRedirects: 0,
  });
  assert.equal(publication.status(), 200);
  const edition = await publication.json();
  assert.equal(edition.state, "published");
  assert.equal(edition.version, 2);
  assert.match(edition.html_sha256, SHA256);

  route.searchParams.set("download", "1");
  const download = await owner.request.get(route.href, { maxRedirects: 0 });
  assert.equal(download.status(), 200);
  assert.match(download.headers()["content-disposition"], /^attachment\b/u);
  const bytes = await download.body();
  assert.equal(createHash("sha256").update(bytes).digest("hex"), edition.html_sha256);
  assert.ok(!bytes.includes(saved.csrf), "The download must omit the CSRF token");
  assert.ok(!bytes.includes(seed.tokens.owner), "The download must omit the owner's session token");
  const file = path.join(workspace, "credit-snapshot.html");
  await writeFile(file, bytes, { mode: 0o600 });

  const offline = await portable.newPage();
  watchErrors(offline, errors);
  await offline.goto(pathToFileURL(file).href);
  await checkCsp(offline, download.headers()["content-security-policy"], "portable");
  await verifySnapshotProjection(offline);
  const stamp = await offline.locator(".snapshot-edition > p").first().innerText();
  assert.match(stamp, /^v2 · Example Owner · \d{4}-\d{2}-\d{2}$/u);
  await text(offline, THESIS).waitFor();
  await openVerify(offline);
  const modified = text(snapshotChrome(offline).getByRole("status"), "Modified copy");
  assert.equal(await modified.count(), 0);
  await editMode(offline);
  await thesis(offline).fill(OFFLINE_THESIS);
  await modified.waitFor();
  await verifyPrint(offline);
  await offline.evaluate(() => window.scrollTo(0, 0));
  await shot(offline, outDir, SNAPSHOT_SHOTS[1]);
  await offline.close();
  assert.deepEqual(errors, [], "Expected zero Snapshot console and page errors");
  return edition.html_sha256;
}

await using resources = new AsyncDisposableStack();
const output = process.env.CREDIT_OS_IQ_PROOF_OUT || "proof-artifacts/iq-proof";
const outDir = path.resolve(project, output, "p4-08");
const relative = path.relative(project, outDir);
assert.ok(relative && !relative.startsWith("..") && !path.isAbsolute(relative));
await mkdir(outDir, { recursive: true });
const receipt = path.join(outDir, "impeccable-receipt.json");
await rm(receipt, { force: true });

const workspace = await mkdtemp(path.join(tmpdir(), "iq-p4-08-"));
resources.defer(() => rm(workspace, { recursive: true, force: true }));
const seed = await startSeed(resources, workspace);
const publicSeed = await startSeed(resources, path.join(workspace, "public"), true);
const proxy = await createOfflineProxy();
resources.defer(() => proxy.close());
const channel = process.env.CREDIT_OS_PROOF_BROWSER ?? "chrome";
const browser = await chromium.launch({ channel, proxy: proxy.settings });
resources.defer(() => browser.close());
const options = { viewport: { width: 1440, height: HEIGHT }, serviceWorkers: "block" };
const owner = await browser.newContext(options);
await owner.addCookies([
  { name: "credit_os_session", value: seed.tokens.owner, url: seed.endpoint, httpOnly: true },
]);
const other = await request.newContext({
  extraHTTPHeaders: { Cookie: `credit_os_session=${seed.tokens.other}` },
});
resources.defer(() => other.dispose());
const portable = await browser.newContext({ ...options, offline: true });
const guards = await Promise.all([installOfflineGuard(owner), installOfflineGuard(portable)]);
const portableRequests = [];
portable.on("request", (req) => {
  if (/^(?:https?|wss?):/u.test(req.url())) portableRequests.push(req.url());
});
guards.push({
  assertOffline() {
    assert.deepEqual(portableRequests, [], "Portable HTML must make no HTTP requests");
  },
});

async function verifyPublicHold() {
  const context = await browser.newContext(options);
  const guard = await installOfflineGuard(context);
  await context.addCookies([
    { name: "credit_os_session", value: publicSeed.tokens.owner, url: publicSeed.endpoint },
  ]);
  const page = await context.newPage();
  const folder = publicSeed.folder;
  const snapshot = `/connected/deliverables/${folder}/credit-snapshot.html`;
  const reason = "Deal fields for new-issue runs are not released yet.";
  for (const enabled of [false, true]) {
    if (enabled) {
      await publicSeed.release();
    }
    for (const route of [
      "/connected/library",
      "/connected/snapshot",
      `/connected/snapshot?run=${folder}`,
    ]) {
      const reply = await context.request.get(new URL(route, publicSeed.endpoint).href);
      assert.equal(reply.status(), 200);
      const rows = Object.values((await reply.json()).workspace.runs);
      const row = rows.find((run) => run.folder === folder);
      assert.equal(row.deal_hold, reason);
      assert.ok(!row.trust_strip && !row.tranche_proposals);
    }
    for (const route of [snapshot, `${snapshot}?download=1`]) {
      const reply = await context.request.get(new URL(route, publicSeed.endpoint).href);
      assert.equal(reply.status(), 200);
      const pattern = /id="credit-snapshot-data" type="application\/json">(.*?)<\/script>/u;
      const data = JSON.parse((await reply.text()).match(pattern)[1]);
      assert.equal(data.deal_hold, reason);
      assert.ok(!data.trust_strip && !data.tranche_proposals);
      const { traceId, ...fields } = data.kpis.creditScore;
      assert.deepEqual(fields, {
        value: null,
        display: "–",
        unit: null,
        subline: [],
        modelRef: null,
      });
      const gap = data.sources.traceById[traceId];
      assert.equal(gap.kind, "gap");
      assert.equal(gap.reason, reason);
      assert.deepEqual(data.recommendations.creditScore, {
        score: null,
        scoreName: null,
        scoredCount: 0,
        totalFactors: 17,
        mean: null,
        floored: false,
        floorReason: null,
        gaps: [],
      });
      const entries = data.sources.register.filter(
        (entry) =>
          entry.block === "Credit Score" &&
          entry.row === "Credit Score" &&
          entry.column === "Value",
      );
      assert.equal(entries.length, 1);
      assert.equal(entries[0].kind, "gap");
      assert.equal(entries[0].written, reason);
      for (const trace of Object.values(data.sources.traceById)) {
        for (const operand of trace.operands) {
          if (operand.label === "Credit Score") assert.equal(operand.value, null);
        }
      }
    }
    for (const route of [`/report/${folder}#overview`, snapshot]) {
      assert.equal((await page.goto(new URL(route, publicSeed.endpoint).href))?.status(), 200);
      await text(page, reason).waitFor();
      if (route === snapshot) {
        const score = page.getByTestId("kpi-creditScore");
        await score.waitFor();
        assert.equal(await score.innerText(), "–");
      }
      for (const label of ["Legacy Archive", "Proposed call", "Indicative (Talk)"]) {
        assert.equal(await text(page, label).count(), 0);
      }
      assert.equal(await page.getByRole("group", { name: "Trust strip" }).count(), 0);
    }
  }
  guard.assertOffline();
  await context.close();
}

let editionSha256;
await runGuarded(async () => {
  await verifyPublicHold();
  const route = new URL(`/report/${seed.folder}#overview`, seed.endpoint);
  await proveOverview(owner, route, outDir);
  editionSha256 = await proveSnapshots(owner, other, portable, seed, outDir, workspace);
}, guards);
const evidence = {
  case: { kind: seed.caseKind, runDigest: seed.runDigest },
  revision: proofRevision(project),
  scope: "Synthetic sealed publication, AE-1 Overview and both Snapshot modes, AE-4 editions",
  browser: { channel, version: browser.version() },
  browserProxyBlocks: proxy.attempts.length,
  cells: WIDTHS.flatMap((width) => THEMES.map((theme) => ({ width, height: HEIGHT, theme }))),
  contrastWidths: [1024, 1440],
  snapshot: { edition: 2, sha256: editionSha256 },
  screenshots: [
    ...Object.entries(CAPTURE_THEMES).map(([width, theme]) => `overview-${width}-${theme}.png`),
    ...SNAPSHOT_SHOTS,
  ],
  automatedChecks: "passed",
  visualReview: "pending Impeccable and unslop review of the captured evidence",
};
await writeFile(receipt, JSON.stringify(evidence, null, 2) + "\n");
console.log(`PASS iq-proof-p4-overview-snapshot (${outDir})`);
