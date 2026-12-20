// Cloud Chrome proof for IQ Slice 1b (`1b-8b-2`, S1BR-8, S1BR-15).
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { createIqArtifacts, proofRevision } from "./iq-proof-harness.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";
import { park, runGuarded } from "./iq-proof-steps.mjs";

const project = fileURLToPath(new URL("../../", import.meta.url));
const pythonBin = process.platform === "win32" ? "Scripts/python.exe" : "bin/python";
const python = path.join(project, ".venv", pythonBin);
const SEED = path.join(project, "web", "scripts", "iq-proof-1b-seed.py");
const PRIVATE_BANNER = "Private memory exists and is not loaded in a public chat";
const NOT_CHECKED = "Figures below were computed by code in this chat and are not checked.";
const has = (scope, text) => scope.getByText(text, { exact: true }).waitFor();
const btn = (scope, name) => scope.getByRole("button", { name, exact: true });

async function startSeedService(resources) {
  const ws = await mkdtemp(path.join(tmpdir(), "iq-1b-"));
  resources.defer(() => rm(ws, { recursive: true, force: true }));
  const env = { PYTHONPATH: [project, path.join(project, "src")].join(path.delimiter) };
  for (const k of ["PATH", "LANG", "TMPDIR", "TMP", "TEMP", "SystemRoot", "LOCALAPPDATA"]) {
    if (process.env[k] !== undefined) env[k] = process.env[k];
  }
  const args = [SEED, "--root", path.join(ws, "root"), "--accounts-dir", path.join(ws, "acc")];
  const child = spawn(python, args, { cwd: project, env, stdio: ["ignore", "pipe", "pipe"] });
  let stderr = "";
  child.stderr.setEncoding("utf8");
  child.stderr.on("data", (c) => (stderr = (stderr + c).slice(-8000)));
  const exited = new Promise((res, rej) => {
    child.once("error", rej);
    child.once("close", res);
  });
  resources.defer(async () => {
    if (child.exitCode === null && child.signalCode === null) child.kill();
    const t = setTimeout(() => child.kill("SIGKILL"), 5000);
    await exited.finally(() => clearTimeout(t));
  });
  const lines = createInterface({ input: child.stdout });
  let timer;
  try {
    const line = await Promise.race([
      new Promise((res) => lines.once("line", res)),
      new Promise((_, rej) => (timer = setTimeout(() => rej(new Error("seed timeout")), 30000))),
      exited.then((c) => Promise.reject(new Error(`seed exited (${c}). ${stderr}`))),
    ]);
    let parsed;
    try {
      parsed = JSON.parse(line);
    } catch {
      // A JSON parser's error can quote the session token in a truncated announcement.
      throw new Error("Invalid JSON from the IQ 1b proof service");
    }
    assert.match(parsed?.endpoint ?? "", /^http:\/\/127\.0\.0\.1:\d+\/$/u);
    assert.match(parsed?.token ?? "", /^[\w-]{43}$/u);
    assert.match(parsed?.sessionId ?? "", /^[0-9a-f]{32}$/u);
    return parsed;
  } finally {
    clearTimeout(timer);
    lines.close();
    child.stdout.resume();
  }
}

async function prepareOutDir() {
  const outEnv = process.env.CREDIT_OS_IQ_PROOF_OUT;
  if (!outEnv) return (await createIqArtifacts()).directory;
  const dir = path.resolve(project, outEnv);
  const rel = path.relative(project, dir);
  assert.ok(rel && !rel.startsWith("..") && !path.isAbsolute(rel), "out dir inside workspace");
  await mkdir(dir, { recursive: true });
  const revision = process.env.CREDIT_OS_PROOF_SHA ?? proofRevision(project);
  await writeFile(path.join(dir, "proof.json"), JSON.stringify({ revision }, null, 2) + "\n");
  return dir;
}

async function checkThemeContrast(page, route) {
  for (const theme of ["dark", "dim", "light"]) {
    await page.evaluate(async (t) => {
      localStorage.setItem("credit-os:theme", t);
      document.documentElement.setAttribute("data-theme", t);
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
      for (const a of document.getAnimations()) {
        if (a.effect?.getComputedTiming().iterations !== Infinity) a.finish();
      }
      await new Promise((r) => requestAnimationFrame(r));
    }, theme);
    const problems = await page.evaluate((active) => {
      const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
      const rgba = (v) => {
        ctx.clearRect(0, 0, 1, 1);
        ctx.fillStyle = v;
        ctx.fillRect(0, 0, 1, 1);
        return ctx.getImageData(0, 0, 1, 1).data;
      };
      const over = (t, b) => b.map((c, i) => (t[i] * t[3] + c * (255 - t[3])) / 255);
      const bg = (n) =>
        n
          ? over(rgba(getComputedStyle(n).backgroundColor), bg(n.parentElement))
          : [...rgba("Canvas").slice(0, 3)];
      const lum = (rgb) =>
        [0.2126, 0.7152, 0.0722].reduce((sum, w, i) => {
          const v = rgb[i] / 255;
          return sum + w * (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
        }, 0);
      const fails = [];
      for (const el of (document.querySelector("main") ?? document.body).querySelectorAll("*")) {
        if (el.closest('[aria-hidden="true"], [aria-disabled="true"], :disabled')) continue;
        const txt = [...el.childNodes]
          .map((n) => (n.nodeType === 3 ? n.textContent.trim() : ""))
          .join("");
        const [rect, css] = [el.getBoundingClientRect(), getComputedStyle(el)];
        const hidden = css.visibility === "hidden" || css.display === "none";
        if (!txt || rect.width <= 1 || rect.height <= 1 || hidden) continue;
        if (parseFloat(css.opacity) === 0) continue;
        const fill = bg(el);
        const [x, y] = [lum(over(rgba(css.color), fill)), lum(fill)];
        const cr = (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
        const sz = parseFloat(css.fontSize);
        const bold = (parseInt(css.fontWeight, 10) || 400) >= 700;
        const min = sz >= 24 || (sz >= 18.66 && bold) ? 3 : 4.5;
        if (cr < min) fails.push({ theme: active, text: txt.slice(0, 50), ratio: cr, min });
      }
      return fails;
    }, theme);
    assert.deepEqual(problems, [], `WCAG AA contrast failed on ${route} (${theme})`);
  }
}

async function openGuarded(context, url, errors, allowMcp409 = false) {
  const page = await context.newPage();
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    const ok =
      allowMcp409 && m.text().includes("409") && (m.location().url ?? "").includes("/mcp-servers");
    if (!ok) errors.push(`console.error: ${m.text()}`);
  });
  if (url !== null) {
    await page.goto(url);
    await park(page);
  }
  return page;
}

async function finishRoute(page, route, outDir, shot) {
  assert.equal(/[$£€]|\bUSD\b/i.test(await page.locator("body").innerText()), false);
  await checkThemeContrast(page, route);
  await page.screenshot({ path: path.join(outDir, shot), animations: "disabled" });
}

const run = (page, fn) => fn(page).finally(() => page.close());

async function verifyMemory(context, endpoint, outDir, errors) {
  const pub = "Example P covenants tighten above 4.5x net leverage.";
  const priv = "Internal desk threshold note on Example P.";
  await run(await openGuarded(context, new URL("/iq/memory", endpoint).href, errors), async (p) => {
    await Promise.all([
      p.getByRole("heading", { level: 1, name: "Memory", exact: true }).waitFor(),
      has(p, PRIVATE_BANNER),
      has(p, pub),
      has(p, priv),
    ]);
    await finishRoute(p, "/iq/memory", outDir, "1b-memory.png");
    const pubItem = p.getByRole("listitem").filter({ hasText: pub });
    await btn(pubItem, "Edit").click();
    const editingItem = p
      .getByRole("listitem")
      .filter({ has: p.getByRole("textbox", { name: "Memory text", exact: true }) });
    const edited = "Example P covenants tighten above 4.25x net leverage.";
    await editingItem.getByRole("textbox", { name: "Memory text", exact: true }).fill(edited);
    await btn(editingItem, "Save").click();
    await has(p, edited);
    await btn(p.getByRole("listitem").filter({ hasText: edited }), "Remove").click();
    await p.getByText(edited, { exact: true }).waitFor({ state: "detached" });
    await has(p, priv);
  });
}

async function verifySession(context, endpoint, sid, outDir, errors) {
  const route = `/iq/s/${sid}`;
  await run(await openGuarded(context, new URL(route, endpoint).href, errors), async (page) => {
    const queries = page.getByRole("region", { name: "Outbound queries", exact: true });
    await has(queries, "Web search: Example P leverage guidance");
    const refused = queries.getByRole("listitem").filter({
      hasText: "A tool call was refused: the tool is not one this chat offers.",
    });
    await has(refused, "Refused");
    const drafts = page.getByRole("region", { name: "Drafts", exact: true });
    await Promise.all([has(drafts, "credit-memo.md"), has(drafts, "leverage-table.csv")]);
    assert.equal(await drafts.getByText(NOT_CHECKED, { exact: true }).count(), 1);
    const text = await page.locator("body").innerText();
    assert.equal(/MODEL_DRAFT_SECRET_BYTES|SANDBOX_DRAFT_SECRET_BYTES/.test(text), false);
    await finishRoute(page, route, outDir, "1b-chat-notices-drafts.png");
  });
}

async function verifyAdminNoMcp(context, endpoint, outDir, errors) {
  await run(await openGuarded(context, null, errors, true), async (page) => {
    const mcpReply = page
      .waitForResponse((res) => new URL(res.url()).pathname === "/connected/iq/admin/mcp-servers")
      .then(
        (res) => ({ ok: true, res }),
        (error) => ({ ok: false, error }),
      );
    await page.goto(new URL("/iq/admin", endpoint).href);
    await park(page);
    const outcome = await mcpReply;
    if (!outcome.ok) throw outcome.error;
    assert.equal(outcome.res.status(), 409);
    await Promise.all([
      page.getByRole("heading", { level: 1, name: "IQ administration", exact: true }).waitFor(),
      has(page, "No active stops."),
    ]);
    assert.equal(await page.getByRole("heading", { name: /mcp/i }).count(), 0);
    assert.equal(/\bmcp\b/i.test(await page.locator("body").innerText()), false);
    await finishRoute(page, "/iq/admin", outDir, "1b-admin-no-mcp.png");
  });
}

await using resources = new AsyncDisposableStack();
const outDir = await prepareOutDir();
const proxy = await createOfflineProxy();
resources.defer(() => proxy.close());
const ch = process.env.CREDIT_OS_PROOF_BROWSER;
const browser = await chromium.launch({ ...(ch ? { channel: ch } : {}), proxy: proxy.settings });
resources.defer(() => browser.close());
const { endpoint, token, sessionId } = await startSeedService(resources);
const context = await browser.newContext({
  viewport: { width: 1440, height: 900 },
  serviceWorkers: "block",
});
resources.defer(() => context.close());
const guard = await installOfflineGuard(context);
await context.addCookies([
  { name: "credit_os_session", value: token, url: endpoint, httpOnly: true },
]);
const errors = [];
await runGuarded(
  async () => {
    await verifyMemory(context, endpoint, outDir, errors);
    await verifySession(context, endpoint, sessionId, outDir, errors);
    await verifyAdminNoMcp(context, endpoint, outDir, errors);
  },
  [
    guard,
    {
      assertOffline() {
        assert.equal(
          proxy.attempts.length,
          0,
          `Non-loopback proxy requests attempted: ${JSON.stringify(proxy.attempts)}`,
        );
      },
    },
  ],
);
assert.deepEqual(errors, [], "Expected zero browser console or page errors");
console.log(`PASS iq-proof-1b (${outDir})`);
